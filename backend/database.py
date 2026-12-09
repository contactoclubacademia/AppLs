from datetime import date, datetime
from typing import Optional
import logging
import uuid

import streamlit as st
from supabase import create_client, Client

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
# UTILIDADES MODELO COPO DE NIEVE (SNOWFLAKE)
# =============================================================================

def _fecha_to_fk_tiempo(fecha) -> int:
    """Convierte una fecha a la clave subrogada INT de dim_tiempo (YYYYMMDD)."""
    if isinstance(fecha, (date, datetime)):
        return int(fecha.strftime("%Y%m%d"))
    return int(str(fecha).replace("-", "").split("T")[0].split(" ")[0])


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

        # 3. Todo jugador nuevo nace debiendo la matricula
        if res_jug.data:
            from backend.cobros import asegurar_cargo_matricula
            asegurar_cargo_matricula(res_jug.data[0]["id"])
        return True
    except Exception as e:
        logger.error(f"Error al guardar jugador: {e}")
        st.error("No se pudo guardar el jugador. Verifica los datos e intenta de nuevo.")
        return False

def actualizar_jugador(id: str, datos_completos: dict) -> bool:
    try:
        apoderado_keys = ["apoderado_rut", "apoderado_nombre", "apoderado_telefono", "apoderado_correo", "telefono_emergencia"]
        apoderado_data = {}
        for k in apoderado_keys:
            if k in datos_completos:
                apoderado_data[k] = datos_completos.pop(k)
        
        if "apoderado_rut" in apoderado_data and apoderado_data["apoderado_rut"]:
            apoderado_upd = {
                "rut": apoderado_data["apoderado_rut"],
                "nombre": apoderado_data.get("apoderado_nombre", ""),
                "telefono": apoderado_data.get("apoderado_telefono", ""),
                "correo": apoderado_data.get("apoderado_correo", ""),
                "telefono_emergencia": apoderado_data.get("telefono_emergencia", "")
            }
            res_apo = get_supabase().table("dim_apoderado").upsert(apoderado_upd, on_conflict="rut").execute()
            if res_apo.data:
                datos_completos["apoderado_id"] = res_apo.data[0]["id"]

        # Un jugador inactivo no pertenece a ninguna categoria: al marcarlo
        # Inactivo se desvincula siempre, por cualquier via que llegue aqui.
        if datos_completos.get("estado") == "Inactivo":
            datos_completos["categoria_id"] = None

        res = get_supabase().table("dim_jugador").update(datos_completos).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo actualizar (0 filas afectadas).", icon=":material/error:")
            return False
        return True
    except Exception as e:
        logger.error(f"Error al actualizar jugador: {e}")
        st.error("No se pudo actualizar el jugador. Intenta de nuevo.")
        return False

def eliminar_jugador(id: str) -> bool:
    try:
        res = get_supabase().table("dim_jugador").update({
            "estado": "Inactivo",
            "categoria_id": None
        }).eq("id", id).execute()
        if not res.data:
            st.error("No se pudo dar de baja al jugador.", icon=":material/error:")
            return False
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
        return True
    except Exception as e:
        logger.error(f"Error al activar jugador: {e}")
        st.error("No se pudo activar al jugador. Intenta de nuevo.")
        return False

@user_cached(ttl=60)
def obtener_jugadores(categoria_id: Optional[str] = None) -> list:
    try:
        query = get_supabase().table("dim_jugador").select("*, dim_categoria(nombre), dim_apoderado(*)")
        if categoria_id:
            query = query.eq("categoria_id", categoria_id)
        res = query.execute()
        
        jugadores_procesados = []
        if res.data:
            for j in res.data:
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

def eliminar_categoria(id: str) -> bool:
    try:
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
        query = get_supabase().table("fact_asistencia").select("*, dim_jugador(nombre, rut, dim_categoria(nombre)), dim_tiempo(fecha)")
        
        if anio and mes:
            # Filtrar directamente por rango de fk_tiempo (YYYYMMDD)
            # Esto es más eficiente que filtrar por atributos embebidos de dim_tiempo
            import calendar
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fk_inicio = int(f"{anio}{mes:02d}01")
            fk_fin = int(f"{anio}{mes:02d}{ultimo_dia:02d}")
            query = query.gte("fk_tiempo", fk_inicio).lte("fk_tiempo", fk_fin)
            
        res = query.execute()
        asistencias = []
        if res.data:
            for row in res.data:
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
        query = get_supabase().table("fact_asistencia_profesores").select(
            "*, dim_usuario(nombre, telefono), dim_tiempo(fecha)"
        )

        if anio and mes:
            import calendar
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fk_inicio = int(f"{anio}{mes:02d}01")
            fk_fin = int(f"{anio}{mes:02d}{ultimo_dia:02d}")
            query = query.gte("fk_tiempo", fk_inicio).lte("fk_tiempo", fk_fin)

        res = query.execute()
        asistencias = []
        if res.data:
            for row in res.data:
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
    Para la matricula, que es un cobro unico sin mes, se usa el miembro
    "No aplica" de dim_tiempo y se asegura que el cargo exista en fact_cargos.
    """
    try:
        from backend.utils import MESES
        from backend.cobros import (
            CONCEPTO_MATRICULA,
            PERIODO_NO_APLICA,
            asegurar_cargo_matricula,
            limpiar_cache_cobros,
        )
        pago_data = pago_data.copy()

        fecha_str = pago_data.pop("fecha_pago")
        pago_data["fk_tiempo_pago"] = _fecha_to_fk_tiempo(fecha_str)

        concepto_id = int(pago_data.get("concepto_id", 1))
        pago_data["concepto_id"] = concepto_id

        mes = pago_data.pop("mes_correspondiente", None)
        anio = pago_data.pop("anio_correspondiente", None)
        if concepto_id == CONCEPTO_MATRICULA:
            pago_data["fk_tiempo_periodo"] = PERIODO_NO_APLICA
            if pago_data.get("jugador_id"):
                asegurar_cargo_matricula(pago_data["jugador_id"])
        else:
            idx_mes = MESES.index(mes) + 1
            pago_data["fk_tiempo_periodo"] = int(f"{anio}{idx_mes:02d}01")

        _asegurar_fk_tiempo(pago_data["fk_tiempo_pago"])
        _asegurar_fk_tiempo(pago_data["fk_tiempo_periodo"])

        get_supabase().table("fact_pagos").insert(pago_data).execute()

        obtener_pagos.clear()
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al guardar pago: {e}")
        st.error("No se pudo registrar el pago. Verifica los datos e intenta de nuevo.")
        return False

def actualizar_pago(id: str, datos: dict) -> bool:
    try:
        from backend.utils import MESES
        from backend.cobros import CONCEPTO_MATRICULA, PERIODO_NO_APLICA, limpiar_cache_cobros

        datos = datos.copy()
        # Verificar concepto real del pago para nunca corromper fk_tiempo_periodo de una matrícula
        concepto_id = datos.get("concepto_id")
        if concepto_id is None:
            res_orig = get_supabase().table("fact_pagos").select("concepto_id").eq("id", id).limit(1).execute()
            if res_orig.data:
                concepto_id = int(res_orig.data[0].get("concepto_id") or 1)
        es_matricula = int(concepto_id or 1) == CONCEPTO_MATRICULA

        if "fecha_pago" in datos:
            datos["fk_tiempo_pago"] = _fecha_to_fk_tiempo(datos.pop("fecha_pago"))
            _asegurar_fk_tiempo(datos["fk_tiempo_pago"])

        if es_matricula:
            datos.pop("mes_correspondiente", None)
            datos.pop("anio_correspondiente", None)
            datos["fk_tiempo_periodo"] = PERIODO_NO_APLICA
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

        query = get_supabase().table("fact_pagos").select(
            "*, dim_jugador(nombre, rut, dim_categoria(nombre)), "
            "tpago:dim_tiempo!fact_pagos_fk_tiempo_pago_fkey(fecha), "
            "tperiodo:dim_tiempo!fact_pagos_fk_tiempo_periodo_fkey(mes, anio)"
        )

        if concepto_id is not None:
            query = query.eq("concepto_id", int(concepto_id))

        res = query.order("fk_tiempo_pago", desc=True).execute()

        idx_mes_filtro = (MESES.index(mes) + 1) if (mes and mes in MESES) else None
        anio_filtro = int(anio) if anio else None

        pagos_procesados = []
        if res.data:
            for p in res.data:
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


# =============================================================================
# AUTENTICACIÓN SUPABASE (OAuth / Email)
# =============================================================================


def autenticar_usuario(email: str, password: str) -> Optional[dict]:
    """Inicia sesión usando Supabase Auth y recupera los datos de dim_usuario.
    
    Retorna un dict con los datos del usuario si las credenciales son correctas,
    o None si falla. NO muestra mensajes de error en UI — eso le corresponde al
    llamador (pages/login.py).
    """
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
        # Credenciales incorrectas o error de red — log sin mostrar UI
        logger.warning(f"Intento de autenticación fallido para {email}: {type(e).__name__}")
    return None


def _get_admin_client() -> Client:
    """Retorna un cliente limpio con el Service Role Key, sin sesión de usuario para tareas administrativas."""
    if not SUPABASE_SERVICE_KEY:
        st.error("Error crítico: SUPABASE_SERVICE_KEY no configurada. Las tareas de administración fallarán.")
    return create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

@user_cached(ttl=60)
def obtener_usuarios() -> list:
    try:
        # Esto requiere permisos de Administrador vía RLS
        response = get_supabase().table("dim_usuario").select("id, nombre, telefono, rol, permisos").order("nombre").execute()
        usuarios = response.data if response.data else []
        
        # Obtener los correos desde auth.users (requiere admin_client)
        try:
            admin = _get_admin_client()
            auth_users = admin.auth.admin.list_users()
            email_map = {u.id: u.email for u in auth_users}
            for u in usuarios:
                u["correo"] = email_map.get(u["id"], "Sin correo")
        except Exception as e_auth:
            logger.warning(f"No se pudieron cargar los correos: {e_auth}")
            for u in usuarios:
                u["correo"] = "Desconocido"
                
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

def eliminar_usuario(user_id: str) -> bool:
    try:
        admin = _get_admin_client()
        # Liberar referencias que bloquean el borrado (FK sin ON DELETE CASCADE):
        # categorias asignadas, asistencias tomadas y auditoria de ediciones.
        admin.table("dim_categoria").update({"profesor_id": None}).eq("profesor_id", user_id).execute()
        admin.table("fact_asistencia").update({"profesor_id": None}).eq("profesor_id", user_id).execute()
        admin.table("fact_asistencia").update({"actualizado_por": None}).eq("actualizado_por", user_id).execute()
        admin.table("fact_pagos").update({"actualizado_por": None}).eq("actualizado_por", user_id).execute()

        # Al eliminar de auth.users, el ON DELETE CASCADE elimina de dim_usuario
        admin.auth.admin.delete_user(user_id)
        return True
    except Exception as e:
        logger.error(f"Error al eliminar usuario: {e}")
        st.error(f"No se pudo eliminar el usuario: {e}")
        return False


def destruir_datos_apoderado(apoderado_id: str) -> bool:
    """Aplica el Derecho al Olvido (Anonimización destructiva) para un apoderado."""
    try:
        admin = _get_admin_client()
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
        import uuid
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

        return True
    except Exception as e:
        logger.error(f"Error al destruir datos de apoderado: {e}")
        return False

def destruir_datos_jugador(jugador_id: str) -> bool:
    """Aplica el Derecho al Olvido (Anonimización destructiva) para un jugador."""
    try:
        admin = _get_admin_client()
        
        # Eliminar comprobantes pendientes asociados a este jugador
        res_comp = admin.table("fact_comprobantes_pendientes").select("imagen_path").eq("jugador_id", jugador_id).execute()
        paths_to_delete = [c["imagen_path"] for c in (res_comp.data or []) if c.get("imagen_path")]
        if paths_to_delete:
            try:
                admin.storage.from_("comprobantes").remove(paths_to_delete)
            except Exception as e:
                pass
        admin.table("fact_comprobantes_pendientes").delete().eq("jugador_id", jugador_id).execute()

        import uuid
        fake_rut = f"BORRADO-{uuid.uuid4().hex[:8]}"
        admin.table("dim_jugador").update({
            "nombre": "Jugador Eliminado",
            "rut": fake_rut,
            "fecha_nacimiento": None,
            "estado": "Inactivo"
        }).eq("id", jugador_id).execute()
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
            "token_registro": token,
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
            .eq("token_registro", token_limpio)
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
            q = q.eq("token_registro", token.strip())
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
        res = get_supabase().table("dim_apoderado").select(
            "id, nombre, telefono, correo, rut, token_registro, token_expira, usuario_id, "
            "dim_usuario(id), dim_jugador(nombre, estado)"
        ).order("nombre").execute()
        apoderados = res.data or []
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
            "id, nombre, rut, fecha_nacimiento, estado, dim_categoria(id, nombre, dim_usuario(nombre))"
        ).eq("apoderado_id", apoderado_id).eq("estado", "Activo").execute()
        jugadores = []
        for j in (res.data or []):
            cat = j.pop("dim_categoria", None) or {}
            prof = cat.pop("dim_usuario", None) or {}
            j["categoria_id"] = cat.get("id", "")
            j["categoria_nombre"] = cat.get("nombre", "Sin Categoría")
            j["profesor_nombre"] = prof.get("nombre", "Sin Profesor")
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
            "estado, dim_tiempo(fecha)"
        ).eq("jugador_id", jugador_id).order("fk_tiempo", desc=True).limit(60).execute()
        resultado = []
        for row in (res.data or []):
            t = row.get("dim_tiempo") or {}
            resultado.append({
                "fecha": t.get("fecha", ""),
                "estado": row.get("estado", "")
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
            pagos.append({
                "id": p["id"],
                "jugador_nombre": jug.get("nombre", ""),
                "jugador_id": p.get("jugador_id"),
                "fecha_pago": t_pago.get("fecha", ""),
                "mes_nombre": MESES[t_per.get("mes", 1) - 1] if t_per else "",
                "anio": t_per.get("anio", 0),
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
    Si ya existe uno rechazado para el mismo apoderado/jugador/mes/año, lo reemplaza."""
    try:
        # Usamos un cliente limpio (service_role) para saltar el RLS,
        # ya que el Apoderado no tiene permisos de DELETE en la política de base de datos.
        admin_client = _get_admin_client()

        # Eliminar rechazados anteriores para permitir re-envío
        admin_client.table("fact_comprobantes_pendientes").delete()\
            .eq("apoderado_id", datos["apoderado_id"])\
            .eq("jugador_id", datos["jugador_id"])\
            .eq("mes", datos["mes"])\
            .eq("anio", datos["anio"])\
            .eq("estado", "rechazado").execute()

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


def aprobar_comprobante(comprobante_id: str, datos_pago: dict) -> bool:
    """Aprueba un comprobante: crea el pago en fact_pagos y actualiza el estado."""
    try:
        # 1. Guardar el pago real
        ok = guardar_pago(datos_pago)
        if not ok:
            return False
        # 2. Marcar el comprobante como aprobado
        user_id = st.session_state.user.get("id")
        res = get_supabase().table("fact_comprobantes_pendientes").update({
            "estado": "aprobado",
            "revisado_por": user_id,
            "revisado_en": datetime.utcnow().isoformat()
        }).eq("id", comprobante_id).execute()
        if not res.data:
            _get_admin_client().table("fact_comprobantes_pendientes").update({
                "estado": "aprobado",
                "revisado_por": user_id,
                "revisado_en": datetime.utcnow().isoformat()
            }).eq("id", comprobante_id).execute()
        # Limpiar caché
        obtener_comprobantes_pendientes_admin.clear()
        obtener_pagos.clear()
        from backend.cobros import limpiar_cache_cobros
        limpiar_cache_cobros()
        return True
    except Exception as e:
        logger.error(f"Error al aprobar comprobante: {e}")
        st.error("No se pudo aprobar el comprobante. Intenta de nuevo.")
        return False


def rechazar_comprobante(comprobante_id: str, motivo: str) -> bool:
    """Rechaza un comprobante de pago."""
    try:
        user_id = st.session_state.user.get("id")
        res = get_supabase().table("fact_comprobantes_pendientes").update({
            "estado": "rechazado",
            "motivo_rechazo": motivo,
            "revisado_por": user_id,
            "revisado_en": datetime.utcnow().isoformat()
        }).eq("id", comprobante_id).execute()
        if not res.data:
            _get_admin_client().table("fact_comprobantes_pendientes").update({
                "estado": "rechazado",
                "motivo_rechazo": motivo,
                "revisado_por": user_id,
                "revisado_en": datetime.utcnow().isoformat()
            }).eq("id", comprobante_id).execute()
        obtener_comprobantes_pendientes_admin.clear()
        return True
    except Exception as e:
        logger.error(f"Error al rechazar comprobante: {e}")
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
