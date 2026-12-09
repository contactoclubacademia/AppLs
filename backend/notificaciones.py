"""
=============================================================================
 SISTEMA DE NOTIFICACIONES IN-APP (SOLO ADMINISTRADOR)
=============================================================================
Tabla: notificaciones
  - id (uuid, PK)
  - tipo (text): jugador_registrado, comprobante_pendiente, pago_registrado,
                 carga_masiva, inscripcion_nueva
  - titulo (text): resumen corto
  - mensaje (text): detalle
  - icono (text): icono Material Design
  - leida (bool, default false)
  - created_at (timestamptz, default now())

Uso:
  crear_notificacion(tipo, titulo, mensaje, icono)   -> inserta
  obtener_notificaciones(limite)                     -> lista recientes
  contar_no_leidas()                                 -> int
  marcar_leida(id)                                   -> marca una
  marcar_todas_leidas()                              -> marca todas
=============================================================================
"""

from __future__ import annotations

import logging
from datetime import datetime

import streamlit as st

logger = logging.getLogger(__name__)


def _admin_client():
    from backend.database import _get_admin_client
    return _get_admin_client()


TABLA = "notificaciones"


# ── Escritura (siempre con service role para saltar RLS) ────────────────

def crear_notificacion(
    tipo: str,
    titulo: str,
    mensaje: str = "",
    icono: str = "notifications",
) -> bool:
    try:
        _admin_client().table(TABLA).insert({
            "tipo": tipo,
            "titulo": titulo[:200],
            "mensaje": mensaje[:500],
            "icono": icono,
            "leida": False,
        }).execute()
        _limpiar_cache()
        return True
    except Exception as e:
        logger.warning(f"No se pudo crear notificación: {e}")
        return False


# ── Lectura ─────────────────────────────────────────────────────────────

@st.cache_data(ttl=30)
def obtener_notificaciones(_dummy: str = "", limite: int = 30) -> list[dict]:
    try:
        res = _admin_client().table(TABLA)\
            .select("*")\
            .order("created_at", desc=True)\
            .limit(limite)\
            .execute()
        return res.data or []
    except Exception as e:
        logger.warning(f"Error al obtener notificaciones: {e}")
        return []


@st.cache_data(ttl=15)
def contar_no_leidas(_dummy: str = "") -> int:
    try:
        res = _admin_client().table(TABLA)\
            .select("id", count="exact")\
            .eq("leida", False)\
            .execute()
        return res.count or 0
    except Exception as e:
        logger.warning(f"Error al contar notificaciones: {e}")
        return 0


# ── Acciones ────────────────────────────────────────────────────────────

def marcar_leida(notif_id: str) -> bool:
    try:
        _admin_client().table(TABLA)\
            .update({"leida": True})\
            .eq("id", notif_id)\
            .execute()
        _limpiar_cache()
        return True
    except Exception as e:
        logger.warning(f"Error al marcar notificación como leída: {e}")
        return False


def marcar_todas_leidas() -> bool:
    try:
        _admin_client().table(TABLA)\
            .update({"leida": True})\
            .eq("leida", False)\
            .execute()
        _limpiar_cache()
        return True
    except Exception as e:
        logger.warning(f"Error al marcar todas como leídas: {e}")
        return False


def _limpiar_cache():
    try:
        obtener_notificaciones.clear()
        contar_no_leidas.clear()
    except Exception:
        pass


# ── Helpers para crear notificaciones desde otros módulos ───────────────

def notificar_jugador_registrado(nombre: str, categoria: str = "") -> bool:
    extra = f" en {categoria}" if categoria else ""
    return crear_notificacion(
        tipo="jugador_registrado",
        titulo=f"Nuevo jugador: {nombre}",
        mensaje=f"{nombre} fue registrado{extra}.",
        icono="person_add",
    )


def notificar_comprobante_pendiente(apoderado: str, jugador: str, mes: str = "") -> bool:
    periodo = f" ({mes})" if mes else ""
    return crear_notificacion(
        tipo="comprobante_pendiente",
        titulo=f"Comprobante por revisar",
        mensaje=f"{apoderado} envió un comprobante de pago para {jugador}{periodo}.",
        icono="receipt_long",
    )


def notificar_carga_masiva(tipo_entidad: str, cantidad: int) -> bool:
    return crear_notificacion(
        tipo="carga_masiva",
        titulo=f"Carga masiva: {cantidad} {tipo_entidad}",
        mensaje=f"Se cargaron {cantidad} {tipo_entidad} mediante carga masiva.",
        icono="upload_file",
    )


def notificar_pago_registrado(jugador: str, monto: str, concepto: str = "") -> bool:
    return crear_notificacion(
        tipo="pago_registrado",
        titulo=f"Pago registrado: {jugador}",
        mensaje=f"Se registró un pago de {monto} ({concepto}) para {jugador}.",
        icono="payments",
    )


def notificar_inscripcion_nueva(nombre_apoderado: str, jugadores: int = 1) -> bool:
    pl = "jugador" if jugadores == 1 else "jugadores"
    return crear_notificacion(
        tipo="inscripcion_nueva",
        titulo=f"Nueva pre-inscripción",
        mensaje=f"{nombre_apoderado} envió una solicitud de inscripción ({jugadores} {pl}).",
        icono="how_to_reg",
    )
