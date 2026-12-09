"""
=============================================================================
 CAPA DE COBROS: CARGOS, MATRÍCULA Y UNIFORME
=============================================================================
Separa la DEUDA (fact_cargos) del PAGO (fact_pagos). Antes la app deducía lo
que un jugador debía comparando sus pagos contra un precio escrito a mano en
el código, y al cambiar ese precio se reevaluaban también los meses cerrados.

Regla central: cada cargo CONGELA su monto al crearse. El precio del catálogo
(dim_concepto_cobro.monto_actual) sirve solo de valor por defecto para cargos
nuevos; el histórico vive en fact_cargos.monto. Por eso cambiar el precio
nunca altera el pasado y no hace falta ninguna tabla de vigencias.

El estado de un cobro (pagado / parcial / pendiente) se lee SIEMPRE de la
vista v_estado_cargos, que cruza ambos hechos por sus dimensiones conformadas.
Es la única fuente de verdad: antes administración y portal lo calculaban por
separado y podían contradecirse.
=============================================================================
"""
from datetime import date
from typing import Optional

import streamlit as st

from backend.database import (
    _asegurar_fk_tiempo,
    _fecha_to_fk_tiempo,
    _get_admin_client,
    get_supabase,
    logger,
    user_cached,
)

# Claves del catálogo (dim_concepto_cobro). Son estables: forman parte del
# modelo, igual que los id de dim_tiempo.
CONCEPTO_MENSUALIDAD = 1
CONCEPTO_MATRICULA = 2

# Miembro "No aplica" de dim_tiempo. La matrícula es un cobro único y no
# pertenece a ningún mes, pero un hecho no puede tener FK nulas.
PERIODO_NO_APLICA = 19000101


def periodo_de(anio: int, mes: int) -> int:
    """Clave de dim_tiempo para el periodo mensual (primer día del mes)."""
    return int(f"{anio}{mes:02d}01")


# ---------------------------------------------------------------------------
# CATÁLOGO DE CONCEPTOS
# ---------------------------------------------------------------------------

@user_cached(ttl=300)
def obtener_conceptos() -> list:
    """Catálogo de conceptos cobrables. Tabla diminuta: se cachea entera."""
    try:
        res = (
            get_supabase()
            .table("dim_concepto_cobro")
            .select("id_concepto, clave, nombre, periodicidad, monto_actual, activo")
            .order("id_concepto")
            .execute()
        )
        return res.data or []
    except Exception as e:
        logger.error(f"Error al obtener conceptos de cobro: {e}")
        return []


def monto_por_defecto(concepto_id: int) -> float:
    """Monto vigente del catálogo, usado SOLO al crear cargos nuevos."""
    for c in obtener_conceptos():
        if c["id_concepto"] == concepto_id:
            return float(c["monto_actual"])
    return 0.0


def actualizar_monto_concepto(concepto_id: int, nuevo_monto: float) -> bool:
    """Cambia el precio de catálogo. No toca ningún cargo ya emitido.

    Es justamente lo que se busca: el precio nuevo rige para lo que se genere
    de aquí en adelante y los meses ya cobrados conservan el suyo.
    """
    try:
        _get_admin_client().table("dim_concepto_cobro").update(
            {"monto_actual": nuevo_monto}
        ).eq("id_concepto", concepto_id).execute()
        obtener_conceptos.clear()
        return True
    except Exception as e:
        logger.error(f"Error al actualizar monto del concepto {concepto_id}: {e}")
        st.error("No se pudo actualizar el precio. Intenta de nuevo.")
        return False


# ---------------------------------------------------------------------------
# GENERACIÓN DE CARGOS
# ---------------------------------------------------------------------------

def generar_cargos_mes(anio: int, mes: int) -> int:
    """Crea la mensualidad del periodo para los jugadores activos que no la tengan.

    Idempotente: se apoya en UNIQUE (jugador_id, concepto_id, fk_tiempo_periodo),
    así que llamarla dos veces no duplica nada. Devuelve cuántos cargos creó.
    """
    try:
        periodo = periodo_de(anio, mes)
        _asegurar_fk_tiempo(periodo)
        cli = _get_admin_client()

        activos = (
            cli.table("dim_jugador").select("id").eq("estado", "Activo").execute().data
        ) or []
        if not activos:
            return 0

        ya = (
            cli.table("fact_cargos")
            .select("jugador_id")
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("fk_tiempo_periodo", periodo)
            .execute()
            .data
        ) or []
        con_cargo = {c["jugador_id"] for c in ya}

        monto = monto_por_defecto(CONCEPTO_MENSUALIDAD)
        nuevos = [
            {
                "jugador_id": j["id"],
                "concepto_id": CONCEPTO_MENSUALIDAD,
                "fk_tiempo_periodo": periodo,
                "monto": monto,
            }
            for j in activos
            if j["id"] not in con_cargo
        ]
        if not nuevos:
            return 0

        for i in range(0, len(nuevos), 500):
            cli.table("fact_cargos").insert(nuevos[i:i + 500]).execute()

        obtener_estado_cobros.clear()
        return len(nuevos)
    except Exception as e:
        logger.error(f"Error al generar cargos de {mes}/{anio}: {e}")
        st.error("No se pudieron generar los cargos del mes. Intenta de nuevo.")
        return 0


def asegurar_cargo_matricula(jugador_id: str) -> bool:
    """Crea la matrícula de un jugador si aún no la tiene.

    Se llama al registrar un jugador nuevo. La UNIQUE del modelo garantiza una
    sola matrícula por jugador aunque esto se invoque de más.
    """
    try:
        cli = _get_admin_client()
        ya = (
            cli.table("fact_cargos")
            .select("id")
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MATRICULA)
            .execute()
            .data
        )
        if ya:
            return True
        cli.table("fact_cargos").insert({
            "jugador_id": jugador_id,
            "concepto_id": CONCEPTO_MATRICULA,
            "fk_tiempo_periodo": PERIODO_NO_APLICA,
            "monto": monto_por_defecto(CONCEPTO_MATRICULA),
        }).execute()
        obtener_estado_cobros.clear()
        return True
    except Exception as e:
        logger.error(f"Error al crear la matrícula de {jugador_id}: {e}")
        return False


# ---------------------------------------------------------------------------
# ESTADO DE COBROS (LECTURA DESDE LA VISTA)
# ---------------------------------------------------------------------------

@user_cached(ttl=60)
def obtener_estado_cobros(concepto_id: int, periodo: int) -> list:
    """Estado de un concepto y periodo, con los datos del jugador y su apoderado.

    Lee de v_estado_cargos: el estado viene ya calculado por la base, idéntico
    para administración y para el portal.
    """
    try:
        cargos = (
            get_supabase()
            .table("v_estado_cargos")
            .select("cargo_id, jugador_id, monto, pagado, saldo, estado")
            .eq("concepto_id", concepto_id)
            .eq("fk_tiempo_periodo", periodo)
            .execute()
            .data
        ) or []
        if not cargos:
            return []

        jugadores = (
            get_supabase()
            .table("dim_jugador")
            .select(
                "id, nombre, rut, estado, categoria_id, "
                "dim_apoderado(nombre, telefono, rut), "
                "dim_categoria(nombre)"
            )
            .execute()
            .data
        ) or []
        por_id = {j["id"]: j for j in jugadores}

        salida = []
        for c in cargos:
            j = por_id.get(c["jugador_id"])
            if not j:
                continue
            apo = j.get("dim_apoderado") or {}
            cat = j.get("dim_categoria") or {}
            salida.append({
                "cargo_id":           c["cargo_id"],
                "jugador_id":         c["jugador_id"],
                "jugador_nombre":     j.get("nombre", ""),
                "jugador_rut":        j.get("rut", ""),
                "jugador_estado":     j.get("estado", ""),
                "categoria":          cat.get("nombre", "Sin Categoría"),
                "apoderado_nombre":   apo.get("nombre", "Sin apoderado"),
                "apoderado_telefono": apo.get("telefono", ""),
                "apoderado_rut":      apo.get("rut", ""),
                "monto":              float(c["monto"]),
                "pagado":             float(c["pagado"]),
                "saldo":              float(c["saldo"]),
                "estado":             c["estado"],
            })
        return sorted(salida, key=lambda x: (x["categoria"], x["jugador_nombre"]))
    except Exception as e:
        logger.error(f"Error al obtener estado de cobros: {e}")
        st.error("No se pudo cargar el estado de cobros. Intenta recargar la página.")
        return []


@user_cached(ttl=60)
def obtener_cargos_jugador(jugador_id: str) -> list:
    """Todos los cargos de un jugador con su estado. Lo usa el portal."""
    try:
        return (
            get_supabase()
            .table("v_estado_cargos")
            .select("cargo_id, concepto_id, fk_tiempo_periodo, monto, pagado, saldo, estado")
            .eq("jugador_id", jugador_id)
            .execute()
            .data
        ) or []
    except Exception as e:
        logger.error(f"Error al obtener cargos del jugador {jugador_id}: {e}")
        return []


def matricula_pagada(jugador_id: str) -> bool:
    """True si el jugador tiene la matrícula saldada.

    De aquí sale el derecho al uniforme: no se guarda en ninguna columna para
    que no existan dos fuentes de verdad que puedan contradecirse.
    """
    for c in obtener_cargos_jugador(jugador_id):
        if c["concepto_id"] == CONCEPTO_MATRICULA:
            return c["estado"] == "pagado"
    return False


# ---------------------------------------------------------------------------
# UNIFORME
# ---------------------------------------------------------------------------

@user_cached(ttl=60)
def obtener_entregas_uniforme() -> dict:
    """jugador_id -> fecha de entrega, para los uniformes ya entregados."""
    try:
        res = (
            get_supabase()
            .table("fact_entrega_uniforme")
            .select("jugador_id, dim_tiempo(fecha)")
            .execute()
            .data
        ) or []
        return {
            e["jugador_id"]: (e.get("dim_tiempo") or {}).get("fecha", "")
            for e in res
        }
    except Exception as e:
        logger.error(f"Error al obtener entregas de uniforme: {e}")
        return {}


def registrar_entrega_uniforme(jugador_id: str, fecha: Optional[date] = None) -> bool:
    """Marca el uniforme como entregado. La UNIQUE impide registrarlo dos veces."""
    try:
        fecha = fecha or date.today()
        fk = _fecha_to_fk_tiempo(fecha)
        _asegurar_fk_tiempo(fk)
        usuario_id = (st.session_state.get("user") or {}).get("id")
        _get_admin_client().table("fact_entrega_uniforme").insert({
            "jugador_id": jugador_id,
            "fk_tiempo": fk,
            "usuario_id": usuario_id,
        }).execute()
        obtener_entregas_uniforme.clear()
        return True
    except Exception as e:
        # El duplicado es el caso esperado si se pulsa dos veces: no es un error
        if "duplicate key" in str(e).lower() or "uq_entrega_uniforme" in str(e):
            logger.info(f"El uniforme de {jugador_id} ya estaba entregado")
            obtener_entregas_uniforme.clear()
            return True
        logger.error(f"Error al registrar entrega de uniforme: {e}")
        st.error("No se pudo registrar la entrega del uniforme.")
        return False


def anular_entrega_uniforme(jugador_id: str) -> bool:
    """Deshace una entrega registrada por error."""
    try:
        _get_admin_client().table("fact_entrega_uniforme") \
            .delete().eq("jugador_id", jugador_id).execute()
        obtener_entregas_uniforme.clear()
        return True
    except Exception as e:
        logger.error(f"Error al anular entrega de uniforme: {e}")
        st.error("No se pudo anular la entrega del uniforme.")
        return False


def anular_cargo_matricula(cargo_id: str, motivo: str) -> bool:
    """Anula o exonera un cargo de matrícula (ej. beca o retiro) dejando motivo registrado."""
    try:
        motivo_limpio = (motivo or "").strip()
        if not motivo_limpio:
            st.warning("Ingresa un motivo para exonerar o anular la matrícula.")
            return False
        res = (
            _get_admin_client()
            .table("fact_cargos")
            .update({"anulado": True, "motivo_anulacion": motivo_limpio})
            .eq("id", cargo_id)
            .eq("concepto_id", CONCEPTO_MATRICULA)
            .execute()
        )
        if not res.data:
            return False
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al anular cargo de matrícula {cargo_id}: {e}")
        st.error("No se pudo anular el cargo de matrícula.")
        return False


def reactivar_cargo_matricula(cargo_id: str) -> bool:
    """Reactiva un cargo de matrícula que había sido anulado por error."""
    try:
        res = (
            _get_admin_client()
            .table("fact_cargos")
            .update({"anulado": False, "motivo_anulacion": None})
            .eq("id", cargo_id)
            .eq("concepto_id", CONCEPTO_MATRICULA)
            .execute()
        )
        if not res.data:
            return False
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al reactivar cargo de matrícula {cargo_id}: {e}")
        st.error("No se pudo reactivar el cargo de matrícula.")
        return False


@user_cached(ttl=60)
def obtener_matriculas_anuladas() -> list:
    """Lista los cargos de matrícula anulados/exonerados con datos del jugador."""
    try:
        res = (
            get_supabase()
            .table("fact_cargos")
            .select(
                "id, jugador_id, monto, motivo_anulacion, "
                "dim_jugador(nombre, rut, estado, dim_categoria(nombre))"
            )
            .eq("concepto_id", CONCEPTO_MATRICULA)
            .eq("anulado", True)
            .execute()
        )
        salida = []
        for r in (res.data or []):
            jug = r.get("dim_jugador") or {}
            cat = jug.get("dim_categoria") or {}
            salida.append({
                "cargo_id": r["id"],
                "jugador_id": r["jugador_id"],
                "jugador_nombre": jug.get("nombre", "Desconocido"),
                "jugador_rut": jug.get("rut", ""),
                "jugador_estado": jug.get("estado", ""),
                "categoria": cat.get("nombre", "Sin Categoría"),
                "monto": float(r.get("monto") or 0),
                "motivo": r.get("motivo_anulacion") or "",
            })
        return sorted(salida, key=lambda x: x["jugador_nombre"].lower())
    except Exception as e:
        logger.error(f"Error al obtener matrículas anuladas: {e}")
        return []


def limpiar_cache_cobros() -> None:
    """Invalida los cachés de esta capa tras registrar un pago o un cargo."""
    for f in (obtener_conceptos, obtener_estado_cobros,
              obtener_cargos_jugador, obtener_entregas_uniforme,
              obtener_matriculas_anuladas):
        try:
            f.clear()
        except Exception:
            pass
