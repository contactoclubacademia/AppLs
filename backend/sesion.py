"""
=============================================================================
 PERSISTENCIA DE SESION VIA COOKIE CIFRADA (FERNET + SUPABASE AUTH)
=============================================================================
Permite mantener la sesión iniciada al recargar la página (F5) o reabrir la
pestaña sin exponer tokens en texto plano:
  - Los tokens de Supabase Auth se comprimen (zlib) y cifran con Fernet
    (AES-128-CBC + HMAC-SHA256) derivado de SUPABASE_SERVICE_KEY.
  - Al refrescar la página, `st.context.cookies` entrega la cookie en el
    primer render (sin parpadeo de Login), se valida contra Supabase Auth con
    `set_session` (refrescando automáticamente si el JWT venció) y se recarga
    el perfil actualizado desde `dim_usuario` respetando RLS.
  - Al cerrar sesión, se revoca en Supabase y se eliminan las cookies.
=============================================================================
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import zlib
from typing import Optional
from urllib.parse import unquote

import streamlit as st
from cryptography.fernet import Fernet, InvalidToken
from supabase import create_client

from backend.database import (
    SUPABASE_KEY,
    SUPABASE_SERVICE_KEY,
    SUPABASE_URL,
    obtener_jugadores_de_apoderado,
)

logger = logging.getLogger(__name__)

COOKIE_SESION = "als_session"
COOKIE_PAGINA = "als_page"
SESION_TTL_SEG = 7 * 24 * 60 * 60  # 7 días


def _fernet_sesion() -> Optional[Fernet]:
    """Construye la instancia Fernet exclusiva para cookies de sesión."""
    if not SUPABASE_SERVICE_KEY:
        return None
    clave = base64.urlsafe_b64encode(
        hashlib.sha256(f"sesion-cookie:{SUPABASE_SERVICE_KEY}".encode("utf-8")).digest()
    )
    return Fernet(clave)


def cifrar_sesion_cookie(access_token: str, refresh_token: str) -> Optional[str]:
    """Comprime y cifra el par de tokens para guardarlo en una cookie compacta."""
    f = _fernet_sesion()
    if not f or not access_token or not refresh_token:
        return None
    payload = json.dumps({"at": access_token, "rt": refresh_token}, separators=(",", ":")).encode("utf-8")
    comprimido = zlib.compress(payload, level=9)
    return f.encrypt(comprimido).decode("ascii")


def descifrar_sesion_cookie(valor_cookie: str) -> Optional[dict]:
    """Valida firma/vigencia y descifra la cookie de sesión. Retorna dict o None."""
    f = _fernet_sesion()
    if not f or not valor_cookie:
        return None
    try:
        limpio = unquote(str(valor_cookie)).strip()
        raw = f.decrypt(limpio.encode("ascii"), ttl=SESION_TTL_SEG)
        datos = json.loads(zlib.decompress(raw).decode("utf-8"))
        at = datos.get("at")
        rt = datos.get("rt")
        if isinstance(at, str) and isinstance(rt, str) and at and rt:
            return {"at": at, "rt": rt}
    except (InvalidToken, ValueError, zlib.error, UnicodeDecodeError):
        return None
    except Exception as e:
        logger.warning(f"Error descifrando cookie de sesión: {e}")
    return None


def construir_ops_guardar_sesion(pagina: Optional[str] = None) -> list[dict]:
    """Construye las operaciones JS para persistir la sesión (y opcionalmente la página)."""
    at = st.session_state.get("access_token")
    rt = st.session_state.get("refresh_token")
    ops: list[dict] = []
    if at and rt:
        cifrado = cifrar_sesion_cookie(at, rt)
        if cifrado:
            ops.append({
                "action": "set",
                "name": COOKIE_SESION,
                "value": cifrado,
                "max_age": SESION_TTL_SEG,
            })
    if pagina:
        ops.append({
            "action": "set",
            "name": COOKIE_PAGINA,
            "value": pagina,
            "max_age": SESION_TTL_SEG,
        })
    return ops


def construir_ops_limpiar_sesion() -> list[dict]:
    """Construye las operaciones JS para borrar las cookies de sesión del navegador."""
    return [
        {"action": "clear", "name": COOKIE_SESION},
        {"action": "clear", "name": COOKIE_PAGINA},
    ]


def restaurar_sesion_desde_cookie() -> tuple[bool, bool]:
    """Intenta restaurar la sesión autenticada desde `st.context.cookies`.

    Retorna:
        (restaurada, limpiar_cookie):
          - (True, False)  si la sesión se validó y restauró en `st.session_state`.
          - (False, False) si no había cookie presente.
          - (False, True)  si la cookie era inválida, expirada o revocada y conviene borrarla.
    """
    try:
        raw_cookie = st.context.cookies.get(COOKIE_SESION)
    except Exception:
        return False, False

    if not raw_cookie:
        return False, False

    tokens = descifrar_sesion_cookie(raw_cookie)
    if not tokens:
        return False, True

    try:
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        res = client.auth.set_session(tokens["at"], tokens["rt"])
        if not res or not res.session or not res.user:
            return False, True

        new_at = res.session.access_token
        new_rt = res.session.refresh_token
        user_id = str(res.user.id)
        email = getattr(res.user, "email", "") or ""

        user_res = client.table("dim_usuario").select("*").eq("id", user_id).execute()
        if not user_res.data:
            return False, True

        perfil = user_res.data[0]
        usuario = {
            "id": user_id,
            "email": email,
            "rol": perfil["rol"],
            "nombre": perfil["nombre"],
            "permisos": perfil.get("permisos") or [],
            "apoderado_id": perfil.get("apoderado_id"),
        }

        # Cargar sesión en session_state antes de validar apoderado (usa get_supabase())
        st.session_state["access_token"] = new_at
        st.session_state["refresh_token"] = new_rt
        st.session_state["supabase_client"] = client
        st.session_state["_supabase_session_set"] = True

        if usuario["rol"] == "Apoderado":
            jugadores_activos = obtener_jugadores_de_apoderado(usuario["apoderado_id"])
            if not jugadores_activos:
                for k in ("access_token", "refresh_token", "supabase_client", "_supabase_session_set"):
                    st.session_state.pop(k, None)
                return False, True

        st.session_state["authenticated"] = True
        st.session_state["user"] = usuario

        # Restaurar última sección activa (render_sidebar valida que sea permitida para el rol)
        try:
            raw_pag = st.context.cookies.get(COOKIE_PAGINA)
            if raw_pag:
                pag_guardada = unquote(str(raw_pag)).strip()
                if pag_guardada:
                    st.session_state["current_page"] = pag_guardada
                    st.session_state["main_nav_radio"] = pag_guardada
                    st.session_state["_last_cookie_page"] = pag_guardada
        except Exception:
            pass

        # Si Supabase rotó el access_token/refresh_token al refrescar, actualizar la cookie
        if new_at != tokens["at"] or new_rt != tokens["rt"]:
            st.session_state["_sync_session_cookie"] = True

        return True, False
    except Exception as e:
        logger.info(f"No se pudo restaurar sesión desde cookie: {type(e).__name__}")
        for k in ("access_token", "refresh_token", "supabase_client", "_supabase_session_set"):
            st.session_state.pop(k, None)
        return False, True
