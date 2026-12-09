"""
Envío de correos automáticos vía SMTP usando la configuración guardada en la BD.
"""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional

import streamlit as st


def obtener_config_smtp() -> Optional[dict]:
    """Config SMTP activa. Prioridad: BD (editable en Administracion) > st.secrets [smtp].
    El dict incluye la clave 'origen' ('base de datos' o 'secrets')."""
    from backend.database import obtener_config_smtp_db
    cfg = obtener_config_smtp_db()
    if cfg:
        return {**cfg, "origen": "base de datos"}
    try:
        s = st.secrets["smtp"]
        return {
            "host": s["host"],
            "port": int(s.get("port", 587)),
            "security": s.get("security", "STARTTLS"),
            "user": s["user"],
            "password": s["password"],
            "from_name": s.get("from_name", ""),
            "from_email": s.get("from_email", s["user"]),
            "origen": "secrets",
        }
    except (KeyError, FileNotFoundError):
        return None


def _conectar(cfg: dict) -> smtplib.SMTP:
    host, puerto = cfg["host"], int(cfg["port"])
    seguridad = cfg.get("security", "STARTTLS")
    if seguridad == "SSL":
        server = smtplib.SMTP_SSL(host, puerto, timeout=15, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(host, puerto, timeout=15)
        server.ehlo()
        if seguridad == "STARTTLS":
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
    server.login(cfg["user"], cfg["password"])
    return server


def probar_conexion(cfg: dict) -> Optional[str]:
    """Intenta conectar y autenticar. Retorna None si OK, o el mensaje de error."""
    try:
        _conectar(cfg).quit()
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def enviar_correo(
    cfg: dict,
    destino: str,
    asunto: str,
    cuerpo: str,
    html: Optional[str] = None,
) -> Optional[str]:
    """Envía un correo (texto plano y opcionalmente HTML). Retorna None si OK, o el mensaje de error."""
    try:
        msg = EmailMessage()
        msg["Subject"] = asunto
        msg["From"] = formataddr((cfg.get("from_name") or "", cfg["from_email"]))
        msg["To"] = destino
        msg.set_content(cuerpo)
        if html:
            msg.add_alternative(html, subtype="html")
        server = _conectar(cfg)
        server.send_message(msg)
        server.quit()
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"
