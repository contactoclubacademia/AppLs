"""
=============================================================================
 RECUPERACION DE CONTRASEÑA VIA CODIGO OTP (SMTP)
=============================================================================
Gestiona el flujo completo de restablecimiento de clave mediante un código
numérico de 6 dígitos enviado por el correo SMTP configurado en Administración:
  - Sin enumeración de usuarios (siempre responde el mismo mensaje neutral).
  - Código generado con CSPRNG (secrets) y almacenado solo como HMAC-SHA256
    con sal aleatoria en el bucket privado 'config-privada' de Storage.
  - Expiración de 15 minutos, máximo 5 intentos y espera de 60 s entre reenvíos.
  - Un solo uso: al actualizar la contraseña el registro se elimina al instante.
=============================================================================
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from html import escape as html_escape
from typing import Optional
from urllib.parse import urlencode, urlsplit, urlunsplit

from backend.database import (
    SUPABASE_SERVICE_KEY,
    _bucket_config,
    _get_admin_client,
)
from backend.email_utils import enviar_correo, obtener_config_smtp

logger = logging.getLogger(__name__)

OTP_DIGITOS = 6
OTP_TTL_SEG = 15 * 60      # 15 minutos
OTP_COOLDOWN_SEG = 60      # 60 segundos entre envíos al mismo correo
OTP_MAX_INTENTOS = 5       # Máximo de intentos fallidos por código
CLAVE_MIN_LARGO = 8

_OTP_PREFIX = "otp_recuperacion"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MSG_ENVIADO_GENERICO = (
    "Si el correo está registrado en Academia La Serena, recibirás un código "
    "de 6 dígitos en los próximos instantes. Revisa también tu carpeta de spam."
)


def _normalizar_correo(email: str) -> str:
    return (email or "").strip().lower()


def _clave_hmac() -> bytes:
    return hashlib.sha256(f"otp-recuperacion:{SUPABASE_SERVICE_KEY}".encode("utf-8")).digest()


def _hash_otp(email_norm: str, codigo: str, salt: str) -> str:
    msg = f"{email_norm}:{codigo}:{salt}".encode("utf-8")
    return hmac.new(_clave_hmac(), msg, hashlib.sha256).hexdigest()


def _ruta_otp(email_norm: str) -> str:
    digest = hashlib.sha256(f"ruta:{email_norm}".encode("utf-8")).hexdigest()
    return f"{_OTP_PREFIX}/{digest}.json"


def _cargar_registro_otp(email_norm: str) -> Optional[dict]:
    try:
        raw = _bucket_config().download(_ruta_otp(email_norm))
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def _guardar_registro_otp(email_norm: str, datos: dict) -> bool:
    try:
        _bucket_config().upload(
            _ruta_otp(email_norm),
            json.dumps(datos, ensure_ascii=False).encode("utf-8"),
            file_options={"content-type": "application/json", "upsert": "true"},
        )
        return True
    except Exception as e:
        logger.error(f"Error guardando registro OTP: {e}")
        return False


def _eliminar_registro_otp(email_norm: str) -> None:
    try:
        _bucket_config().remove([_ruta_otp(email_norm)])
    except Exception as e:
        logger.debug(f"No se pudo eliminar registro OTP (puede no existir): {e}")


def _buscar_usuario_por_correo(email_norm: str) -> Optional[dict]:
    """Busca un usuario activo en Supabase Auth y valida que exista en dim_usuario."""
    try:
        admin = _get_admin_client()
        page = 1
        per_page = 1000
        user_id: Optional[str] = None

        while True:
            lote = admin.auth.admin.list_users(page=page, per_page=per_page)
            if not lote:
                break
            for u in lote:
                if (getattr(u, "email", None) or "").strip().lower() == email_norm:
                    user_id = str(u.id)
                    break
            if user_id or len(lote) < per_page:
                break
            page += 1

        if not user_id:
            return None

        res_dim = (
            admin.table("dim_usuario")
            .select("id, nombre, rol")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )
        if not res_dim.data:
            return None

        perfil = res_dim.data[0]
        return {
            "id": user_id,
            "nombre": perfil.get("nombre") or "Usuario",
            "rol": perfil.get("rol") or "",
        }
    except Exception as e:
        logger.error(f"Error buscando usuario para recuperación: {e}")
        return None


def _normalizar_app_url(app_url: Optional[str]) -> str:
    """Devuelve la URL base limpia (esquema + host + ruta sin query/fragment) o ''."""
    raw = (app_url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if parts.scheme in ("http", "https") and parts.netloc:
            return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))
    except Exception:
        pass
    return ""


def _construir_correo_otp(
    nombre: str,
    codigo: str,
    email_norm: str = "",
    app_url: Optional[str] = None,
) -> tuple[str, str, str]:
    """Construye asunto, cuerpo texto plano y cuerpo HTML para el código OTP."""
    asunto = f"Código de recuperación: {codigo} — Academia Deportiva La Serena"
    minutos = OTP_TTL_SEG // 60

    base_url = _normalizar_app_url(app_url)
    link_auto = ""
    if base_url and email_norm:
        qs = urlencode({"rec_email": email_norm, "rec_code": codigo})
        link_auto = f"{base_url}/?{qs}"

    bloque_link_txt = (
        f"\nTambién puedes abrir directamente la pantalla con el código ya cargado:\n{link_auto}\n"
        if link_auto
        else ""
    )
    cuerpo_txt = (
        f"Hola {nombre},\n\n"
        "Recibimos una solicitud para restablecer la contraseña de tu cuenta en "
        "Academia Deportiva La Serena.\n\n"
        f"Tu código de verificación es: {codigo}\n"
        f"{bloque_link_txt}\n"
        f"Este código es válido durante {minutos} minutos y solo puede utilizarse una vez.\n"
        "No compartas este código con nadie.\n\n"
        "Si tú no solicitaste este cambio, puedes ignorar este correo de forma segura.\n\n"
        "— Academia Deportiva La Serena"
    )

    # Evitar que Gmail convierta nombres con '@' en un enlace azul mailto:
    nombre_safe = html_escape(nombre).replace("@", "&#8203;@&#8203;").replace(".", "&#8203;.&#8203;")
    bloque_boton_html = ""
    if link_auto:
        link_safe = html_escape(link_auto, quote=True)
        bloque_boton_html = f"""
        <div style="text-align:center;margin:0 0 20px 0;">
          <a href="{link_safe}" target="_blank" rel="noopener noreferrer"
             style="display:inline-block;background:#C8102E;color:#FFFFFF !important;text-decoration:none;
                    font-size:14px;font-weight:700;letter-spacing:0.4px;padding:13px 26px;
                    border-radius:10px;box-shadow:0 4px 14px rgba(200,16,46,0.32);">
            Usar código automáticamente &rarr;
          </a>
        </div>"""

    cuerpo_html = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px 12px;background-color:#F4F5F7;font-family:'Segoe UI',Arial,sans-serif;color:#1F2937;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;margin:0 auto;background:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #E5E7EB;">
    <tr>
      <td style="background:linear-gradient(135deg,#1A1A1E 0%,#2C1016 100%);padding:24px 28px;text-align:center;border-bottom:4px solid #C8102E;">
        <div style="font-size:18px;font-weight:800;color:#FFFFFF;letter-spacing:1px;text-transform:uppercase;">
          Academia Deportiva La Serena
        </div>
        <div style="font-size:12px;color:#FDA4AF;margin-top:4px;letter-spacing:0.6px;">
          Recuperación de contraseña
        </div>
      </td>
    </tr>
    <tr>
      <td style="padding:28px 28px 24px 28px;">
        <p style="margin:0 0 12px 0;font-size:15px;color:#111827;">
          Hola <strong style="color:#111827;text-decoration:none;">{nombre_safe}</strong>,
        </p>
        <p style="margin:0 0 20px 0;font-size:14px;line-height:1.55;color:#4B5563;">
          Recibimos una solicitud para restablecer la contraseña de tu cuenta. Copia el siguiente código o usa el botón para completarlo automáticamente:
        </p>
        <div style="background:#FFF8F9;border:1.5px dashed #C8102E;border-radius:12px;padding:18px 16px 14px 16px;text-align:center;margin:0 0 18px 0;">
          <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.2px;color:#8E0B20;margin-bottom:8px;">
            Código de verificación
          </div>
          <div style="display:inline-block;background:#FFFFFF;border:1px solid #F3D1D7;border-radius:10px;padding:10px 18px 10px 28px;font-size:32px;font-weight:800;letter-spacing:10px;color:#111827;font-family:'Courier New',monospace;user-select:all;-webkit-user-select:all;-moz-user-select:all;cursor:pointer;">{codigo}</div>
          <div style="font-size:11.5px;color:#6B7280;margin-top:9px;">
            Haz clic sobre el código para seleccionarlo completo y copiarlo (Ctrl+C)
          </div>
        </div>
        {bloque_boton_html}
        <p style="margin:0 0 10px 0;font-size:13px;line-height:1.5;color:#4B5563;">
          Este código expira en <strong>{minutos} minutos</strong> y es de un solo uso. Por tu seguridad, nunca lo compartas con nadie.
        </p>
        <p style="margin:0;font-size:12.5px;line-height:1.5;color:#6B7280;">
          Si no solicitaste este cambio, puedes ignorar este mensaje; tu contraseña actual seguirá intacta.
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


def validar_nueva_contrasena(nueva_clave: str, confirmar_clave: str) -> Optional[str]:
    """Valida requisitos mínimos de la nueva contraseña. Retorna error o None si es válida."""
    if not nueva_clave:
        return "Ingresa tu nueva contraseña."
    if len(nueva_clave) < CLAVE_MIN_LARGO:
        return f"La contraseña debe tener al menos {CLAVE_MIN_LARGO} caracteres."
    if not any(c.isalpha() for c in nueva_clave) or not any(c.isdigit() for c in nueva_clave):
        return "La contraseña debe incluir al menos una letra y un número."
    if nueva_clave != confirmar_clave:
        return "Las contraseñas no coinciden."
    return None


def segundos_espera_reenvio(email: str) -> int:
    """Retorna cuántos segundos faltan para poder reenviar un código (0 si ya se puede)."""
    email_norm = _normalizar_correo(email)
    if not email_norm:
        return 0
    reg = _cargar_registro_otp(email_norm)
    if not reg:
        return 0
    creado_en = float(reg.get("creado_en", 0))
    transcurrido = time.time() - creado_en
    restante = int(OTP_COOLDOWN_SEG - transcurrido)
    return max(0, restante)


def solicitar_codigo_recuperacion(email: str, app_url: Optional[str] = None) -> dict:
    """Genera y envía un código OTP de 6 dígitos por SMTP para recuperar la contraseña.

    Retorna:
        {"ok": bool, "mensaje": str, "motivo": str, "esperar_seg": int (opcional)}
    """
    email_norm = _normalizar_correo(email)
    if not _EMAIL_RE.match(email_norm):
        return {
            "ok": False,
            "motivo": "formato_invalido",
            "mensaje": "Ingresa un correo electrónico válido.",
        }

    cfg_smtp = obtener_config_smtp()
    if not cfg_smtp:
        return {
            "ok": False,
            "motivo": "sin_smtp",
            "mensaje": (
                "El envío de correos aún no está configurado en el sistema. "
                "Comunícate con la administración para restablecer tu clave."
            ),
        }

    # Control de espera entre reenvíos (60 s)
    ahora = time.time()
    reg_previo = _cargar_registro_otp(email_norm)
    if reg_previo:
        transcurrido = ahora - float(reg_previo.get("creado_en", 0))
        if transcurrido < OTP_COOLDOWN_SEG:
            esperar = max(1, int(OTP_COOLDOWN_SEG - transcurrido))
            return {
                "ok": False,
                "motivo": "cooldown",
                "esperar_seg": esperar,
                "mensaje": f"Ya enviamos un código hace un momento. Espera {esperar} segundos para solicitar uno nuevo.",
            }

    # Buscar cuenta sin revelar si el correo existe o no
    usuario = _buscar_usuario_por_correo(email_norm)
    if not usuario:
        logger.info(f"Recuperación solicitada para correo no registrado: {email_norm}")
        return {
            "ok": True,
            "motivo": "enviado",
            "mensaje": _MSG_ENVIADO_GENERICO,
        }

    codigo = f"{secrets.randbelow(10 ** OTP_DIGITOS):0{OTP_DIGITOS}d}"
    salt = secrets.token_hex(16)
    registro = {
        "user_id": usuario["id"],
        "salt": salt,
        "otp_hash": _hash_otp(email_norm, codigo, salt),
        "creado_en": ahora,
        "expira_en": ahora + OTP_TTL_SEG,
        "intentos": 0,
    }

    if not _guardar_registro_otp(email_norm, registro):
        return {
            "ok": False,
            "motivo": "error_interno",
            "mensaje": "No pudimos generar el código de recuperación en este momento. Intenta nuevamente.",
        }

    asunto, cuerpo_txt, cuerpo_html = _construir_correo_otp(
        usuario["nombre"],
        codigo,
        email_norm=email_norm,
        app_url=app_url,
    )
    err_envio = enviar_correo(cfg_smtp, email_norm, asunto, cuerpo_txt, html=cuerpo_html)
    if err_envio:
        logger.error(f"Error enviando correo OTP a {email_norm}: {err_envio}")
        _eliminar_registro_otp(email_norm)
        return {
            "ok": False,
            "motivo": "error_envio",
            "mensaje": (
                "No pudimos enviar el correo en este momento. "
                "Verifica tu conexión o intenta nuevamente en unos minutos."
            ),
        }

    return {
        "ok": True,
        "motivo": "enviado",
        "mensaje": _MSG_ENVIADO_GENERICO,
    }


def verificar_y_cambiar_contrasena(
    email: str,
    codigo: str,
    nueva_clave: str,
    confirmar_clave: str,
) -> dict:
    """Valida el código OTP de 6 dígitos y actualiza la contraseña en Supabase Auth."""
    email_norm = _normalizar_correo(email)
    codigo_limpio = re.sub(r"\s+", "", codigo or "")

    if not _EMAIL_RE.match(email_norm):
        return {
            "ok": False,
            "motivo": "correo_invalido",
            "mensaje": "El correo electrónico no es válido. Vuelve al paso anterior.",
        }

    if len(codigo_limpio) != OTP_DIGITOS or not codigo_limpio.isdigit():
        return {
            "ok": False,
            "motivo": "codigo_formato",
            "mensaje": f"Ingresa el código numérico de {OTP_DIGITOS} dígitos que recibiste en tu correo.",
        }

    err_clave = validar_nueva_contrasena(nueva_clave, confirmar_clave)
    if err_clave:
        return {
            "ok": False,
            "motivo": "clave_invalida",
            "mensaje": err_clave,
        }

    registro = _cargar_registro_otp(email_norm)
    if not registro:
        return {
            "ok": False,
            "motivo": "invalido",
            "mensaje": "El código no es válido o ya expiró. Solicita un nuevo código.",
        }

    ahora = time.time()
    if ahora > float(registro.get("expira_en", 0)):
        _eliminar_registro_otp(email_norm)
        return {
            "ok": False,
            "motivo": "expirado",
            "mensaje": "Este código expiró (dura 15 minutos). Presiona 'Reenviar código' para recibir uno nuevo.",
        }

    esperado = str(registro.get("otp_hash", ""))
    calculado = _hash_otp(email_norm, codigo_limpio, str(registro.get("salt", "")))

    if not hmac.compare_digest(esperado, calculado):
        intentos = int(registro.get("intentos", 0)) + 1
        restantes = OTP_MAX_INTENTOS - intentos
        if restantes <= 0:
            _eliminar_registro_otp(email_norm)
            return {
                "ok": False,
                "motivo": "max_intentos",
                "mensaje": (
                    "Superaste el máximo de intentos permitidos para este código. "
                    "Por seguridad fue invalidado; solicita uno nuevo."
                ),
            }
        registro["intentos"] = intentos
        _guardar_registro_otp(email_norm, registro)
        plural = "s" if restantes != 1 else ""
        return {
            "ok": False,
            "motivo": "codigo_incorrecto",
            "mensaje": f"Código incorrecto. Te queda{'' if restantes == 1 else 'n'} {restantes} intento{plural}.",
        }

    # Código válido: actualizar contraseña en Supabase Auth y eliminar OTP (un solo uso)
    user_id = registro.get("user_id")
    try:
        _get_admin_client().auth.admin.update_user_by_id(user_id, {"password": nueva_clave})
    except Exception as e:
        logger.error(f"Error actualizando contraseña en Auth para {email_norm}: {e}")
        return {
            "ok": False,
            "motivo": "error_auth",
            "mensaje": "No se pudo actualizar la contraseña. Intenta nuevamente en unos instantes.",
        }

    _eliminar_registro_otp(email_norm)
    return {
        "ok": True,
        "motivo": "actualizada",
        "mensaje": "¡Contraseña actualizada! Ya puedes iniciar sesión con tu nueva clave.",
    }
