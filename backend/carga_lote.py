"""
=============================================================================
 GUARDADO EN LOTE PARA LAS CARGAS MASIVAS
=============================================================================
"""

import logging
from datetime import date

from backend.database import (_asegurar_fk_tiempo, _fecha_to_fk_tiempo,
                              _get_admin_client, get_supabase,
                              obtener_jugadores, obtener_pagos)

logger = logging.getLogger(__name__)
# Una carga de 500 filas hacía ~1.500 llamadas a Supabase (una por fila y
# tabla). Estas funciones agrupan en lotes y solo bajan a fila-por-fila cuando
# un lote falla, para poder decir exactamente qué fila no se guardó.

_TAM_LOTE = 200


def _trozos(lista: list, n: int = _TAM_LOTE):
    for i in range(0, len(lista), n):
        yield lista[i:i + n]


def _asegurar_fk_tiempos(fks) -> None:
    """Versión en lote de _asegurar_fk_tiempo: una sola llamada por lote."""
    filas = []
    for fk in {int(f) for f in fks if f}:
        try:
            s = f"{fk:08d}"
            dt = date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            continue
        filas.append({
            "id_tiempo": fk, "fecha": dt.isoformat(), "anio": dt.year, "mes": dt.month,
            "dia": dt.day, "trimestre": (dt.month - 1) // 3 + 1, "dia_semana": dt.isoweekday(),
        })
    for lote in _trozos(filas):
        try:
            _get_admin_client().table("dim_tiempo").upsert(lote, on_conflict="id_tiempo").execute()
        except Exception as e:
            logger.warning(f"No se pudo asegurar dim_tiempo en lote: {e}")
            for f in lote:
                _asegurar_fk_tiempo(f["id_tiempo"])


def _asegurar_matriculas_lote(jugador_ids: list, anio: int | None = None) -> None:
    """Crea el cargo de matrícula de la temporada `anio` (por defecto la actual)
    de varios jugadores (idempotente gracias a la UNIQUE)."""
    from backend.cobros import (CONCEPTO_MATRICULA, asegurar_cargo_matricula,
                                monto_por_defecto, periodo_matricula,
                                temporada_actual)
    ids = list(dict.fromkeys(i for i in jugador_ids if i))
    if not ids:
        return
    anio = anio or temporada_actual()
    periodo = periodo_matricula(anio)
    _asegurar_fk_tiempo(periodo)
    monto = monto_por_defecto(CONCEPTO_MATRICULA)
    cli = _get_admin_client()
    for lote in _trozos(ids):
        filas = [{"jugador_id": j, "concepto_id": CONCEPTO_MATRICULA,
                  "fk_tiempo_periodo": periodo, "monto": monto} for j in lote]
        try:
            cli.table("fact_cargos").upsert(
                filas, on_conflict="jugador_id,concepto_id,fk_tiempo_periodo",
                ignore_duplicates=True).execute()
        except Exception as e:
            logger.warning(f"Matrículas en lote fallaron, se reintenta una a una: {e}")
            for j in lote:
                asegurar_cargo_matricula(j, anio)


def _motivo_bd(e: Exception) -> str:
    msg = str(e).lower()
    if "duplicate" in msg or "23505" in msg or "unique" in msg:
        return "ya existe en el sistema (RUT o registro duplicado)"
    if "too long" in msg or "22001" in msg:
        return "un texto es demasiado largo para la base de datos"
    if "foreign key" in msg or "23503" in msg:
        return "hace referencia a un dato que ya no existe (categoría o jugador)"
    if "permission" in msg or "row-level security" in msg or "42501" in msg:
        return "sin permisos para guardar"
    return "error al guardar en la base de datos"


def guardar_jugadores_lote(jugadores: list[dict]) -> tuple[int, list[tuple[str, str]]]:
    """Guarda muchos jugadores. Cada dict trae los campos de guardar_jugador + '_fila'.

    Devuelve (cantidad_guardada, [(fila, motivo), ...]). Nunca lanza excepción.
    """
    fallidos: list[tuple[str, str]] = []
    guardados = 0
    if not jugadores:
        return 0, fallidos
    sb = get_supabase()

    # 1) Apoderados: uno por RUT (el último gana, igual que el upsert individual)
    apoderados: dict[str, dict] = {}
    for j in jugadores:
        apoderados[j["apoderado_rut"]] = {
            "rut": j["apoderado_rut"], "nombre": j["apoderado_nombre"],
            "telefono": j["apoderado_telefono"], "correo": j["apoderado_correo"],
            "telefono_emergencia": j["telefono_emergencia"],
        }
    id_apo: dict[str, str] = {}
    for lote in _trozos(list(apoderados.values())):
        try:
            res = sb.table("dim_apoderado").upsert(lote, on_conflict="rut").execute()
            for a in res.data or []:
                id_apo[a["rut"]] = a["id"]
        except Exception as e:
            logger.warning(f"Apoderados en lote fallaron, se reintenta uno a uno: {e}")
            for a in lote:
                try:
                    res = sb.table("dim_apoderado").upsert(a, on_conflict="rut").execute()
                    if res.data:
                        id_apo[a["rut"]] = res.data[0]["id"]
                except Exception as e2:
                    logger.error(f"Apoderado {a['rut']}: {e2}")

    # 2) Jugadores
    pendientes = []
    for j in jugadores:
        aid = id_apo.get(j["apoderado_rut"])
        if not aid:
            fallidos.append((j["_fila"], "no se pudo guardar el apoderado"))
            continue
        pendientes.append((j["_fila"], {
            "rut": j["rut"], "nombre": j["nombre"], "fecha_nacimiento": j["fecha_nacimiento"],
            "categoria_id": j["categoria_id"], "estado": j.get("estado", "Activo"),
            "apoderado_id": aid,
        }))

    nuevos_ids = []
    id_por_rut: dict[str, str] = {}
    for lote in _trozos(pendientes):
        try:
            res = sb.table("dim_jugador").insert([d for _, d in lote]).execute()
            nuevos_ids += [r["id"] for r in res.data or []]
            id_por_rut.update({r.get("rut"): r["id"] for r in res.data or []})
            guardados += len(lote)
        except Exception as e:
            logger.warning(f"Lote de jugadores falló, se reintenta uno a uno: {e}")
            for fila, d in lote:
                try:
                    res = sb.table("dim_jugador").insert(d).execute()
                    nuevos_ids += [r["id"] for r in res.data or []]
                    id_por_rut.update({r.get("rut"): r["id"] for r in res.data or []})
                    guardados += 1
                except Exception as e2:
                    logger.error(f"Jugador fila {fila}: {e2}")
                    fallidos.append((fila, _motivo_bd(e2)))

    # 3) Todo jugador nuevo nace debiendo la matrícula de la temporada y, si el
    #    mes en curso ya se emitió, su mensualidad (emite solo a los que faltan)
    _asegurar_matriculas_lote(nuevos_ids)

    # 3b) Alumnos antiguos: matrícula pagada / uniforme entregado ANTES del sistema
    #     (columnas opcionales). No se crea un pago: el cargo queda saldado fuera
    #     del sistema, así la recaudación no se infla.
    ids_mat = [id_por_rut[j["rut"]] for j in jugadores if j.get("_matricula_pagada") and j["rut"] in id_por_rut]
    ids_unif = [id_por_rut[j["rut"]] for j in jugadores if j.get("_uniforme_entregado") and j["rut"] in id_por_rut]
    if ids_mat:
        try:
            from backend.cobros import (CONCEPTO_MATRICULA, marcar_saldado_fuera_sistema,
                                        periodo_matricula)
            cargos = []
            for trozo in _trozos(ids_mat):
                cargos += [c["id"] for c in (
                    _get_admin_client().table("fact_cargos").select("id")
                    .in_("jugador_id", trozo).eq("concepto_id", CONCEPTO_MATRICULA)
                    .eq("fk_tiempo_periodo", periodo_matricula()).execute().data or []
                )]
            marcar_saldado_fuera_sistema(cargos)
        except Exception as e:
            logger.error(f"No se pudieron marcar las matrículas pagadas antes del sistema: {e}")
    if ids_unif:
        try:
            from backend.cobros import registrar_entrega_uniforme_lote
            registrar_entrega_uniforme_lote(ids_unif)
        except Exception as e:
            logger.error(f"No se pudieron registrar los uniformes entregados: {e}")

    try:
        from backend.cobros import completar_mes_en_curso
        completar_mes_en_curso()
    except Exception as e:
        logger.warning(f"No se pudo completar la mensualidad del mes en curso: {e}")
    try:
        obtener_jugadores.clear()
        from backend.cobros import limpiar_cache_cobros
        limpiar_cache_cobros()
    except Exception:
        pass
    return guardados, fallidos


def guardar_pagos_lote(pagos: list[dict]) -> tuple[int, list[tuple[str, str]]]:
    """Guarda muchos pagos (mismo formato que guardar_pago + '_fila'). Nunca lanza excepción."""
    from backend.utils import MESES
    from backend.cobros import (CONCEPTO_MATRICULA, limpiar_cache_cobros,
                                periodo_matricula, temporada_actual)

    fallidos: list[tuple[str, str]] = []
    filas = []
    for p in pagos:
        try:
            concepto_id = int(p.get("concepto_id", 1))
            d = {
                "jugador_id": p["jugador_id"], "concepto_id": concepto_id,
                "monto": p["monto"], "metodo_pago": p["metodo_pago"],
                "fk_tiempo_pago": _fecha_to_fk_tiempo(p["fecha_pago"]),
            }
            if concepto_id == CONCEPTO_MATRICULA:
                # Matrícula anual: la temporada viene en anio_correspondiente
                d["fk_tiempo_periodo"] = periodo_matricula(
                    int(p.get("anio_correspondiente") or temporada_actual()))
            else:
                idx_mes = MESES.index(p["mes_correspondiente"]) + 1
                d["fk_tiempo_periodo"] = int(f"{int(p['anio_correspondiente'])}{idx_mes:02d}01")
            filas.append((p["_fila"], d))
        except Exception as e:
            logger.error(f"Pago fila {p.get('_fila')}: {e}")
            fallidos.append((p.get("_fila", "?"), "datos del pago incompletos"))

    if not filas:
        return 0, fallidos

    _asegurar_fk_tiempos([d["fk_tiempo_pago"] for _, d in filas] + [d["fk_tiempo_periodo"] for _, d in filas])
    # El cargo de matrícula de cada temporada pagada debe existir (se agrupa por año)
    por_temporada: dict[int, list] = {}
    for _, d in filas:
        if d["concepto_id"] == CONCEPTO_MATRICULA:
            por_temporada.setdefault(int(str(d["fk_tiempo_periodo"])[:4]), []).append(d["jugador_id"])
    for anio_mat, ids_mat in por_temporada.items():
        _asegurar_matriculas_lote(ids_mat, anio_mat)

    guardados = 0
    sb = get_supabase()
    # apoderado_id del jugador: el portal (RLS) muestra los pagos por esa columna
    apo_de: dict = {}
    for ids in _trozos(list({d["jugador_id"] for _, d in filas})):
        try:
            for r in sb.table("dim_jugador").select("id, apoderado_id").in_("id", ids).execute().data or []:
                apo_de[r["id"]] = r.get("apoderado_id")
        except Exception as e:
            logger.warning(f"No se pudo leer el apoderado de los jugadores del lote: {e}")
    for _, d in filas:
        # Siempre la misma clave en todas las filas (insert en lote homogéneo)
        d["apoderado_id"] = apo_de.get(d["jugador_id"])
    for lote in _trozos(filas):
        try:
            sb.table("fact_pagos").insert([d for _, d in lote]).execute()
            guardados += len(lote)
        except Exception as e:
            logger.warning(f"Lote de pagos falló, se reintenta uno a uno: {e}")
            for fila, d in lote:
                try:
                    sb.table("fact_pagos").insert(d).execute()
                    guardados += 1
                except Exception as e2:
                    logger.error(f"Pago fila {fila}: {e2}")
                    fallidos.append((fila, _motivo_bd(e2)))

    try:
        obtener_pagos.clear()
        limpiar_cache_cobros()
    except Exception:
        pass
    return guardados, fallidos
