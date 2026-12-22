"""
=============================================================================
 MODULO: INICIO DEL PROFESOR (MOBILE-FIRST)
=============================================================================
Panel principal exclusivo para profesores, diseñado con prioridad móvil para
uso en cancha desde el teléfono: resumen del día, accesos rápidos lado a lado,
agenda semanal inteligente, categorías a cargo e historial propio en tarjetas.
=============================================================================
"""

from datetime import date, datetime
from html import escape as html_escape

import streamlit as st

from backend.database import (
    asistencia_profesores_habilitada,
    obtener_categorias,
    obtener_horarios_categoria,
    obtener_jugadores,
    obtener_mi_asistencia_profesor,
)
from backend.utils import MESES, hoy_chile

_DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_DIAS_CORTO = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
_REGISTROS_POR_PAGINA = 5

_SVG_CAT = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="2" width="6" height="5" rx="1"/>'
    '<rect x="2" y="17" width="6" height="5" rx="1"/>'
    '<rect x="9" y="17" width="6" height="5" rx="1"/>'
    '<rect x="16" y="17" width="6" height="5" rx="1"/>'
    '<path d="M12 7v5M5 17v-3h14v3M12 12v5"/></svg>'
)
_SVG_GRUPO = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>'
    '<circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/>'
    '<path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>'
)
_SVG_CAL = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="3" y="4" width="18" height="18" rx="2" ry="2"/>'
    '<line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/>'
    '<line x1="3" y1="10" x2="21" y2="10"/></svg>'
)
_SVG_BARRAS = (
    '<svg viewBox="0 0 24 24" fill="currentColor">'
    '<rect x="3" y="12" width="4" height="9" rx="1"/>'
    '<rect x="10" y="7" width="4" height="14" rx="1"/>'
    '<rect x="17" y="3" width="4" height="18" rx="1"/></svg>'
)

_INICIO_PROF_CSS = """
<style>
/* ==================== HERO DE BIENVENIDA ==================== */
.prof-hero {
    position: relative;
    overflow: hidden;
    background:
        radial-gradient(circle at 92% 18%, rgba(200, 16, 46, 0.32) 0%, transparent 52%),
        linear-gradient(145deg, #16161A 0%, #1F1216 60%, #2C1016 100%);
    border-radius: 18px;
    padding: 22px 24px;
    color: #FFFFFF;
    margin: 2px 0 14px 0;
    border-left: 5px solid #C8102E;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.14);
}
.prof-hero-top {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px 16px;
}
.prof-hero-kicker {
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    color: #FDA4AF;
    margin-bottom: 4px;
}
.prof-hero-title {
    font-size: 23px;
    font-weight: 800;
    color: #FFFFFF;
    margin: 0;
    line-height: 1.22;
}
.prof-hero-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 14px;
}
.prof-badge {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 12px;
    border-radius: 999px;
    font-size: 12.5px;
    font-weight: 600;
    line-height: 1.3;
}
.prof-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex-shrink: 0;
}
.prof-badge-ok   { background: rgba(34, 197, 94, 0.18); color: #BBF7D0; border: 1px solid rgba(74, 222, 128, 0.42); }
.prof-badge-ok .prof-dot   { background: #4ADE80; }
.prof-badge-warn { background: rgba(245, 158, 11, 0.20); color: #FDE68A; border: 1px solid rgba(251, 191, 36, 0.42); }
.prof-badge-warn .prof-dot { background: #FBBF24; }
.prof-badge-err  { background: rgba(239, 68, 68, 0.22); color: #FECACA; border: 1px solid rgba(248, 113, 113, 0.45); }
.prof-badge-err .prof-dot  { background: #F87171; }
.prof-badge-neu  { background: rgba(255, 255, 255, 0.10); color: #E5E7EB; border: 1px solid rgba(255, 255, 255, 0.20); }
.prof-badge-neu .prof-dot  { background: #9CA3AF; }

/* ==================== ACCESOS RÁPIDOS (SIEMPRE LADO A LADO) ==================== */
.st-key-prof_quick_actions [data-testid="stHorizontalBlock"] {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: 10px !important;
}
.st-key-prof_quick_actions [data-testid="stColumn"] {
    flex: 1 1 50% !important;
    width: 50% !important;
    min-width: 0 !important;
}
.st-key-prof_quick_actions button {
    min-height: 46px !important;
    border-radius: 12px !important;
    font-size: 13.5px !important;
    font-weight: 700 !important;
    padding: 8px 12px !important;
}

/* ==================== 4 KPI CARDS ==================== */
.prof-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 12px;
    margin: 10px 0 16px 0;
}
.prof-kpi-card {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 15px;
    border-radius: 14px;
    background: #FFFFFF;
    border: 1px solid #E4E6EB;
    box-shadow: 0 3px 12px rgba(0, 0, 0, 0.04);
    min-height: 76px;
}
.prof-kpi-card-pct {
    background: linear-gradient(135deg, #FBF2F4 0%, #F1DFE3 100%);
    border-color: #DEC1C7;
}
.prof-kpi-icon {
    width: 40px;
    height: 40px;
    border-radius: 11px;
    background: #F3F4F6;
    border: 1px solid #E5E7EB;
    color: #374151;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.prof-kpi-card-pct .prof-kpi-icon {
    background: rgba(255, 255, 255, 0.80);
    color: #991B1B;
}
.prof-kpi-icon svg { width: 20px; height: 20px; }
.prof-kpi-body { flex: 1; min-width: 0; }
.prof-kpi-label {
    font-size: 12px;
    font-weight: 500;
    color: #4B5563;
    line-height: 1.25;
}
.prof-kpi-val {
    font-size: 22px;
    font-weight: 800;
    color: #111827;
    line-height: 1.15;
    margin-top: 2px;
    font-variant-numeric: tabular-nums;
}
.prof-kpi-bar-track {
    width: 100%;
    height: 6px;
    border-radius: 99px;
    background: rgba(255, 255, 255, 0.80);
    margin-top: 6px;
    overflow: hidden;
}
.prof-kpi-bar-fill {
    height: 100%;
    border-radius: 99px;
    background: linear-gradient(90deg, #8E0B20 0%, #C8102E 100%);
}

/* ==================== SECCIÓN TARJETA ==================== */
.prof-sec-title {
    font-size: 16.5px;
    font-weight: 700;
    color: #111827;
    margin: 0 0 8px 0;
    display: flex;
    align-items: center;
    gap: 8px;
}

/* ==================== CATEGORIAS A CARGO ==================== */
.prof-cat-list {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 2px 0 12px 0;
}
.prof-cat-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 999px;
    padding: 5px 10px 5px 12px;
    font-size: 12.5px;
    font-weight: 600;
    color: #1F2937;
}
.prof-cat-count {
    background: #F6ECEE;
    color: #8E0B20;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
}

/* ==================== HORARIO SEMANAL (DESKTOP: 7 COLUMNAS) ==================== */
.prof-week-desktop {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(118px, 1fr));
    gap: 9px;
}
.prof-week-mobile {
    display: none;
}
.prof-day-col {
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    padding: 10px 8px;
    min-height: 104px;
    display: flex;
    flex-direction: column;
    gap: 6px;
}
.prof-day-col-hoy {
    background: #FFF8F9;
    border: 1.5px solid #C8102E;
    box-shadow: 0 3px 10px rgba(200, 16, 46, 0.10);
}
.prof-day-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 13px;
    font-weight: 700;
    color: #1F2937;
    padding-bottom: 4px;
    border-bottom: 1px solid #ECEEF2;
}
.prof-day-col-hoy .prof-day-head {
    color: #991B1B;
    border-bottom-color: #F4C7CE;
}
.prof-hoy-tag {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    background: #C8102E;
    color: #FFFFFF;
    padding: 2px 7px;
    border-radius: 999px;
}
.prof-blk {
    background: #FFFFFF;
    border: 1px solid #E5D6D9;
    border-left: 3px solid #C8102E;
    border-radius: 8px;
    padding: 6px 8px;
}
.prof-blk-time {
    font-size: 12px;
    font-weight: 700;
    color: #111827;
    line-height: 1.25;
}
.prof-blk-cat {
    font-size: 11.5px;
    color: #6B7280;
    margin-top: 2px;
    line-height: 1.2;
}
.prof-libre {
    font-size: 12px;
    color: #9CA3AF;
    text-align: center;
    margin: auto 0;
    padding: 10px 0;
}

/* ==================== HORARIO MÓVIL (AGENDA LIMPIA) ==================== */
.prof-mob-day {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 12px;
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    margin-bottom: 8px;
}
.prof-mob-day-hoy {
    background: #FFF6F7;
    border: 1.5px solid #C8102E;
}
.prof-mob-day-badge {
    min-width: 58px;
    text-align: center;
    padding: 6px 6px;
    border-radius: 9px;
    background: #FFFFFF;
    border: 1px solid #E2E4E8;
    font-size: 12px;
    font-weight: 800;
    color: #1F2937;
    flex-shrink: 0;
}
.prof-mob-day-hoy .prof-mob-day-badge {
    background: #C8102E;
    border-color: #C8102E;
    color: #FFFFFF;
}
.prof-mob-day-sub {
    display: block;
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.4px;
    text-transform: uppercase;
    opacity: 0.9;
    margin-top: 1px;
}
.prof-mob-blocks {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
}
.prof-mob-blk {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: #FFFFFF;
    border: 1px solid #ECEEF2;
    border-radius: 8px;
    padding: 6px 10px;
}
.prof-mob-blk-time {
    font-size: 12.5px;
    font-weight: 700;
    color: #111827;
    white-space: nowrap;
}
.prof-mob-blk-cat {
    font-size: 12px;
    font-weight: 600;
    color: #8E0B20;
    background: #FBF0F2;
    padding: 2px 8px;
    border-radius: 999px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.prof-mob-libres {
    font-size: 12px;
    color: #6B7280;
    background: #F3F4F6;
    border-radius: 9px;
    padding: 7px 12px;
    margin-top: 2px;
}

/* ==================== HISTORIAL PROPIO (TARJETAS LIMPIAS) ==================== */
.st-key-prof_hist_filtros [data-testid="stHorizontalBlock"] {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: 10px !important;
}
.st-key-prof_hist_filtros [data-testid="stColumn"] {
    flex: 1 1 50% !important;
    width: 50% !important;
    min-width: 0 !important;
}
.prof-stat-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 8px;
    margin: 8px 0 14px 0;
}
.prof-stat-pill {
    border-radius: 11px;
    padding: 9px 6px;
    text-align: center;
    border: 1px solid #E5E7EB;
    background: #F9FAFB;
}
.prof-stat-pill strong {
    display: block;
    font-size: 18px;
    font-weight: 800;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
}
.prof-stat-pill span {
    display: block;
    font-size: 11px;
    color: #4B5563;
    font-weight: 600;
    margin-top: 1px;
}
.prof-stat-pres { background: #ECFDF5; border-color: #A7F3D0; color: #166534; }
.prof-stat-aus  { background: #FEF2F2; border-color: #FECACA; color: #991B1B; }
.prof-stat-just { background: #FFFBEB; border-color: #FDE68A; color: #92400E; }

.prof-asist-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
}
.prof-asist-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 11px;
    background: #FAFAFB;
    border: 1px solid #ECEEF2;
}
.prof-asist-left {
    min-width: 0;
    flex: 1;
}
.prof-asist-fecha {
    font-size: 13.5px;
    font-weight: 700;
    color: #111827;
    line-height: 1.25;
}
.prof-asist-obs {
    font-size: 12px;
    color: #6B7280;
    margin-top: 2px;
    line-height: 1.3;
    word-break: break-word;
}
.prof-pill-est {
    display: inline-flex;
    align-items: center;
    padding: 4px 11px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    white-space: nowrap;
    flex-shrink: 0;
}
.prof-pill-pres { background: #DCFCE7; color: #166534; border: 1px solid #86EFAC; }
.prof-pill-aus  { background: #FEE2E2; color: #991B1B; border: 1px solid #FCA5A5; }
.prof-pill-just { background: #FEF3C7; color: #92400E; border: 1px solid #FCD34D; }

/* Paginación del historial de asistencia */
.st-key-prof_hist_pag {
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid #ECEEF2;
}
.st-key-prof_hist_pag [data-testid="stHorizontalBlock"] {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    align-items: center !important;
    gap: 8px !important;
}
.st-key-prof_hist_pag [data-testid="stColumn"]:nth-child(1),
.st-key-prof_hist_pag [data-testid="stColumn"]:nth-child(3) {
    flex: 1 1 0 !important;
    min-width: 0 !important;
}
.st-key-prof_hist_pag [data-testid="stColumn"]:nth-child(2) {
    flex: 1.4 1 0 !important;
    min-width: 0 !important;
}
.st-key-prof_hist_pag button {
    min-height: 38px !important;
    border-radius: 10px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    padding: 6px 10px !important;
    background: #FFFFFF !important;
    color: #1F2937 !important;
    border: 1.5px solid #D9DCE3 !important;
    box-shadow: none !important;
}
.st-key-prof_hist_pag button:hover:not(:disabled) {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF9FA !important;
}
.st-key-prof_hist_pag button:disabled {
    opacity: 0.45 !important;
    background: #F9FAFB !important;
    color: #9CA3AF !important;
    border-color: #E5E7EB !important;
}
.st-key-prof_hist_pag button p,
.st-key-prof_hist_pag button span {
    color: inherit !important;
    white-space: nowrap !important;
}
.prof-pag-info {
    text-align: center;
    line-height: 1.25;
}
.prof-pag-info strong {
    display: block;
    font-size: 13px;
    font-weight: 700;
    color: #111827;
    font-variant-numeric: tabular-nums;
}
.prof-pag-info span {
    display: block;
    font-size: 11.5px;
    color: #6B7280;
    margin-top: 2px;
    font-variant-numeric: tabular-nums;
}

/* ==================== ADAPTACIÓN MÓVIL (<= 640px) ==================== */
@media (max-width: 640px) {
    .prof-hero {
        padding: 16px 16px 15px 16px;
        border-radius: 16px;
        margin-bottom: 12px;
    }
    .prof-hero-title { font-size: 19px; }
    .prof-hero-badges { margin-top: 10px; gap: 6px; }
    .prof-badge { font-size: 11.5px; padding: 5px 10px; }

    .st-key-prof_quick_actions button {
        font-size: 12.5px !important;
        padding: 8px 8px !important;
        min-height: 46px !important;
    }

    .prof-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 8px;
        margin: 8px 0 12px 0;
    }
    .prof-kpi-card {
        padding: 11px 11px;
        gap: 9px;
        min-height: 68px;
        border-radius: 13px;
    }
    .prof-kpi-icon { width: 34px; height: 34px; border-radius: 9px; }
    .prof-kpi-icon svg { width: 17px; height: 17px; }
    .prof-kpi-label { font-size: 11px; }
    .prof-kpi-val { font-size: 19px; }

    .prof-week-desktop { display: none; }
    .prof-week-mobile  { display: block; }

    .prof-stat-strip { gap: 6px; }
    .prof-stat-pill { padding: 8px 4px; }
    .prof-stat-pill strong { font-size: 16px; }
    .prof-stat-pill span { font-size: 10px; }

    .st-key-prof_hist_pag button {
        font-size: 12px !important;
        padding: 6px 6px !important;
        min-height: 36px !important;
    }
    .prof-pag-info strong { font-size: 12px; }
    .prof-pag-info span { font-size: 10.5px; }
}
</style>
"""


def _ir_pagina_asistencia(nueva_pagina: int) -> None:
    """Actualiza la página activa del historial propio del profesor."""
    st.session_state["inicio_prof_hist_pag"] = nueva_pagina


def _formatear_fecha_legible(fecha_iso: str) -> str:
    """Convierte YYYY-MM-DD a 'Mar 01 Dic 2026' para lectura rápida en celular."""
    try:
        dt = datetime.strptime(str(fecha_iso).split("T")[0].split(" ")[0], "%Y-%m-%d").date()
        dia_txt = _DIAS_CORTO[dt.isoweekday() - 1]
        mes_txt = MESES[dt.month - 1][:3]
        return f"{dia_txt} {dt.day:02d} {mes_txt} {dt.year}"
    except Exception:
        return str(fecha_iso)


def render_inicio_profesor() -> None:
    """Panel principal del Profesor: resumen del día, horarios y asistencia propia."""
    user = st.session_state.user
    if user.get("rol") != "Profesor":
        st.error("Este módulo es exclusivo para profesores.", icon=":material/error:")
        return

    st.markdown(_INICIO_PROF_CSS, unsafe_allow_html=True)

    pid = user.get("id")
    nombre = user.get("nombre", "Profesor")
    hoy = hoy_chile()
    dia_hoy_idx = hoy.isoweekday()  # 1=Lunes .. 7=Domingo
    fecha_kicker = f"{_DIAS_SEMANA[dia_hoy_idx - 1]} {hoy.day} de {MESES[hoy.month - 1]}"

    # 1. Cargar categorías asignadas, jugadores y horarios
    todas_cats = obtener_categorias()
    mis_cats = [c for c in todas_cats if c.get("profesor_id") == pid]
    mis_cat_ids = {c["id"] for c in mis_cats}

    jugadores = obtener_jugadores()
    jugadores_por_cat: dict[str, int] = {}
    total_jugadores = 0
    for j in jugadores:
        if j.get("estado", "Activo") == "Activo" and j.get("categoria_id") in mis_cat_ids:
            total_jugadores += 1
            cid = j["categoria_id"]
            jugadores_por_cat[cid] = jugadores_por_cat.get(cid, 0) + 1

    bloques_por_dia: dict[int, list[dict]] = {d: [] for d in range(1, 8)}
    total_bloques = 0
    for cat in mis_cats:
        horarios = obtener_horarios_categoria(cat["id"])
        for h in horarios:
            d = int(h.get("dia_semana", 0))
            if 1 <= d <= 7:
                bloques_por_dia[d].append({
                    "hora_inicio": str(h.get("hora_inicio", ""))[:5],
                    "hora_fin": str(h.get("hora_fin", ""))[:5],
                    "categoria": cat.get("nombre", ""),
                })
                total_bloques += 1
    for d in bloques_por_dia:
        bloques_por_dia[d].sort(key=lambda x: x["hora_inicio"])

    bloques_hoy = bloques_por_dia.get(dia_hoy_idx, [])

    # 2. Cargar asistencia propia del mes actual
    asist_habilitada = asistencia_profesores_habilitada()
    asist_mes_actual = (
        obtener_mi_asistencia_profesor(pid, mes=hoy.month, anio=hoy.year)
        if asist_habilitada
        else []
    )
    fk_hoy = int(hoy.strftime("%Y%m%d"))
    reg_hoy = next((r for r in asist_mes_actual if r.get("fk_tiempo") == fk_hoy), None)
    estado_hoy = reg_hoy.get("estado") if reg_hoy else None

    tot_mes = len(asist_mes_actual)
    pres_mes = sum(1 for r in asist_mes_actual if r.get("estado") == "Presente")
    pct_mes = round((pres_mes / tot_mes) * 100) if tot_mes else 0

    if not asist_habilitada:
        badge_asist_html = '<span class="prof-badge prof-badge-neu"><span class="prof-dot"></span>Asistencia docente por activar</span>'
    elif estado_hoy == "Presente":
        badge_asist_html = '<span class="prof-badge prof-badge-ok"><span class="prof-dot"></span>Asistencia hoy: Presente</span>'
    elif estado_hoy == "Justificado":
        badge_asist_html = '<span class="prof-badge prof-badge-warn"><span class="prof-dot"></span>Asistencia hoy: Justificado</span>'
    elif estado_hoy == "Ausente":
        badge_asist_html = '<span class="prof-badge prof-badge-err"><span class="prof-dot"></span>Asistencia hoy: Ausente</span>'
    else:
        badge_asist_html = '<span class="prof-badge prof-badge-neu"><span class="prof-dot"></span>Asistencia hoy: Sin registrar</span>'

    if bloques_hoy:
        resumen_hoy = " · ".join(f"{b['categoria']} {b['hora_inicio']}–{b['hora_fin']}" for b in bloques_hoy)
        badge_clases_html = f'<span class="prof-badge prof-badge-ok"><span class="prof-dot"></span>Hoy: {html_escape(resumen_hoy)}</span>'
    else:
        badge_clases_html = '<span class="prof-badge prof-badge-neu"><span class="prof-dot"></span>Sin clases hoy</span>'

    # 3. Hero card
    st.markdown(
        f"""
        <div class="prof-hero">
            <div class="prof-hero-top">
                <div>
                    <div class="prof-hero-kicker">{html_escape(fecha_kicker)}</div>
                    <h1 class="prof-hero-title">Hola, {html_escape(nombre)}</h1>
                </div>
            </div>
            <div class="prof-hero-badges">
                {badge_asist_html}
                {badge_clases_html}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Accesos rápidos (siempre lado a lado incluso en celular)
    permisos_prof = user.get("permisos") or ["Control de Asistencia"]
    tiene_asist_jug = "Control de Asistencia" in permisos_prof
    with st.container(key="prof_quick_actions"):
        if tiene_asist_jug:
            q1, q2 = st.columns(2)
            with q1:
                if st.button("Mi QR", icon=":material/qr_code_2:", type="primary", width="stretch", key="inicio_prof_go_qr"):
                    st.session_state["_nav_target"] = "Mi QR"
                    st.rerun()
            with q2:
                if st.button("Pasar Lista", icon=":material/calendar_month:", type="secondary", width="stretch", key="inicio_prof_go_asist"):
                    st.session_state["_nav_target"] = "Control de Asistencia"
                    st.rerun()
        else:
            if st.button("Mostrar Mi QR de Asistencia", icon=":material/qr_code_2:", type="primary", width="stretch", key="inicio_prof_go_qr"):
                st.session_state["_nav_target"] = "Mi QR"
                st.rerun()

    # 4. Tarjetas KPI (2x2 en celular, 4 en escritorio)
    pct_label = f"{pct_mes}%" if tot_mes else "—"
    st.markdown(
        f"""
        <div class="prof-kpi-grid">
            <div class="prof-kpi-card">
                <div class="prof-kpi-icon">{_SVG_CAT}</div>
                <div class="prof-kpi-body">
                    <div class="prof-kpi-label">Categorías</div>
                    <div class="prof-kpi-val">{len(mis_cats)}</div>
                </div>
            </div>
            <div class="prof-kpi-card">
                <div class="prof-kpi-icon">{_SVG_GRUPO}</div>
                <div class="prof-kpi-body">
                    <div class="prof-kpi-label">Jugadores</div>
                    <div class="prof-kpi-val">{total_jugadores}</div>
                </div>
            </div>
            <div class="prof-kpi-card">
                <div class="prof-kpi-icon">{_SVG_CAL}</div>
                <div class="prof-kpi-body">
                    <div class="prof-kpi-label">Bloques / sem</div>
                    <div class="prof-kpi-val">{total_bloques}</div>
                </div>
            </div>
            <div class="prof-kpi-card prof-kpi-card-pct">
                <div class="prof-kpi-icon">{_SVG_BARRAS}</div>
                <div class="prof-kpi-body">
                    <div class="prof-kpi-label">Asistencia {html_escape(MESES[hoy.month - 1][:3])}</div>
                    <div class="prof-kpi-val">{pct_label}</div>
                    <div class="prof-kpi-bar-track">
                        <div class="prof-kpi-bar-fill" style="width: {pct_mes if tot_mes else 0}%;"></div>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 5. Mi Horario Semanal (grilla en PC, agenda limpia en celular)
    with st.container(border=True):
        st.markdown('<p class="prof-sec-title">Mi Horario Semanal</p>', unsafe_allow_html=True)
        if not mis_cats:
            st.info("Aún no tienes categorías asignadas. Contacta al Administrador.")
        else:
            chips_html = []
            for c in sorted(mis_cats, key=lambda x: x.get("nombre", "").lower()):
                cnt = jugadores_por_cat.get(c["id"], 0)
                lbl = "1 jug." if cnt == 1 else f"{cnt} jug."
                chips_html.append(
                    f'<div class="prof-cat-chip">'
                    f'<span>{html_escape(c.get("nombre", ""))}</span>'
                    f'<span class="prof-cat-count">{html_escape(lbl)}</span>'
                    f'</div>'
                )
            st.markdown(f'<div class="prof-cat-list">{"".join(chips_html)}</div>', unsafe_allow_html=True)

            if total_bloques == 0:
                st.info("Tus categorías aún no tienen bloques de horario configurados.")
            else:
                # Vista Desktop: 7 columnas
                cols_desktop = []
                for idx_dia in range(1, 8):
                    es_hoy = idx_dia == dia_hoy_idx
                    cls_col = "prof-day-col prof-day-col-hoy" if es_hoy else "prof-day-col"
                    tag_hoy = '<span class="prof-hoy-tag">Hoy</span>' if es_hoy else ""
                    bloques = bloques_por_dia[idx_dia]
                    if bloques:
                        blks_html = "".join(
                            f'<div class="prof-blk">'
                            f'<div class="prof-blk-time">{html_escape(b["hora_inicio"])} – {html_escape(b["hora_fin"])}</div>'
                            f'<div class="prof-blk-cat">{html_escape(b["categoria"])}</div>'
                            f'</div>'
                            for b in bloques
                        )
                    else:
                        blks_html = '<div class="prof-libre">Libre</div>'

                    cols_desktop.append(
                        f'<div class="{cls_col}">'
                        f'<div class="prof-day-head"><span>{_DIAS_CORTO[idx_dia - 1]}</span>{tag_hoy}</div>'
                        f'{blks_html}'
                        f'</div>'
                    )

                # Vista Móvil: agenda vertical compacta (Hoy primero si tiene clases, luego días con clases + resumen de libres)
                dias_con_clase = [d for d in range(1, 8) if bloques_por_dia[d]]
                if dia_hoy_idx in dias_con_clase:
                    dias_ordenados = [dia_hoy_idx] + [d for d in dias_con_clase if d != dia_hoy_idx]
                else:
                    dias_ordenados = dias_con_clase

                filas_mobile = []
                for idx_dia in dias_ordenados:
                    es_hoy = idx_dia == dia_hoy_idx
                    cls_row = "prof-mob-day prof-mob-day-hoy" if es_hoy else "prof-mob-day"
                    sub_hoy = '<span class="prof-mob-day-sub">HOY</span>' if es_hoy else ""
                    blks_mob = "".join(
                        f'<div class="prof-mob-blk">'
                        f'<span class="prof-mob-blk-time">{html_escape(b["hora_inicio"])} – {html_escape(b["hora_fin"])}</span>'
                        f'<span class="prof-mob-blk-cat">{html_escape(b["categoria"])}</span>'
                        f'</div>'
                        for b in bloques_por_dia[idx_dia]
                    )
                    filas_mobile.append(
                        f'<div class="{cls_row}">'
                        f'<div class="prof-mob-day-badge">{_DIAS_CORTO[idx_dia - 1]}{sub_hoy}</div>'
                        f'<div class="prof-mob-blocks">{blks_mob}</div>'
                        f'</div>'
                    )

                dias_libres = [_DIAS_CORTO[d - 1] for d in range(1, 8) if not bloques_por_dia[d]]
                if dias_libres:
                    filas_mobile.append(
                        f'<div class="prof-mob-libres"><strong>Días libres:</strong> {", ".join(dias_libres)}</div>'
                    )

                st.markdown(
                    f'<div class="prof-week-desktop">{"".join(cols_desktop)}</div>'
                    f'<div class="prof-week-mobile">{"".join(filas_mobile)}</div>',
                    unsafe_allow_html=True,
                )

    # 6. Mi Asistencia como Profesor (tarjetas limpias sin scroll horizontal)
    with st.container(border=True):
        st.markdown('<p class="prof-sec-title">Mi Asistencia como Profesor</p>', unsafe_allow_html=True)

        if not asist_habilitada:
            st.info(
                "El historial de asistencia de profesores aún no está habilitado por el Administrador.",
                icon=":material/info:",
            )
            return

        with st.container(key="prof_hist_filtros"):
            c_mes, c_anio = st.columns(2)
            with c_mes:
                mes_sel = st.selectbox("Mes", MESES, index=hoy.month - 1, key="inicio_prof_mes")
            with c_anio:
                anio_sel = st.selectbox("Año", [hoy.year, hoy.year - 1], key="inicio_prof_anio")

        mes_num = MESES.index(mes_sel) + 1
        if mes_num == hoy.month and int(anio_sel) == hoy.year:
            registros = asist_mes_actual
        else:
            registros = obtener_mi_asistencia_profesor(pid, mes=mes_num, anio=int(anio_sel))

        if not registros:
            st.info(f"No tienes registros de asistencia en {mes_sel} {anio_sel}.")
        else:
            n_tot = len(registros)
            n_pres = sum(1 for r in registros if r.get("estado") == "Presente")
            n_just = sum(1 for r in registros if r.get("estado") == "Justificado")
            n_aus = n_tot - n_pres - n_just
            pct_sel = round((n_pres / n_tot) * 100) if n_tot else 0

            st.markdown(
                f"""
                <div class="prof-stat-strip">
                    <div class="prof-stat-pill prof-stat-pres"><strong>{n_pres}</strong><span>Presentes</span></div>
                    <div class="prof-stat-pill prof-stat-aus"><strong>{n_aus}</strong><span>Ausentes</span></div>
                    <div class="prof-stat-pill prof-stat-just"><strong>{n_just}</strong><span>Justif.</span></div>
                    <div class="prof-stat-pill"><strong>{pct_sel}%</strong><span>Asist.</span></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Paginación del historial para mantener la vista compacta
            ctx_hist = f"{pid}:{anio_sel}:{mes_num}"
            if st.session_state.get("inicio_prof_hist_ctx") != ctx_hist:
                st.session_state["inicio_prof_hist_ctx"] = ctx_hist
                st.session_state["inicio_prof_hist_pag"] = 1

            total_paginas = max(1, (n_tot + _REGISTROS_POR_PAGINA - 1) // _REGISTROS_POR_PAGINA)
            pag_actual = int(st.session_state.get("inicio_prof_hist_pag", 1))
            if pag_actual < 1:
                pag_actual = 1
            elif pag_actual > total_paginas:
                pag_actual = total_paginas
            st.session_state["inicio_prof_hist_pag"] = pag_actual

            idx_inicio = (pag_actual - 1) * _REGISTROS_POR_PAGINA
            idx_fin = min(idx_inicio + _REGISTROS_POR_PAGINA, n_tot)
            registros_pagina = registros[idx_inicio:idx_fin]

            items_html = []
            for r in registros_pagina:
                fecha_txt = _formatear_fecha_legible(r.get("fecha", ""))
                est = r.get("estado", "")
                obs = (r.get("observacion") or "").strip()
                if est == "Presente":
                    cls_est = "prof-pill-est prof-pill-pres"
                elif est == "Justificado":
                    cls_est = "prof-pill-est prof-pill-just"
                else:
                    cls_est = "prof-pill-est prof-pill-aus"
                obs_html = f'<div class="prof-asist-obs">{html_escape(obs)}</div>' if obs else ""
                items_html.append(
                    f'<div class="prof-asist-item">'
                    f'<div class="prof-asist-left">'
                    f'<div class="prof-asist-fecha">{html_escape(fecha_txt)}</div>'
                    f'{obs_html}'
                    f'</div>'
                    f'<span class="{cls_est}">{html_escape(est)}</span>'
                    f'</div>'
                )
            st.markdown(f'<div class="prof-asist-list">{"".join(items_html)}</div>', unsafe_allow_html=True)

            with st.container(key="prof_hist_pag"):
                p_prev, p_info, p_next = st.columns([1, 1.4, 1], vertical_alignment="center")
                with p_prev:
                    st.button(
                        "Anterior",
                        icon=":material/chevron_left:",
                        width="stretch",
                        disabled=pag_actual <= 1,
                        key="inicio_prof_pag_prev",
                        on_click=_ir_pagina_asistencia,
                        args=(pag_actual - 1,),
                    )
                with p_info:
                    st.markdown(
                        f'<div class="prof-pag-info">'
                        f'<strong>Página {pag_actual} de {total_paginas}</strong>'
                        f'<span>Mostrando {idx_inicio + 1}–{idx_fin} de {n_tot}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                with p_next:
                    st.button(
                        "Siguiente",
                        icon=":material/chevron_right:",
                        icon_position="right",
                        width="stretch",
                        disabled=pag_actual >= total_paginas,
                        key="inicio_prof_pag_next",
                        on_click=_ir_pagina_asistencia,
                        args=(pag_actual + 1,),
                    )


if __name__ == "__main__":
    if "authenticated" not in st.session_state or not st.session_state.authenticated:
        st.switch_page("app.py")
    else:
        render_inicio_profesor()
