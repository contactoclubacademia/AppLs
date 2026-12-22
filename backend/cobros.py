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
from datetime import date, datetime, timezone
from backend.utils import hoy_chile
from typing import Optional

import streamlit as st

from backend.database import (
    _asegurar_fk_tiempo,
    _fetch_all,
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

# La matrícula es un cobro único de por vida: apunta a este miembro "No aplica"
# de dim_tiempo (un hecho no puede tener FK nula).
PERIODO_NO_APLICA = 19000101

# Motivo con el que se anulan los cargos futuros de un jugador dado de baja. Se
# usa también para reconocerlos y reactivarlos si el jugador vuelve.
MOTIVO_BAJA = "Baja del jugador"


def periodo_de(anio: int, mes: int) -> int:
    """Clave de dim_tiempo para el periodo mensual (primer día del mes)."""
    return int(f"{anio}{mes:02d}01")


def periodo_matricula(anio=None) -> int:
    """Clave de dim_tiempo de la matrícula. Es un cobro ÚNICO por jugador (de por
    vida): siempre apunta al miembro "No aplica", sin importar el año. El UNIQUE
    (jugador, concepto, periodo) de fact_cargos garantiza una sola matrícula."""
    return PERIODO_NO_APLICA


def temporada_actual() -> int:
    """Año calendario actual."""
    return hoy_chile().year


def etiqueta_matricula(periodo=None) -> str:
    """Rótulo de la matrícula (cobro único, sin año)."""
    return "Matrícula"


def anio_de_periodo(periodo: int) -> int:
    """Año de una clave de dim_tiempo (AAAAMMDD)."""
    return int(str(int(periodo))[:4])


def aplicar_descuento(monto, descuento_pct) -> float:
    """monto * (1 - descuento/100), redondeado al peso. Descuento fuera de 0-100 se acota."""
    try:
        pct = min(100.0, max(0.0, float(descuento_pct or 0)))
    except (TypeError, ValueError):
        pct = 0.0
    return float(int(float(monto) * (100.0 - pct) / 100.0 + 0.5))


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


_CONFIG_COBRO_ARCHIVO = "config_cobro.json"
DIA_COBRO_DEFECTO = 1


@st.cache_data(ttl=60, show_spinner=False)
def obtener_config_cobro() -> dict:
    """Configuración del día de cobro: {"dia_fijo": bool, "dia": int (1-28)}.

    dia_fijo=False -> "como está": la mensualidad rige desde el día 1 del mes.
    dia_fijo=True  -> se cobra a todos desde el día `dia`.
    Se guarda en el Storage privado (sin tablas). Si no existe o falla, se
    asume el comportamiento actual (día fijo apagado).
    """
    try:
        import json
        from backend.database import _bucket_config
        raw = _bucket_config().download(_CONFIG_COBRO_ARCHIVO)
        data = json.loads(raw.decode("utf-8"))
        dia = min(28, max(1, int(data.get("dia_cobro", DIA_COBRO_DEFECTO))))
        return {"dia_fijo": bool(data.get("dia_fijo", False)), "dia": dia}
    except Exception:
        return {"dia_fijo": False, "dia": DIA_COBRO_DEFECTO}


def obtener_dia_cobro() -> int:
    """Día del mes desde el cual rige la mensualidad (1 si el día fijo está apagado)."""
    cfg = obtener_config_cobro()
    return cfg["dia"] if cfg["dia_fijo"] else DIA_COBRO_DEFECTO


def guardar_config_cobro(dia_fijo: bool, dia: int) -> bool:
    """Guarda el interruptor y el día. Solo afecta a los meses que se emitan de
    aquí en adelante; los ya emitidos no cambian."""
    try:
        import json
        from backend.database import _bucket_config
        dia = min(28, max(1, int(dia)))
        _bucket_config().upload(
            _CONFIG_COBRO_ARCHIVO,
            json.dumps({"dia_fijo": bool(dia_fijo), "dia_cobro": dia}).encode("utf-8"),
            file_options={"content-type": "application/json", "upsert": "true"},
        )
        obtener_config_cobro.clear()
        return True
    except Exception as e:
        logger.error(f"Error al guardar la configuración de cobro: {e}")
        st.error("No se pudo guardar la configuración de cobro. Intenta de nuevo.")
        return False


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

def _activos_con_descuento(cli) -> list:
    """Jugadores activos con su % de beca. Si la columna descuento_pct aún no
    existe (migración 20261221_11 sin aplicar), cae a solo el id y sin descuento."""
    try:
        return _fetch_all(
            lambda: cli.table("dim_jugador")
            .select("id, descuento_pct").eq("estado", "Activo").order("id")
        )
    except Exception:
        return _fetch_all(
            lambda: cli.table("dim_jugador").select("id").eq("estado", "Activo").order("id")
        )


def _descuento_de(cli, jugador_id: str) -> float:
    """% de beca de un jugador (0 si no tiene o si la columna aún no existe)."""
    try:
        res = (
            cli.table("dim_jugador").select("descuento_pct")
            .eq("id", jugador_id).limit(1).execute().data
        )
        return float((res[0].get("descuento_pct") if res else 0) or 0)
    except Exception:
        return 0.0


def mes_ya_emitido(anio: int, mes: int) -> bool:
    """True si ya existe al menos una mensualidad emitida para ese mes."""
    try:
        res = (
            _get_admin_client().table("fact_cargos").select("id")
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("fk_tiempo_periodo", periodo_de(anio, mes))
            .limit(1).execute()
        )
        return bool(res.data)
    except Exception as e:
        logger.warning(f"No se pudo comprobar si {mes}/{anio} ya fue emitido: {e}")
        return False


def generar_cargos_mes(anio: int, mes: int, silencioso: bool = False) -> int:
    """Crea la mensualidad del periodo para los jugadores activos que no la tengan.

    Idempotente: se apoya en UNIQUE (jugador_id, concepto_id, fk_tiempo_periodo),
    así que llamarla dos veces no duplica nada (tampoco recrea un cargo que se
    anuló a propósito: sigue ocupando la fila). Cada cargo aplica la beca del
    jugador (dim_jugador.descuento_pct) sobre el precio vigente. Devuelve
    cuántos cargos creó. Con silencioso=True no muestra errores en pantalla
    (para la emisión automática al entrar).
    """
    try:
        periodo = periodo_de(anio, mes)
        _asegurar_fk_tiempo(periodo)
        cli = _get_admin_client()

        activos = _activos_con_descuento(cli)
        if not activos:
            return 0

        ya = _fetch_all(
            lambda: cli.table("fact_cargos")
            .select("id, jugador_id")
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("fk_tiempo_periodo", periodo)
            .order("id")
        )
        con_cargo = {c["jugador_id"] for c in ya}

        precio = monto_por_defecto(CONCEPTO_MENSUALIDAD)
        nuevos = [
            {
                "jugador_id": j["id"],
                "concepto_id": CONCEPTO_MENSUALIDAD,
                "fk_tiempo_periodo": periodo,
                "monto": aplicar_descuento(precio, j.get("descuento_pct")),
            }
            for j in activos
            if j["id"] not in con_cargo
        ]
        if not nuevos:
            return 0

        # upsert + ignore_duplicates: si otro administrador emite el mismo mes a la
        # vez, los cargos repetidos se ignoran en vez de fallar todo el lote.
        for i in range(0, len(nuevos), 500):
            cli.table("fact_cargos").upsert(
                nuevos[i:i + 500],
                on_conflict="jugador_id,concepto_id,fk_tiempo_periodo",
                ignore_duplicates=True,
            ).execute()

        limpiar_cache_cobros()
        return len(nuevos)
    except Exception as e:
        logger.error(f"Error al generar cargos de {mes}/{anio}: {e}")
        if not silencioso:
            st.error("No se pudieron generar los cargos del mes. Intenta de nuevo.")
        return 0


def asegurar_cargo_mensualidad(jugador_id: str, anio: Optional[int] = None,
                               mes: Optional[int] = None) -> bool:
    """Crea la mensualidad del mes en curso de UN jugador, si ese mes ya se emitió.

    Se llama al registrar, aprobar o reactivar un jugador: si la academia ya
    emitió las mensualidades de este mes, el recién llegado no puede quedar
    fuera (nadie le cobraría). Si el mes aún no se emitió no hace nada: ya lo
    emitirá generar_cargos_mes con todos. Idempotente. Devuelve True si el
    cargo existe al terminar.
    """
    try:
        hoy = hoy_chile()
        anio = anio or hoy.year
        mes = mes or hoy.month
        if not mes_ya_emitido(anio, mes):
            return False
        periodo = periodo_de(anio, mes)
        cli = _get_admin_client()
        ya = (
            cli.table("fact_cargos").select("id")
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("fk_tiempo_periodo", periodo)
            .limit(1).execute().data
        )
        if ya:
            return True
        _asegurar_fk_tiempo(periodo)
        cli.table("fact_cargos").insert({
            "jugador_id": jugador_id,
            "concepto_id": CONCEPTO_MENSUALIDAD,
            "fk_tiempo_periodo": periodo,
            "monto": aplicar_descuento(
                monto_por_defecto(CONCEPTO_MENSUALIDAD), _descuento_de(cli, jugador_id)
            ),
        }).execute()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al crear la mensualidad de {jugador_id}: {e}")
        return False


def completar_mes_en_curso() -> int:
    """Si el mes en curso ya fue emitido, emite a los activos que falten.

    Versión en lote de asegurar_cargo_mensualidad (la usa la carga masiva).
    Devuelve cuántos cargos creó.
    """
    hoy = hoy_chile()
    if not mes_ya_emitido(hoy.year, hoy.month):
        return 0
    return generar_cargos_mes(hoy.year, hoy.month, silencioso=True)


def asegurar_cargo_matricula(jugador_id: str, anio: Optional[int] = None) -> bool:
    """Crea la matrícula (cobro único) del jugador si aún no la tiene.

    Se llama al registrar un jugador nuevo y al registrar un pago de matrícula.
    La UNIQUE (jugador, concepto, periodo) garantiza una sola matrícula por
    jugador aunque esto se invoque de más. `anio` se ignora (compatibilidad).
    """
    try:
        periodo = periodo_matricula(anio or temporada_actual())
        cli = _get_admin_client()
        ya = (
            cli.table("fact_cargos")
            .select("id")
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MATRICULA)
            .eq("fk_tiempo_periodo", periodo)
            .execute()
            .data
        )
        if ya:
            return True
        _asegurar_fk_tiempo(periodo)
        cli.table("fact_cargos").insert({
            "jugador_id": jugador_id,
            "concepto_id": CONCEPTO_MATRICULA,
            "fk_tiempo_periodo": periodo,
            "monto": monto_por_defecto(CONCEPTO_MATRICULA),
        }).execute()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al crear la matrícula de {jugador_id}: {e}")
        return False


@user_cached(ttl=60)
def contar_activos_sin_cargo(concepto_id: int, periodo: int) -> int:
    """Cuántos jugadores activos NO tienen cargo de ese concepto y periodo.

    Sirve para avisar "faltan N por emitir" en Morosos y en Matrículas.
    """
    try:
        cli = _get_admin_client()
        activos = _fetch_all(
            lambda: cli.table("dim_jugador").select("id").eq("estado", "Activo").order("id")
        )
        ya = _fetch_all(
            lambda: cli.table("fact_cargos").select("id, jugador_id")
            .eq("concepto_id", concepto_id)
            .eq("fk_tiempo_periodo", periodo)
            .order("id")
        )
        con_cargo = {c["jugador_id"] for c in ya}
        return sum(1 for j in activos if j["id"] not in con_cargo)
    except Exception as e:
        logger.warning(f"No se pudo contar activos sin cargo: {e}")
        return 0


# ---------------------------------------------------------------------------
# BAJAS Y REACTIVACIONES
# ---------------------------------------------------------------------------

def anular_cargos_futuros_jugador(jugador_id: str) -> int:
    """Al dar de baja a un jugador: anula sus mensualidades de periodos FUTUROS
    (posteriores al mes actual) que no tengan pagos. Los cargos pasados y el mes
    en curso no se tocan. Devuelve cuántos anuló."""
    try:
        cli = _get_admin_client()
        hoy = hoy_chile()
        limite = periodo_de(hoy.year, hoy.month)
        cargos = (
            cli.table("fact_cargos").select("id, fk_tiempo_periodo")
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("anulado", False)
            .gt("fk_tiempo_periodo", limite)
            .execute().data
        ) or []
        if not cargos:
            return 0
        pagos = (
            cli.table("fact_pagos").select("fk_tiempo_periodo")
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .gt("fk_tiempo_periodo", limite)
            .execute().data
        ) or []
        con_pago = {p["fk_tiempo_periodo"] for p in pagos}
        ids = [c["id"] for c in cargos if c["fk_tiempo_periodo"] not in con_pago]
        if not ids:
            return 0
        cli.table("fact_cargos").update(
            {"anulado": True, "motivo_anulacion": MOTIVO_BAJA}
        ).in_("id", ids).execute()
        limpiar_cache_cobros()
        return len(ids)
    except Exception as e:
        logger.error(f"Error al anular cargos futuros de {jugador_id}: {e}")
        return 0


def reactivar_cargos_por_baja(jugador_id: str) -> int:
    """Al reactivar un jugador: restituye las mensualidades que se anularon por su
    baja y que son del mes en curso en adelante (las de meses ya pasados siguen
    anuladas: no se cobra el tiempo que estuvo fuera). Devuelve cuántas restituyó."""
    try:
        hoy = hoy_chile()
        res = (
            _get_admin_client().table("fact_cargos")
            .update({"anulado": False, "motivo_anulacion": None})
            .eq("jugador_id", jugador_id)
            .eq("concepto_id", CONCEPTO_MENSUALIDAD)
            .eq("anulado", True)
            .eq("motivo_anulacion", MOTIVO_BAJA)
            .gte("fk_tiempo_periodo", periodo_de(hoy.year, hoy.month))
            .execute()
        )
        n = len(res.data or [])
        if n:
            limpiar_cache_cobros()
        return n
    except Exception as e:
        logger.error(f"Error al reactivar cargos por baja de {jugador_id}: {e}")
        return 0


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
        cargos = _fetch_all(
            lambda: get_supabase()
            .table("v_estado_cargos")
            .select("cargo_id, jugador_id, monto, pagado, saldo, estado" + _col_saldado_fuera())
            .eq("concepto_id", concepto_id)
            .eq("fk_tiempo_periodo", periodo)
            .order("cargo_id")
        )
        if not cargos:
            return []

        jugadores = _fetch_all(
            lambda: get_supabase()
            .table("dim_jugador")
            .select(
                "id, nombre, rut, estado, categoria_id, "
                "dim_apoderado(nombre, telefono, rut), "
                "dim_categoria(nombre)"
            )
            .order("id")
        )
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
                "saldado_fuera":      bool(c.get("saldado_fuera_sistema")),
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
            .select("cargo_id, concepto_id, fk_tiempo_periodo, monto, pagado, saldo, estado" + _col_saldado_fuera())
            .eq("jugador_id", jugador_id)
            .execute()
            .data
        ) or []
    except Exception as e:
        logger.error(f"Error al obtener cargos del jugador {jugador_id}: {e}")
        return []


# ---------------------------------------------------------------------------
# Cobros saldados FUERA del sistema (migración 20261222_02)
# ---------------------------------------------------------------------------
# Para alumnos que ya pagaron (p. ej. la matrícula) antes de usar la app. No se
# inventa un pago (fact_pagos = solo dinero registrado aquí, así la recaudación
# no se infla) ni se anula el cargo (anular = exonerar/beca). Queda auditado
# (quién, cuándo, por qué) y es reversible. v_estado_cargos lo muestra 'pagado'.

MOTIVO_PAGADO_ANTES = "Pagada antes de usar el sistema"


@st.cache_data(ttl=300)
def soporta_saldado_fuera() -> bool:
    """True si la base ya tiene la columna (migración aplicada)."""
    try:
        _get_admin_client().table("fact_cargos").select("saldado_fuera_sistema").limit(1).execute()
        return True
    except Exception:
        return False


def _col_saldado_fuera() -> str:
    return ", saldado_fuera_sistema" if soporta_saldado_fuera() else ""


def marcar_saldado_fuera_sistema(cargo_ids: list, motivo: str = MOTIVO_PAGADO_ANTES) -> int:
    """Marca cargos como pagados fuera del sistema. Devuelve cuántos se marcaron.

    Solo toca cargos vigentes (no anulados), aún no marcados y SIN pagos
    registrados: si ya hay un abono, lo correcto es registrar el resto como pago.
    """
    if not cargo_ids:
        return 0
    if not soporta_saldado_fuera():
        st.error("Falta aplicar la migración `20261222_02_saldado_fuera_sistema.sql` en Supabase.",
                 icon=":material/error:")
        return 0
    motivo = (motivo or "").strip() or MOTIVO_PAGADO_ANTES
    cli = _get_admin_client()
    usuario_id = (st.session_state.get("user") or {}).get("id")
    ahora = datetime.now(timezone.utc).isoformat()
    marcados = 0
    try:
        ids = list(dict.fromkeys(cargo_ids))
        for i in range(0, len(ids), 200):
            lote = ids[i:i + 200]
            con_pago = {
                r["cargo_id"] for r in (
                    cli.table("v_estado_cargos").select("cargo_id, pagado")
                    .in_("cargo_id", lote).gt("pagado", 0).execute().data or []
                )
            }
            elegibles = [c for c in lote if c not in con_pago]
            if not elegibles:
                continue
            res = (
                cli.table("fact_cargos")
                .update({
                    "saldado_fuera_sistema": True,
                    "saldado_fuera_en": ahora,
                    "saldado_fuera_por": usuario_id,
                    "saldado_fuera_motivo": motivo,
                })
                .in_("id", elegibles)
                .eq("anulado", False)
                .eq("saldado_fuera_sistema", False)
                .execute()
            )
            marcados += len(res.data or [])
        limpiar_cache_cobros()
        return marcados
    except Exception as e:
        logger.error(f"Error al marcar cargos como saldados fuera del sistema: {e}")
        st.error("No se pudieron marcar los cobros. Intenta de nuevo.", icon=":material/error:")
        limpiar_cache_cobros()
        return marcados


def revertir_saldado_fuera_sistema(cargo_ids: list) -> int:
    """Deshace la marca: el cobro vuelve a quedar pendiente."""
    if not cargo_ids or not soporta_saldado_fuera():
        return 0
    try:
        res = (
            _get_admin_client().table("fact_cargos")
            .update({"saldado_fuera_sistema": False, "saldado_fuera_en": None,
                     "saldado_fuera_por": None, "saldado_fuera_motivo": None})
            .in_("id", list(cargo_ids))
            .eq("saldado_fuera_sistema", True)
            .execute()
        )
        limpiar_cache_cobros()
        return len(res.data or [])
    except Exception as e:
        logger.error(f"Error al revertir cargos saldados fuera del sistema: {e}")
        st.error("No se pudo deshacer la marca. Intenta de nuevo.", icon=":material/error:")
        return 0


def registrar_entrega_uniforme_lote(jugador_ids: list) -> int:
    """Registra como entregado el uniforme de varios jugadores (alumnos antiguos
    que ya lo tienen). Ignora a quienes ya lo tenían registrado."""
    ids = list(dict.fromkeys(j for j in (jugador_ids or []) if j))
    if not ids:
        return 0
    try:
        fk = _fecha_to_fk_tiempo(hoy_chile())
        _asegurar_fk_tiempo(fk)
        usuario_id = (st.session_state.get("user") or {}).get("id")
        cli = _get_admin_client()
        nuevos = 0
        for i in range(0, len(ids), 200):
            res = cli.table("fact_entrega_uniforme").upsert(
                [{"jugador_id": j, "fk_tiempo": fk, "usuario_id": usuario_id} for j in ids[i:i + 200]],
                on_conflict="jugador_id", ignore_duplicates=True,
            ).execute()
            nuevos += len(res.data or [])
        obtener_entregas_uniforme.clear()
        return nuevos
    except Exception as e:
        logger.error(f"Error al registrar entregas de uniforme en lote: {e}")
        st.error("No se pudieron registrar las entregas de uniforme.", icon=":material/error:")
        return 0


def matricula_pagada(jugador_id: str, anio: Optional[int] = None) -> bool:
    """True si el jugador tiene saldada la matrícula de la temporada `anio`
    (por defecto la actual).

    De aquí sale el derecho al uniforme: no se guarda en ninguna columna para
    que no existan dos fuentes de verdad que puedan contradecirse.
    """
    periodo = periodo_matricula(anio or temporada_actual())
    for c in obtener_cargos_jugador(jugador_id):
        if c["concepto_id"] == CONCEPTO_MATRICULA and c["fk_tiempo_periodo"] == periodo:
            return c["estado"] == "pagado"
    return False


@user_cached(ttl=60)
def obtener_deuda_por_familia() -> list:
    """Deuda acumulada por apoderado: suma de los saldos pendientes de TODOS los
    periodos ya vencidos (hasta el mes en curso), de mensualidades y matrículas.

    Lee de v_estado_cargos (única fuente de verdad del estado). Cada elemento:
    apoderado_id, apoderado_nombre, apoderado_telefono, apoderado_rut,
    jugadores (nombres), deuda_total, n_cargos, detalle (texto con los
    periodos adeudados por jugador) y filas (lista para exportar).
    Ordenado de mayor a menor deuda.
    """
    from backend.utils import MESES
    try:
        hoy = hoy_chile()
        limite = periodo_de(hoy.year, hoy.month)
        cargos = _fetch_all(
            lambda: get_supabase()
            .table("v_estado_cargos")
            .select("cargo_id, jugador_id, concepto_id, fk_tiempo_periodo, saldo")
            .gt("saldo", 0)
            .lte("fk_tiempo_periodo", limite)
            .order("cargo_id")
        )
        if not cargos:
            return []

        jugadores = _fetch_all(
            lambda: get_supabase()
            .table("dim_jugador")
            .select("id, nombre, apoderado_id, dim_apoderado(id, nombre, telefono, rut)")
            .order("id")
        )
        por_id = {j["id"]: j for j in jugadores}

        familias: dict = {}
        for c in cargos:
            j = por_id.get(c["jugador_id"])
            if not j:
                continue
            apo = j.get("dim_apoderado") or {}
            clave = j.get("apoderado_id") or f"sin-apoderado-{j['id']}"
            fam = familias.setdefault(clave, {
                "apoderado_id": j.get("apoderado_id"),
                "apoderado_nombre": apo.get("nombre", "Sin apoderado"),
                "apoderado_telefono": apo.get("telefono", "") or "",
                "apoderado_rut": apo.get("rut", "") or "",
                "jugadores": set(),
                "deuda_total": 0.0,
                "n_cargos": 0,
                "_por_jugador": {},
                "filas": [],
            })
            saldo = float(c["saldo"])
            per = int(c["fk_tiempo_periodo"])
            if int(c["concepto_id"]) == CONCEPTO_MATRICULA:
                etiqueta = etiqueta_matricula(per)
            else:
                mes = int(str(per)[4:6])
                etiqueta = f"{MESES[mes - 1]} {anio_de_periodo(per)}"
            fam["jugadores"].add(j.get("nombre", ""))
            fam["deuda_total"] += saldo
            fam["n_cargos"] += 1
            fam["_por_jugador"].setdefault(j.get("nombre", ""), []).append((per, etiqueta))
            fam["filas"].append({
                "Apoderado": fam["apoderado_nombre"],
                "Jugador": j.get("nombre", ""),
                "Periodo": etiqueta,
                "Saldo ($)": saldo,
                "_per": per,
            })

        salida = []
        for fam in familias.values():
            partes = []
            for nombre, items in sorted(fam.pop("_por_jugador").items()):
                etiquetas = ", ".join(e for _, e in sorted(items))
                partes.append(f"{nombre}: {etiquetas}" if len(fam["jugadores"]) > 1 else etiquetas)
            fam["detalle"] = " | ".join(partes)
            fam["jugadores"] = sorted(fam["jugadores"])
            fam["filas"].sort(key=lambda f: (f["Jugador"], f["_per"]))
            for f in fam["filas"]:
                f.pop("_per", None)
            salida.append(fam)
        return sorted(salida, key=lambda f: -f["deuda_total"])
    except Exception as e:
        logger.error(f"Error al calcular la deuda por familia: {e}")
        st.error("No se pudo calcular la deuda por familia. Intenta recargar la página.")
        return []


# ---------------------------------------------------------------------------
# UNIFORME
# ---------------------------------------------------------------------------

@user_cached(ttl=60)
def obtener_entregas_uniforme() -> dict:
    """jugador_id -> fecha de entrega, para los uniformes ya entregados."""
    try:
        res = _fetch_all(
            lambda: get_supabase()
            .table("fact_entrega_uniforme")
            .select("id, jugador_id, dim_tiempo(fecha)")
            .order("id")
        )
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
        fecha = fecha or hoy_chile()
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


def anular_cargo(cargo_id: str, motivo: str, concepto_id: Optional[int] = None) -> bool:
    """Anula o exonera un cargo (matrícula o mensualidad: beca, retiro, error)
    dejando el motivo registrado. No borra pagos previos. Con `concepto_id` se
    exige que el cargo sea de ese concepto (protección contra ids cruzados)."""
    try:
        motivo_limpio = (motivo or "").strip()
        if not motivo_limpio:
            st.warning("Ingresa un motivo para exonerar o anular el cobro.")
            return False
        q = (
            _get_admin_client()
            .table("fact_cargos")
            .update({"anulado": True, "motivo_anulacion": motivo_limpio})
            .eq("id", cargo_id)
        )
        if concepto_id is not None:
            q = q.eq("concepto_id", concepto_id)
        res = q.execute()
        if not res.data:
            return False
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al anular el cargo {cargo_id}: {e}")
        st.error("No se pudo anular el cobro.")
        return False


def reactivar_cargo(cargo_id: str, concepto_id: Optional[int] = None) -> bool:
    """Reactiva un cargo que había sido anulado por error."""
    try:
        q = (
            _get_admin_client()
            .table("fact_cargos")
            .update({"anulado": False, "motivo_anulacion": None})
            .eq("id", cargo_id)
        )
        if concepto_id is not None:
            q = q.eq("concepto_id", concepto_id)
        res = q.execute()
        if not res.data:
            return False
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al reactivar el cargo {cargo_id}: {e}")
        st.error("No se pudo reactivar el cobro.")
        return False


def anular_cargo_matricula(cargo_id: str, motivo: str) -> bool:
    """Anula o exonera un cargo de matrícula (ej. beca o retiro)."""
    return anular_cargo(cargo_id, motivo, concepto_id=CONCEPTO_MATRICULA)


def reactivar_cargo_matricula(cargo_id: str) -> bool:
    """Reactiva un cargo de matrícula que había sido anulado por error."""
    return reactivar_cargo(cargo_id, concepto_id=CONCEPTO_MATRICULA)


def ajustar_monto_cargo(cargo_id: str, nuevo_monto: float, motivo: str) -> bool:
    """Cambia el monto de UN cargo puntual (beca o descuento de ese mes).

    Deja el motivo en fact_cargos.nota (migración 20261221_11). El monto del
    resto de los cargos no cambia: cada cargo congela el suyo.
    """
    try:
        motivo_limpio = (motivo or "").strip()
        if not motivo_limpio:
            st.warning("Ingresa el motivo del ajuste (ej: beca deportiva, hermano).")
            return False
        if nuevo_monto is None or float(nuevo_monto) < 0:
            st.warning("El monto no puede ser negativo.")
            return False
        res = (
            _get_admin_client()
            .table("fact_cargos")
            .update({"monto": float(nuevo_monto), "nota": motivo_limpio})
            .eq("id", cargo_id)
            .execute()
        )
        if not res.data:
            return False
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al ajustar el monto del cargo {cargo_id}: {e}")
        st.error(
            "No se pudo ajustar el monto. Verifica que la migración "
            "`20261221_11_descuentos_y_nota_cargos.sql` esté aplicada."
        )
        return False


def actualizar_descuento_jugador(jugador_id: str, descuento_pct: float) -> bool:
    """Fija el % de beca (0-100) de un jugador. Se aplica a las mensualidades que
    se emitan DE AHÍ EN ADELANTE; las ya emitidas se ajustan una a una."""
    try:
        pct = float(descuento_pct)
        if not 0 <= pct <= 100:
            st.warning("El descuento debe estar entre 0 y 100 %.")
            return False
        res = (
            _get_admin_client().table("dim_jugador")
            .update({"descuento_pct": pct}).eq("id", jugador_id).execute()
        )
        if not res.data:
            return False
        from backend.database import obtener_jugadores
        obtener_jugadores.clear()
        return True
    except Exception as e:
        logger.error(f"Error al actualizar el descuento de {jugador_id}: {e}")
        st.error(
            "No se pudo guardar el descuento. Verifica que la migración "
            "`20261221_11_descuentos_y_nota_cargos.sql` esté aplicada."
        )
        return False


@user_cached(ttl=60)
def obtener_cargos_anulados_jugador(jugador_id: str) -> list:
    """Cargos anulados/exonerados de un jugador (para poder reactivarlos)."""
    try:
        res = (
            get_supabase().table("fact_cargos")
            .select("id, concepto_id, fk_tiempo_periodo, monto, motivo_anulacion")
            .eq("jugador_id", jugador_id).eq("anulado", True)
            .order("fk_tiempo_periodo").execute()
        )
        return res.data or []
    except Exception as e:
        logger.error(f"Error al obtener cargos anulados de {jugador_id}: {e}")
        return []


@user_cached(ttl=60)
def obtener_matriculas_anuladas(anio: Optional[int] = None) -> list:
    """Lista los cargos de matrícula anulados/exonerados con datos del jugador.

    Con `anio`, solo los de esa temporada.
    """
    try:
        def _consulta():
            q = (
                get_supabase()
                .table("fact_cargos")
                .select(
                    "id, jugador_id, monto, motivo_anulacion, "
                    "dim_jugador(nombre, rut, estado, dim_categoria(nombre))"
                )
                .eq("concepto_id", CONCEPTO_MATRICULA)
                .eq("anulado", True)
            )
            if anio:
                q = q.eq("fk_tiempo_periodo", periodo_matricula(anio))
            return q.order("id")

        filas = _fetch_all(_consulta)
        salida = []
        for r in filas:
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
              obtener_matriculas_anuladas, obtener_cargos_anulados_jugador,
              obtener_deuda_por_familia, contar_activos_sin_cargo):
        try:
            f.clear()
        except Exception:
            pass
