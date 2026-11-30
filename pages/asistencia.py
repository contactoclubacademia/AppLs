"""
=============================================================================
 MODULO: CONTROL DE ASISTENCIA
=============================================================================
Modulo: toma de asistencia por fecha y categoria (Administrador y Profesor) e
historial mensual con filtros sin pérdida de vista.
=============================================================================
"""

import io
from datetime import date
from html import escape as html_escape

import pandas as pd
import streamlit as st

from backend.database import (
    guardar_asistencia,
    obtener_asistencia,
    obtener_asistencia_general,
    obtener_categorias,
    obtener_horarios_categoria,
    obtener_jugadores,
)
from backend.utils import MESES, verificar_permisos

_OPCIONES_ESTADO = ["Presente", "Ausente", "Justificado"]

_SVG_GRUPO = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>'
    '<circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/>'
    '<path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>'
)
_SVG_CHECK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>'
)
_SVG_CRUZ = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/>'
    '<line x1="6" y1="6" x2="18" y2="18"/></svg>'
)
_SVG_BARRAS = (
    '<svg viewBox="0 0 24 24" fill="currentColor">'
    '<rect x="3" y="12" width="4" height="9" rx="1"/>'
    '<rect x="10" y="7" width="4" height="14" rx="1"/>'
    '<rect x="17" y="3" width="4" height="18" rx="1"/></svg>'
)

_ASISTENCIA_CSS = """
<style>
/* ==================== KPI CARDS (4 TARJETAS) ==================== */
.asist-kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 14px;
    margin: 6px 0 18px 0;
}
.asist-kpi-card {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 14px 16px;
    border-radius: 14px;
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.05);
    min-height: 78px;
}
.asist-kpi-total {
    background: linear-gradient(135deg, #F1F3F6 0%, #DFE3EA 100%);
    border: 1px solid #D1D6DF;
}
.asist-kpi-pres {
    background: linear-gradient(135deg, #E2F7E7 0%, #B8EBC5 100%);
    border: 1px solid #9ADFA9;
}
.asist-kpi-aus {
    background: linear-gradient(135deg, #FDE2E2 0%, #FEF0C7 100%);
    border: 1px solid #F6CACA;
}
.asist-kpi-pct {
    background: linear-gradient(135deg, #EAD8DB 0%, #DCBFC4 100%);
    border: 1px solid #CEA8AF;
}
.asist-kpi-icon {
    width: 44px;
    height: 44px;
    border-radius: 11px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    background: rgba(255, 255, 255, 0.65);
    border: 1px solid rgba(255, 255, 255, 0.75);
}
.asist-kpi-icon svg { width: 22px; height: 22px; }
.asist-kpi-total .asist-kpi-icon { color: #4B5563; }
.asist-kpi-pres  .asist-kpi-icon { color: #15803D; }
.asist-kpi-aus   .asist-kpi-icon { color: #B91C1C; }
.asist-kpi-pct   .asist-kpi-icon { color: #7F1D1D; }

.asist-kpi-body { flex: 1; min-width: 0; }
.asist-kpi-label {
    font-size: 12.5px;
    font-weight: 500;
    color: #374151;
    line-height: 1.25;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.asist-kpi-pres .asist-kpi-label { color: #166534; }
.asist-kpi-aus  .asist-kpi-label { color: #7F1D1D; }
.asist-kpi-pct  .asist-kpi-label { color: #4C1118; }

.asist-kpi-val {
    font-size: 24px;
    font-weight: 800;
    color: #111827;
    line-height: 1.15;
    margin-top: 2px;
}
.asist-kpi-pres .asist-kpi-val { color: #14532D; }
.asist-kpi-aus  .asist-kpi-val { color: #7F1D1D; }

.asist-kpi-pct-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
}
.asist-kpi-pct-num {
    font-size: 20px;
    font-weight: 800;
    color: #2A0A0E;
}
.asist-kpi-bar-track {
    width: 100%;
    height: 8px;
    border-radius: 99px;
    background: rgba(255, 255, 255, 0.72);
    margin-top: 8px;
    overflow: hidden;
}
.asist-kpi-bar-fill {
    height: 100%;
    border-radius: 99px;
    background: linear-gradient(90deg, #8E0B20 0%, #B91C1C 100%);
    transition: width 0.25s ease;
}

/* ==================== CONTROLES SUPERIORES ==================== */
.st-key-asist_horario_pop button {
    background: #FFFFFF !important;
    color: #1F2937 !important;
    border: 1.5px solid #D1D5DB !important;
    border-radius: 10px !important;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.05) !important;
    font-weight: 600 !important;
}
.st-key-asist_horario_pop button:hover {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF9FA !important;
}
.st-key-asist_horario_pop button p,
.st-key-asist_horario_pop button span {
    color: inherit !important;
}
/* Borde consistente para el selector de fecha y el buscador con ícono interno */
div[data-testid="stDateInput"] [data-baseweb="input"] {
    border-radius: 8px !important;
    border: 1.5px solid #E2E4E8 !important;
    background: #FFFFFF !important;
}
div[data-testid="stDateInput"] input {
    border: none !important;
}
.st-key-asist_buscador [data-testid="stTextInputRootElement"] {
    border-radius: 10px !important;
    border: 1.5px solid #D9DCE3 !important;
    background: #F9FAFB !important;
    padding-left: 10px !important;
    align-items: center !important;
}
.st-key-asist_buscador [data-baseweb="base-input"],
.st-key-asist_buscador input {
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
}
.st-key-asist_buscador input {
    padding-left: 4px !important;
}

/* ==================== TARJETA DE PLANTILLA ==================== */
.st-key-asist_roster_card {
    background: #FFFFFF !important;
    border-radius: 16px !important;
    border: 1px solid #E2E4E8 !important;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.05) !important;
    padding: 8px 10px !important;
}
.asist-card-title {
    font-size: 19px;
    font-weight: 700;
    color: #111827;
    margin: 0;
    line-height: 1.3;
}

/* Botones masivos Todos Presentes / Todos Ausentes */
.st-key-btn_all_pres button {
    background: #ECFDF5 !important;
    color: #166534 !important;
    border: 1.5px solid #86EFAC !important;
    border-radius: 999px !important;
    padding: 6px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
.st-key-btn_all_pres button:hover {
    background: #D1FAE5 !important;
    border-color: #22C55E !important;
    transform: none !important;
}
.st-key-btn_all_aus button {
    background: #FEF2F2 !important;
    color: #991B1B !important;
    border: 1.5px solid #FCA5A5 !important;
    border-radius: 999px !important;
    padding: 6px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
.st-key-btn_all_aus button:hover {
    background: #FEE2E2 !important;
    border-color: #EF4444 !important;
    transform: none !important;
}
.st-key-btn_all_pres button p, .st-key-btn_all_pres button span,
.st-key-btn_all_aus  button p, .st-key-btn_all_aus  button span {
    color: inherit !important;
    font-size: 13px !important;
    white-space: nowrap !important;
}

/* ==================== FILA DE JUGADOR ==================== */
.asist-player-cell {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 4px 0;
}
.asist-avatar {
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: #EFE4E6;
    color: #6E1423;
    font-weight: 700;
    font-size: 13px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    letter-spacing: 0.4px;
}
.asist-player-text {
    min-width: 0;
    font-size: 14.5px;
    color: #1F2937;
    line-height: 1.35;
}
.asist-player-name { font-weight: 600; color: #111827; }
.asist-player-rut  { font-weight: 400; color: #4B5563; font-size: 13.5px; }
.asist-row-sep {
    border: none;
    border-top: 1px solid #F0F1F4;
    margin: 6px 0;
}

/* ==================== SEGMENTED CONTROL 3 ESTADOS ==================== */
.st-key-asist_roster_card div:has(> button[data-testid^="stBaseButton-segmented_control"]) {
    background: #FAF8F8;
    border: 1px solid #E2DADA;
    border-radius: 10px;
    padding: 2px;
    gap: 2px !important;
    width: 100%;
    display: flex !important;
}
.st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"] {
    flex: 1 1 0 !important;
    border-radius: 8px !important;
    border: none !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    padding: 5px 10px !important;
    min-height: 34px !important;
    box-shadow: none !important;
    background: transparent !important;
    color: #4B5563 !important;
}
.st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"] p {
    color: inherit !important;
    font-size: 13px !important;
    margin: 0 !important;
}
/* Colores de estado activo por posición: 1=Presente, 2=Ausente, 3=Justificado */
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(1) {
    background: #2E6F40 !important;
    color: #FFFFFF !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_control"]:nth-child(1) {
    background: #E7F6EC !important;
    color: #166534 !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(2) {
    background: #7F0E20 !important;
    color: #FFFFFF !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(3) {
    background: #B45309 !important;
    color: #FFFFFF !important;
}

/* ==================== BARRA INFERIOR GUARDAR ==================== */
.asist-footer-count {
    font-size: 13.5px;
    color: #4B5563;
    font-weight: 500;
    padding-top: 8px;
}
.st-key-btn_guardar_asist button {
    background: linear-gradient(135deg, #8E0B20 0%, #680717 100%) !important;
    border-radius: 10px !important;
    font-weight: 700 !important;
    padding: 10px 22px !important;
}

/* ==================== RESPONSIVE (TABLET Y MÓVIL) ==================== */
@media (max-width: 960px) {
    .asist-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
    }
}
@media (max-width: 640px) {
    .asist-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 14px;
    }
    .asist-kpi-card {
        padding: 10px 12px;
        gap: 10px;
        min-height: 68px;
    }
    .asist-kpi-icon { width: 36px; height: 36px; }
    .asist-kpi-icon svg { width: 18px; height: 18px; }
    .asist-kpi-label { font-size: 11px; }
    .asist-kpi-val, .asist-kpi-pct-num { font-size: 19px; }
    .asist-card-title { font-size: 16px; margin-bottom: 4px; }
    /* En celular: título y buscador arriba a lo ancho, botones Todos Presentes/Ausentes lado a lado */
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 10px !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(1),
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(2) {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(3),
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(4) {
        flex: 1 1 calc(50% - 5px) !important;
        max-width: calc(50% - 5px) !important;
        min-width: 0 !important;
    }
    .st-key-btn_all_pres button, .st-key-btn_all_aus button {
        padding: 7px 8px !important;
        font-size: 12px !important;
    }
    .st-key-btn_all_pres button p, .st-key-btn_all_aus button p {
        font-size: 12px !important;
    }
    .asist-player-cell { gap: 10px; padding: 6px 0 2px 0; }
    .asist-avatar { width: 34px; height: 34px; font-size: 12px; }
    .asist-player-text { font-size: 14px; }
    .asist-player-rut { display: block; font-size: 12px; }
    .st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"] {
        min-height: 40px !important;
        font-size: 12.5px !important;
    }
    .asist-footer-count { text-align: center; padding-bottom: 4px; }
}
</style>
"""


def _iniciales(nombre: str) -> str:
    """Devuelve 2 iniciales representativas para el avatar circular."""
    partes = [p for p in str(nombre or "").strip().split() if p]
    if not partes:
        return "--"
    if len(partes) == 1:
        return partes[0][:2].upper()
    if len(partes) >= 4:
        return f"{partes[0][0]}{partes[2][0]}".upper()
    return f"{partes[0][0]}{partes[1][0]}".upper()


def _render_kpi_cards(
    total: int,
    presentes: int,
    ausentes_justif: int,
    pct: int,
    label_total: str = "Total Plantilla:",
    label_aus: str = "Ausentes / Justif.:",
) -> None:
    """Renderiza las 4 tarjetas de resumen con íconos SVG y barra de progreso."""
    st.markdown(
        f"""
        <div class="asist-kpi-grid">
            <div class="asist-kpi-card asist-kpi-total">
                <div class="asist-kpi-icon">{_SVG_GRUPO}</div>
                <div class="asist-kpi-body">
                    <div class="asist-kpi-label">{html_escape(label_total)}</div>
                    <div class="asist-kpi-val">{total}</div>
                </div>
            </div>
            <div class="asist-kpi-card asist-kpi-pres">
                <div class="asist-kpi-icon">{_SVG_CHECK}</div>
                <div class="asist-kpi-body">
                    <div class="asist-kpi-label">Presentes:</div>
                    <div class="asist-kpi-val">{presentes}</div>
                </div>
            </div>
            <div class="asist-kpi-card asist-kpi-aus">
                <div class="asist-kpi-icon">{_SVG_CRUZ}</div>
                <div class="asist-kpi-body">
                    <div class="asist-kpi-label">{html_escape(label_aus)}</div>
                    <div class="asist-kpi-val">{ausentes_justif}</div>
                </div>
            </div>
            <div class="asist-kpi-card asist-kpi-pct">
                <div class="asist-kpi-icon">{_SVG_BARRAS}</div>
                <div class="asist-kpi-body">
                    <div class="asist-kpi-pct-head">
                        <span class="asist-kpi-label">% Asistencia:</span>
                        <span class="asist-kpi-pct-num">{pct}%</span>
                    </div>
                    <div class="asist-kpi-bar-track">
                        <div class="asist-kpi-bar-fill" style="width: {pct}%;"></div>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_horario_popover(cat_id: str, cat_nombre: str) -> None:
    """Muestra el horario semanal en un popover compacto sin desplazar la lista."""
    with st.popover("Ver Horario Semanal", icon=":material/calendar_month:", width="stretch", key="asist_horario_pop"):
        st.markdown(f"**Horario · {html_escape(cat_nombre)}**")
        horarios = obtener_horarios_categoria(cat_id)
        if not horarios:
            st.info("Esta categoría no tiene un horario configurado.")
            return
        dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        for i, nombre_dia in enumerate(dias, start=1):
            bloques = [h for h in horarios if h["dia_semana"] == i]
            if bloques:
                texto = ", ".join(f"{str(h['hora_inicio'])[:5]}–{str(h['hora_fin'])[:5]}" for h in bloques)
                st.write(f"**{nombre_dia}:** {texto}")


def _sincronizar_borrador(cat_id: str, fecha_str: str, jugadores: list) -> None:
    """Inicializa o actualiza el borrador de asistencia en session_state."""
    ctx = (cat_id, fecha_str)
    if st.session_state.get("asist_ctx") != ctx:
        previa = {
            a["jugador_id"]: a
            for a in obtener_asistencia(fecha_str, cat_id)
        }
        borrador = {}
        for j in jugadores:
            jid = j["id"]
            reg = previa.get(jid, {})
            est = reg.get("estado", "Presente")
            if est not in _OPCIONES_ESTADO:
                est = "Presente"
            borrador[jid] = {
                "estado": est,
                "obs": reg.get("observacion") or "",
            }
        st.session_state["asist_ctx"] = ctx
        st.session_state["asist_draft"] = borrador
        st.session_state["asist_ver"] = st.session_state.get("asist_ver", 0) + 1
    else:
        borrador = st.session_state.setdefault("asist_draft", {})
        for j in jugadores:
            if j["id"] not in borrador:
                borrador[j["id"]] = {"estado": "Presente", "obs": ""}


def _actualizar_estado_jugador(jid: str, widget_key: str) -> None:
    """Callback al cambiar el segmented_control de un jugador."""
    val = st.session_state.get(widget_key)
    borrador = st.session_state.get("asist_draft", {})
    if jid in borrador:
        if val in _OPCIONES_ESTADO:
            borrador[jid]["estado"] = val
        else:
            st.session_state[widget_key] = borrador[jid]["estado"]


def _actualizar_obs_jugador(jid: str, widget_key: str) -> None:
    """Callback al editar la observación de un jugador."""
    borrador = st.session_state.get("asist_draft", {})
    if jid in borrador:
        borrador[jid]["obs"] = st.session_state.get(widget_key, "")


def _render_tomar_asistencia(categorias: list) -> None:
    """Vista principal de toma de asistencia por categoría y fecha."""
    c_cat, c_fecha, c_hor = st.columns([2.2, 1.6, 1.4], vertical_alignment="bottom")
    with c_cat:
        cat_sel = st.selectbox(
            "Seleccionar Categoría",
            categorias,
            format_func=lambda x: x["nombre"] if isinstance(x, dict) else x,
            key="asist_cat_sel",
        )
    with c_fecha:
        fecha_sel = st.date_input(
            "Fecha de asistencia",
            value=date.today(),
            format="DD/MM/YYYY",
            key="asist_fecha_sel",
        )

    if not cat_sel or not isinstance(cat_sel, dict):
        return

    cat_id = cat_sel["id"]
    cat_nombre = cat_sel["nombre"]
    fecha_str = fecha_sel.strftime("%Y-%m-%d")

    with c_hor:
        _render_horario_popover(cat_id, cat_nombre)

    jugadores = sorted(obtener_jugadores(cat_id), key=lambda x: x.get("nombre", "").lower())
    if not jugadores:
        st.info(f"No hay jugadores registrados en la categoría {cat_nombre}.")
        return

    _sincronizar_borrador(cat_id, fecha_str, jugadores)
    borrador = st.session_state["asist_draft"]
    ver = st.session_state.get("asist_ver", 0)

    # Calcular KPIs en vivo usando todo el plantel de la categoría
    total = len(jugadores)
    presentes = sum(1 for j in jugadores if borrador[j["id"]]["estado"] == "Presente")
    ausentes_justif = total - presentes
    pct = round((presentes / total) * 100) if total else 0

    _render_kpi_cards(total, presentes, ausentes_justif, pct)

    with st.container(border=True, key="asist_roster_card"):
        h_title, h_busq, h_pres, h_aus = st.columns([2.1, 1.9, 1.15, 1.15], vertical_alignment="center")
        with h_title:
            st.markdown(f'<p class="asist-card-title">Plantilla - {html_escape(cat_nombre)}</p>', unsafe_allow_html=True)
        with h_busq:
            busqueda = st.text_input(
                "Buscador",
                placeholder="Buscador",
                icon=":material/search:",
                label_visibility="collapsed",
                key="asist_buscador",
            )
        with h_pres:
            if st.button("Todos Presentes", icon=":material/check:", width="stretch", key="btn_all_pres"):
                for j in jugadores:
                    borrador[j["id"]]["estado"] = "Presente"
                st.session_state["asist_ver"] = ver + 1
                st.rerun()
        with h_aus:
            if st.button("Todos Ausentes", icon=":material/close:", width="stretch", key="btn_all_aus"):
                for j in jugadores:
                    borrador[j["id"]]["estado"] = "Ausente"
                st.session_state["asist_ver"] = ver + 1
                st.rerun()

        st.markdown('<hr class="asist-row-sep">', unsafe_allow_html=True)

        termino = (busqueda or "").strip().lower()
        if termino:
            filtrados = [
                j for j in jugadores
                if termino in str(j.get("nombre", "")).lower()
                or termino in str(j.get("rut", "")).lower()
            ]
        else:
            filtrados = jugadores

        if not filtrados:
            st.info("No se encontraron jugadores que coincidan con la búsqueda.")
        else:
            for idx, j in enumerate(filtrados):
                jid = j["id"]
                nombre = j.get("nombre", "Sin Nombre")
                rut = j.get("rut", "")
                ini = _iniciales(nombre)

                col_p, col_est, col_obs = st.columns([4.0, 3.3, 2.3], vertical_alignment="center")
                with col_p:
                    st.markdown(
                        f"""
                        <div class="asist-player-cell">
                            <div class="asist-avatar">{html_escape(ini)}</div>
                            <div class="asist-player-text">
                                <span class="asist-player-name">{html_escape(nombre)}</span>
                                <span class="asist-player-rut"> (RUT: {html_escape(rut)})</span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with col_est:
                    seg_key = f"seg_{ver}_{jid}"
                    st.segmented_control(
                        "Estado",
                        options=_OPCIONES_ESTADO,
                        default=borrador[jid]["estado"],
                        required=True,
                        label_visibility="collapsed",
                        width="stretch",
                        key=seg_key,
                        on_change=_actualizar_estado_jugador,
                        args=(jid, seg_key),
                    )
                with col_obs:
                    obs_key = f"obs_{ver}_{jid}"
                    st.text_input(
                        "Observación",
                        value=borrador[jid]["obs"],
                        placeholder="Observación (ej. Lesión)...",
                        label_visibility="collapsed",
                        key=obs_key,
                        on_change=_actualizar_obs_jugador,
                        args=(jid, obs_key),
                    )

                if idx < len(filtrados) - 1:
                    st.markdown('<hr class="asist-row-sep">', unsafe_allow_html=True)

    f_left, f_right = st.columns([3, 1.3], vertical_alignment="center")
    with f_left:
        st.markdown(
            f'<div class="asist-footer-count">Mostrando {len(filtrados)} de {total} jugadores</div>',
            unsafe_allow_html=True,
        )
    with f_right:
        if st.button("Guardar Asistencia", icon=":material/save:", type="primary", width="stretch", key="btn_guardar_asist"):
            registros = [
                {
                    "jugador_id": j["id"],
                    "estado": borrador[j["id"]]["estado"],
                    "observacion": borrador[j["id"]]["obs"],
                }
                for j in jugadores
            ]
            if guardar_asistencia(fecha_str, cat_id, registros):
                st.session_state.msg_asistencia_exito = (
                    f"Asistencia del {fecha_sel.strftime('%d/%m/%Y')} para {cat_nombre} guardada correctamente."
                )
                st.session_state.pop("asist_ctx", None)
                st.rerun()


def _render_historial_asistencia(categorias: list) -> None:
    """Vista de historial mensual; los filtros mantienen la pantalla activa."""
    with st.container(border=True):
        st.subheader(":material/history: Historial y Estadísticas Mensuales")

        mes_actual = date.today().month
        anio_actual = date.today().year
        cf1, cf2, cf3 = st.columns([1, 1, 1.4])
        with cf1:
            mes_str = st.selectbox("Mes", MESES, index=mes_actual - 1, key="hist_mes_sel")
        with cf2:
            anio_str = st.selectbox("Año", [anio_actual, anio_actual - 1], key="hist_anio_sel")
        with cf3:
            cat_hist = st.selectbox(
                "Categoría",
                ["Todas"] + categorias,
                format_func=lambda x: x["nombre"] if isinstance(x, dict) else x,
                key="hist_cat",
            )

        mes_idx = MESES.index(mes_str) + 1
        historial_mes = obtener_asistencia_general(mes=mes_idx, anio=int(anio_str))

        if cat_hist != "Todas" and isinstance(cat_hist, dict):
            historial_mes = [h for h in historial_mes if h.get("categoria") == cat_hist["nombre"]]

        if not historial_mes:
            st.info("No hay registros de asistencia para los filtros seleccionados.")
            return

        jugadores_unicos = sorted(
            {f"{h['jugador_nombre']} - {h['jugador_rut']}" for h in historial_mes}
        )
        jugador_filtro = st.selectbox(
            "Buscar por jugador",
            options=jugadores_unicos,
            index=None,
            placeholder="Todos los jugadores (escribe nombre o RUT)...",
            key="hist_jugador_filtro",
        )

        if jugador_filtro:
            historial_mes = [
                h for h in historial_mes
                if f"{h['jugador_nombre']} - {h['jugador_rut']}" == jugador_filtro
            ]

        if not historial_mes:
            st.warning("No hay registros que coincidan con estos filtros en el mes seleccionado.", icon=":material/warning:")
            return

    total_reg = len(historial_mes)
    total_presentes = sum(1 for h in historial_mes if h.get("estado") == "Presente")
    total_aus_just = total_reg - total_presentes
    pct = round((total_presentes / total_reg) * 100) if total_reg else 0
    _render_kpi_cards(
        total_reg,
        total_presentes,
        total_aus_just,
        pct,
        label_total="Total Registros:",
        label_aus="Ausentes / Justif.:",
    )

    with st.container(border=True):
        tiene_obs = any(bool(h.get("observacion")) for h in historial_mes)
        cols = ["fecha", "jugador_nombre", "jugador_rut", "categoria", "estado"]
        nombres_cols = ["Fecha", "Jugador", "RUT", "Categoría", "Estado"]
        if tiene_obs:
            cols.append("observacion")
            nombres_cols.append("Observación")

        df_historial = pd.DataFrame(historial_mes)[cols]
        df_historial.columns = nombres_cols
        df_historial = df_historial.sort_values(by=["Fecha", "Jugador"], ascending=[False, True])

        st.dataframe(df_historial, width="stretch", hide_index=True)

        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
            df_historial.to_excel(writer, index=False, sheet_name="Asistencia")

        st.download_button(
            label=":material/download: Descargar Historial en Excel",
            data=excel_buffer.getvalue(),
            file_name=f"Historial_Asistencia_{mes_str}_{anio_str}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="secondary",
        )


def render_asistencia() -> None:
    """Modulo: toma de asistencia por fecha y categoria (Administrador y Profesor)."""
    if not verificar_permisos("Control de Asistencia"):
        return

    st.markdown(_ASISTENCIA_CSS, unsafe_allow_html=True)
    st.title(":material/calendar_check: Control de Asistencia")

    if "msg_asistencia_exito" in st.session_state:
        st.success(st.session_state.msg_asistencia_exito, icon=":material/check_circle:")
        del st.session_state.msg_asistencia_exito

    categorias = obtener_categorias()
    if not categorias:
        st.warning("No hay categorías creadas. Ve a 'Categorías' para crear una.")
        return

    # Selector de vista persistente: evita volver a 'Tomar Asistencia' al filtrar en Historial
    vista = st.segmented_control(
        "Vista",
        options=["Tomar Asistencia", "Historial de Asistencia"],
        default="Tomar Asistencia",
        required=True,
        label_visibility="collapsed",
        key="asistencia_vista",
    )

    if vista == "Historial de Asistencia":
        _render_historial_asistencia(categorias)
    else:
        _render_tomar_asistencia(categorias)


if __name__ == "__main__":
    if "authenticated" not in st.session_state or not st.session_state.authenticated:
        st.switch_page("app.py")
    else:
        render_asistencia()
