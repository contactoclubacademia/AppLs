from datetime import date, datetime
from typing import Optional
import logging
import uuid

import streamlit as st
from supabase import create_client, Client

from backend.utils import hoy_chile, normalizar_rut_simple, validar_rut

logger = logging.getLogger(__name__)


import functools

def user_cached(ttl=60):
    """
    Decorador que envuelve @st.cache_data inyectando automáticamente
    el ID del usuario actual en la clave de caché.
    Previene fugas de datos entre sesiones.
    """
    def decorator(func):
        @st.cache_data(ttl=ttl)
        @functools.wraps(func)
        def _cached_func(user_id: str, *args, **kwargs):
            return func(*args, **kwargs)
            
        @functools.wraps(func)
        def _caller(*args, **kwargs):
            user_id = "anon"
            if "user" in st.session_state and isinstance(st.session_state.user, dict):
                user_id = st.session_state.user.get("id", "anon")
            return _cached_func(user_id, *args, **kwargs)
            
        setattr(_caller, "clear", _cached_func.clear)
        return _caller
    return decorator


def _normalizar_url_supabase(url_bruta: str) -> str:
    url = (url_bruta or "").strip().strip('"').strip("'")
    if url and not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    for sufijo in ("/rest/v1/", "/rest/v1", "/auth/v1/", "/auth/v1"):
        if url.endswith(sufijo):
            url = url[: -len(sufijo)]
    return url.rstrip("/")

SUPABASE_URL = _normalizar_url_supabase(st.secrets["SUPABASE_URL"])
# Clave pública para cliente general (RLS activado)
SUPABASE_KEY = st.secrets["SUPABASE_KEY"].strip().strip('"').strip("'")
# Clave privada para tareas de administración exclusivas
SUPABASE_SERVICE_KEY = st.secrets.get("SUPABASE_SERVICE_KEY", "").strip().strip('"').strip("'")

def get_supabase() -> Client:
    """Retorna un cliente Supabase enlazado a la sesión actual del usuario."""
    if "supabase_client" not in st.session_state:
        st.session_state.supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
        st.session_state._supabase_session_set = False
        
    client = st.session_state.supabase_client
    
    # Inyectar sesión si existe para que RLS funcione correctamente
    # Solo se setea una vez por sesión para evitar llamadas repetidas
    if not st.session_state.get("_supabase_session_set", False):
        if "access_token" in st.session_state and "refresh_token" in st.session_state:
            try:
                client.auth.set_session(st.session_state["access_token"], st.session_state["refresh_token"])
                st.session_state._supabase_session_set = True
            except Exception as e:
                logger.warning(f"Error seteando sesión en cliente Supabase: {e}")
            
    return client


# =============================================================================
# PAGINACIÓN (LÍMITE DE FILAS DE POSTGREST)
# =============================================================================

_TAM_PAGINA = 1000


def _fetch_all(construir_consulta, tam_pagina: int = _TAM_PAGINA) -> list:
    """Trae TODAS las filas de una consulta, paginando con .range().

    PostgREST (Supabase) devuelve como máximo 1000 filas por petición y corta
    en silencio el resto. Este helper pide páginas hasta agotar el resultado.

    `construir_consulta` es una función sin argumentos que devuelve una
    consulta NUEVA cada vez (el query builder de supabase-py se muta al
    llamar .range(), así que no se puede reutilizar entre páginas). La
    consulta debe llevar un orden determinista que termine en una columna
    única (p. ej. .order("id")) para que las páginas no se solapen.
    """
    filas: list = []
    inicio = 0
    while True:
        res = construir_consulta().range(inicio, inicio + tam_pagina - 1).execute()
        lote = res.data or []
        filas.extend(lote)
        if len(lote) < tam_pagina:
            return filas
        inicio += tam_pagina


# =============================================================================
# UTILIDADES MODELO COPO DE NIEVE (SNOWFLAKE)
# =============================================================================

def _fecha_to_fk_tiempo(fecha) -> int:
    """Convierte una fecha a la clave subrogada INT de dim_tiempo (YYYYMMDD)."""
    if isinstance(fecha, (date, datetime)):
        return int(fecha.strftime("%Y%m%d"))
    return int(str(fecha).replace("-", "").split("T")[0].split(" ")[0])


def _rechazar_fecha_futura_asistencia(fk_tiempo: int) -> bool:
    """True (y avisa en pantalla) si la fecha de asistencia es posterior a hoy.

    No se pasa lista de una clase que aún no ocurre: casi siempre es un error
    de fecha. Compara contra el día de Chile, no el del servidor.
    """
    if int(fk_tiempo) > _fecha_to_fk_tiempo(hoy_chile()):
        st.error("No se puede registrar asistencia con fecha futura.", icon=":material/error:")
        return True
    return False


def _asegurar_fk_tiempo(fk_tiempo: int) -> None:
    """Garantiza que fk_tiempo (YYYYMMDD) exista en dim_tiempo antes de insertar hechos."""
    try:
        s = f"{int(fk_tiempo):08d}"
        dt = date(int(s[:4]), int(s[4:6]), int(s[6:8]))
        trimestre = (dt.month - 1) // 3 + 1
        _get_admin_client().table("dim_tiempo").upsert({
            "id_tiempo": int(fk_tiempo),
            "fecha": dt.isoformat(),
            "anio": dt.year,
            "mes": dt.month,
            "dia": dt.day,
            "trimestre": trimestre,
            "dia_semana": dt.isoweekday()
        }, on_conflict="id_tiempo").execute()
    except Exception as e:
        logger.warning(f"No se pudo asegurar fk_tiempo {fk_tiempo} en dim_tiempo: {e}")


# =============================================================================
# CAPA DE DATOS - JUGADORES (dim_jugador)
# =============================================================================

def guardar_jugador(datos_completos: dict) -> bool:
    try:
        # 0. El RUT se valida también aquí (dígito verificador), no solo en el
        #    formulario: así ningún otro camino puede guardar un RUT inválido.
        for clave, quien in (("rut", "del jugador"), ("apoderado_rut", "del apoderado")):
            rut_ok = normalizar_rut_simple(str(datos_completos.get(clave) or ""))
            if not validar_rut(rut_ok):
                st.error(f"El RUT {quien} no es válido (revisa el dígito verificador).", icon=":material/error:")
                return False
            datos_completos[clave] = rut_ok

        # 1. Separar datos del apoderado
        apoderado_data = {
            "rut": datos_completos.pop("apoderado_rut"),
            "nombre": datos_completos.pop("apoderado_nombre"),
            "telefono": datos_completos.pop("apoderado_telefono"),
            "correo": datos_completos.pop("apoderado_correo"),
            "telefono_emergencia": datos_completos.pop("telefono_emergencia")
        }
        
        # Guardar (Upsert) el apoderado primero
        res_apo = get_supabase().table("dim_apoderado").upsert(apoderado_data, on_conflict="rut").execute()
        if not res_apo.data:
            st.error("Error al registrar el apoderado.")
            return False
            
        # 2. Guardar el jugador
        datos_completos["apoderado_id"] = res_apo.data[0]["id"]
        res_jug = get_supabase().table("dim_jugador").insert(datos_completos).execute()

        # 3. Todo jugador nuevo nace debiendo la matricula y,
        #    si el mes en curso ya se emitio para los demas, su mensualidad.
        if res_jug.data:
            from backend.cobros import asegurar_cargo_matricula, asegurar_cargo_mensualidad
            asegurar_cargo_matricula(res_jug.data[0]["id"])
            asegurar_cargo_mensualidad(res_jug.data[0]["id"])
        return True
    except Exception as e:
        logger.error(f"Error al guardar jugador: {e}")
        st.error("No se pudo guardar el jugador. Verifica los datos e intenta de nuevo.")
        return False

def actualizar_jugador(id: str, datos_completos: dict) -> bool:
    """Actualiza un jugador y, si vienen, los datos de su apoderado.

    RUT: solo se valida el dígito verificador cuando el RUT CAMBIA respecto del
    guardado (hay datos legados con RUT inválido que deben seguir pudiendo
    editarse en lo demás). Corregir el RUT del apoderado actualiza ESE
    apoderado; nunca crea uno duplicado. Si el RUT nuevo ya pertenece a otro
    apoderado, el jugador se vincula a ese.
    """
    try:
        apoderado_keys = ["apoderado_rut", "apoderado_nombre", "apoderado_telefono", "apoderado_correo", "telefono_emergencia"]
        apoderado_data = {}
        for k in apoderado_keys:
            if k in datos_completos:
                apoderado_data[k] = datos_completos.pop(k)

        # Estado actual: sirve para detectar cambios de RUT, bajas y reactivaciones
        actual = {}
        try:
            res_act = (
                get_supabase().table("dim_jugador")
                .select("rut, estado, apoderado_id, dim_apoderado(id, rut)")
                .eq("id", id).limit(1).execute()
            )
            actual = (res_act.data or [{}])[0]
        except Exception as e_act:
            logger.warning(f"No se pudo leer el estado actual del jugador {id}: {e_act}")
        apo_id_actual = actual.get("apoderado_id")
        rut_apo_actual = (actual.get("dim_apoderado") or {}).get("rut", "")

        # --- RUT del jugador ---
        if datos_completos.get("rut"):
            rut_j = normalizar_rut_simple(datos_completos["rut"])
            if rut_j == normalizar_rut_simple(actual.get("rut", "")):
                datos_completos.pop("rut")          # sin cambio: no tocar el guardado
            elif not validar_rut(rut_j):
                st.error("El RUT del jugador no es válido (ej: 21988505-9).", icon=":material/error:")
                return False
            else:
                datos_completos["rut"] = rut_j

        # --- Apoderado ---
        if apoderado_data.get("apoderado_rut"):
            rut_apo = normalizar_rut_simple(apoderado_data["apoderado_rut"])
            cambio_rut = rut_apo != normalizar_rut_simple(rut_apo_actual)
            if cambio_rut and not validar_rut(rut_apo):
                st.error("El RUT del apoderado no es válido (ej: 12345678-9).", icon=":material/error:")
                return False

            campos_apo = {}
            for clave_form, columna in (
                ("apoderado_nombre", "nombre"), ("apoderado_telefono", "telefono"),
                ("apoderado_correo", "correo"), ("telefono_emergencia", "telefono_emergencia"),
            ):
                if clave_form in apoderado_data:
                    campos_apo[columna] = apoderado_data[clave_form]

            if apo_id_actual:
                vincular_a = None
                if cambio_rut:
                    otro = (
                        get_supabase().table("dim_apoderado").select("id, nombre")
                        .eq("rut", rut_apo).neq("id", apo_id_actual).limit(1).execute().data
                    ) or []
                    if otro:
                        vincular_a = otro[0]
                if vincular_a:
                    # Ese RUT ya es de otro apoderado: se vincula al jugador con él
                    # y NO se pisan sus datos con los del formulario.
                    datos_completos["apoderado_id"] = vincular_a["id"]
                    st.warning(
                        f"El RUT {rut_apo} ya pertenece a «{vincular_a.get('nombre', 'otro apoderado')}»: "
                        "el jugador quedó vinculado a ese apoderado existente.",
                        icon=":material/link:",
                    )
                else:
                    if cambio_rut:
                        campos_apo["rut"] = rut_apo
                    if campos_apo:
                        get_supabase().table("dim_apoderado").update(campos_apo).eq("id", apo_id_actual).execute()
                    obtener_apoderados_con_estado.clear()
            else:
                # Jugador sin apoderado: se crea o reutiliza el del RUT indicado
                if not validar_rut(rut_apo):
                    st.error("El RUT del apoderado no es válido (ej: 12345678-9).", icon=":material/error:")
                    return False
                campos_apo["rut"] = rut_apo
                res_apo = get_supabase().table("dim_apoderado").upsert(campos_apo, on_conflict="rut").execute()
                if res_apo.data:
                    datos_completos["apoderado_id"] = res_apo.data[0]["id"]
                obtener_apoderados_con_estado.clear()

        # Al marcarlo Inactivo CONSERVA su categoría (igual que eliminar_jugador):
        # así, al reactivarlo, vuelve a la misma. Los listados y conteos ya
        # excluyen a los inactivos porque filtran por estado.

        res = get_supabase().table("dim_jugador").update(datos_completos).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo actualizar (0 filas afectadas).", icon=":material/error:")
            return False

        # Efectos sobre los cobros del cambio de estado
        estado_nuevo = datos_completos.get("estado")
        estado_previo = actual.get("estado")
        if estado_nuevo == "Inactivo" and estado_previo != "Inactivo":
            from backend.cobros import anular_cargos_futuros_jugador
            anular_cargos_futuros_jugador(id)
        elif estado_nuevo == "Activo" and estado_previo == "Inactivo":
            _cobros_por_reactivacion(id)
        return True
    except Exception as e:
        logger.error(f"Error al actualizar jugador: {e}")
        st.error("No se pudo actualizar el jugador. Intenta de nuevo.")
        return False


def _cobros_por_reactivacion(jugador_id: str) -> None:
    """Cobros de un jugador que vuelve: restituye lo anulado por su baja (del mes
    en curso en adelante), asegura la matrícula y su mensualidad
    del mes en curso si ese mes ya se emitió. Nunca lanza."""
    try:
        from backend.cobros import (
            asegurar_cargo_matricula,
            asegurar_cargo_mensualidad,
            reactivar_cargos_por_baja,
        )
        reactivar_cargos_por_baja(jugador_id)
        asegurar_cargo_matricula(jugador_id)
        asegurar_cargo_mensualidad(jugador_id)
    except Exception as e:
        logger.warning(f"No se pudieron ajustar los cobros del jugador reactivado {jugador_id}: {e}")


def eliminar_jugador(id: str) -> bool:
    try:
        # La categoría se conserva: así, al reactivarlo, vuelve a la misma. Un
        # jugador inactivo no aparece en listas de asistencia ni en conteos
        # (todos filtran por estado = Activo).
        res = get_supabase().table("dim_jugador").update({
            "estado": "Inactivo",
        }).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo dar de baja al jugador.", icon=":material/error:")
            return False
        # La baja anula las mensualidades futuras sin pagos (las pasadas no se tocan)
        from backend.cobros import anular_cargos_futuros_jugador
        anular_cargos_futuros_jugador(id)
        return True
    except Exception as e:
        logger.error(f"Error al dar de baja jugador: {e}")
        st.error("No se pudo dar de baja al jugador. Intenta de nuevo.")
        return False

def activar_jugador(id: str, categoria_id: str) -> bool:
    try:
        res = get_supabase().table("dim_jugador").update({
            "estado": "Activo",
            "categoria_id": categoria_id
        }).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo activar al jugador.", icon=":material/error:")
            return False
        _cobros_por_reactivacion(id)
        return True
    except Exception as e:
        logger.error(f"Error al activar jugador: {e}")
        st.error("No se pudo activar al jugador. Intenta de nuevo.")
        return False

@user_cached(ttl=60)
def obtener_jugadores(categoria_id: Optional[str] = None) -> list:
    try:
        def _consulta():
            q = get_supabase().table("dim_jugador").select("*, dim_categoria(nombre), dim_apoderado(*)")
            if categoria_id:
                q = q.eq("categoria_id", categoria_id)
            return q.order("id")

        filas = _fetch_all(_consulta)

        jugadores_procesados = []
        if filas:
            for j in filas:
                apoderado = j.pop("dim_apoderado", {}) or {}
                j["apoderado_rut"] = apoderado.get("rut", "")
                j["apoderado_nombre"] = apoderado.get("nombre", "")
                j["apoderado_telefono"] = apoderado.get("telefono", "")
                j["apoderado_correo"] = apoderado.get("correo", "")
                j["telefono_emergencia"] = apoderado.get("telefono_emergencia", "")
                
                if "dim_categoria" in j and j["dim_categoria"]:
                    j["categoria"] = j["dim_categoria"]["nombre"]
                else:
                    j["categoria"] = "Sin Categoria"
                jugadores_procesados.append(j)
        return jugadores_procesados
    except Exception as e:
        logger.error(f"Error al obtener jugadores: {e}")
        st.error("No se pudieron cargar los jugadores. Intenta recargar la página.")
        return []

# =============================================================================
# CAPA DE DATOS - CATEGORÍAS (dim_categoria)
# =============================================================================

@user_cached(ttl=60)
def obtener_categorias() -> list:
    try:
        response = get_supabase().table("dim_categoria").select("*, dim_usuario(nombre)").order("nombre").execute()
        cats = response.data if response.data else []
        for c in cats:
            if "dim_usuario" in c and c["dim_usuario"]:
                c["profesor_nombre"] = c["dim_usuario"].get("nombre", "Sin Profesor")
            else:
                c["profesor_nombre"] = "Sin Profesor"
        return cats
    except Exception as e:
        logger.error(f"Error al obtener categorías: {e}")
        st.error("No se pudieron cargar las categorías. Intenta recargar la página.")
        return []

def crear_categoria(nombre: str, profesor_id: Optional[str] = None) -> bool:
    nombre = nombre.strip()
    if not nombre:
        st.error("El nombre de la categoría no puede estar vacío.", icon=":material/warning:")
        return False
    try:
        data = {"nombre": nombre}
        if profesor_id:
            data["profesor_id"] = profesor_id
        get_supabase().table("dim_categoria").insert(data).execute()
        return True
    except Exception as e:
        logger.error(f"Error al crear categoría: {e}")
        st.error("No se pudo crear la categoría. Es posible que ya exista.")
        return False

def desvincular_jugadores_categoria(id: str) -> bool:
    try:
        get_supabase().table("dim_jugador").update({"categoria_id": None}).eq("categoria_id", id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al desvincular jugadores: {e}")
        st.error("No se pudieron desvincular los jugadores de la categoría.")
        return False

def mover_jugadores_activos_categoria(origen_id: str, destino_id: str) -> int:
    """Pasa los jugadores ACTIVOS de una categoría a otra. Retorna cuántos movió (-1 si falló).

    Se usa para poder eliminar una categoría sin dejar jugadores activos sin
    categoría (quedarían fuera de toda lista de asistencia).
    """
    try:
        if not origen_id or not destino_id or origen_id == destino_id:
            return -1
        res = (
            get_supabase().table("dim_jugador")
            .update({"categoria_id": destino_id})
            .eq("categoria_id", origen_id)
            .eq("estado", "Activo")
            .execute()
        )
        obtener_jugadores.clear()
        return len(res.data or [])
    except Exception as e:
        logger.error(f"Error al mover jugadores de categoría: {e}")
        st.error("No se pudieron mover los jugadores a la otra categoría.")
        return -1


def eliminar_categoria(id: str) -> bool:
    try:
        # Con jugadores activos no se borra: quedarían sin categoría y fuera de
        # toda lista de asistencia. La pantalla ya lo impide; esto lo asegura.
        activos = get_supabase().table("dim_jugador").select("id", count="exact") \
            .eq("categoria_id", id).eq("estado", "Activo").limit(1).execute()
        if (activos.count or 0) > 0:
            st.error(
                f"La categoría tiene {activos.count} jugador(es) activo(s): muévelos o dalos de baja antes de eliminarla.",
                icon=":material/block:",
            )
            return False
        res = get_supabase().table("dim_categoria").delete().eq("id", id).execute()
        if not res.data:
            st.error("No se pudo eliminar la categoría.", icon=":material/error:")
            return False
        return True
    except Exception as e:
        logger.error(f"Error al eliminar categoría: {e}")
        st.error("No se pudo eliminar la categoría. Intenta de nuevo.")
        return False

def actualizar_profesor_categoria(id: str, profesor_id: Optional[str] = None) -> bool:
    try:
        res = get_supabase().table("dim_categoria").update({"profesor_id": profesor_id}).eq("id", id).execute()
        if not res.data:
            return False
        return True
    except Exception as e:
        logger.error(f"Error al actualizar profesor de categoría: {e}")
        st.error("No se pudo actualizar el profesor. Intenta de nuevo.")
        return False

@user_cached(ttl=60)
def obtener_profesores() -> list:
    try:
        res = get_supabase().table("dim_usuario").select("*").eq("rol", "Profesor").order("nombre").execute()
        return res.data if res.data else []
    except Exception as e:
        logger.error(f"Error al cargar lista de profesores: {e}")
        return []

@user_cached(ttl=60)
def obtener_horarios_categoria(categoria_id: str) -> list:
    try:
        res = get_supabase().table("dim_horario_categoria").select("*").eq("categoria_id", categoria_id).order("dia_semana").order("hora_inicio").execute()
        return res.data if res.data else []
    except Exception as e:
        logger.error(f"Error al obtener horarios de categoría: {e}")
        return []

def agregar_horario_categoria(categoria_id: str, dia_semana: int, hora_inicio: str, hora_fin: str) -> bool:
    try:
        data = {
            "categoria_id": categoria_id,
            "dia_semana": dia_semana,
            "hora_inicio": hora_inicio,
            "hora_fin": hora_fin
        }
        res = get_supabase().table("dim_horario_categoria").insert(data).execute()
        return True
    except Exception as e:
        logger.error(f"Error al agregar horario: {e}")
        st.error("No se pudo agregar el horario. Es posible que el horario ya exista o se cruce.", icon=":material/error:")
        return False

def eliminar_horario_categoria(id: str) -> bool:
    try:
        res = get_supabase().table("dim_horario_categoria").delete().eq("id", id).execute()
        if not res.data:
            st.error("No se pudo eliminar el horario.", icon=":material/error:")
            return False
        return True
    except Exception as e:
        logger.error(f"Error al eliminar horario: {e}")
        st.error("Error al eliminar horario. Intenta de nuevo.")
        return False

# =============================================================================
# CAPA DE DATOS - ASISTENCIA (fact_asistencia)
# =============================================================================

@user_cached(ttl=30)
def obtener_asistencia(fecha: date | str, categoria_id: str) -> list:
    try:
        fk_tiempo = _fecha_to_fk_tiempo(fecha)
        res = get_supabase().table("fact_asistencia").select("*").eq("fk_tiempo", fk_tiempo).eq("categoria_id", categoria_id).execute()
        return res.data if res.data else []
    except Exception as e:
        logger.error(f"Error al obtener asistencia: {e}")
        st.error("No se pudo cargar la asistencia. Intenta de nuevo.")
        return []

@st.cache_data(ttl=120)
def asistencia_soporta_extendido() -> bool:
    """Verifica si la BD tiene aplicada la migración de observacion / Justificado."""
    try:
        get_supabase().table("fact_asistencia").select("observacion").limit(1).execute()
        return True
    except Exception:
        return False


def guardar_asistencia(fecha: date | str, categoria_id: str, registros: list) -> bool:
    if not registros:
        return True
    try:
        fk_tiempo = _fecha_to_fk_tiempo(fecha)
        if _rechazar_fecha_futura_asistencia(fk_tiempo):
            return False
        current_user_id = st.session_state.user.get("id")
        soporta_ext = asistencia_soporta_extendido()
        usa_ext = any(
            reg.get("estado") == "Justificado" or bool((reg.get("observacion") or "").strip())
            for reg in registros
        )

        if usa_ext and not soporta_ext:
            st.error(
                "Para guardar el estado 'Justificado' o una 'Observación', ejecuta primero "
                "la migración `supabase/migrations/20261116_asistencia_justificado_obs.sql` en Supabase.",
                icon=":material/error:",
            )
            return False

        data_to_upsert = []
        for reg in registros:
            fila = {
                "fk_tiempo": fk_tiempo,
                "categoria_id": categoria_id,
                "jugador_id": reg["jugador_id"],
                "estado": reg["estado"],
                "profesor_id": current_user_id,
                "actualizado_por": current_user_id,
            }
            if soporta_ext:
                obs = (reg.get("observacion") or "").strip()
                fila["observacion"] = obs if obs else None
            data_to_upsert.append(fila)

        get_supabase().table("fact_asistencia").upsert(data_to_upsert, on_conflict="jugador_id, fk_tiempo").execute()
        obtener_asistencia.clear()
        obtener_asistencia_general.clear()
        return True
    except Exception as e:
        logger.error(f"Error al guardar asistencia: {e}")
        msg = str(e)
        if "estado_asistencia" in msg or "observacion" in msg:
            asistencia_soporta_extendido.clear()
            st.error(
                "La base de datos aún no tiene la migración para 'Justificado' u 'observacion'. "
                "Ejecuta `supabase/migrations/20261116_asistencia_justificado_obs.sql` en Supabase.",
                icon=":material/error:",
            )
        else:
            st.error("No se pudo guardar la asistencia (posible restricción RLS o duplicado).")
        return False

@user_cached(ttl=60)
def obtener_asistencia_general(mes: Optional[int] = None, anio: Optional[int] = None) -> list:
    try:
        fk_inicio = fk_fin = None
        if anio and mes:
            # Filtrar directamente por rango de fk_tiempo (YYYYMMDD)
            # Esto es más eficiente que filtrar por atributos embebidos de dim_tiempo
            import calendar
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fk_inicio = int(f"{anio}{mes:02d}01")
            fk_fin = int(f"{anio}{mes:02d}{ultimo_dia:02d}")

        def _consulta():
            q = get_supabase().table("fact_asistencia").select(
                "*, dim_jugador(nombre, rut, dim_categoria(nombre)), dim_tiempo(fecha)"
            )
            if fk_inicio is not None:
                q = q.gte("fk_tiempo", fk_inicio).lte("fk_tiempo", fk_fin)
            return q.order("fk_tiempo").order("id")

        filas = _fetch_all(_consulta)
        asistencias = []
        if filas:
            for row in filas:
                t_obj = row.get("dim_tiempo") or {}
                jug = row.get("dim_jugador") or {}
                cat = jug.get("dim_categoria") or {}
                a_out = row.copy()
                a_out["fecha"] = t_obj.get("fecha", "")
                a_out["jugador_nombre"] = jug.get("nombre", "Desconocido")
                a_out["jugador_rut"] = jug.get("rut", "Desconocido")
                a_out["categoria"] = cat.get("nombre", "Sin Categoría")
                a_out["observacion"] = row.get("observacion") or ""
                a_out.pop("dim_jugador", None)
                a_out.pop("dim_tiempo", None)
                asistencias.append(a_out)
        return asistencias
    except Exception as e:
        logger.error(f"Error al obtener historial de asistencia: {e}")
        st.error("No se pudo cargar el historial de asistencia. Intenta recargar la página.")
        return []


# =============================================================================
# CAPA DE DATOS - ASISTENCIA DE PROFESORES (fact_asistencia_profesores)
# =============================================================================

@st.cache_data(ttl=120)
def asistencia_profesores_habilitada() -> bool:
    """Verifica si la tabla fact_asistencia_profesores existe en Supabase."""
    try:
        get_supabase().table("fact_asistencia_profesores").select("id").limit(1).execute()
        return True
    except Exception:
        return False


@user_cached(ttl=30)
def obtener_asistencia_profesores(fecha: date | str) -> list:
    """Retorna la asistencia de profesores registrada para una fecha dada."""
    try:
        fk_tiempo = _fecha_to_fk_tiempo(fecha)
        res = (
            get_supabase()
            .table("fact_asistencia_profesores")
            .select("*")
            .eq("fk_tiempo", fk_tiempo)
            .execute()
        )
        return res.data if res.data else []
    except Exception as e:
        logger.error(f"Error al obtener asistencia de profesores: {e}")
        st.error("No se pudo cargar la asistencia de profesores. Intenta de nuevo.")
        return []


def guardar_asistencia_profesores(fecha: date | str, registros: list) -> bool:
    """Guarda o actualiza (upsert) la asistencia diaria de profesores (solo Administrador)."""
    if not registros:
        return True
    if st.session_state.user.get("rol") != "Administrador":
        st.error("Solo un Administrador puede registrar la asistencia de profesores.", icon=":material/error:")
        return False
    try:
        fk_tiempo = _fecha_to_fk_tiempo(fecha)
        if _rechazar_fecha_futura_asistencia(fk_tiempo):
            return False
        _asegurar_fk_tiempo(fk_tiempo)
        current_user_id = st.session_state.user.get("id")
        ahora_iso = datetime.utcnow().isoformat()

        data_to_upsert = []
        for reg in registros:
            obs = (reg.get("observacion") or "").strip()
            data_to_upsert.append({
                "fk_tiempo": fk_tiempo,
                "profesor_id": reg["profesor_id"],
                "estado": reg["estado"],
                "observacion": obs if obs else None,
                "actualizado_en": ahora_iso,
                "actualizado_por": current_user_id,
            })

        get_supabase().table("fact_asistencia_profesores").upsert(
            data_to_upsert, on_conflict="fk_tiempo, profesor_id"
        ).execute()
        obtener_asistencia_profesores.clear()
        obtener_asistencia_profesores_general.clear()
        obtener_mi_asistencia_profesor.clear()
        return True
    except Exception as e:
        logger.error(f"Error al guardar asistencia de profesores: {e}")
        msg = str(e)
        if "fact_asistencia_profesores" in msg or "estado_asistencia" in msg:
            asistencia_profesores_habilitada.clear()
            st.error(
                "La tabla `fact_asistencia_profesores` aún no existe en la base de datos. "
                "Ejecuta la migración `supabase/migrations/20261201_asistencia_profesores.sql` en Supabase.",
                icon=":material/error:",
            )
        else:
            st.error("No se pudo guardar la asistencia de profesores. Intenta de nuevo.", icon=":material/error:")
        return False


def registrar_asistencia_profesor_individual(fecha: date | str, profesor_id: str, estado: str = "Presente") -> bool:
    """Registra o actualiza únicamente la asistencia de un profesor (usado al escanear QR)."""
    if st.session_state.user.get("rol") != "Administrador":
        st.error("Solo un Administrador puede registrar la asistencia de profesores.", icon=":material/error:")
        return False
    try:
        fk_tiempo = _fecha_to_fk_tiempo(fecha)
        if _rechazar_fecha_futura_asistencia(fk_tiempo):
            return False
        _asegurar_fk_tiempo(fk_tiempo)
        current_user_id = st.session_state.user.get("id")
        ahora_iso = datetime.utcnow().isoformat()

        fila = {
            "fk_tiempo": fk_tiempo,
            "profesor_id": profesor_id,
            "estado": estado,
            "actualizado_en": ahora_iso,
            "actualizado_por": current_user_id,
        }
        get_supabase().table("fact_asistencia_profesores").upsert(
            fila, on_conflict="fk_tiempo, profesor_id"
        ).execute()
        obtener_asistencia_profesores.clear()
        obtener_asistencia_profesores_general.clear()
        obtener_mi_asistencia_profesor.clear()
        return True
    except Exception as e:
        logger.error(f"Error al registrar asistencia individual por QR: {e}")
        msg = str(e)
        if "fact_asistencia_profesores" in msg or "estado_asistencia" in msg:
            asistencia_profesores_habilitada.clear()
            st.error(
                "La tabla `fact_asistencia_profesores` aún no existe en la base de datos. "
                "Ejecuta la migración `supabase/migrations/20261201_asistencia_profesores.sql` en Supabase.",
                icon=":material/error:",
            )
        else:
            st.error("No se pudo registrar la asistencia del profesor.", icon=":material/error:")
        return False


@user_cached(ttl=60)
def obtener_asistencia_profesores_general(mes: Optional[int] = None, anio: Optional[int] = None) -> list:
    """Retorna el historial mensual de asistencia de profesores."""
    try:
        fk_inicio = fk_fin = None
        if anio and mes:
            import calendar
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fk_inicio = int(f"{anio}{mes:02d}01")
            fk_fin = int(f"{anio}{mes:02d}{ultimo_dia:02d}")

        def _consulta():
            q = get_supabase().table("fact_asistencia_profesores").select(
                "*, dim_usuario(nombre, telefono), dim_tiempo(fecha)"
            )
            if fk_inicio is not None:
                q = q.gte("fk_tiempo", fk_inicio).lte("fk_tiempo", fk_fin)
            return q.order("fk_tiempo").order("id")

        filas = _fetch_all(_consulta)
        asistencias = []
        if filas:
            for row in filas:
                t_obj = row.get("dim_tiempo") or {}
                prof = row.get("dim_usuario") or {}
                a_out = row.copy()
                a_out["fecha"] = t_obj.get("fecha", "")
                a_out["profesor_nombre"] = prof.get("nombre", "Desconocido")
                a_out["profesor_telefono"] = prof.get("telefono") or ""
                a_out["observacion"] = row.get("observacion") or ""
                a_out.pop("dim_usuario", None)
                a_out.pop("dim_tiempo", None)
                asistencias.append(a_out)
        return asistencias
    except Exception as e:
        logger.error(f"Error al obtener historial de asistencia de profesores: {e}")
        st.error("No se pudo cargar el historial de asistencia de profesores. Intenta recargar la página.")
        return []


@user_cached(ttl=60)
def obtener_mi_asistencia_profesor(
    profesor_id: str, mes: Optional[int] = None, anio: Optional[int] = None
) -> list:
    """Retorna los registros de asistencia propios de un profesor (para su panel de Inicio)."""
    try:
        query = (
            get_supabase()
            .table("fact_asistencia_profesores")
            .select("fk_tiempo, estado, observacion, dim_tiempo(fecha)")
            .eq("profesor_id", profesor_id)
        )
        if anio and mes:
            import calendar
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fk_inicio = int(f"{anio}{mes:02d}01")
            fk_fin = int(f"{anio}{mes:02d}{ultimo_dia:02d}")
            query = query.gte("fk_tiempo", fk_inicio).lte("fk_tiempo", fk_fin)

        res = query.order("fk_tiempo", desc=True).execute()
        salida = []
        for row in (res.data or []):
            t_obj = row.get("dim_tiempo") or {}
            salida.append({
                "fk_tiempo": row.get("fk_tiempo"),
                "fecha": t_obj.get("fecha", ""),
                "estado": row.get("estado", ""),
                "observacion": row.get("observacion") or "",
            })
        return salida
    except Exception as e:
        logger.warning(f"No se pudo cargar la asistencia propia del profesor: {e}")
        return []

# =============================================================================
# CAPA DE DATOS - PAGOS (fact_pagos)
# =============================================================================

def guardar_pago(pago_data: dict) -> bool:
    """Registra un pago.

    El periodo del pago debe coincidir con el del cargo que salda, porque la
    vista v_estado_cargos cruza ambos hechos por (jugador, concepto, periodo).
    La matricula es un cobro unico (sin mes ni año): usa el periodo "No aplica"
    y se asegura que el cargo exista en fact_cargos.

    Rechaza fechas de pago futuras (la fecha de hoy es la de Chile).
    """
    try:
        from backend.utils import MESES
        from backend.cobros import (
            CONCEPTO_MATRICULA,
            asegurar_cargo_matricula,
            limpiar_cache_cobros,
            periodo_matricula,
        )
        pago_data = pago_data.copy()

        fecha_str = pago_data.pop("fecha_pago")
        if _fecha_to_fk_tiempo(fecha_str) > _fecha_to_fk_tiempo(hoy_chile()):
            st.error("La fecha de pago no puede ser futura.", icon=":material/error:")
            return False
        pago_data["fk_tiempo_pago"] = _fecha_to_fk_tiempo(fecha_str)

        concepto_id = int(pago_data.get("concepto_id", 1))
        pago_data["concepto_id"] = concepto_id

        mes = pago_data.pop("mes_correspondiente", None)
        anio = pago_data.pop("anio_correspondiente", None)
        if concepto_id == CONCEPTO_MATRICULA:
            # Cobro único: sin mes ni año
            pago_data["fk_tiempo_periodo"] = periodo_matricula()
            if pago_data.get("jugador_id"):
                asegurar_cargo_matricula(pago_data["jugador_id"])
        else:
            idx_mes = MESES.index(mes) + 1
            pago_data["fk_tiempo_periodo"] = int(f"{anio}{idx_mes:02d}01")

        _asegurar_fk_tiempo(pago_data["fk_tiempo_pago"])
        _asegurar_fk_tiempo(pago_data["fk_tiempo_periodo"])

        # El apoderado ve sus pagos (y el estado de sus cargos en
        # v_estado_cargos) por fact_pagos.apoderado_id (RLS): un pago sin él
        # queda invisible en el portal y el mes figura impago.
        if not pago_data.get("apoderado_id") and pago_data.get("jugador_id"):
            res_apo = (
                get_supabase().table("dim_jugador").select("apoderado_id")
                .eq("id", pago_data["jugador_id"]).limit(1).execute().data
            ) or []
            if res_apo and res_apo[0].get("apoderado_id"):
                pago_data["apoderado_id"] = res_apo[0]["apoderado_id"]

        get_supabase().table("fact_pagos").insert(pago_data).execute()

        obtener_pagos.clear()
        obtener_pagos_apoderado.clear()
        obtener_pagos_fecha_futura.clear()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al guardar pago: {e}")
        st.error("No se pudo registrar el pago. Verifica los datos e intenta de nuevo.")
        return False

def actualizar_pago(id: str, datos: dict) -> bool:
    try:
        from backend.utils import MESES
        from backend.cobros import (
            CONCEPTO_MATRICULA,
            asegurar_cargo_matricula,
            limpiar_cache_cobros,
            periodo_matricula,
        )

        datos = datos.copy()
        # Verificar concepto real del pago para nunca corromper fk_tiempo_periodo de una matrícula
        concepto_id = datos.get("concepto_id")
        jugador_id_pago = None
        res_orig = get_supabase().table("fact_pagos").select("concepto_id, jugador_id").eq("id", id).limit(1).execute()
        if res_orig.data:
            jugador_id_pago = res_orig.data[0].get("jugador_id")
            if concepto_id is None:
                concepto_id = int(res_orig.data[0].get("concepto_id") or 1)
        es_matricula = int(concepto_id or 1) == CONCEPTO_MATRICULA

        if "fecha_pago" in datos:
            if _fecha_to_fk_tiempo(datos["fecha_pago"]) > _fecha_to_fk_tiempo(hoy_chile()):
                st.error("La fecha de pago no puede ser futura.", icon=":material/error:")
                return False
            datos["fk_tiempo_pago"] = _fecha_to_fk_tiempo(datos.pop("fecha_pago"))
            _asegurar_fk_tiempo(datos["fk_tiempo_pago"])

        if es_matricula:
            # La matrícula es un cobro único: nunca lleva mes ni año
            datos.pop("mes_correspondiente", None)
            datos.pop("anio_correspondiente", None)
            datos["fk_tiempo_periodo"] = periodo_matricula()
            if jugador_id_pago:
                asegurar_cargo_matricula(jugador_id_pago)
        elif "mes_correspondiente" in datos and "anio_correspondiente" in datos:
            mes = datos.pop("mes_correspondiente")
            anio = datos.pop("anio_correspondiente")
            if mes in MESES:
                idx_mes = MESES.index(mes) + 1
                datos["fk_tiempo_periodo"] = int(f"{anio}{idx_mes:02d}01")
                _asegurar_fk_tiempo(datos["fk_tiempo_periodo"])

        datos["actualizado_por"] = st.session_state.user.get("id")

        res = get_supabase().table("fact_pagos").update(datos).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo actualizar el pago.", icon=":material/error:")
            return False
        obtener_pagos.clear()
        obtener_pagos_fecha_futura.clear()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al actualizar pago: {e}")
        st.error("No se pudo actualizar el pago. Intenta de nuevo.")
        return False

def eliminar_pago(id: str) -> bool:
    try:
        from backend.cobros import limpiar_cache_cobros

        res = get_supabase().table("fact_pagos").delete().eq("id", id).execute()
        if not res.data:
            st.error("No se pudo eliminar el pago.", icon=":material/error:")
            return False
        obtener_pagos.clear()
        obtener_pagos_fecha_futura.clear()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar pago: {e}")
        st.error("No se pudo eliminar el pago. Intenta de nuevo.")
        return False

@user_cached(ttl=60)
def obtener_pagos(
    mes: Optional[str] = None,
    anio: Optional[str] = None,
    concepto_id: Optional[int] = None,
) -> list:
    try:
        from backend.utils import MESES
        from backend.cobros import CONCEPTO_MATRICULA

        def _consulta():
            q = get_supabase().table("fact_pagos").select(
                "*, dim_jugador(nombre, rut, dim_categoria(nombre)), "
                "tpago:dim_tiempo!fact_pagos_fk_tiempo_pago_fkey(fecha), "
                "tperiodo:dim_tiempo!fact_pagos_fk_tiempo_periodo_fkey(mes, anio)"
            )
            if concepto_id is not None:
                q = q.eq("concepto_id", int(concepto_id))
            # Orden total (fecha + id) para que la paginación no repita filas
            return q.order("fk_tiempo_pago", desc=True).order("id")

        filas = _fetch_all(_consulta)

        idx_mes_filtro = (MESES.index(mes) + 1) if (mes and mes in MESES) else None
        anio_filtro = int(anio) if anio else None

        pagos_procesados = []
        if filas:
            for p in filas:
                cid = int(p.get("concepto_id") or 1)
                es_mat = cid == CONCEPTO_MATRICULA
                t_pago = p.get("tpago") or {}
                t_per = p.get("tperiodo") or {}
                fecha_pago_str = str(t_pago.get("fecha") or "1900-01-01")
                try:
                    anio_pago = int(fecha_pago_str[:4])
                    mes_pago = int(fecha_pago_str[5:7])
                except (ValueError, IndexError):
                    anio_pago, mes_pago = 1900, 1

                # Filtrado coherente: mensualidades por periodo cobrado; matrículas por fecha de pago real
                if es_mat:
                    if anio_filtro is not None and anio_pago != anio_filtro:
                        continue
                    if idx_mes_filtro is not None and mes_pago != idx_mes_filtro:
                        continue
                else:
                    per_anio = int(t_per.get("anio") or 0)
                    per_mes = int(t_per.get("mes") or 0)
                    if anio_filtro is not None and per_anio != anio_filtro:
                        continue
                    if idx_mes_filtro is not None and per_mes != idx_mes_filtro:
                        continue

                jug = p.get("dim_jugador") or {}
                cat = jug.get("dim_categoria") or {}

                p_out = p.copy()
                p_out["concepto_id"] = cid
                p_out["concepto_nombre"] = "Matrícula" if es_mat else "Mensualidad"
                p_out["jugador_nombre"] = jug.get("nombre", "Desconocido")
                p_out["jugador_rut"] = jug.get("rut", "Desconocido")
                p_out["categoria"] = cat.get("nombre", "Sin Categoría")
                p_out["fecha_pago"] = fecha_pago_str

                if es_mat:
                    p_out["mes_correspondiente"] = "Matrícula (única)"
                    p_out["anio_correspondiente"] = anio_pago
                elif t_per:
                    p_out["mes_correspondiente"] = MESES[max(1, min(12, int(t_per.get("mes", 1)))) - 1]
                    p_out["anio_correspondiente"] = int(t_per.get("anio", 1900))
                else:
                    p_out["mes_correspondiente"] = "Desconocido"
                    p_out["anio_correspondiente"] = 0

                p_out.pop("dim_jugador", None)
                p_out.pop("tpago", None)
                p_out.pop("tperiodo", None)
                pagos_procesados.append(p_out)
        return pagos_procesados
    except Exception as e:
        logger.error(f"Error al obtener pagos: {e}")
        st.error("No se pudieron cargar los pagos. Intenta recargar la página.")
        return []

def obtener_estado_pagos_mes(mes: int, anio: int) -> list:
    """Estado de la mensualidad del periodo, leido de v_estado_cargos.

    Antes esta funcion sumaba los pagos del mes y dejaba que la pagina los
    clasificara comparando contra un monto escrito a mano. Eso hacia que al
    cambiar el precio se reevaluaran tambien los meses ya cerrados. Ahora cada
    cargo trae su propio monto congelado y su estado ya calculado.

    Devuelve solo los jugadores que TIENEN cargo del periodo: no se puede ser
    moroso de un mes que nunca se emitio. Si la lista sale vacia, hay que
    generar los cargos de ese mes.

    Cada dict trae: jugador_id, jugador_nombre, jugador_rut, categoria,
    apoderado_nombre, apoderado_telefono, apoderado_rut, monto, pagado, saldo,
    estado ('pagado' | 'parcial' | 'pendiente') y total_pagado (alias de
    pagado, por compatibilidad).
    """
    from backend.cobros import (
        CONCEPTO_MENSUALIDAD,
        obtener_estado_cobros,
        periodo_de,
    )
    filas = obtener_estado_cobros(CONCEPTO_MENSUALIDAD, periodo_de(anio, mes))
    for f in filas:
        f["total_pagado"] = f["pagado"]
    return filas


@user_cached(ttl=60)
def obtener_pagos_fecha_futura() -> list:
    """Pagos cuya fecha de pago es posterior a hoy (error de digitación).

    No se corrigen solos: el administrador los revisa y los edita a mano. Cada
    dict trae id, jugador_nombre, jugador_rut, concepto_nombre, periodo, monto,
    metodo_pago y fecha_pago (texto AAAA-MM-DD).
    """
    try:
        from backend.utils import MESES
        from backend.cobros import CONCEPTO_MATRICULA

        hoy_fk = _fecha_to_fk_tiempo(hoy_chile())
        filas = _fetch_all(
            lambda: get_supabase().table("fact_pagos").select(
                "id, monto, metodo_pago, concepto_id, fk_tiempo_pago, "
                "dim_jugador(nombre, rut), "
                "tpago:dim_tiempo!fact_pagos_fk_tiempo_pago_fkey(fecha), "
                "tperiodo:dim_tiempo!fact_pagos_fk_tiempo_periodo_fkey(mes, anio)"
            ).gt("fk_tiempo_pago", hoy_fk).order("fk_tiempo_pago").order("id")
        )
        salida = []
        for p in filas:
            es_mat = int(p.get("concepto_id") or 1) == CONCEPTO_MATRICULA
            t_per = p.get("tperiodo") or {}
            jug = p.get("dim_jugador") or {}
            if es_mat:
                periodo = "Matrícula"
            elif t_per:
                periodo = f"{MESES[max(1, min(12, int(t_per.get('mes', 1)))) - 1]} {t_per.get('anio', '')}"
            else:
                periodo = ""
            salida.append({
                "id": p["id"],
                "jugador_nombre": jug.get("nombre", "Desconocido"),
                "jugador_rut": jug.get("rut", ""),
                "concepto_nombre": "Matrícula" if es_mat else "Mensualidad",
                "periodo": periodo,
                "monto": p.get("monto", 0),
                "metodo_pago": p.get("metodo_pago", ""),
                "fecha_pago": str((p.get("tpago") or {}).get("fecha") or ""),
            })
        return salida
    except Exception as e:
        logger.error(f"Error al obtener pagos con fecha futura: {e}")
        return []


# =============================================================================
# AUTENTICACIÓN SUPABASE (OAuth / Email)
# =============================================================================


def autenticar_usuario(email: str, password: str) -> Optional[dict]:
    """Inicia sesión usando Supabase Auth y recupera los datos de dim_usuario.
    
    Retorna un dict con los datos del usuario si las credenciales son correctas,
    o None si falla. NO muestra mensajes de error en UI — eso le corresponde al
    llamador (pages/login.py).
    """
    st.session_state.pop("_login_cuenta_desactivada", None)
    try:
        res = get_supabase().auth.sign_in_with_password({"email": email, "password": password})
        if res.session:
            st.session_state["access_token"] = res.session.access_token
            st.session_state["refresh_token"] = res.session.refresh_token

            user_res = get_supabase().table("dim_usuario").select("*").eq("id", res.user.id).execute()
            if user_res.data and len(user_res.data) > 0:
                usuario = user_res.data[0]
                return {
                    "id": res.user.id,
                    "email": email,
                    "rol": usuario["rol"],
                    "nombre": usuario["nombre"],
                    "permisos": usuario.get("permisos") or [],
                    "apoderado_id": usuario.get("apoderado_id")
                }
            else:
                # Usuario existe en Auth pero no en dim_usuario — error de configuración
                logger.error(f"Usuario {email} autenticado en Supabase Auth pero sin registro en dim_usuario.")
                return None
    except Exception as e:
        # Credenciales incorrectas o error de red — log sin mostrar UI.
        # Una cuenta desactivada (ban de Supabase Auth) se marca para que el
        # login diga "cuenta desactivada" y no "contraseña incorrecta".
        if "banned" in str(e).lower():
            st.session_state["_login_cuenta_desactivada"] = True
        logger.warning(f"Intento de autenticación fallido para {email}: {type(e).__name__}")
    return None


def _get_admin_client() -> Client:
    """Retorna un cliente limpio con el Service Role Key, sin sesión de usuario para tareas administrativas."""
    if not SUPABASE_SERVICE_KEY:
        st.error("Error crítico: SUPABASE_SERVICE_KEY no configurada. Las tareas de administración fallarán.")
    return create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

def _esta_baneado(banned_until) -> bool:
    """True si el usuario de Auth tiene un bloqueo (banned_until) aún vigente."""
    if not banned_until:
        return False
    try:
        dt = _parse_utc(banned_until if isinstance(banned_until, str) else str(banned_until))
        return bool(dt and dt > datetime.now(timezone.utc))
    except Exception:
        return False


@user_cached(ttl=60)
def obtener_usuarios() -> list:
    try:
        # Esto requiere permisos de Administrador vía RLS
        response = get_supabase().table("dim_usuario").select("id, nombre, telefono, rol, permisos").order("nombre").execute()
        usuarios = response.data if response.data else []
        
        # Obtener los correos desde auth.users (requiere admin_client)
        try:
            admin = _get_admin_client()
            # La API de administración de Auth pagina (50 por defecto): sin
            # recorrer todas las páginas, las cuentas más nuevas quedaban
            # "Sin correo".
            email_map = {}
            ban_map = {}
            pagina, por_pagina = 1, 200
            while True:
                lote = admin.auth.admin.list_users(page=pagina, per_page=por_pagina) or []
                for u in lote:
                    email_map[u.id] = u.email
                    ban_map[u.id] = getattr(u, "banned_until", None)
                if len(lote) < por_pagina:
                    break
                pagina += 1
            for u in usuarios:
                u["correo"] = email_map.get(u["id"], "Sin correo")
                u["desactivada"] = _esta_baneado(ban_map.get(u["id"]))
        except Exception as e_auth:
            logger.warning(f"No se pudieron cargar los correos: {e_auth}")
            for u in usuarios:
                u["correo"] = "Desconocido"
                u["desactivada"] = False
                
        return usuarios
    except Exception as e:
        logger.error(f"Error al obtener usuarios: {e}")
        st.error("No se pudieron cargar los usuarios. Intenta recargar la página.")
        return []

# Para crear usuarios desde la app, usaremos el admin api
# Requiere SUPABASE_SERVICE_KEY
def crear_usuario(datos: dict) -> bool:
    try:
        email = datos.pop("username") # En la interfaz antigua era username, ahora será email
        password = datos.pop("password")
        
        # 1. Crear en auth.users usando el cliente administrador (que mantiene los privilegios)
        admin_client = _get_admin_client()
        new_user = admin_client.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True
        })
        
        if new_user.user:
            try:
                # 2. Actualizar en dim_usuario (la base de datos tiene un trigger que ya inserta el id inicial)
                datos_guardado = datos.copy()
                res = admin_client.table("dim_usuario").update(datos_guardado).eq("id", new_user.user.id).execute()
                
                if not res.data:
                    raise Exception("No se pudo confirmar la actualización en la base de datos.")
                    
                return True
            except Exception as e_update:
                # ROLLBACK: Si la actualización falla, eliminamos la cuenta recién creada
                logger.error(f"Error actualizando usuario, haciendo rollback: {e_update}")
                admin_client.auth.admin.delete_user(new_user.user.id)
                raise Exception(f"Error al guardar los datos del profesor: {e_update}")
                
        return False
    except Exception as e:
        logger.error(f"Error al crear usuario: {e}")
        st.error(f"No se pudo crear la cuenta: {e}", icon=":material/error:")
        return False

def actualizar_usuario(user_id: str, datos: dict) -> bool:
    try:
        # Si incluye password, actualizar en auth.users
        if "password" in datos and datos["password"]:
            password = datos.pop("password")
            _get_admin_client().auth.admin.update_user_by_id(user_id, {"password": password})
        else:
            datos.pop("password", None)
            
        datos.pop("username", None) # Ignorar email por ahora en actualizaciones
            
        res = get_supabase().table("dim_usuario").update(datos).eq("id", user_id).execute()
        if not res.data:
            st.error("No se pudo actualizar el usuario.", icon=":material/error:")
            return False
        return True
    except Exception as e:
        logger.error(f"Error al actualizar usuario: {e}")
        st.error("No se pudo actualizar el usuario. Intenta de nuevo.")
        return False

def _es_yo(user_id: str) -> bool:
    """True si user_id es la cuenta con la que se inició sesión."""
    return user_id == (st.session_state.get("user") or {}).get("id")


def actualizar_cuenta(user_id: str, nombre: str, telefono: str, rol: str) -> bool:
    """Edita nombre, teléfono y rol (Profesor/Administrador) de una cuenta.

    Un administrador no puede quitarse el rol a sí mismo (se quedaría sin
    acceso a esta pantalla). Al pasar de Administrador a Profesor se le deja
    solo el permiso de asistencia; al pasar a Administrador se vacían los
    permisos (un administrador ve todo).
    """
    try:
        if rol not in ("Profesor", "Administrador"):
            st.error("Rol no válido.", icon=":material/error:")
            return False
        if _es_yo(user_id) and rol != "Administrador":
            st.error("No puedes quitarte a ti mismo el rol de Administrador.", icon=":material/error:")
            return False

        admin = _get_admin_client()
        previo = admin.table("dim_usuario").select("rol, permisos").eq("id", user_id).limit(1).execute().data or []
        cambios = {"nombre": nombre.strip(), "telefono": telefono.strip(), "rol": rol}
        if previo and previo[0].get("rol") != rol:
            cambios["permisos"] = [] if rol == "Administrador" else ["Control de Asistencia"]

        res = admin.table("dim_usuario").update(cambios).eq("id", user_id).execute()
        if not res.data:
            st.error("No se pudo actualizar la cuenta.", icon=":material/error:")
            return False
        obtener_usuarios.clear()
        return True
    except Exception as e:
        logger.error(f"Error al actualizar la cuenta {user_id}: {e}")
        st.error("No se pudo actualizar la cuenta. Intenta de nuevo.")
        return False


def restablecer_clave_cuenta(user_id: str, nueva_clave: str) -> bool:
    """Fuerza una nueva contraseña para una cuenta de profesor/administrador.

    La contraseña se envía tal cual (sin strip): los espacios son válidos.
    """
    try:
        _get_admin_client().auth.admin.update_user_by_id(user_id, {"password": nueva_clave})
        return True
    except Exception as e:
        logger.error(f"Error al restablecer la clave de {user_id}: {e}")
        st.error("No se pudo restablecer la contraseña. Intenta de nuevo.")
        return False


def cambiar_estado_cuenta(user_id: str, desactivar: bool) -> bool:
    """Desactiva (bloquea el ingreso) o reactiva una cuenta, sin borrarla.

    Alternativa a eliminar_usuario: conserva el historial. Se implementa con un
    bloqueo de Auth (ban_duration): 876000 h ≈ 100 años equivale a "para
    siempre"; "none" lo levanta. Nadie puede desactivarse a sí mismo.
    """
    try:
        if desactivar and _es_yo(user_id):
            st.error("No puedes desactivar tu propia cuenta.", icon=":material/error:")
            return False
        _get_admin_client().auth.admin.update_user_by_id(
            user_id, {"ban_duration": "876000h" if desactivar else "none"}
        )
        obtener_usuarios.clear()
        return True
    except Exception as e:
        logger.error(f"Error al cambiar el estado de la cuenta {user_id}: {e}")
        st.error("No se pudo cambiar el estado de la cuenta. Intenta de nuevo.")
        return False


def eliminar_usuario(user_id: str) -> bool:
    """Elimina una cuenta (auth.users -> dim_usuario en cascada).

    Las referencias de autoría (quién revisó, emitió, editó o entregó algo) y
    la categoría asignada quedan en NULL por las FK ON DELETE SET NULL de la
    migración 20261221_04_fk_borrado_seguro.sql, así que el historial se
    conserva. La única excepción es el historial de asistencia del propio
    profesor (fact_asistencia_profesores, ON DELETE RESTRICT): si existe, no se
    borra la cuenta para no perderlo.
    """
    try:
        admin = _get_admin_client()

        if user_id == (st.session_state.get("user") or {}).get("id"):
            st.error("No puedes eliminar tu propia cuenta.", icon=":material/error:")
            return False

        try:
            hist = (
                admin.table("fact_asistencia_profesores")
                .select("id", count="exact")
                .eq("profesor_id", user_id)
                .limit(1)
                .execute()
            )
            n_hist = hist.count or 0
        except Exception:
            n_hist = 0  # Tabla aún no creada: no hay historial que proteger

        if n_hist > 0:
            st.error(
                f"Esta cuenta tiene {n_hist} registro(s) de asistencia como profesor. "
                "Eliminarla borraría ese historial, así que no se eliminó. "
                "Si ya no trabaja en la academia, quítale sus permisos y sus categorías en su lugar.",
                icon=":material/history:",
            )
            return False

        # Respaldo por si la migración de FK aún no se aplicó: liberar a mano
        # las referencias de autoría (lo mismo que hará ON DELETE SET NULL).
        for tabla, columna in (
            ("dim_categoria", "profesor_id"),
            ("fact_asistencia", "profesor_id"),
            ("fact_asistencia", "actualizado_por"),
            ("fact_pagos", "actualizado_por"),
            ("fact_comprobantes_pendientes", "revisado_por"),
            ("fact_cargos", "creado_por"),
            ("fact_entrega_uniforme", "usuario_id"),
        ):
            try:
                admin.table(tabla).update({columna: None}).eq(columna, user_id).execute()
            except Exception as e_ref:
                logger.warning(f"No se pudo liberar {tabla}.{columna} de {user_id}: {e_ref}")

        admin.auth.admin.delete_user(user_id)
        return True
    except Exception as e:
        logger.error(f"Error al eliminar usuario {user_id}: {e}")
        st.error(
            "No se pudo eliminar la cuenta. Es posible que tenga registros asociados "
            "que la base de datos protege; intenta de nuevo o contacta al soporte técnico.",
            icon=":material/error:",
        )
        return False


def _ids_solicitudes_de(admin: Client, apoderado_id: Optional[str],
                        apoderado_rut: Optional[str]) -> list:
    """Filas de solicitudes_inscripcion de una familia: por apoderado_id (las
    aprobadas) y por el RUT original del apoderado (también las pendientes y
    rechazadas, que no tienen apoderado_id). Devuelve [(id, jugadores)]."""
    filas: dict = {}
    if apoderado_id:
        for r in (admin.table("solicitudes_inscripcion").select("id, jugadores")
                  .eq("apoderado_id", apoderado_id).execute().data or []):
            filas[r["id"]] = r.get("jugadores")
    if apoderado_rut:
        for r in (admin.table("solicitudes_inscripcion").select("id, jugadores")
                  .eq("apoderado_rut", apoderado_rut).execute().data or []):
            filas[r["id"]] = r.get("jugadores")
    return list(filas.items())


def _anonimizar_solicitudes_inscripcion(admin: Client, apoderado_id: Optional[str],
                                        apoderado_rut: Optional[str]) -> None:
    """Anonimiza TODAS las solicitudes de inscripción de una familia (Derecho al Olvido).

    Esa tabla guarda copia de nombre, RUT, correo, teléfonos y comentarios del
    apoderado, y los RUT y nombres de los hijos dentro de un jsonb, así que
    anonimizar solo dim_* dejaba los datos personales en las solicitudes.
    `jugadores` tiene un CHECK de array no vacío: se reemplaza por
    [{"nombre": "Eliminado"}]. Una solicitud pendiente sin datos pasa a
    Rechazada para que no quede esperando aprobación. Nunca lanza.
    """
    try:
        ids = [i for i, _ in _ids_solicitudes_de(admin, apoderado_id, apoderado_rut)]
        if not ids:
            return
        admin.table("solicitudes_inscripcion").update({
            "apoderado_rut": f"BORRADO-{uuid.uuid4().hex[:8]}",
            "apoderado_nombre": "Apoderado Eliminado",
            "apoderado_correo": "eliminado@eliminado.invalid",
            "apoderado_telefono": "Eliminado",
            "telefono_emergencia": "Eliminado",
            "jugadores": [{"nombre": "Eliminado"}],
            "comentarios": None,
            "motivo_rechazo": None,
        }).in_("id", ids).execute()
        admin.table("solicitudes_inscripcion").update({"estado": "Rechazada"}) \
            .in_("id", ids).eq("estado", "Pendiente").execute()
    except Exception as e:
        logger.error(f"Error al anonimizar solicitudes de inscripción: {e}")


def _anonimizar_jugador_en_solicitudes(admin: Client, jugador_rut: Optional[str],
                                       apoderado_id: Optional[str],
                                       apoderado_rut: Optional[str]) -> None:
    """Borra los datos de UN alumno dentro del jsonb de las solicitudes de su
    familia (el resto de la solicitud queda intacta). Nunca lanza."""
    try:
        if not jugador_rut:
            return
        rut_norm = normalizar_rut_simple(jugador_rut)
        for sid, jugadores in _ids_solicitudes_de(admin, apoderado_id, apoderado_rut):
            if not isinstance(jugadores, list):
                continue
            nuevos, tocado = [], False
            for j in jugadores:
                if isinstance(j, dict) and normalizar_rut_simple(j.get("rut", "")) == rut_norm:
                    nuevos.append({"nombre": "Eliminado"})
                    tocado = True
                else:
                    nuevos.append(j)
            if tocado:
                admin.table("solicitudes_inscripcion").update({"jugadores": nuevos}).eq("id", sid).execute()
    except Exception as e:
        logger.error(f"Error al anonimizar un jugador en las solicitudes: {e}")


def destruir_datos_apoderado(apoderado_id: str) -> bool:
    """Aplica el Derecho al Olvido (Anonimización destructiva) para un apoderado."""
    try:
        admin = _get_admin_client()
        # 0. El RUT original se lee ANTES de anonimizar: las solicitudes de
        #    inscripción lo guardan en texto y es la única forma de ubicarlas.
        res_rut = admin.table("dim_apoderado").select("rut").eq("id", apoderado_id).limit(1).execute()
        rut_original = (res_rut.data[0].get("rut") if res_rut.data else None)

        # 1. Eliminar al usuario de auth.users si existe (esto borra dim_usuario en cascada)
        res_usr = admin.table("dim_usuario").select("id").eq("apoderado_id", apoderado_id).execute()
        for usr in (res_usr.data or []):
            try:
                admin.auth.admin.delete_user(usr["id"])
            except Exception:
                pass
        
        # 2. Borrar comprobantes físicos asociados al apoderado
        res_comp = admin.table("fact_comprobantes_pendientes").select("imagen_path").eq("apoderado_id", apoderado_id).execute()
        paths_to_delete = [c["imagen_path"] for c in (res_comp.data or []) if c.get("imagen_path")]
        if paths_to_delete:
            try:
                admin.storage.from_("comprobantes").remove(paths_to_delete)
            except Exception as e:
                logger.error(f"Error borrando imágenes de comprobantes: {e}")
        
        admin.table("fact_comprobantes_pendientes").delete().eq("apoderado_id", apoderado_id).execute()

        # 2.5 Buscar a todos sus jugadores y destruirlos también
        res_jug = admin.table("dim_jugador").select("id").eq("apoderado_id", apoderado_id).execute()
        for jug in (res_jug.data or []):
            destruir_datos_jugador(jug["id"])

        # 3. Anonimizar el registro en dim_apoderado
        fake_rut = f"BORRADO-{uuid.uuid4().hex[:8]}"
        admin.table("dim_apoderado").update({
            "nombre": "Apoderado Eliminado",
            "rut": fake_rut,
            "telefono": None,
            "correo": None,
            "telefono_emergencia": None,
            "token_registro": None,
            "token_expira": None,
            "usuario_id": None
        }).eq("id", apoderado_id).execute()

        # 4. Anonimizar sus solicitudes de inscripción (guardan copia de sus datos
        #    y los de sus hijos), ubicadas por apoderado_id y por el RUT original
        _anonimizar_solicitudes_inscripcion(admin, apoderado_id, rut_original)

        return True
    except Exception as e:
        logger.error(f"Error al destruir datos de apoderado: {e}")
        return False

def destruir_datos_jugador(jugador_id: str) -> bool:
    """Aplica el Derecho al Olvido (Anonimización destructiva) para un jugador."""
    try:
        admin = _get_admin_client()

        # El RUT original del jugador y de su apoderado se leen ANTES de
        # anonimizar: las solicitudes de inscripción los guardan en texto.
        res_j = (
            admin.table("dim_jugador").select("rut, apoderado_id, dim_apoderado(rut)")
            .eq("id", jugador_id).limit(1).execute().data
        ) or []
        rut_jugador_original = res_j[0].get("rut") if res_j else None
        apo_id_jugador = res_j[0].get("apoderado_id") if res_j else None
        rut_apo_original = ((res_j[0].get("dim_apoderado") or {}).get("rut") if res_j else None)

        # Eliminar comprobantes pendientes asociados a este jugador
        res_comp = admin.table("fact_comprobantes_pendientes").select("imagen_path").eq("jugador_id", jugador_id).execute()
        paths_to_delete = [c["imagen_path"] for c in (res_comp.data or []) if c.get("imagen_path")]
        if paths_to_delete:
            try:
                admin.storage.from_("comprobantes").remove(paths_to_delete)
            except Exception as e:
                pass
        admin.table("fact_comprobantes_pendientes").delete().eq("jugador_id", jugador_id).execute()

        fake_rut = f"BORRADO-{uuid.uuid4().hex[:8]}"
        admin.table("dim_jugador").update({
            "nombre": "Jugador Eliminado",
            "rut": fake_rut,
            "fecha_nacimiento": None,
            "estado": "Inactivo"
        }).eq("id", jugador_id).execute()

        # Sus datos también viven en el jsonb de las solicitudes de inscripción
        _anonimizar_jugador_en_solicitudes(
            admin, rut_jugador_original, apo_id_jugador, rut_apo_original
        )
        return True
    except Exception as e:
        logger.error(f"Error al destruir datos de jugador: {e}")
        return False

def restablecer_contrasena_admin(apoderado_id: str, nueva_clave: str) -> bool:
    """Permite a un administrador forzar el cambio de contraseña de un apoderado."""
    try:
        # 1. Obtener el auth.user.id vinculado a este apoderado
        res = get_supabase().table("dim_usuario").select("id").eq("apoderado_id", apoderado_id).execute()
        if not res.data:
            return False
        
        user_id = res.data[0]["id"]
        
        # 2. Forzar actualización de clave con admin_client
        _get_admin_client().auth.admin.update_user_by_id(user_id, {"password": nueva_clave})
        return True
    except Exception as e:
        logger.error(f"Error al forzar restablecimiento de clave: {e}")
        return False

# =============================================================================
# PORTAL DEL APODERADO — CAPA DE DATOS
# =============================================================================

import re as _re
import secrets as _secrets
import hashlib as _hashlib
import urllib.parse as _urllib_parse
from datetime import timedelta, timezone


def _parse_utc(iso_str: Optional[str]) -> Optional[datetime]:
    """Convierte un timestamp ISO de Supabase a datetime UTC con timezone."""
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _hash_token(token: str) -> str:
    """SHA-256 del token de invitación. En la BD solo se guarda el hash: aunque un
    Profesor pueda leer dim_apoderado, no obtiene un token utilizable."""
    return _hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def _apoderado_tiene_cuenta(admin_client: Client, apoderado_id: str, usuario_id_col: Optional[str] = None) -> bool:
    """Verifica si el apoderado ya tiene cuenta en dim_apoderado.usuario_id o dim_usuario."""
    if usuario_id_col:
        return True
    try:
        res_u = (
            admin_client.table("dim_usuario")
            .select("id")
            .eq("apoderado_id", apoderado_id)
            .limit(1)
            .execute()
        )
        return bool(res_u.data)
    except Exception:
        return False


def construir_link_invitacion(token: str, app_url: str) -> str:
    """Construye la URL limpia de registro del apoderado (?token=...)."""
    base = (app_url or "").strip().rstrip("/")
    qs = _urllib_parse.urlencode({"token": token})
    return f"{base}/?{qs}"


def generar_token_registro(apoderado_id: str) -> Optional[str]:
    """Genera un token criptográfico URL-safe (256 bits) válido por 7 días UTC.
    Retorna el token si se guardó en dim_apoderado, o None si ya tiene cuenta o falla."""
    try:
        admin = _get_admin_client()
        res_apo = (
            admin.table("dim_apoderado")
            .select("id, usuario_id")
            .eq("id", apoderado_id)
            .limit(1)
            .execute()
        )
        if not res_apo.data:
            return None
        if _apoderado_tiene_cuenta(admin, apoderado_id, res_apo.data[0].get("usuario_id")):
            logger.warning(f"Se intentó generar token para apoderado ya activo: {apoderado_id}")
            return None

        token = _secrets.token_urlsafe(32)
        expira = datetime.now(timezone.utc) + timedelta(days=7)
        res_upd = get_supabase().table("dim_apoderado").update({
            "token_registro": _hash_token(token),
            "token_expira": expira.isoformat(),
        }).eq("id", apoderado_id).execute()
        if not res_upd.data:
            return None
        obtener_apoderados_con_estado.clear()
        return token
    except Exception as e:
        logger.error(f"Error al generar token de registro: {e}")
        return None


def _formatear_plantilla_wsp_segura(
    plantilla: str,
    nombre_apoderado: str,
    nombre_jugador: str,
    link_registro: str,
) -> str:
    """Reemplaza solo las variables conocidas sin fallar si hay llaves '{' sueltas."""
    reemplazos = {
        "{nombre_apoderado}": nombre_apoderado,
        "{nombre_jugador}": nombre_jugador,
        "{link_registro}": link_registro,
    }
    resultado = plantilla
    for marcador, valor in reemplazos.items():
        resultado = resultado.replace(marcador, valor)
    return resultado


def construir_link_wsp(telefono: str, token: str, nombre_apoderado: str,
                       nombre_jugador: str, app_url: str, plantilla_msj: Optional[str] = None) -> str:
    """Construye un enlace wa.me con mensaje pre-escrito en español (Chile)."""
    # Normalizar teléfono dejando solo dígitos y prefijo internacional de Chile (56)
    tel = _re.sub(r"\D", "", str(telefono or ""))
    if tel.startswith("56") and len(tel) >= 11:
        pass
    elif tel.startswith("9") and len(tel) == 9:
        tel = "56" + tel
    elif tel.startswith("0") and len(tel) >= 9:
        tel = "56" + tel.lstrip("0")
    elif tel:
        tel = "56" + tel

    link_registro = construir_link_invitacion(token, app_url)

    if plantilla_msj and plantilla_msj.strip():
        mensaje = _formatear_plantilla_wsp_segura(
            plantilla_msj,
            nombre_apoderado=nombre_apoderado,
            nombre_jugador=nombre_jugador,
            link_registro=link_registro,
        )
    else:
        mensaje = (
            f"Hola {nombre_apoderado} 👋, te invitamos al *Portal Academia La Serena*.\n\n"
            f"Desde aquí podrás ver los pagos y asistencia de *{nombre_jugador}*.\n\n"
            f"🔗 Accede aquí:\n{link_registro}\n\n"
            f"⏰ Este link vence en *7 días*.\n"
            f"_Si tienes problemas, contacta al administrador._"
        )
    encoded = _urllib_parse.quote(mensaje)
    return f"https://wa.me/{tel}?text={encoded}"


def validar_token_apoderado_detallado(token: str) -> dict:
    """Valida el token de invitación y retorna estado detallado + apoderado + jugadores activos.

    Retorna:
        {
            "estado": "valido" | "invalido" | "expirado" | "ya_registrado",
            "apoderado": dict | None,
            "jugadores": list[str],
        }
    """
    token_limpio = (token or "").strip()
    if not token_limpio or len(token_limpio) > 128:
        return {"estado": "invalido", "apoderado": None, "jugadores": []}

    try:
        admin = _get_admin_client()
        res = (
            admin.table("dim_apoderado")
            .select("*")
            .eq("token_registro", _hash_token(token_limpio))
            .limit(1)
            .execute()
        )
        if not res.data:
            return {"estado": "invalido", "apoderado": None, "jugadores": []}

        apoderado = res.data[0]
        if _apoderado_tiene_cuenta(admin, apoderado["id"], apoderado.get("usuario_id")):
            return {"estado": "ya_registrado", "apoderado": apoderado, "jugadores": []}

        expira = _parse_utc(apoderado.get("token_expira"))
        if expira and datetime.now(timezone.utc) > expira:
            return {"estado": "expirado", "apoderado": apoderado, "jugadores": []}

        res_jug = (
            admin.table("dim_jugador")
            .select("nombre")
            .eq("apoderado_id", apoderado["id"])
            .eq("estado", "Activo")
            .order("nombre")
            .execute()
        )
        jugadores = [j["nombre"] for j in (res_jug.data or []) if j.get("nombre")]
        return {"estado": "valido", "apoderado": apoderado, "jugadores": jugadores}
    except Exception as e:
        logger.error(f"Error al validar token de apoderado: {e}")
        return {"estado": "invalido", "apoderado": None, "jugadores": []}


def validar_token_apoderado(token: str) -> Optional[dict]:
    """Verifica que el token sea válido y no haya expirado. Retorna el dict del apoderado o None."""
    res = validar_token_apoderado_detallado(token)
    return res["apoderado"] if res["estado"] == "valido" else None


def crear_cuenta_apoderado(
    apoderado_id: str,
    email: str,
    password: str,
    nombre: str,
    token: Optional[str] = None,
) -> dict:
    """Crea la cuenta de apoderado en Supabase Auth y la vincula atómicamente con rollback.

    Usa admin_client porque el apoderado aún no está autenticado y RLS bloquea
    las actualizaciones anónimas en dim_usuario y dim_apoderado.
    Retorna {"ok": bool, "motivo": str, "mensaje": str}.
    """
    email_norm = (email or "").strip().lower()
    if not email_norm or not password:
        return {"ok": False, "motivo": "datos_incompletos", "mensaje": "Completa correo y contraseña."}

    admin_client = _get_admin_client()

    # 1. Revalidar token y verificar que el apoderado aún no tenga cuenta (evita doble envío)
    try:
        q = admin_client.table("dim_apoderado").select("id, usuario_id, token_registro, token_expira").eq("id", apoderado_id)
        if token is not None:
            q = q.eq("token_registro", _hash_token(token))
        res_chk = q.limit(1).execute()
        if not res_chk.data:
            return {
                "ok": False,
                "motivo": "token_invalido",
                "mensaje": "Este enlace ya fue utilizado o no es válido.",
            }
        apo_row = res_chk.data[0]
        if _apoderado_tiene_cuenta(admin_client, apoderado_id, apo_row.get("usuario_id")):
            return {
                "ok": False,
                "motivo": "ya_registrado",
                "mensaje": "Este apoderado ya tiene una cuenta activa. Inicia sesión directamente.",
            }
        expira = _parse_utc(apo_row.get("token_expira"))
        if expira and datetime.now(timezone.utc) > expira:
            return {
                "ok": False,
                "motivo": "expirado",
                "mensaje": "El enlace de invitación expiró. Solicita uno nuevo al administrador.",
            }
    except Exception as e:
        logger.error(f"Error revalidando apoderado antes de crear cuenta: {e}")
        return {
            "ok": False,
            "motivo": "error_interno",
            "mensaje": "No se pudo validar tu invitación en este momento. Intenta nuevamente.",
        }

    # 2. Crear usuario en Supabase Auth
    user_id: Optional[str] = None
    try:
        new_user = admin_client.auth.admin.create_user({
            "email": email_norm,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"nombre": nombre, "rol": "Apoderado"},
        })
        if not new_user or not new_user.user:
            return {
                "ok": False,
                "motivo": "error_auth",
                "mensaje": "No se pudo crear el usuario. Intenta nuevamente.",
            }
        user_id = str(new_user.user.id)
    except Exception as e:
        err_txt = str(e).lower()
        logger.warning(f"Error creando usuario Auth para apoderado {apoderado_id}: {e}")
        if "already" in err_txt or "exists" in err_txt or "duplicate" in err_txt or "registered" in err_txt:
            return {
                "ok": False,
                "motivo": "correo_duplicado",
                "mensaje": (
                    "Este correo electrónico ya está registrado en el sistema. "
                    "Si ya tienes cuenta u olvidaste tu clave, usa 'Recuperar contraseña' en el inicio de sesión."
                ),
            }
        return {
            "ok": False,
            "motivo": "error_auth",
            "mensaje": "No se pudo crear la cuenta. Verifica tu correo e intenta nuevamente.",
        }

    # 3. Vincular dim_usuario y dim_apoderado con admin_client (con rollback si algo falla)
    try:
        res_usr = admin_client.table("dim_usuario").update({
            "rol": "Apoderado",
            "nombre": nombre,
            "apoderado_id": apoderado_id,
            "permisos": ["Portal Apoderado"],
        }).eq("id", user_id).execute()

        if not res_usr.data:
            # Respaldo por si el trigger on_auth_user_created no insertó la fila
            res_usr = admin_client.table("dim_usuario").upsert({
                "id": user_id,
                "rol": "Apoderado",
                "nombre": nombre,
                "apoderado_id": apoderado_id,
                "permisos": ["Portal Apoderado"],
            }).execute()
            if not res_usr.data:
                raise RuntimeError("No se pudo registrar el perfil en dim_usuario.")

        res_apo = admin_client.table("dim_apoderado").update({
            "usuario_id": user_id,
            "correo": email_norm,
            "token_registro": None,
            "token_expira": None,
        }).eq("id", apoderado_id).execute()

        if not res_apo.data:
            raise RuntimeError("No se pudo vincular el apoderado en dim_apoderado.")

        obtener_apoderados_con_estado.clear()
        obtener_usuarios.clear()
        return {
            "ok": True,
            "motivo": "creada",
            "mensaje": "¡Cuenta creada exitosamente! Ya puedes iniciar sesión con tu correo y contraseña.",
        }
    except Exception as e:
        logger.error(f"Error vinculando cuenta de apoderado {apoderado_id}, ejecutando rollback: {e}")
        try:
            admin_client.auth.admin.delete_user(user_id)
        except Exception as e_rb:
            logger.error(f"Error en rollback delete_user({user_id}): {e_rb}")
        return {
            "ok": False,
            "motivo": "error_vinculacion",
            "mensaje": "Ocurrió un problema al activar tu cuenta. Por favor intenta nuevamente.",
        }


@user_cached(ttl=60)
def obtener_apoderados_con_estado() -> list:
    """Retorna todos los apoderados con su estado de cuenta y jugadores activos."""
    try:
        apoderados = _fetch_all(
            lambda: get_supabase().table("dim_apoderado").select(
                "id, nombre, telefono, correo, rut, token_registro, token_expira, usuario_id, "
                "dim_usuario(id), dim_jugador(nombre, estado)"
            ).order("nombre").order("id")
        )
        ahora = datetime.now(timezone.utc)
        for a in apoderados:
            tiene_usuario = bool(a.get("usuario_id")) or bool(a.get("dim_usuario"))
            if tiene_usuario:
                a["estado_cuenta"] = "activa"
            elif a.get("token_registro") and a.get("token_expira"):
                expira = _parse_utc(a.get("token_expira"))
                a["estado_cuenta"] = "pendiente" if (expira and ahora < expira) else "expirada"
            else:
                a["estado_cuenta"] = "sin_cuenta"

            jugs = a.get("dim_jugador") or []
            a["jugadores_activos"] = [
                j["nombre"] for j in jugs
                if j.get("nombre") and j.get("estado", "Activo") == "Activo"
            ]
        return apoderados
    except Exception as e:
        logger.error(f"Error al obtener apoderados con estado: {e}")
        return []


@user_cached(ttl=60)
def obtener_jugadores_de_apoderado(apoderado_id: str) -> list:
    """Retorna los jugadores vinculados a un apoderado con info de categoría."""
    try:
        res = get_supabase().table("dim_jugador").select(
            "id, nombre, rut, fecha_nacimiento, estado, dim_categoria(id, nombre, profesor_id)"
        ).eq("apoderado_id", apoderado_id).eq("estado", "Activo").execute()
        filas = res.data or []

        # RLS no deja al apoderado leer dim_usuario (nombre, teléfono y permisos
        # de los profesores). Solo se trae el NOMBRE del profesor de las
        # categorías de SUS hijos, con el cliente de servicio.
        prof_ids = sorted({
            (j.get("dim_categoria") or {}).get("profesor_id")
            for j in filas if (j.get("dim_categoria") or {}).get("profesor_id")
        })
        nombres_prof: dict = {}
        if prof_ids:
            try:
                rows = _get_admin_client().table("dim_usuario").select("id, nombre").in_("id", prof_ids).execute().data or []
                nombres_prof = {r["id"]: r.get("nombre") for r in rows}
            except Exception as e_prof:
                logger.warning(f"No se pudo obtener el nombre del profesor: {e_prof}")

        jugadores = []
        for j in filas:
            cat = j.pop("dim_categoria", None) or {}
            j["categoria_id"] = cat.get("id", "")
            j["categoria_nombre"] = cat.get("nombre", "Sin Categoría")
            j["profesor_nombre"] = nombres_prof.get(cat.get("profesor_id")) or "Sin Profesor"
            jugadores.append(j)
        return jugadores
    except Exception as e:
        logger.error(f"Error al obtener jugadores del apoderado: {e}")
        return []


@user_cached(ttl=60)
def obtener_asistencia_jugador_apoderado(jugador_id: str) -> list:
    """Retorna el historial de asistencia de un jugador para el portal del apoderado."""
    try:
        res = get_supabase().table("fact_asistencia").select(
            "estado, observacion, dim_tiempo(fecha)"
        ).eq("jugador_id", jugador_id).order("fk_tiempo", desc=True).limit(60).execute()
        resultado = []
        for row in (res.data or []):
            t = row.get("dim_tiempo") or {}
            resultado.append({
                "fecha": t.get("fecha", ""),
                "estado": row.get("estado", ""),
                "observacion": row.get("observacion") or "",
            })
        return resultado
    except Exception as e:
        logger.error(f"Error al obtener asistencia del jugador: {e}")
        return []


@user_cached(ttl=60)
def obtener_pagos_apoderado(apoderado_id: str) -> list:
    """Retorna el historial de pagos aprobados del apoderado (de fact_pagos)."""
    try:
        from backend.utils import MESES
        res = get_supabase().table("fact_pagos").select(
            "id, monto, metodo_pago, jugador_id, concepto_id, "
            "tpago:dim_tiempo!fact_pagos_fk_tiempo_pago_fkey(fecha), "
            "tperiodo:dim_tiempo!fact_pagos_fk_tiempo_periodo_fkey(mes, anio), "
            "dim_jugador(nombre)"
        ).eq("apoderado_id", apoderado_id).order("fk_tiempo_pago", desc=True).execute()

        pagos = []
        for p in (res.data or []):
            t_pago = p.get("tpago") or {}
            t_per = p.get("tperiodo") or {}
            jug = p.get("dim_jugador") or {}
            anio_per = t_per.get("anio", 0) if t_per else 0
            # Matrícula: el año del periodo es la TEMPORADA pagada. Un pago legado
            # (periodo 1900) cae al año en que se pagó.
            if int(p.get("concepto_id") or 1) == 2 and int(anio_per or 0) < 2000:
                try:
                    anio_per = int(str(t_pago.get("fecha", ""))[:4])
                except ValueError:
                    anio_per = 0
            pagos.append({
                "id": p["id"],
                "jugador_nombre": jug.get("nombre", ""),
                "jugador_id": p.get("jugador_id"),
                "fecha_pago": t_pago.get("fecha", ""),
                "mes_nombre": MESES[t_per.get("mes", 1) - 1] if t_per else "",
                "anio": anio_per,
                "monto": p.get("monto", 0),
                "metodo_pago": p.get("metodo_pago", ""),
                "concepto_id": p.get("concepto_id", 1),
            })
        return pagos
    except Exception as e:
        logger.error(f"Error al obtener pagos del apoderado: {e}")
        return []


@user_cached(ttl=60)
def obtener_comprobantes_apoderado(apoderado_id: str) -> list:
    """Retorna los comprobantes enviados por el apoderado."""
    try:
        res = get_supabase().table("fact_comprobantes_pendientes").select(
            "*, dim_jugador(nombre)"
        ).eq("apoderado_id", apoderado_id).order("creado_en", desc=True).execute()
        result = []
        for r in (res.data or []):
            jug = r.pop("dim_jugador", None) or {}
            r["jugador_nombre"] = jug.get("nombre", "")
            result.append(r)
        return result
    except Exception as e:
        logger.error(f"Error al obtener comprobantes del apoderado: {e}")
        return []


def subir_comprobante_imagen(archivo_bytes: bytes, nombre_archivo: str, apoderado_id: str) -> tuple[Optional[str], Optional[str]]:
    """Sube la imagen del comprobante a Supabase Storage y retorna la URL pública firmada y la ruta."""
    try:
        import mimetypes
        ext = nombre_archivo.rsplit(".", 1)[-1].lower() if "." in nombre_archivo else "jpg"
        path = f"{apoderado_id}/{uuid.uuid4()}.{ext}"
        content_type = mimetypes.guess_type(nombre_archivo)[0] or "image/jpeg"
        get_supabase().storage.from_("comprobantes").upload(
            path=path,
            file=archivo_bytes,
            file_options={"content-type": content_type}
        )
        # URL firmada válida por 1 año
        signed = get_supabase().storage.from_("comprobantes").create_signed_url(path, 31536000)
        return signed.get("signedURL") or signed.get("signed_url"), path
    except Exception as e:
        logger.error(f"Error al subir comprobante: {e}")
        return None, None


def guardar_comprobante_pendiente(datos: dict) -> bool:
    """Inserta o actualiza un comprobante pendiente.
    Si ya existe uno rechazado para el mismo apoderado/jugador/concepto/mes/año,
    lo reemplaza (y borra su imagen del Storage: no deben quedar huérfanas)."""
    try:
        # Usamos un cliente limpio (service_role) para saltar el RLS,
        # ya que el Apoderado no tiene permisos de DELETE en la política de base de datos.
        admin_client = _get_admin_client()

        # Rechazados anteriores del MISMO cobro (concepto incluido: una matrícula
        # rechazada no debe borrar el rechazo de una mensualidad del mismo mes).
        def _filtro_rechazados(q):
            return (
                q.eq("apoderado_id", datos["apoderado_id"])
                .eq("jugador_id", datos["jugador_id"])
                .eq("mes", datos["mes"])
                .eq("anio", datos["anio"])
                .eq("concepto_id", datos.get("concepto_id", 1))
                .eq("estado", "rechazado")
            )

        previos = _filtro_rechazados(
            admin_client.table("fact_comprobantes_pendientes").select("imagen_path")
        ).execute().data or []
        paths = [p["imagen_path"] for p in previos if p.get("imagen_path")]
        # No borrar la imagen recién subida si el apoderado reenvió la misma
        paths = [p for p in paths if p != datos.get("imagen_path")]
        if paths:
            try:
                admin_client.storage.from_("comprobantes").remove(paths)
            except Exception as e_img:
                logger.warning(f"No se pudieron borrar las imágenes de comprobantes rechazados: {e_img}")

        _filtro_rechazados(admin_client.table("fact_comprobantes_pendientes").delete()).execute()

        get_supabase().table("fact_comprobantes_pendientes").insert(datos).execute()
        return True
    except Exception as e:
        logger.error(f"Error al guardar comprobante: {e}")
        return False


@user_cached(ttl=30)
def obtener_comprobantes_pendientes_admin() -> list:
    """Para el admin: retorna todos los comprobantes en estado 'pendiente'."""
    try:
        res = get_supabase().table("fact_comprobantes_pendientes").select(
            "*, dim_apoderado(nombre, telefono), dim_jugador(nombre, rut)"
        ).eq("estado", "pendiente").order("creado_en").execute()
        result = []
        for r in (res.data or []):
            apo = r.pop("dim_apoderado", None) or {}
            jug = r.pop("dim_jugador", None) or {}
            r["apoderado_nombre"] = apo.get("nombre", "")
            r["apoderado_telefono"] = apo.get("telefono", "")
            r["jugador_nombre"] = jug.get("nombre", "")
            r["jugador_rut"] = jug.get("rut", "")
            result.append(r)
        return result
    except Exception as e:
        logger.error(f"Error al obtener comprobantes pendientes: {e}")
        return []


def _normalizar_num_operacion(num_operacion) -> str:
    """Sin espacios y en minúsculas. Debe coincidir con el índice único
    uq_comprobante_num_operacion_aprobado (migración 20261221_05)."""
    return _re.sub(r"\s", "", str(num_operacion or "")).lower()


def mapa_num_operacion_aprobados() -> dict:
    """{num_operacion normalizado: comprobante aprobado} para detectar
    transferencias ya usadas. Una sola consulta para toda la bandeja."""
    mapa: dict = {}
    try:
        aprobados = _fetch_all(
            lambda: _get_admin_client()
            .table("fact_comprobantes_pendientes")
            .select("id, num_operacion, mes, anio, concepto_id, dim_jugador(nombre)")
            .eq("estado", "aprobado")
            .not_.is_("num_operacion", "null")
            .order("id")
        )
        for c in aprobados:
            clave = _normalizar_num_operacion(c.get("num_operacion"))
            if clave and clave not in mapa:
                jug = c.pop("dim_jugador", None) or {}
                c["jugador_nombre"] = jug.get("nombre", "")
                mapa[clave] = c
    except Exception as e:
        logger.warning(f"No se pudo cargar los números de operación aprobados: {e}")
    return mapa


def buscar_num_operacion_aprobado(
    num_operacion, excluir_id: Optional[str] = None, mapa: Optional[dict] = None
) -> Optional[dict]:
    """Devuelve otro comprobante YA APROBADO con el mismo número de operación,
    o None. Sirve para no aceptar dos veces la misma transferencia."""
    clave = _normalizar_num_operacion(num_operacion)
    if not clave:
        return None
    if mapa is None:
        mapa = mapa_num_operacion_aprobados()
    previo = mapa.get(clave)
    if previo and previo.get("id") != excluir_id:
        return previo
    return None


def _marcar_comprobante(comprobante_id: str, cambios: dict, solo_si_pendiente: bool = True) -> bool:
    """UPDATE condicional del comprobante. True si afectó exactamente una fila.

    Con solo_si_pendiente=True actúa como "reclamo" atómico: si dos clics o
    dos administradores llegan a la vez, solo uno encuentra estado='pendiente'.
    """
    q = _get_admin_client().table("fact_comprobantes_pendientes").update(cambios).eq("id", comprobante_id)
    if solo_si_pendiente:
        q = q.eq("estado", "pendiente")
    res = q.execute()
    return bool(res.data) and len(res.data) == 1


def aprobar_comprobante(comprobante_id: str, datos_pago: dict) -> bool:
    """Aprueba un comprobante y registra el pago, sin permitir dobles aprobaciones.

    1. Bloquea si otro comprobante aprobado usa el mismo número de operación.
    2. "Reclama" el comprobante con un UPDATE condicional (solo si sigue
       pendiente). Si no afecta ninguna fila, otro proceso ya lo resolvió.
    3. Registra el pago. Si falla, devuelve el comprobante a 'pendiente'.
    """
    user_id = st.session_state.user.get("id")
    try:
        actual = (
            _get_admin_client()
            .table("fact_comprobantes_pendientes")
            .select("id, estado, num_operacion")
            .eq("id", comprobante_id)
            .limit(1)
            .execute()
            .data
        ) or []
        if not actual:
            st.error("El comprobante ya no existe.", icon=":material/error:")
            obtener_comprobantes_pendientes_admin.clear()
            return False
        if actual[0].get("estado") != "pendiente":
            st.warning(
                f"Este comprobante ya fue {actual[0].get('estado')} por otro administrador. "
                "No se registró ningún pago nuevo.",
                icon=":material/info:",
            )
            obtener_comprobantes_pendientes_admin.clear()
            return False

        dup = buscar_num_operacion_aprobado(actual[0].get("num_operacion"), excluir_id=comprobante_id)
        if dup:
            st.error(
                f"El número de operación **{actual[0].get('num_operacion')}** ya se aprobó en otro "
                f"comprobante ({dup.get('jugador_nombre') or 'otro jugador'}, "
                f"{dup.get('mes')}/{dup.get('anio')}). Revisa si es la misma transferencia "
                "antes de aprobar; si es un error del apoderado, recházalo.",
                icon=":material/content_copy:",
            )
            return False

        # Reclamo atómico
        try:
            reclamado = _marcar_comprobante(comprobante_id, {
                "estado": "aprobado",
                "revisado_por": user_id,
                "revisado_en": datetime.now(timezone.utc).isoformat(),
            })
        except Exception as e_claim:
            if "uq_comprobante_num_operacion_aprobado" in str(e_claim) or "duplicate key" in str(e_claim).lower():
                st.error(
                    "Ese número de operación acaba de ser aprobado en otro comprobante. "
                    "No se registró el pago.",
                    icon=":material/content_copy:",
                )
                return False
            raise
        if not reclamado:
            st.warning(
                "Este comprobante ya fue procesado (posible doble clic u otro administrador). "
                "No se registró ningún pago nuevo.",
                icon=":material/info:",
            )
            obtener_comprobantes_pendientes_admin.clear()
            return False

        # Registrar el pago; si falla, liberar el comprobante
        if not guardar_pago(datos_pago):
            try:
                _marcar_comprobante(comprobante_id, {
                    "estado": "pendiente",
                    "revisado_por": None,
                    "revisado_en": None,
                }, solo_si_pendiente=False)
            except Exception as e_rb:
                logger.error(f"No se pudo revertir el comprobante {comprobante_id} a pendiente: {e_rb}")
            return False

        obtener_comprobantes_pendientes_admin.clear()
        obtener_comprobantes_apoderado.clear()   # el portal ve el cambio al instante
        obtener_pagos.clear()
        from backend.cobros import limpiar_cache_cobros
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al aprobar comprobante {comprobante_id}: {e}")
        st.error("No se pudo aprobar el comprobante. Intenta de nuevo.")
        return False


def rechazar_comprobante(comprobante_id: str, motivo: str) -> bool:
    """Rechaza un comprobante, solo si sigue pendiente."""
    try:
        user_id = st.session_state.user.get("id")
        ok = _marcar_comprobante(comprobante_id, {
            "estado": "rechazado",
            "motivo_rechazo": motivo,
            "revisado_por": user_id,
            "revisado_en": datetime.now(timezone.utc).isoformat(),
        })
        obtener_comprobantes_pendientes_admin.clear()
        obtener_comprobantes_apoderado.clear()
        if not ok:
            st.warning(
                "Este comprobante ya había sido procesado; no se modificó.",
                icon=":material/info:",
            )
            return False
        return True
    except Exception as e:
        logger.error(f"Error al rechazar comprobante {comprobante_id}: {e}")
        st.error("No se pudo rechazar el comprobante. Intenta de nuevo.")
        return False


def purgar_comprobantes_antiguos(meses: int) -> int:
    """Borra físicamente las imágenes de comprobantes antiguos aprobados/rechazados para cumplimiento legal (ARCOP)."""
    try:
        from datetime import datetime, timedelta
        fecha_limite = datetime.utcnow() - timedelta(days=30 * meses)
        fecha_str = fecha_limite.isoformat()
        
        admin_client = _get_admin_client()
        # Se usa imagen_path (ruta interna en Storage): imagen_url es una URL firmada
        # con sufijo ?token=..., por lo que no sirve para derivar la ruta del archivo.
        res = admin_client.table("fact_comprobantes_pendientes")\
            .select("id, imagen_path")\
            .in_("estado", ["aprobado", "rechazado"])\
            .lt("creado_en", fecha_str)\
            .not_.is_("imagen_path", "null")\
            .execute()
            
        comprobantes = [c for c in (res.data or []) if c.get("imagen_path")]
        if not comprobantes:
            return 0
            
        paths_a_borrar = [c["imagen_path"] for c in comprobantes]
        ids_a_actualizar = [c["id"] for c in comprobantes]
        
        admin_client.storage.from_("comprobantes").remove(paths_a_borrar)
        
        for c_id in ids_a_actualizar:
            admin_client.table("fact_comprobantes_pendientes").update({
                "imagen_url": None,
                "imagen_path": None
            }).eq("id", c_id).execute()
                
        return len(paths_a_borrar)
    except Exception as e:
        logger.error(f"Error al purgar comprobantes: {e}")
        return 0


# =============================================================================
# CONFIGURACION SMTP (correos automaticos) - archivo cifrado en Storage privado, sin tablas
# La contraseña se cifra con Fernet; la clave se deriva de SUPABASE_SERVICE_KEY,
# asi que un volcado de la BD por si solo no revela la contraseña.
# =============================================================================

def _fernet():
    import base64, hashlib
    from cryptography.fernet import Fernet
    clave = base64.urlsafe_b64encode(hashlib.sha256(("smtp:" + SUPABASE_SERVICE_KEY).encode()).digest())
    return Fernet(clave)


_SMTP_BUCKET = "config-privada"
_SMTP_ARCHIVO = "smtp.json"


def _bucket_config():
    """Bucket privado de Storage (sin tablas). Se crea solo la primera vez."""
    admin = _get_admin_client()
    try:
        admin.storage.get_bucket(_SMTP_BUCKET)
    except Exception:
        admin.storage.create_bucket(_SMTP_BUCKET, options={"public": False})
    return admin.storage.from_(_SMTP_BUCKET)


def obtener_config_smtp_db() -> Optional[dict]:
    """Config SMTP guardada en Storage (password descifrada) o None si no existe."""
    try:
        import json
        raw = _get_admin_client().storage.from_(_SMTP_BUCKET).download(_SMTP_ARCHIVO)
        cfg = json.loads(raw.decode("utf-8"))
        cfg["password"] = _fernet().decrypt(cfg.pop("password_cifrada").encode()).decode()
        return cfg
    except Exception as e:
        logger.info(f"Sin config SMTP en Storage: {e}")
        return None


_PLANTILLA_WSP_ARCHIVO = "plantilla_wsp.json"


def obtener_plantilla_wsp_db() -> Optional[str]:
    """Lee la plantilla personalizada de invitación WhatsApp desde Storage privado."""
    try:
        import json
        raw = _get_admin_client().storage.from_(_SMTP_BUCKET).download(_PLANTILLA_WSP_ARCHIVO)
        data = json.loads(raw.decode("utf-8"))
        msg = data.get("mensaje")
        return msg if isinstance(msg, str) and msg.strip() else None
    except Exception:
        return None


def guardar_plantilla_wsp_db(mensaje: str) -> Optional[str]:
    """Guarda la plantilla de invitación WhatsApp en Storage privado. Retorna None si OK."""
    try:
        import json
        _bucket_config().upload(
            _PLANTILLA_WSP_ARCHIVO,
            json.dumps({"mensaje": mensaje}, ensure_ascii=False).encode("utf-8"),
            file_options={"content-type": "application/json", "upsert": "true"},
        )
        return None
    except Exception as e:
        logger.error(f"Error al guardar plantilla WhatsApp: {e}")
        return str(e)


def guardar_config_smtp_db(cfg: dict) -> Optional[str]:
    """Guarda la config en Storage. Retorna None si OK, o el mensaje de error."""
    try:
        import json
        datos = {k: v for k, v in cfg.items() if k not in ("password", "origen")}
        datos["password_cifrada"] = _fernet().encrypt(cfg["password"].encode()).decode()
        _bucket_config().upload(
            _SMTP_ARCHIVO,
            json.dumps(datos, ensure_ascii=False).encode("utf-8"),
            file_options={"content-type": "application/json", "upsert": "true"},
        )
        return None
    except Exception as e:
        logger.error(f"Error al guardar config SMTP: {e}")
        return str(e)
