"""
=============================================================================
 PRE-INSCRIPCION PUBLICA DE APODERADOS Y JUGADORES (CON APROBACION ADMIN)
=============================================================================
Gestiona el ciclo completo de auto-registro:
  1. Un apoderado nuevo (o existente agregando un hermano) completa el
     cuestionario público (?inscripcion=1) con sus datos y los de 1 o más hijos.
  2. La solicitud queda en `solicitudes_inscripcion` con estado 'Pendiente'
     (sin tocar `dim_apoderado`, `dim_jugador` ni `auth.users`).
  3. El Administrador revisa la solicitud en Administración, asigna la
     categoría definitiva a cada hijo y aprueba o rechaza.
  4. Al aprobar: se crea/actualiza `dim_apoderado`, se insertan los hijos en
     `dim_jugador` (con su cargo de matrícula), se genera un link único de
     activación (si aún no tiene cuenta) y se envía automáticamente por SMTP.
=============================================================================
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone
from backend.utils import hoy_chile
from html import escape as html_escape
from typing import Optional

import streamlit as st

from backend.cobros import asegurar_cargo_matricula, asegurar_cargo_mensualidad
from backend.database import (
    _apoderado_tiene_cuenta,
    _bucket_config,
    _cobros_por_reactivacion,
    _get_admin_client,
    construir_link_invitacion,
    construir_link_wsp,
    generar_token_registro,
    get_supabase,
    obtener_apoderados_con_estado,
    obtener_jugadores,
    obtener_plantilla_wsp_db,
)
from backend.email_utils import enviar_correo, obtener_config_smtp
from backend.utils import (
    correo_valido,
    formatear_celular_chileno,
    validar_celular_chileno,
    validar_nombre_completo,
    validar_rut,
)

logger = logging.getLogger(__name__)

_CONFIG_INSC_ARCHIVO = "config_inscripcion.json"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_HIJOS_POR_SOLICITUD = 6


def _limpiar_espacios(texto: str) -> str:
    return " ".join(str(texto or "").split())


def normalizar_telefono(telefono: str) -> str:
    """Normaliza teléfonos chilenos (ej: '9 1234-5678' -> '+56 9 1234 5678')."""
    digitos = re.sub(r"\D", "", str(telefono or ""))
    if not digitos:
        return ""
    if digitos.startswith("56") and len(digitos) == 11:
        num = digitos[2:]
    elif digitos.startswith("9") and len(digitos) == 9:
        num = digitos
    elif digitos.startswith("0") and len(digitos) == 10:
        num = digitos[1:]
    else:
        return _limpiar_espacios(telefono)
    return f"+56 {num[0]} {num[1:5]} {num[5:]}"


def normalizar_rut(rut: str) -> str:
    """Limpia puntos y espacios, normaliza a formato 12345678-K."""
    limpio = re.sub(r"[\.\s]+", "", str(rut or "")).upper()
    if "-" not in limpio and len(limpio) >= 8:
        limpio = f"{limpio[:-1]}-{limpio[-1]}"
    return limpio


@st.cache_data(ttl=20, show_spinner=False)
def inscripciones_habilitadas() -> bool:
    """Verifica si la tabla `solicitudes_inscripcion` ya fue creada en Supabase."""
    try:
        _get_admin_client().table("solicitudes_inscripcion").select("id").limit(1).execute()
        return True
    except Exception:
        return False


def obtener_config_inscripcion() -> dict:
    """Lee si las inscripciones públicas están abiertas desde Storage privado."""
    default = {
        "abiertas": True,
        "mensaje_pausa": (
            "Las inscripciones en línea se encuentran pausadas temporalmente. "
            "Contáctanos por WhatsApp o redes sociales para consultar nuevos cupos."
        ),
    }
    try:
        raw = _bucket_config().download(_CONFIG_INSC_ARCHIVO)
        data = json.loads(raw.decode("utf-8"))
        return {
            "abiertas": bool(data.get("abiertas", True)),
            "mensaje_pausa": str(data.get("mensaje_pausa") or default["mensaje_pausa"]),
        }
    except Exception:
        return default


def guardar_config_inscripcion(abiertas: bool, mensaje_pausa: str = "") -> Optional[str]:
    """Guarda el estado abierto/pausado de inscripciones públicas. Retorna None si OK."""
    try:
        datos = {
            "abiertas": bool(abiertas),
            "mensaje_pausa": (mensaje_pausa or "").strip()
            or "Las inscripciones en línea se encuentran pausadas temporalmente.",
        }
        _bucket_config().upload(
            _CONFIG_INSC_ARCHIVO,
            json.dumps(datos, ensure_ascii=False).encode("utf-8"),
            file_options={"content-type": "application/json", "upsert": "true"},
        )
        return None
    except Exception as e:
        logger.error(f"Error guardando config de inscripciones: {e}")
        return str(e)


def crear_solicitud_inscripcion(datos: dict) -> dict:
    """Valida y guarda una pre-inscripción pública en `solicitudes_inscripcion`."""
    if not inscripciones_habilitadas():
        return {
            "ok": False,
            "motivo": "no_habilitado",
            "mensaje": "El formulario de inscripción aún no está habilitado. Contacta a la administración.",
        }

    cfg = obtener_config_inscripcion()
    if not cfg.get("abiertas", True):
        return {
            "ok": False,
            "motivo": "pausadas",
            "mensaje": cfg["mensaje_pausa"],
        }

    apo_rut = normalizar_rut(datos.get("apoderado_rut", ""))
    apo_nombre = _limpiar_espacios(datos.get("apoderado_nombre") or "")
    apo_correo = (datos.get("apoderado_correo") or "").strip().lower()
    apo_tel_raw = datos.get("apoderado_telefono") or ""
    tel_emerg_raw = datos.get("telefono_emergencia") or ""
    comentarios = _limpiar_espacios(datos.get("comentarios") or "")
    privacidad = bool(datos.get("privacidad_aceptada"))
    jugadores_raw = datos.get("jugadores") or []

    # 1. Validaciones de apoderado
    if not validar_rut(apo_rut):
        return {"ok": False, "motivo": "rut_apoderado", "mensaje": "El RUT del apoderado no es válido (ej: 12345678-9)."}
    err_nom_apo = validar_nombre_completo(apo_nombre, "El nombre del apoderado")
    if err_nom_apo:
        return {"ok": False, "motivo": "nombre_apoderado", "mensaje": err_nom_apo}
    if not correo_valido(apo_correo):
        return {"ok": False, "motivo": "correo", "mensaje": "Ingresa un correo electrónico válido (ej: nombre@dominio.cl)."}
    err_tel = validar_celular_chileno(apo_tel_raw, "El teléfono de contacto")
    if err_tel:
        return {"ok": False, "motivo": "telefono", "mensaje": err_tel}
    err_emerg = validar_celular_chileno(tel_emerg_raw, "El teléfono de emergencia")
    if err_emerg:
        return {"ok": False, "motivo": "emergencia", "mensaje": err_emerg}
    apo_tel = formatear_celular_chileno(apo_tel_raw)
    tel_emerg = formatear_celular_chileno(tel_emerg_raw)
    if not privacidad:
        return {"ok": False, "motivo": "privacidad", "mensaje": "Debes aceptar la Política de Privacidad para enviar la inscripción."}

    # 2. Validaciones de jugadores (1..N hijos)
    if not jugadores_raw or len(jugadores_raw) > _MAX_HIJOS_POR_SOLICITUD:
        return {
            "ok": False,
            "motivo": "jugadores",
            "mensaje": f"Debes incluir entre 1 y {_MAX_HIJOS_POR_SOLICITUD} alumnos en la solicitud.",
        }

    jugadores_limpios: list[dict] = []
    ruts_vistos: set[str] = set()
    anio_actual = hoy_chile().year

    for idx, j in enumerate(jugadores_raw, start=1):
        j_rut = normalizar_rut(j.get("rut", ""))
        j_nom = _limpiar_espacios(j.get("nombre") or "")
        j_fnac = str(j.get("fecha_nacimiento") or "").strip()

        if not validar_rut(j_rut):
            return {"ok": False, "motivo": "rut_jugador", "mensaje": f"El RUT del alumno #{idx} no es válido (ej: 21988505-9)."}
        if j_rut == apo_rut:
            return {"ok": False, "motivo": "rut_igual", "mensaje": f"El RUT del alumno #{idx} no puede ser igual al del apoderado."}
        if j_rut in ruts_vistos:
            return {"ok": False, "motivo": "rut_duplicado_form", "mensaje": f"El RUT {j_rut} está repetido entre los alumnos del formulario."}
        err_nom_j = validar_nombre_completo(j_nom, f"El nombre del alumno #{idx}")
        if err_nom_j:
            return {"ok": False, "motivo": "nombre_jugador", "mensaje": err_nom_j}
        try:
            dt_nac = datetime.strptime(j_fnac, "%Y-%m-%d").date()
            if not (2004 <= dt_nac.year <= anio_actual) or dt_nac > hoy_chile():
                return {"ok": False, "motivo": "fecha_nac", "mensaje": f"Revisa la fecha de nacimiento del alumno #{idx}."}
        except ValueError:
            return {"ok": False, "motivo": "fecha_nac", "mensaje": f"La fecha de nacimiento del alumno #{idx} no es válida."}

        ruts_vistos.add(j_rut)
        jugadores_limpios.append({
            "rut": j_rut,
            "nombre": j_nom,
            "fecha_nacimiento": dt_nac.isoformat(),
        })

    # 3. Anti-spam y verificación de duplicados en BD
    admin = _get_admin_client()
    try:
        pend_rut = (
            admin.table("solicitudes_inscripcion")
            .select("id")
            .eq("estado", "Pendiente")
            .eq("apoderado_rut", apo_rut)
            .limit(1)
            .execute()
        )
        if pend_rut.data:
            return {
                "ok": False,
                "motivo": "pendiente_existente",
                "mensaje": (
                    "Ya existe una solicitud pendiente de revisión asociada a tu RUT. "
                    "La administración te avisará apenas sea aprobada."
                ),
            }

        pend_mail = (
            admin.table("solicitudes_inscripcion")
            .select("id")
            .eq("estado", "Pendiente")
            .ilike("apoderado_correo", apo_correo)
            .limit(1)
            .execute()
        )
        if pend_mail.data:
            return {
                "ok": False,
                "motivo": "pendiente_existente",
                "mensaje": (
                    "Ya existe una solicitud pendiente registrada con ese correo electrónico. "
                    "La administración la revisará pronto."
                ),
            }

        # Verificar si alguno de los alumnos ya está inscrito y activo
        res_exist = (
            admin.table("dim_jugador")
            .select("rut, nombre, estado")
            .in_("rut", list(ruts_vistos))
            .execute()
        )
        ya_activos = [r for r in (res_exist.data or []) if r.get("estado") == "Activo"]
        if ya_activos:
            r0 = ya_activos[0]
            return {
                "ok": False,
                "motivo": "jugador_existente",
                "mensaje": (
                    f"El alumno con RUT {r0['rut']} ya se encuentra inscrito en la academia. "
                    "Si necesitas acceso al portal, solicita tu enlace a la administración."
                ),
            }

        payload = {
            "apoderado_rut": apo_rut,
            "apoderado_nombre": apo_nombre,
            "apoderado_correo": apo_correo,
            "apoderado_telefono": apo_tel,
            "telefono_emergencia": tel_emerg,
            "jugadores": jugadores_limpios,
            "comentarios": comentarios or None,
            "privacidad_aceptada": True,
            "estado": "Pendiente",
        }
        res_ins = admin.table("solicitudes_inscripcion").insert(payload).execute()
        if not res_ins.data:
            return {
                "ok": False,
                "motivo": "error_interno",
                "mensaje": "No pudimos registrar tu solicitud en este momento. Intenta nuevamente.",
            }
        from backend.notificaciones import notificar_inscripcion_nueva
        notificar_inscripcion_nueva(apo_nombre, len(jugadores_limpios))
        return {
            "ok": True,
            "motivo": "creada",
            "id": res_ins.data[0]["id"],
            "mensaje": "¡Solicitud enviada! La administración revisará los datos y te enviará tu enlace de acceso.",
        }
    except Exception as e:
        logger.error(f"Error creando solicitud de inscripción: {e}")
        return {
            "ok": False,
            "motivo": "error_interno",
            "mensaje": "Ocurrió un error al enviar tu solicitud. Intenta nuevamente en unos minutos.",
        }


def listar_solicitudes_inscripcion(estado: Optional[str] = None) -> list[dict]:
    """Lista las solicitudes de inscripción (requiere sesión Administrador por RLS)."""
    try:
        q = get_supabase().table("solicitudes_inscripcion").select("*").order("creado_en", desc=True)
        if estado and estado != "Todas":
            q = q.eq("estado", estado)
        res = q.execute()
        return res.data or []
    except Exception as e:
        logger.error(f"Error listando solicitudes de inscripción: {e}")
        return []


def contar_solicitudes_pendientes() -> int:
    """Cuenta cuántas solicitudes están pendientes de aprobación (para badge en Administración)."""
    try:
        res = (
            get_supabase()
            .table("solicitudes_inscripcion")
            .select("id", count="exact")
            .eq("estado", "Pendiente")
            .execute()
        )
        return int(res.count or len(res.data or []))
    except Exception:
        return 0


def _construir_correo_bienvenida_inscripcion(
    nombre_apoderado: str,
    nombres_jugadores: list[str],
    link_activacion: str,
) -> tuple[str, str, str]:
    """Correo HTML + texto plano que se envía al apoderado cuando aprueban su inscripción."""
    asunto = "¡Inscripción aprobada! Activa tu cuenta — Academia Deportiva La Serena"
    if len(nombres_jugadores) == 1:
        texto_hijos = nombres_jugadores[0]
    elif len(nombres_jugadores) > 1:
        texto_hijos = ", ".join(nombres_jugadores[:-1]) + f" y {nombres_jugadores[-1]}"
    else:
        texto_hijos = "tu pupilo/a"

    cuerpo_txt = (
        f"Hola {nombre_apoderado},\n\n"
        f"¡Buenas noticias! La inscripción de {texto_hijos} en Academia Deportiva La Serena fue aprobada.\n\n"
        "Para acceder al Portal Apoderado (ver asistencia, pagos y comprobantes), "
        "crea tu contraseña ingresando al siguiente enlace:\n"
        f"{link_activacion}\n\n"
        "Este enlace es único, personal y válido durante 7 días.\n\n"
        "— Academia Deportiva La Serena"
    )

    nom_safe = html_escape(nombre_apoderado).replace("@", "&#8203;@&#8203;").replace(".", "&#8203;.&#8203;")
    hijos_safe = html_escape(texto_hijos)
    link_safe = html_escape(link_activacion, quote=True)

    cuerpo_html = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px 12px;background-color:#F4F5F7;font-family:'Segoe UI',Arial,sans-serif;color:#1F2937;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:540px;margin:0 auto;background:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #E5E7EB;">
    <tr>
      <td style="background:linear-gradient(135deg,#1A1A1E 0%,#2C1016 100%);padding:24px 28px;text-align:center;border-bottom:4px solid #C8102E;">
        <div style="font-size:18px;font-weight:800;color:#FFFFFF;letter-spacing:1px;text-transform:uppercase;">
          Academia Deportiva La Serena
        </div>
        <div style="font-size:12px;color:#FDA4AF;margin-top:4px;letter-spacing:0.6px;">
          Inscripción aprobada · Portal Apoderado
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:28px 28px 24px 28px;">
        <p style="margin:0 0 12px 0;font-size:15px;color:#111827;">
          Hola <strong style="color:#111827;text-decoration:none;">{nom_safe}</strong>,
        </p>
        <p style="margin:0 0 18px 0;font-size:14px;line-height:1.58;color:#4B5563;">
          ¡Bienvenido/a! Confirmamos que la inscripción de <strong style="color:#111827;">{hijos_safe}</strong> fue aprobada por la administración.
        </p>
        <p style="margin:0 0 22px 0;font-size:14px;line-height:1.55;color:#4B5563;">
          Crea tu contraseña para ingresar al <strong>Portal Apoderado</strong> y consultar asistencia, horarios y pagos:
        </p>
        <div style="text-align:center;margin:0 0 22px 0;">
          <a href="{link_safe}" target="_blank" rel="noopener noreferrer"
             style="display:inline-block;background:#C8102E;color:#FFFFFF !important;text-decoration:none;
                    font-size:14.5px;font-weight:700;letter-spacing:0.4px;padding:14px 28px;
                    border-radius:10px;box-shadow:0 4px 14px rgba(200,16,46,0.32);">
            Activar mi cuenta &rarr;
          </a>
        </div>
        <p style="margin:0 0 10px 0;font-size:12.5px;line-height:1.5;color:#6B7280;">
          Este enlace es personal, de un solo uso y vence en <strong>7 días</strong>. Si el botón no abre, copia y pega esta dirección en tu navegador:
        </p>
        <p style="margin:0;font-size:11.5px;word-break:break-all;color:#8E0B20;background:#FFF8F9;border:1px solid #F3D1D7;border-radius:8px;padding:9px 11px;">
          {link_safe}
        </p>
      </td>
    </tr>
    <tr>
      <td style="background:#F9FAFB;padding:14px 28px;text-align:center;border-top:1px solid #ECEEF2;font-size:11.5px;color:#9CA3AF;">
        Academia Deportiva La Serena · Mensaje automático, no responder.
      </td>
    </tr>
  </table>
</body>
</html>"""

    return asunto, cuerpo_txt, cuerpo_html


def aprobar_solicitud_inscripcion(
    solicitud_id: str,
    datos_apoderado: dict,
    jugadores_con_categoria: list[dict],
    app_url: str,
    enviar_correo_auto: bool = True,
) -> dict:
    """Aprueba una solicitud pendiente: guarda apoderado + jugadores + genera enlace de activación."""
    admin = _get_admin_client()
    sb = get_supabase()
    admin_uid = (st.session_state.get("user") or {}).get("id")

    # 1. Confirmar que sigue pendiente
    try:
        res_sol = (
            sb.table("solicitudes_inscripcion")
            .select("*")
            .eq("id", solicitud_id)
            .limit(1)
            .execute()
        )
        if not res_sol.data:
            return {"ok": False, "mensaje": "La solicitud no existe."}
        sol = res_sol.data[0]
        if sol.get("estado") != "Pendiente":
            return {"ok": False, "mensaje": f"Esta solicitud ya fue marcada como {sol.get('estado')}."}
    except Exception as e:
        logger.error(f"Error consultando solicitud {solicitud_id}: {e}")
        return {"ok": False, "mensaje": "No se pudo verificar la solicitud."}

    # 2. Validar datos editables antes de insertar
    apo_rut = normalizar_rut(datos_apoderado.get("rut", ""))
    apo_nombre = (datos_apoderado.get("nombre") or "").strip()
    apo_correo = (datos_apoderado.get("correo") or "").strip().lower()
    apo_tel = (datos_apoderado.get("telefono") or "").strip()
    tel_emerg = (datos_apoderado.get("telefono_emergencia") or "").strip()

    if not validar_rut(apo_rut):
        return {"ok": False, "mensaje": "Revisa el RUT del apoderado."}
    err_nom_apo = validar_nombre_completo(apo_nombre, "El nombre del apoderado")
    if err_nom_apo:
        return {"ok": False, "mensaje": err_nom_apo}
    if apo_correo and not correo_valido(apo_correo):
        return {"ok": False, "mensaje": "El correo del apoderado no es válido."}
    err_tel = validar_celular_chileno(apo_tel, "El teléfono del apoderado")
    if err_tel:
        return {"ok": False, "mensaje": err_tel}
    if tel_emerg:
        err_emerg = validar_celular_chileno(tel_emerg, "El teléfono de emergencia")
        if err_emerg:
            return {"ok": False, "mensaje": err_emerg}
    apo_tel = formatear_celular_chileno(apo_tel)
    tel_emerg = formatear_celular_chileno(tel_emerg) if tel_emerg else ""
    if not jugadores_con_categoria:
        return {"ok": False, "mensaje": "Debe haber al menos un alumno para aprobar."}

    for j in jugadores_con_categoria:
        if not j.get("categoria_id"):
            return {"ok": False, "mensaje": f"Debes asignar una categoría a {j.get('nombre', 'cada alumno')}."}
        if not validar_rut(normalizar_rut(j.get("rut", ""))):
            return {"ok": False, "mensaje": f"El RUT de {j.get('nombre', 'un alumno')} no es válido."}
        err_nom_j = validar_nombre_completo(j.get("nombre", ""), "El nombre del alumno")
        if err_nom_j:
            return {"ok": False, "mensaje": f"{err_nom_j} ({j.get('nombre') or 'sin nombre'})"}

    # 3. Upsert apoderado en dim_apoderado (si ya existe por RUT, actualiza datos sin perder usuario_id)
    try:
        res_apo_exist = (
            admin.table("dim_apoderado")
            .select("id, usuario_id")
            .eq("rut", apo_rut)
            .limit(1)
            .execute()
        )
        apo_payload = {
            "rut": apo_rut,
            "nombre": apo_nombre,
            "telefono": apo_tel,
            "correo": apo_correo or None,
            "telefono_emergencia": tel_emerg,
        }
        if res_apo_exist.data:
            apoderado_id = res_apo_exist.data[0]["id"]
            usuario_id_col = res_apo_exist.data[0].get("usuario_id")
            sb.table("dim_apoderado").update(apo_payload).eq("id", apoderado_id).execute()
        else:
            res_apo_new = sb.table("dim_apoderado").insert(apo_payload).execute()
            if not res_apo_new.data:
                return {"ok": False, "mensaje": "No se pudo guardar el apoderado en la base de datos."}
            apoderado_id = res_apo_new.data[0]["id"]
            usuario_id_col = None

        # 4. Insertar cada jugador en dim_jugador + cargo de matrícula
        nombres_insertados: list[str] = []
        ruts_nuevos = [normalizar_rut(j["rut"]) for j in jugadores_con_categoria]
        res_dup = admin.table("dim_jugador").select("rut, nombre").in_("rut", ruts_nuevos).execute()
        ruts_ya_en_bd = {r["rut"]: r.get("nombre", "") for r in (res_dup.data or [])}

        for j in jugadores_con_categoria:
            j_rut = normalizar_rut(j["rut"])
            j_nom = (j.get("nombre") or "").strip()
            if j_rut in ruts_ya_en_bd:
                # Si el jugador ya existía (ej. inactivo), actualizarlo y reactivarlo
                res_react = sb.table("dim_jugador").update({
                    "nombre": j_nom,
                    "fecha_nacimiento": j["fecha_nacimiento"],
                    "categoria_id": j["categoria_id"],
                    "apoderado_id": apoderado_id,
                    "estado": "Activo",
                }).eq("rut", j_rut).execute()
                # Vuelve a cobrarse: restituye lo anulado por su baja, asegura la
                # matrícula de la temporada y su mensualidad del mes en curso.
                for fila_react in (res_react.data or []):
                    _cobros_por_reactivacion(fila_react["id"])
            else:
                res_jug = sb.table("dim_jugador").insert({
                    "rut": j_rut,
                    "nombre": j_nom,
                    "fecha_nacimiento": j["fecha_nacimiento"],
                    "categoria_id": j["categoria_id"],
                    "apoderado_id": apoderado_id,
                    "estado": "Activo",
                }).execute()
                if res_jug.data:
                    try:
                        asegurar_cargo_matricula(res_jug.data[0]["id"])
                        # Si el mes en curso ya se emitió para los demás, también su mensualidad
                        asegurar_cargo_mensualidad(res_jug.data[0]["id"])
                    except Exception as e_mat:
                        logger.warning(f"No se pudo generar los cargos de {j_nom}: {e_mat}")
            nombres_insertados.append(j_nom)

        # 5. Marcar solicitud como Aprobada
        sb.table("solicitudes_inscripcion").update({
            "estado": "Aprobada",
            "apoderado_id": apoderado_id,
            "revisado_en": datetime.now(timezone.utc).isoformat(),
            "revisado_por": admin_uid,
        }).eq("id", solicitud_id).execute()

        # 6. Generar enlace de invitación si aún no tiene cuenta en el portal
        ya_tenia_cuenta = _apoderado_tiene_cuenta(admin, apoderado_id, usuario_id_col)
        link_invitacion = ""
        url_wsp = ""
        correo_enviado = False
        error_correo = ""

        if not ya_tenia_cuenta:
            token = generar_token_registro(apoderado_id)
            if token:
                link_invitacion = construir_link_invitacion(token, app_url)
                if len(nombres_insertados) == 1:
                    jug_txt = nombres_insertados[0]
                elif len(nombres_insertados) > 1:
                    jug_txt = ", ".join(nombres_insertados[:-1]) + f" y {nombres_insertados[-1]}"
                else:
                    jug_txt = "tu hijo/a"

                if apo_tel:
                    plantilla = obtener_plantilla_wsp_db()
                    url_wsp = construir_link_wsp(
                        telefono=apo_tel,
                        token=token,
                        nombre_apoderado=apo_nombre,
                        nombre_jugador=jug_txt,
                        app_url=app_url,
                        plantilla_msj=plantilla,
                    )

                if enviar_correo_auto and apo_correo:
                    cfg_smtp = obtener_config_smtp()
                    if cfg_smtp:
                        asunto, txt, html = _construir_correo_bienvenida_inscripcion(
                            apo_nombre, nombres_insertados, link_invitacion
                        )
                        err_env = enviar_correo(cfg_smtp, apo_correo, asunto, txt, html=html)
                        if err_env:
                            error_correo = err_env
                            logger.warning(f"Aprobada pero falló correo a {apo_correo}: {err_env}")
                        else:
                            correo_enviado = True
                    else:
                        error_correo = "SMTP no configurado"

        obtener_jugadores.clear()
        obtener_apoderados_con_estado.clear()

        return {
            "ok": True,
            "apoderado_id": apoderado_id,
            "nombre_apoderado": apo_nombre,
            "correo_apoderado": apo_correo,
            "jugadores": nombres_insertados,
            "ya_tenia_cuenta": ya_tenia_cuenta,
            "link_invitacion": link_invitacion,
            "url_wsp": url_wsp,
            "correo_enviado": correo_enviado,
            "error_correo": error_correo,
            "mensaje": f"Inscripción aprobada para {apo_nombre} ({len(nombres_insertados)} alumno(s)).",
        }
    except Exception as e:
        logger.error(f"Error aprobando solicitud {solicitud_id}: {e}")
        return {"ok": False, "mensaje": f"No se pudo aprobar la solicitud: {e}"}


def rechazar_solicitud_inscripcion(solicitud_id: str, motivo: str = "") -> dict:
    """Marca una solicitud pendiente como Rechazada sin afectar tablas oficiales."""
    try:
        admin_uid = (st.session_state.get("user") or {}).get("id")
        res = (
            get_supabase()
            .table("solicitudes_inscripcion")
            .update({
                "estado": "Rechazada",
                "motivo_rechazo": (motivo or "").strip() or None,
                "revisado_en": datetime.now(timezone.utc).isoformat(),
                "revisado_por": admin_uid,
            })
            .eq("id", solicitud_id)
            .eq("estado", "Pendiente")
            .execute()
        )
        if not res.data:
            return {"ok": False, "mensaje": "No se pudo rechazar (puede que ya haya sido revisada)."}
        return {"ok": True, "mensaje": "Solicitud rechazada."}
    except Exception as e:
        logger.error(f"Error rechazando solicitud {solicitud_id}: {e}")
        return {"ok": False, "mensaje": "Ocurrió un error al rechazar la solicitud."}
