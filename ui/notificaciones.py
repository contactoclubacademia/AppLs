"""
Panel de notificaciones del administrador (sidebar).

La parte visual vive aquí y no en app.py para poder probarla aparte con
datos de ejemplo. Los estilos están en ui/estilos.py (bloque NOTIFICACIONES),
todos colgados de la clase .st-key-panel_notif que Streamlit le pone al
expander por su key, así no tocan nada más del sidebar.
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape as html_escape
from typing import Callable

import streamlit as st

from backend.utils import a_hora_chile, hoy_chile

MAX_VISIBLES = 15

# Íconos Material (Apache 2.0) en SVG: el HTML de st.markdown no tiene la
# fuente de íconos de Streamlit, así que van dibujados.
_SVG = {
    "persona": "M15 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm-9-2V7H4v3H1v2h3v3h2v-3h3v-2H6zm9 4c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z",
    "documento": "M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z",
    "dinero": "M11.8 10.9c-2.27-.59-3-1.2-3-2.15 0-1.09 1.01-1.85 2.7-1.85 1.78 0 2.44.85 2.5 2.1h2.21c-.07-1.72-1.12-3.3-3.21-3.81V3h-3v2.16c-1.94.42-3.5 1.68-3.5 3.61 0 2.31 1.91 3.46 4.7 4.13 2.5.6 3 1.48 3 2.41 0 .69-.49 1.79-2.7 1.79-2.06 0-2.87-.92-2.98-2.1h-2.2c.12 2.19 1.76 3.42 3.68 3.83V21h3v-2.15c1.95-.37 3.5-1.5 3.5-3.55 0-2.84-2.43-3.81-4.7-4.4z",
    "subida": "M9 16h6v-6h4l-7-7-7 7h4zm-4 2h14v2H5z",
    "formulario": "M19 3h-4.18C14.4 1.84 13.3 1 12 1c-1.3 0-2.4.84-2.82 2H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 0c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm2 14H7v-2h7v2zm3-4H7v-2h10v2zm0-4H7V7h10v2z",
    "campana": "M12 22c1.1 0 2-.9 2-2h-4c0 1.1.89 2 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z",
    "check": "M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z",
}

# tipo -> (etiqueta, clase de color, ícono)
_TIPOS = {
    "jugador_registrado": ("Jugador", "azul", "persona"),
    "comprobante_pendiente": ("Comprobante", "ambar", "documento"),
    "pago_registrado": ("Pago", "verde", "dinero"),
    "carga_masiva": ("Carga masiva", "violeta", "subida"),
    "inscripcion_nueva": ("Inscripción", "rojo", "formulario"),
}


def _svg(nombre: str) -> str:
    return (
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        f'<path d="{_SVG.get(nombre, _SVG["campana"])}"/></svg>'
    )


def _tiempo_relativo(dt: datetime) -> str:
    """'hace 5 min', 'hace 3 h', 'ayer 14:32', '12/12 09:10' (hora de Chile)."""
    ahora = datetime.now(timezone.utc)
    segundos = int((ahora - dt).total_seconds())
    if segundos < 60:
        return "ahora"
    if segundos < 3600:
        return f"hace {segundos // 60} min"
    local = a_hora_chile(dt)
    if local is None:
        return ""
    dias = (hoy_chile() - local.date()).days
    if dias <= 0:
        return f"hace {segundos // 3600} h"
    if dias == 1:
        return f"ayer {local:%H:%M}"
    if local.year == hoy_chile().year:
        return f"{local:%d/%m %H:%M}"
    return f"{local:%d/%m/%Y}"


def _grupo(dt_local: datetime | None) -> str:
    if dt_local is None:
        return "Anteriores"
    dias = (hoy_chile() - dt_local.date()).days
    if dias <= 0:
        return "Hoy"
    if dias == 1:
        return "Ayer"
    if dias < 7:
        return "Esta semana"
    return "Anteriores"


def tarjeta_html(n: dict) -> str:
    """HTML de una notificación. Título y mensaje se escapan: traen nombres
    escritos por terceros (formulario público, apoderados)."""
    etiqueta, color, icono = _TIPOS.get(n.get("tipo") or "", ("Aviso", "gris", "campana"))
    leida = bool(n.get("leida"))
    titulo = html_escape(str(n.get("titulo") or ""))
    mensaje = html_escape(str(n.get("mensaje") or ""))

    hace, exacta = "", ""
    dt = a_hora_chile(n.get("created_at"))
    if dt is not None:
        hace = _tiempo_relativo(dt)
        exacta = f"{dt:%d/%m/%Y %H:%M}"

    estado = "ntf-leida" if leida else "ntf-nueva"
    msg = f'<div class="ntf-msg">{mensaje}</div>' if mensaje else ""
    return (
        f'<div class="ntf-card {estado} ntf-{color}" title="{exacta}">'
        f'<div class="ntf-ico">{_svg(icono)}</div>'
        '<div class="ntf-body">'
        f'<div class="ntf-meta"><span class="ntf-tipo">{etiqueta}</span>'
        f'<span class="ntf-hora">{hace}</span></div>'
        f'<div class="ntf-titulo">{titulo}</div>'
        f"{msg}"
        "</div></div>"
    )


def render_panel_notificaciones(
    notifs: list[dict],
    n_no_leidas: int,
    marcar_leida: Callable[[str], object],
    marcar_todas: Callable[[], object],
    expandido: bool = False,
) -> None:
    """Expander del sidebar con la bandeja de notificaciones."""
    if n_no_leidas:
        etiqueta = f"Notificaciones :red-badge[{n_no_leidas if n_no_leidas < 100 else '99+'}]"
        icono = ":material/notifications_active:"
    else:
        etiqueta = "Notificaciones"
        icono = ":material/notifications:"

    # Con key el expander conserva su estado aunque cambie la etiqueta: antes,
    # al marcar una como leída el contador cambiaba y el panel se cerraba.
    with st.expander(etiqueta, expanded=expandido, icon=icono, key="panel_notif"):
        cab = st.container(horizontal=True, vertical_alignment="center", key="notif_cabecera")
        with cab:
            if n_no_leidas:
                txt = "1 sin leer" if n_no_leidas == 1 else f"{n_no_leidas} sin leer"
                st.markdown(f'<span class="ntf-resumen">{txt}</span>', unsafe_allow_html=True)
                if st.button("Marcar todas", icon=":material/done_all:", type="tertiary",
                             key="btn_marcar_todas", help="Marcar todas como leídas"):
                    marcar_todas()
                    st.rerun()
            elif notifs:
                st.markdown('<span class="ntf-resumen">Todo al día</span>', unsafe_allow_html=True)

        if not notifs:
            st.markdown(
                '<div class="ntf-vacio">'
                f'<div class="ntf-vacio-ico">{_svg("check")}</div>'
                '<div class="ntf-vacio-titulo">Estás al día</div>'
                '<div class="ntf-vacio-texto">Aquí aparecerán los pagos, comprobantes '
                "e inscripciones nuevas.</div></div>",
                unsafe_allow_html=True,
            )
            return

        grupo_actual = None
        for n in notifs[:MAX_VISIBLES]:
            grupo = _grupo(a_hora_chile(n.get("created_at")))
            if grupo != grupo_actual:
                st.markdown(f'<div class="ntf-grupo">{grupo}</div>', unsafe_allow_html=True)
                grupo_actual = grupo

            with st.container(horizontal=True, vertical_alignment="center", gap="small",
                              key=f"ntf_fila_{n['id']}"):
                st.markdown(tarjeta_html(n), unsafe_allow_html=True, width="stretch")
                if not n.get("leida"):
                    if st.button("", icon=":material/check:", type="tertiary",
                                 key=f"ml_{n['id']}", help="Marcar como leída"):
                        marcar_leida(n["id"])
                        st.rerun()

        if len(notifs) > MAX_VISIBLES:
            st.markdown(
                f'<div class="ntf-pie">Mostrando las {MAX_VISIBLES} más recientes</div>',
                unsafe_allow_html=True,
            )
