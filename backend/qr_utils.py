"""
=============================================================================
 UTILIDADES QR — ASISTENCIA DE PROFESORES (DINÁMICO CADA 2 MINUTOS)
=============================================================================
Generación de códigos QR dinámicos firmados con HMAC-SHA256 que rotan cada
2 minutos (120 s) por profesor, y decodificación robusta con OpenCV.
=============================================================================
"""

import functools
import hashlib
import hmac
import io
import logging
import time
import uuid
from typing import Optional

import numpy as np
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

_QR_PREFIX = "ALS-PROF"
QR_INTERVALO_SEG = 120   # El QR cambia automáticamente cada 2 minutos
_GRACIA_CAMBIO_SEG = 15  # Tolerancia breve justo al cruzar el cambio de ventana


def _clave_hmac() -> bytes:
    """Deriva la clave HMAC desde los secretos de la app para firmar códigos QR."""
    base = (
        st.secrets.get("SUPABASE_SERVICE_KEY", "")
        or st.secrets.get("SUPABASE_KEY", "")
        or "academia-la-serena-qr"
    )
    return hashlib.sha256(f"qr-asistencia-prof:{base.strip()}".encode("utf-8")).digest()


def obtener_ventana_qr(ahora: Optional[float] = None) -> int:
    """Retorna el identificador de ventana actual de 2 minutos."""
    ts = time.time() if ahora is None else ahora
    return int(ts) // QR_INTERVALO_SEG


def segundos_restantes_qr(ahora: Optional[float] = None) -> int:
    """Retorna cuántos segundos faltan para que cambie el código QR actual."""
    ts = time.time() if ahora is None else ahora
    transcurridos = int(ts) % QR_INTERVALO_SEG
    return QR_INTERVALO_SEG - transcurridos


def generar_codigo_qr_profesor(profesor_id: str, ventana: Optional[int] = None) -> str:
    """Genera el texto firmado para el QR de un profesor válido en la ventana de 2 minutos."""
    pid = str(profesor_id).strip()
    win = obtener_ventana_qr() if ventana is None else int(ventana)
    firma = hmac.new(
        _clave_hmac(), f"prof:{pid}:{win}".encode("utf-8"), hashlib.sha256
    ).hexdigest()[:16]
    return f"{_QR_PREFIX}:{pid}:{win}:{firma}"


def validar_codigo_qr_profesor_detallado(
    texto_qr: str, ahora: Optional[float] = None
) -> dict:
    """Valida firma HMAC y vigencia (2 min) de un QR escaneado.

    Retorna dict:
        {"valido": bool, "motivo": "ok" | "expirado" | "invalido", "profesor_id": Optional[str]}
    """
    if not texto_qr or not isinstance(texto_qr, str):
        return {"valido": False, "motivo": "invalido", "profesor_id": None}

    partes = texto_qr.strip().split(":")
    if len(partes) != 4 or partes[0] != _QR_PREFIX:
        return {"valido": False, "motivo": "invalido", "profesor_id": None}

    _, pid, win_str, firma_recibida = partes
    try:
        uuid.UUID(pid)
        win = int(win_str)
    except ValueError:
        return {"valido": False, "motivo": "invalido", "profesor_id": None}

    firma_esperada = hmac.new(
        _clave_hmac(), f"prof:{pid}:{win}".encode("utf-8"), hashlib.sha256
    ).hexdigest()[:16]
    if not hmac.compare_digest(firma_recibida.lower(), firma_esperada.lower()):
        return {"valido": False, "motivo": "invalido", "profesor_id": None}

    ts = time.time() if ahora is None else ahora
    win_actual = int(ts) // QR_INTERVALO_SEG
    seg_en_ventana = int(ts) % QR_INTERVALO_SEG

    if win == win_actual:
        return {"valido": True, "motivo": "ok", "profesor_id": pid}
    if win == win_actual - 1 and seg_en_ventana < _GRACIA_CAMBIO_SEG:
        return {"valido": True, "motivo": "ok", "profesor_id": pid}

    return {"valido": False, "motivo": "expirado", "profesor_id": pid}


def validar_codigo_qr_profesor(texto_qr: str, ahora: Optional[float] = None) -> Optional[str]:
    """Valida firma y vigencia; retorna el profesor_id si es válido o None."""
    res = validar_codigo_qr_profesor_detallado(texto_qr, ahora=ahora)
    return res["profesor_id"] if res["valido"] else None


def _cargar_fuente(size: int, bold: bool = False):
    """Carga una fuente TrueType legible si existe en el SO, con fallback seguro."""
    candidatas = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for nombre in candidatas:
        try:
            return ImageFont.truetype(nombre, size)
        except OSError:
            continue
    return ImageFont.load_default()


@functools.lru_cache(maxsize=64)
def _render_qr_card_cached(payload: str, nombre_profesor: str) -> bytes:
    """Renderiza y cachea en memoria el PNG del QR para la ventana actual."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#111827", back_color="#FFFFFF").convert("RGB")

    qr_w, qr_h = qr_img.size
    pad_x = 36
    header_h = 68
    footer_h = 74 if nombre_profesor else 32
    card_w = qr_w + pad_x * 2
    card_h = header_h + qr_h + footer_h

    card = Image.new("RGB", (card_w, card_h), "#FFFFFF")
    draw = ImageDraw.Draw(card)

    # Franja superior corporativa
    draw.rectangle([(0, 0), (card_w, header_h)], fill="#1A1A1E")
    draw.rectangle([(0, header_h - 4), (card_w, header_h)], fill="#C8102E")

    f_title = _cargar_fuente(19, bold=True)
    f_sub = _cargar_fuente(13, bold=False)
    f_name = _cargar_fuente(18, bold=True)

    draw.text((card_w / 2, 24), "ACADEMIA LA SERENA", fill="#FFFFFF", font=f_title, anchor="mm")
    draw.text((card_w / 2, 47), "QR DINÁMICO · ASISTENCIA PROFESOR", fill="#E5E7EB", font=f_sub, anchor="mm")

    card.paste(qr_img, (pad_x, header_h + 6))

    if nombre_profesor:
        nombre_limpio = str(nombre_profesor).strip()
        if len(nombre_limpio) > 34:
            nombre_limpio = nombre_limpio[:31] + "..."
        draw.text((card_w / 2, header_h + qr_h + 28), nombre_limpio, fill="#111827", font=f_name, anchor="mm")
        draw.text((card_w / 2, header_h + qr_h + 52), "Código temporal · cambia cada 2 minutos", fill="#6B7280", font=f_sub, anchor="mm")

    draw.rectangle([(0, 0), (card_w - 1, card_h - 1)], outline="#D1D5DB", width=2)

    buf = io.BytesIO()
    card.save(buf, format="PNG")
    return buf.getvalue()


@functools.lru_cache(maxsize=64)
def _render_qr_puro_cached(payload: str) -> bytes:
    """Renderiza y cachea un QR puro de alto contraste (negro sobre blanco) ideal para escaneo móvil."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    return buf.getvalue()


def generar_qr_puro_png(profesor_id: str, ventana: Optional[int] = None) -> bytes:
    """Genera el PNG limpio (solo QR) del profesor para la ventana de 2 minutos actual."""
    payload = generar_codigo_qr_profesor(profesor_id, ventana=ventana)
    return _render_qr_puro_cached(payload)


def generar_imagen_qr_png(
    profesor_id: str, nombre_profesor: str = "", ventana: Optional[int] = None
) -> bytes:
    """Genera el PNG del QR dinámico del profesor para la ventana de 2 minutos actual."""
    payload = generar_codigo_qr_profesor(profesor_id, ventana=ventana)
    return _render_qr_card_cached(payload, str(nombre_profesor or "").strip())


def decodificar_qr_imagen(imagen_bytes: bytes) -> Optional[str]:
    """Decodifica un código QR desde bytes de imagen (cámara o archivo) usando OpenCV."""
    try:
        import cv2

        pil_img = Image.open(io.BytesIO(imagen_bytes)).convert("RGB")
        rgb = np.array(pil_img)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        detector = cv2.QRCodeDetector()

        data, _, _ = detector.detectAndDecode(bgr)
        if data:
            return data.strip()

        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        data, _, _ = detector.detectAndDecode(gray)
        if data:
            return data.strip()

        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        data, _, _ = detector.detectAndDecode(enhanced)
        if data:
            return data.strip()

        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        data, _, _ = detector.detectAndDecode(thresh)
        if data:
            return data.strip()

        h, w = gray.shape[:2]
        for scale in (1.5, 0.5):
            resized = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
            data, _, _ = detector.detectAndDecode(resized)
            if data:
                return data.strip()

        return None
    except Exception as e:
        logger.error(f"Error al decodificar QR: {e}")
        return None
