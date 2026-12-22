"""
=============================================================================
 MODULO: CONTROL DE ASISTENCIA
=============================================================================
Modulo: toma de asistencia por fecha y categoria (Administrador y Profesor) e
historial mensual con filtros sin pérdida de vista.
=============================================================================
"""

import base64
import hashlib
import logging
import re
from datetime import date, datetime
from html import escape as html_escape
from pathlib import Path

import pandas as pd
import streamlit as st

from backend.database import (
    asistencia_profesores_habilitada,
    guardar_asistencia,
    guardar_asistencia_profesores,
    obtener_asistencia,
    obtener_asistencia_general,
    obtener_asistencia_profesores,
    obtener_asistencia_profesores_general,
    obtener_categorias,
    obtener_horarios_categoria,
    obtener_jugadores,
    obtener_profesores,
    registrar_asistencia_profesor_individual,
)
from backend.carga_masiva import (COL_FILA, clave_rut, clave_texto,
                                  fila_de, huella_archivo, leer_excel,
                                  limpiar_celda, parsear_fecha)
from backend.plantilla_excel import (
    ESTADOS_ASISTENCIA_VALIDOS,
    MAX_FILAS,
    NOMBRES_COLUMNAS_ASISTENCIA,
    exportar_excel_corporativo,
    generar_plantilla_asistencia,
)
from backend.qr_utils import (
    QR_INTERVALO_SEG,
    decodificar_qr_imagen,
    generar_qr_puro_png,
    segundos_restantes_qr,
    validar_codigo_qr_profesor_detallado,
)
from backend.utils import MESES, hoy_chile, verificar_permisos
from ui.componentes.qr_scanner import escaner_qr

_OPCIONES_ESTADO = ["Presente", "Ausente", "Justificado"]

# Jugadores y profesores parten SIN MARCAR (None) cuando el registro es nuevo:
# la asistencia solo se puede guardar cuando todos tienen un estado explícito.
# Así nadie queda "Presente" por defecto sin que alguien lo haya revisado.
_ESTADO_PROF_POR_DEFECTO = None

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
/* ==================== KPI CARDS (4 TARJETAS ADAPTATIVAS) ==================== */
.asist-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 12px;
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
.st-key-asist_buscador [data-testid="stTextInputRootElement"],
.st-key-asist_prof_buscador [data-testid="stTextInputRootElement"] {
    border-radius: 10px !important;
    border: 1.5px solid #D9DCE3 !important;
    background: #F9FAFB !important;
    padding-left: 10px !important;
    align-items: center !important;
}
.st-key-asist_buscador [data-baseweb="base-input"],
.st-key-asist_buscador input,
.st-key-asist_prof_buscador [data-baseweb="base-input"],
.st-key-asist_prof_buscador input {
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
}
.st-key-asist_buscador input,
.st-key-asist_prof_buscador input {
    padding-left: 4px !important;
}

/* ==================== TARJETA DE PLANTILLA ==================== */
.st-key-asist_roster_card,
.st-key-asist_prof_card {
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
.st-key-btn_all_pres button,
.st-key-btn_prof_all_pres button {
    background: #ECFDF5 !important;
    color: #166534 !important;
    border: 1.5px solid #86EFAC !important;
    border-radius: 999px !important;
    padding: 6px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
.st-key-btn_all_pres button:hover,
.st-key-btn_prof_all_pres button:hover {
    background: #D1FAE5 !important;
    border-color: #22C55E !important;
    transform: none !important;
}
.st-key-btn_all_aus button,
.st-key-btn_prof_all_aus button {
    background: #FEF2F2 !important;
    color: #991B1B !important;
    border: 1.5px solid #FCA5A5 !important;
    border-radius: 999px !important;
    padding: 6px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
.st-key-btn_all_aus button:hover,
.st-key-btn_prof_all_aus button:hover {
    background: #FEE2E2 !important;
    border-color: #EF4444 !important;
    transform: none !important;
}
.st-key-btn_all_pres button p, .st-key-btn_all_pres button span,
.st-key-btn_all_aus  button p, .st-key-btn_all_aus  button span,
.st-key-btn_prof_all_pres button p, .st-key-btn_prof_all_pres button span,
.st-key-btn_prof_all_aus  button p, .st-key-btn_prof_all_aus  button span {
    color: inherit !important;
    font-size: 13px !important;
    white-space: nowrap !important;
}

/* ==================== FILA DE JUGADOR / PROFESOR ==================== */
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
.asist-prof-sub    { display: block; font-size: 12.5px; color: #6B7280; margin-top: 1px; }
.asist-row-sep {
    border: none;
    border-top: 1px solid #F0F1F4;
    margin: 6px 0;
}

/* ==================== SEGMENTED CONTROL 3 ESTADOS ==================== */
.st-key-asist_roster_card div:has(> button[data-testid^="stBaseButton-segmented_control"]),
.st-key-asist_prof_card div:has(> button[data-testid^="stBaseButton-segmented_control"]) {
    background: #FAF8F8;
    border: 1px solid #E2DADA;
    border-radius: 10px;
    padding: 2px;
    gap: 2px !important;
    width: 100%;
    display: flex !important;
}
.st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"],
.st-key-asist_prof_card button[data-testid^="stBaseButton-segmented_control"] {
    flex: 1 1 0 !important;
    border-radius: 8px !important;
    border: none !important;
    font-size: 12.5px !important;
    font-weight: 600 !important;
    padding: 5px 6px !important;
    min-height: 34px !important;
    min-width: 0 !important;
    box-shadow: none !important;
    background: transparent !important;
    color: #4B5563 !important;
}
.st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"] p,
.st-key-asist_prof_card button[data-testid^="stBaseButton-segmented_control"] p {
    color: inherit !important;
    font-size: 12.5px !important;
    margin: 0 !important;
    white-space: nowrap !important;
}
/* Colores de estado activo por posición: 1=Presente, 2=Ausente, 3=Justificado */
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(1),
.st-key-asist_prof_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(1) {
    background: #2E6F40 !important;
    color: #FFFFFF !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_control"]:nth-child(1),
.st-key-asist_prof_card button[data-testid="stBaseButton-segmented_control"]:nth-child(1) {
    background: #E7F6EC !important;
    color: #166534 !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(2),
.st-key-asist_prof_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(2) {
    background: #7F0E20 !important;
    color: #FFFFFF !important;
}
.st-key-asist_roster_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(3),
.st-key-asist_prof_card button[data-testid="stBaseButton-segmented_controlActive"]:nth-child(3) {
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
.st-key-btn_guardar_asist button,
.st-key-btn_guardar_asist_prof button {
    background: linear-gradient(135deg, #8E0B20 0%, #680717 100%) !important;
    border-radius: 10px !important;
    font-weight: 700 !important;
    padding: 10px 22px !important;
}

/* ==================== RESPONSIVE (LAPTOP ANGOSTO, TABLET Y MÓVIL) ==================== */
@media (max-width: 1120px) {
    /* En laptops 1280/1366px con sidebar abierto o 125% zoom:
       encabezado con botones lado a lado debajo del título y filas con nombre arriba */
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_prof_all_pres) {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 8px !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(1),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_prof_all_pres) > [data-testid="stColumn"]:nth-child(1) {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(2),
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_all_pres) > [data-testid="stColumn"]:nth-child(3),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_prof_all_pres) > [data-testid="stColumn"]:nth-child(2),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has(.st-key-btn_prof_all_pres) > [data-testid="stColumn"]:nth-child(3) {
        flex: 1 1 calc(50% - 4px) !important;
        max-width: calc(50% - 4px) !important;
        min-width: 0 !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 8px !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(1),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(1) {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(2),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(2) {
        flex: 1.4 1 240px !important;
        min-width: 0 !important;
    }
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(3),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(3) {
        flex: 1 1 180px !important;
        min-width: 0 !important;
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
    .st-key-btn_all_pres button, .st-key-btn_all_aus button,
    .st-key-btn_prof_all_pres button, .st-key-btn_prof_all_aus button {
        padding: 7px 8px !important;
        font-size: 12px !important;
    }
    .st-key-btn_all_pres button p, .st-key-btn_all_aus button p,
    .st-key-btn_prof_all_pres button p, .st-key-btn_prof_all_aus button p {
        font-size: 12px !important;
    }
    .asist-player-cell { gap: 10px; padding: 6px 0 2px 0; }
    .asist-avatar { width: 34px; height: 34px; font-size: 12px; }
    .asist-player-text { font-size: 14px; width: 100%; }
    .asist-player-rut { font-size: 12px; }

    /* ---- Alto real de la columna del nombre ----
       Streamlit calcula el alto de esa columna como si el RUT (o el
       subtítulo del profesor) no ocupara su propia línea: la caja quedaba
       de una línea, el texto sobresalía por abajo y el control de estado
       de la fila siguiente lo tapaba a media altura (se veía el RUT
       cortado por la mitad). Se reserva el alto de las dos líneas y se
       limita cada una a una sola línea, así ese alto es siempre exacto por
       largo que sea el nombre. Sólo en las filas de jugador/profesor, que
       son las que llevan el control de estado: la cabecera de la tarjeta
       usa el mismo tipo de fila y no debe ganar ese hueco. */
    .st-key-asist_roster_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(1),
    .st-key-asist_prof_card [data-testid="stHorizontalBlock"]:has([data-testid="stButtonGroup"]) > [data-testid="stColumn"]:nth-child(1) {
        min-height: 52px !important;
    }
    .asist-player-name,
    .asist-player-rut,
    .asist-prof-sub {
        display: block;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"],
    .st-key-asist_prof_card button[data-testid^="stBaseButton-segmented_control"] {
        min-height: 42px !important;
        padding: 6px 4px !important;
        font-size: 12px !important;
    }
    .st-key-asist_roster_card button[data-testid^="stBaseButton-segmented_control"] p,
    .st-key-asist_prof_card button[data-testid^="stBaseButton-segmented_control"] p {
        font-size: 12px !important;
    }
    .st-key-btn_guardar_asist button,
    .st-key-btn_guardar_asist_prof button {
        min-height: 48px !important;
        font-size: 15px !important;
    }
    .asist-footer-count { text-align: center; padding-bottom: 4px; }
}

/* Filtros del historial: se quedan en rejilla de 2 por fila tambien en celular,
   en vez de apilarse a lo ancho como el resto de columnas. Ocupan menos alto y
   dejan mas espacio a la tabla. Pisa la regla global de apilado (0,2,0) con mas
   especificidad y !important. Va a 768px para cubrir toda la franja movil. */
@media (max-width: 768px) {
    .st-key-hist_filtros [data-testid="stHorizontalBlock"] {
        flex-wrap: nowrap !important;
        gap: 0.5rem !important;
    }
    .st-key-hist_filtros [data-testid="stColumn"] {
        flex: 1 1 0 !important;
        min-width: 0 !important;
        width: auto !important;
    }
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
            # Registro nuevo => sin marcar (None): hay que decidir jugador por
            # jugador (o usar "Todos Presentes"); así no se guarda "Presente"
            # a quien nadie revisó. Lo ya guardado conserva su estado.
            est = reg.get("estado")
            if est not in _OPCIONES_ESTADO:
                est = None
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
                borrador[j["id"]] = {"estado": None, "obs": ""}


def _actualizar_estado_jugador(jid: str, widget_key: str) -> None:
    """Callback al cambiar el segmented_control de un jugador.

    Si el usuario vuelve a pulsar la opción activa, el control queda sin
    selección (None) y el jugador pasa a "sin marcar".
    """
    val = st.session_state.get(widget_key)
    borrador = st.session_state.get("asist_draft", {})
    if jid in borrador:
        borrador[jid]["estado"] = val if val in _OPCIONES_ESTADO else None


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
            value=hoy_chile(),
            format="DD/MM/YYYY",
            key="asist_fecha_sel",
        )

    if not cat_sel or not isinstance(cat_sel, dict):
        return

    # Sin max_value en el widget: si se escribe una fecha futura, Streamlit la
    # marcaba en rojo pero devolvía la fecha anterior y se guardaba otra en
    # silencio. Se valida aquí, con un mensaje visible.
    if fecha_sel and fecha_sel > hoy_chile():
        st.error("No se puede registrar asistencia de una fecha futura. Elige hoy o un día anterior.",
                 icon=":material/event_busy:")
        return

    cat_id = cat_sel["id"]
    cat_nombre = cat_sel["nombre"]
    fecha_str = fecha_sel.strftime("%Y-%m-%d")

    with c_hor:
        _render_horario_popover(cat_id, cat_nombre)

    # Solo jugadores ACTIVOS: a un jugador inactivo no se le pasa lista. Asi la
    # "Total Plantilla" coincide con el conteo de la pantalla de Categorias, que
    # tambien cuenta solo activos.
    jugadores = sorted(
        (j for j in obtener_jugadores(cat_id) if j.get("estado", "Activo") == "Activo"),
        key=lambda x: x.get("nombre", "").lower(),
    )
    if not jugadores:
        st.info(f"No hay jugadores activos en la categoría {cat_nombre}.")
        return

    _sincronizar_borrador(cat_id, fecha_str, jugadores)
    borrador = st.session_state["asist_draft"]
    ver = st.session_state.get("asist_ver", 0)

    # Calcular KPIs en vivo usando todo el plantel de la categoría
    total = len(jugadores)
    presentes = sum(1 for j in jugadores if borrador[j["id"]]["estado"] == "Presente")
    ausentes_justif = sum(1 for j in jugadores if borrador[j["id"]]["estado"] in ("Ausente", "Justificado"))
    sin_marcar = total - presentes - ausentes_justif
    pct = round((presentes / total) * 100) if total else 0

    _render_kpi_cards(total, presentes, ausentes_justif, pct)

    with st.container(border=True, key="asist_roster_card"):
        h_title, h_pres, h_aus = st.columns([2.6, 1.25, 1.25], vertical_alignment="center")
        with h_title:
            st.markdown(f'<p class="asist-card-title">Plantilla - {html_escape(cat_nombre)}</p>', unsafe_allow_html=True)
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

        busqueda = st.text_input(
            "Buscador",
            placeholder="Buscar jugador por nombre o RUT...",
            icon=":material/search:",
            label_visibility="collapsed",
            key="asist_buscador",
        )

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

                col_p, col_est, col_obs = st.columns([3.3, 3.8, 2.3], vertical_alignment="center")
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
                    # Sin selección inicial para registros nuevos (default=None)
                    st.segmented_control(
                        "Estado",
                        options=_OPCIONES_ESTADO,
                        default=borrador[jid]["estado"],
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
        if sin_marcar > 0:
            st.caption(f"Faltan {sin_marcar} por marcar")
        if st.button(
            "Guardar Asistencia", icon=":material/save:", type="primary", width="stretch",
            key="btn_guardar_asist", disabled=sin_marcar > 0,
        ):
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

        mes_actual = hoy_chile().month
        anio_actual = hoy_chile().year
        # El filtro por categoria solo tiene sentido con mas de una: un profesor
        # con una sola categoria asignada no debe verlo.
        multi_cat = len(categorias) > 1

        # Filtros en rejilla compacta (2 por fila, tambien en celular gracias al
        # CSS de .st-key-hist_filtros), para ocupar menos alto y dejar mas sitio
        # a la tabla. Fila 1: Mes y Año. Fila 2: Categoria y el buscador de
        # jugador; el buscador necesita los datos ya cargados, asi que su columna
        # se rellena mas abajo.
        with st.container(key="hist_filtros"):
            cf1, cf2 = st.columns(2)
            with cf1:
                mes_str = st.selectbox("Mes", MESES, index=mes_actual - 1, key="hist_mes_sel")
            with cf2:
                anio_str = st.selectbox("Año", [anio_actual, anio_actual - 1], key="hist_anio_sel")

            cf_buscador = None
            if multi_cat:
                cf3, cf4 = st.columns(2)
                with cf3:
                    cat_hist = st.selectbox(
                        "Categoría",
                        ["Todas"] + categorias,
                        format_func=lambda x: x["nombre"] if isinstance(x, dict) else x,
                        key="hist_cat",
                    )
                cf_buscador = cf4
            else:
                # Con una sola categoria (o ninguna) no hay nada que elegir: los
                # datos ya vienen acotados a ella y el buscador va a lo ancho.
                cat_hist = "Todas"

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

            def _buscador():
                return st.selectbox(
                    "Buscar por jugador",
                    options=jugadores_unicos,
                    index=None,
                    placeholder="Todos los jugadores (escribe nombre o RUT)...",
                    key="hist_jugador_filtro",
                )

            if cf_buscador is not None:
                with cf_buscador:
                    jugador_filtro = _buscador()
            else:
                jugador_filtro = _buscador()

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

        st.download_button(
            label=":material/download: Descargar Historial en Excel",
            data=exportar_excel_corporativo(
                {"Asistencia": df_historial},
                titulo=f"Historial de Asistencia — {mes_str} {anio_str}",
            ),
            file_name=f"Historial_Asistencia_{mes_str}_{anio_str}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="secondary",
        )


# ---------------------------------------------------------------------------
# ASISTENCIA DE PROFESORES (SOLO ADMINISTRADOR)
# ---------------------------------------------------------------------------

def _sincronizar_borrador_profesores(fecha_str: str, profesores: list) -> None:
    """Inicializa o actualiza el borrador de asistencia de profesores en session_state."""
    if st.session_state.get("asist_prof_ctx") != fecha_str:
        previa_lista = obtener_asistencia_profesores(fecha_str)
        previa = {a["profesor_id"]: a for a in previa_lista}
        borrador = {}
        for p in profesores:
            pid = p["id"]
            reg = previa.get(pid, {})
            # Igual que con los jugadores, un registro nuevo parte SIN MARCAR:
            # hay que confirmar a cada profesor (el escaneo del QR ya marca
            # Presente a medida que llegan y eso se guarda directo).
            est = reg.get("estado")
            if est not in _OPCIONES_ESTADO:
                est = _ESTADO_PROF_POR_DEFECTO
            borrador[pid] = {
                "estado": est,
                "obs": reg.get("observacion") or "",
            }
        st.session_state["asist_prof_ctx"] = fecha_str
        st.session_state["asist_prof_draft"] = borrador
        st.session_state["asist_prof_tiene_previa"] = bool(previa_lista)
        st.session_state["asist_prof_ver"] = st.session_state.get("asist_prof_ver", 0) + 1
    else:
        borrador = st.session_state.setdefault("asist_prof_draft", {})
        for p in profesores:
            if p["id"] not in borrador:
                borrador[p["id"]] = {"estado": _ESTADO_PROF_POR_DEFECTO, "obs": ""}


def _actualizar_estado_profesor(pid: str, widget_key: str) -> None:
    """Callback al cambiar el segmented_control de un profesor."""
    val = st.session_state.get(widget_key)
    borrador = st.session_state.get("asist_prof_draft", {})
    if pid in borrador:
        borrador[pid]["estado"] = val if val in _OPCIONES_ESTADO else None


def _actualizar_obs_profesor(pid: str, widget_key: str) -> None:
    """Callback al editar la observación de un profesor."""
    borrador = st.session_state.get("asist_prof_draft", {})
    if pid in borrador:
        borrador[pid]["obs"] = st.session_state.get(widget_key, "")


def _render_tomar_asistencia_profesores(profesores: list, categorias_por_prof: dict) -> None:
    """Vista de toma de asistencia diaria de profesores (solo Administrador)."""
    c_fecha, c_info = st.columns([1.6, 3.6], vertical_alignment="bottom")
    with c_fecha:
        fecha_sel = st.date_input(
            "Fecha de asistencia",
            value=hoy_chile(),
            format="DD/MM/YYYY",
            key="asist_prof_fecha_sel",
        )

    # Sin max_value en el widget: si se escribe una fecha futura, Streamlit la
    # marcaba en rojo pero devolvía la fecha anterior y se guardaba otra en
    # silencio. Se valida aquí, con un mensaje visible.
    if fecha_sel and fecha_sel > hoy_chile():
        st.error("No se puede registrar asistencia de una fecha futura. Elige hoy o un día anterior.",
                 icon=":material/event_busy:")
        return

    fecha_str = fecha_sel.strftime("%Y-%m-%d")
    _sincronizar_borrador_profesores(fecha_str, profesores)
    borrador = st.session_state["asist_prof_draft"]
    ver = st.session_state.get("asist_prof_ver", 0)

    with c_info:
        if st.session_state.get("asist_prof_tiene_previa"):
            st.info(
                f"Ya existe asistencia registrada para el **{fecha_sel.strftime('%d/%m/%Y')}**. "
                "Puedes modificarla y volver a guardar.",
                icon=":material/edit_calendar:",
            )

    total = len(profesores)
    presentes = sum(1 for p in profesores if borrador[p["id"]]["estado"] == "Presente")
    ausentes_justif = sum(1 for p in profesores if borrador[p["id"]]["estado"] in ("Ausente", "Justificado"))
    sin_marcar = total - presentes - ausentes_justif
    pct = round((presentes / total) * 100) if total else 0

    _render_kpi_cards(
        total,
        presentes,
        ausentes_justif,
        pct,
        label_total="Total Profesores:",
        label_aus="Ausentes / Justif.:",
    )

    with st.container(border=True, key="asist_prof_card"):
        h_title, h_pres, h_aus = st.columns([2.6, 1.25, 1.25], vertical_alignment="center")
        with h_title:
            st.markdown(
                f'<p class="asist-card-title">Profesores - {fecha_sel.strftime("%d/%m/%Y")}</p>',
                unsafe_allow_html=True,
            )
        with h_pres:
            if st.button("Todos Presentes", icon=":material/check:", width="stretch", key="btn_prof_all_pres"):
                for p in profesores:
                    borrador[p["id"]]["estado"] = "Presente"
                st.session_state["asist_prof_ver"] = ver + 1
                st.rerun()
        with h_aus:
            if st.button("Todos Ausentes", icon=":material/close:", width="stretch", key="btn_prof_all_aus"):
                for p in profesores:
                    borrador[p["id"]]["estado"] = "Ausente"
                st.session_state["asist_prof_ver"] = ver + 1
                st.rerun()

        busqueda = st.text_input(
            "Buscar profesor",
            placeholder="Buscar profesor por nombre, teléfono o categoría...",
            icon=":material/search:",
            label_visibility="collapsed",
            key="asist_prof_buscador",
        )

        st.markdown('<hr class="asist-row-sep">', unsafe_allow_html=True)

        termino = (busqueda or "").strip().lower()
        if termino:
            filtrados = [
                p for p in profesores
                if termino in str(p.get("nombre", "")).lower()
                or termino in str(p.get("telefono") or "").lower()
                or termino in ", ".join(categorias_por_prof.get(p["id"], [])).lower()
            ]
        else:
            filtrados = profesores

        if not filtrados:
            st.info("No se encontraron profesores que coincidan con la búsqueda.")
        else:
            for idx, p in enumerate(filtrados):
                pid = p["id"]
                nombre = p.get("nombre", "Sin Nombre")
                cats_txt = ", ".join(categorias_por_prof.get(pid, [])) or "Sin categoría asignada"
                tel = (p.get("telefono") or "").strip()
                subtitulo = f"{cats_txt} · {tel}" if tel else cats_txt
                ini = _iniciales(nombre)

                col_p, col_est, col_obs = st.columns([3.3, 3.8, 2.3], vertical_alignment="center")
                with col_p:
                    st.markdown(
                        f"""
                        <div class="asist-player-cell">
                            <div class="asist-avatar">{html_escape(ini)}</div>
                            <div class="asist-player-text">
                                <span class="asist-player-name">{html_escape(nombre)}</span>
                                <span class="asist-prof-sub">{html_escape(subtitulo)}</span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with col_est:
                    seg_key = f"pseg_{ver}_{pid}"
                    st.segmented_control(
                        "Estado",
                        options=_OPCIONES_ESTADO,
                        default=borrador[pid]["estado"],
                        label_visibility="collapsed",
                        width="stretch",
                        key=seg_key,
                        on_change=_actualizar_estado_profesor,
                        args=(pid, seg_key),
                    )
                with col_obs:
                    obs_key = f"pobs_{ver}_{pid}"
                    st.text_input(
                        "Observación",
                        value=borrador[pid]["obs"],
                        placeholder="Observación (ej. Licencia, Reemplazo)...",
                        label_visibility="collapsed",
                        key=obs_key,
                        on_change=_actualizar_obs_profesor,
                        args=(pid, obs_key),
                    )

                if idx < len(filtrados) - 1:
                    st.markdown('<hr class="asist-row-sep">', unsafe_allow_html=True)

    f_left, f_right = st.columns([3, 1.3], vertical_alignment="center")
    with f_left:
        st.markdown(
            f'<div class="asist-footer-count">Mostrando {len(filtrados)} de {total} profesores</div>',
            unsafe_allow_html=True,
        )
    with f_right:
        if sin_marcar > 0:
            st.caption(f"Faltan {sin_marcar} por marcar")
        if st.button(
            "Guardar Asistencia", icon=":material/save:", type="primary", width="stretch",
            key="btn_guardar_asist_prof", disabled=sin_marcar > 0,
        ):
            registros = [
                {
                    "profesor_id": p["id"],
                    "estado": borrador[p["id"]]["estado"],
                    "observacion": borrador[p["id"]]["obs"],
                }
                for p in profesores
            ]
            if guardar_asistencia_profesores(fecha_str, registros):
                st.session_state.msg_asistencia_exito = (
                    f"Asistencia de profesores del {fecha_sel.strftime('%d/%m/%Y')} guardada correctamente."
                )
                st.session_state.pop("asist_prof_ctx", None)
                st.rerun()


def _render_historial_profesores(categorias_por_prof: dict) -> None:
    """Vista de historial mensual y resumen por profesor (solo Administrador)."""
    with st.container(border=True):
        st.subheader(":material/history: Historial Mensual de Profesores")

        mes_actual = hoy_chile().month
        anio_actual = hoy_chile().year
        cf1, cf2 = st.columns(2)
        with cf1:
            mes_str = st.selectbox("Mes", MESES, index=mes_actual - 1, key="hist_prof_mes_sel")
        with cf2:
            anio_str = st.selectbox("Año", [anio_actual, anio_actual - 1], key="hist_prof_anio_sel")

        mes_idx = MESES.index(mes_str) + 1
        historial_mes = obtener_asistencia_profesores_general(mes=mes_idx, anio=int(anio_str))

        if not historial_mes:
            st.info("No hay registros de asistencia de profesores para el periodo seleccionado.")
            return

        profesores_unicos = sorted({h["profesor_nombre"] for h in historial_mes})
        prof_filtro = st.selectbox(
            "Filtrar por profesor",
            options=profesores_unicos,
            index=None,
            placeholder="Todos los profesores...",
            key="hist_prof_filtro",
        )

        if prof_filtro:
            historial_mes = [h for h in historial_mes if h["profesor_nombre"] == prof_filtro]

        if not historial_mes:
            st.warning("No hay registros que coincidan con el filtro seleccionado.", icon=":material/warning:")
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

    # Construir resumen por profesor
    resumen_map: dict[str, dict] = {}
    for h in historial_mes:
        pid = h.get("profesor_id", "")
        nombre = h.get("profesor_nombre", "Desconocido")
        item = resumen_map.setdefault(
            pid or nombre,
            {
                "Profesor": nombre,
                "Categorías": ", ".join(categorias_por_prof.get(pid, [])) or "Sin categoría",
                "Días Registrados": 0,
                "Presentes": 0,
                "Ausentes": 0,
                "Justificados": 0,
            },
        )
        item["Días Registrados"] += 1
        est = h.get("estado")
        if est == "Presente":
            item["Presentes"] += 1
        elif est == "Justificado":
            item["Justificados"] += 1
        else:
            item["Ausentes"] += 1

    resumen_rows = []
    for item in sorted(resumen_map.values(), key=lambda x: x["Profesor"].lower()):
        tot = item["Días Registrados"]
        item["% Asistencia"] = f"{round((item['Presentes'] / tot) * 100)}%" if tot else "0%"
        resumen_rows.append(item)
    df_resumen = pd.DataFrame(resumen_rows)

    with st.container(border=True):
        st.markdown("#### Resumen por Profesor")
        st.dataframe(df_resumen, width="stretch", hide_index=True)

    with st.container(border=True):
        st.markdown("#### Detalle Diario")
        filas_detalle = []
        for h in historial_mes:
            pid = h.get("profesor_id", "")
            filas_detalle.append({
                "Fecha": h.get("fecha", ""),
                "Profesor": h.get("profesor_nombre", "Desconocido"),
                "Categorías": ", ".join(categorias_por_prof.get(pid, [])) or "Sin categoría",
                "Estado": h.get("estado", ""),
                "Observación": h.get("observacion", ""),
            })
        df_detalle = pd.DataFrame(filas_detalle).sort_values(by=["Fecha", "Profesor"], ascending=[False, True])
        if not df_detalle["Observación"].astype(str).str.strip().any():
            df_mostrar = df_detalle.drop(columns=["Observación"])
        else:
            df_mostrar = df_detalle

        st.dataframe(df_mostrar, width="stretch", hide_index=True)

        st.download_button(
            label=":material/download: Descargar Asistencia de Profesores (Excel)",
            data=exportar_excel_corporativo(
                {"Resumen": df_resumen, "Detalle": df_detalle},
                titulo=f"Asistencia de Profesores — {mes_str} {anio_str}",
            ),
            file_name=f"Asistencia_Profesores_{mes_str}_{anio_str}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="secondary",
            key="dl_asist_prof_excel",
        )


def _procesar_imagen_qr_profesor(
    img_bytes: bytes,
    fecha_sel: date,
    profesores_map: dict,
    asistencia_actual: dict,
    profs_con_clase: set[str] | None = None,
) -> None:
    """Decodifica un QR de profesor desde una imagen y registra su asistencia."""
    frame_hash = hashlib.sha256(img_bytes).hexdigest()
    if st.session_state.get("qr_last_frame_hash") == frame_hash:
        return
    st.session_state["qr_last_frame_hash"] = frame_hash

    texto_qr = decodificar_qr_imagen(img_bytes)
    if not texto_qr:
        st.session_state["qr_scan_feedback"] = (
            "warning",
            "No se detectó ningún código QR en la imagen. Acerca un poco más el QR con buena iluminación e intenta de nuevo.",
        )
        st.rerun()
        return

    _procesar_texto_qr_profesor(
        texto_qr, fecha_sel, profesores_map, asistencia_actual, profs_con_clase=profs_con_clase
    )


def _procesar_texto_qr_profesor(
    texto_qr: str,
    fecha_sel: date,
    profesores_map: dict,
    asistencia_actual: dict,
    ts_lectura: int | None = None,
    profs_con_clase: set[str] | None = None,
) -> None:
    """Valida el contenido de un QR decodificado, marca Presente y dispara confirmación inmediata."""
    import time as _time
    nonce = ts_lectura or int(_time.time() * 1000)

    res_val = validar_codigo_qr_profesor_detallado(texto_qr)
    if not res_val["valido"]:
        if res_val["motivo"] == "expirado":
            msg = "Este código QR expiró (se renueva cada 2 minutos). Pídele al profesor su QR actualizado."
            st.session_state["qr_scan_feedback"] = ("warning", msg)
            st.session_state["qr_overlay_feedback"] = {"type": "warning", "text": "QR expirado · Pide el actualizado", "nonce": nonce}
        else:
            msg = "El código QR escaneado no pertenece a una credencial válida de Academia La Serena."
            st.session_state["qr_scan_feedback"] = ("error", msg)
            st.session_state["qr_overlay_feedback"] = {"type": "error", "text": "QR no válido", "nonce": nonce}
        st.rerun()
        return

    pid = res_val["profesor_id"]
    prof = profesores_map.get(pid)
    if not prof:
        msg = "El QR es válido, pero el profesor no se encuentra activo en el sistema."
        st.session_state["qr_scan_feedback"] = ("error", msg)
        st.session_state["qr_overlay_feedback"] = {"type": "error", "text": "Profesor no encontrado", "nonce": nonce}
        st.rerun()
        return

    nombre_prof = prof.get("nombre", "Profesor")
    fecha_str = fecha_sel.strftime("%Y-%m-%d")
    fecha_fmt = fecha_sel.strftime("%d/%m/%Y")
    sin_clase_hoy = profs_con_clase is not None and pid not in profs_con_clase

    if asistencia_actual.get(pid) == "Presente":
        extra = " (sin clases programadas hoy)" if sin_clase_hoy else ""
        msg = f"**{nombre_prof}** ya estaba marcado como **Presente** para el {fecha_fmt}{extra}."
        st.session_state["qr_scan_feedback"] = ("info", msg)
        st.session_state["qr_overlay_feedback"] = {"type": "info", "text": f"Ya estaba presente: {nombre_prof}", "nonce": nonce}
        st.rerun()
        return

    if registrar_asistencia_profesor_individual(fecha_str, pid, estado="Presente"):
        st.session_state.pop("asist_prof_ctx", None)
        if sin_clase_hoy:
            msg = (
                f"Asistencia registrada como **Presente** para **{nombre_prof}** ({fecha_fmt}), "
                "pero **no tenía clases programadas hoy** (reemplazo, partido o reunión)."
            )
            st.session_state["qr_scan_feedback"] = ("warning", msg)
            st.session_state["qr_overlay_feedback"] = {
                "type": "warning",
                "text": f"✓ Presente: {nombre_prof} (sin clases hoy)",
                "nonce": nonce,
            }
        else:
            msg = f"Asistencia registrada: **{nombre_prof}** marcado como **Presente** ({fecha_fmt})."
            st.session_state["qr_scan_feedback"] = ("success", msg)
            st.session_state["qr_overlay_feedback"] = {
                "type": "success",
                "text": f"✓ Presente: {nombre_prof}",
                "nonce": nonce,
            }
        st.rerun()


def _render_escanear_qr_profesores(profesores: list, categorias: list) -> None:
    """Escáner QR continuo en vivo para que el Administrador marque asistencia de profesores."""
    fecha_sel = st.date_input(
        "Fecha de asistencia",
        value=hoy_chile(),
        format="DD/MM/YYYY",
        key="qr_prof_fecha_sel",
    )

    # Sin max_value en el widget: si se escribe una fecha futura, Streamlit la
    # marcaba en rojo pero devolvía la fecha anterior y se guardaba otra en
    # silencio. Se valida aquí, con un mensaje visible.
    if fecha_sel and fecha_sel > hoy_chile():
        st.error("No se puede registrar asistencia de una fecha futura. Elige hoy o un día anterior.",
                 icon=":material/event_busy:")
        return

    fecha_str = fecha_sel.strftime("%Y-%m-%d")
    dia_sem = fecha_sel.isoweekday()  # 1=Lunes .. 7=Domingo
    profesores_map = {p["id"]: p for p in profesores}
    registros_dia = obtener_asistencia_profesores(fecha_str)
    estado_por_prof = {r["profesor_id"]: r.get("estado") for r in registros_dia}

    # Determinar qué profesores tienen bloques horarios programados en el día seleccionado
    profs_con_clase: set[str] = set()
    for cat in categorias:
        pid_cat = cat.get("profesor_id")
        if not pid_cat:
            continue
        horarios = obtener_horarios_categoria(cat["id"])
        if any(int(h.get("dia_semana", 0)) == dia_sem for h in horarios):
            profs_con_clase.add(pid_cat)

    # Mostrar confirmación instantánea (toast flotante + tarjeta destacada)
    feedback = st.session_state.pop("qr_scan_feedback", None)
    if feedback:
        tipo, msg = feedback
        msg_plano = msg.replace("**", "")
        if tipo == "success":
            st.toast(msg_plano, icon=":material/check_circle:")
            st.success(msg, icon=":material/check_circle:")
        elif tipo == "info":
            st.toast(msg_plano, icon=":material/info:")
            st.info(msg, icon=":material/info:")
        elif tipo == "warning":
            st.toast(msg_plano, icon=":material/event_busy:")
            st.warning(msg, icon=":material/event_busy:")
        else:
            st.toast(msg_plano, icon=":material/error:")
            st.error(msg, icon=":material/error:")

    overlay_fb = st.session_state.get("qr_overlay_feedback")

    col_cam, col_estado = st.columns([1.3, 1.0], gap="medium")

    with col_cam:
        with st.container(border=True):
            st.markdown("#### :material/qr_code_scanner: Escáner QR en Vivo")
            st.caption("Apunta la cámara al QR del profesor: apenas lo detecte quedará marcado como **Presente** automáticamente.")

            lectura = escaner_qr(key="qr_scan_vivo_continuo", feedback=overlay_fb)
            if lectura and lectura.get("texto"):
                marca = f"{lectura.get('ts')}:{lectura['texto']}"
                if st.session_state.get("qr_ultima_lectura") != marca:
                    st.session_state["qr_ultima_lectura"] = marca
                    _procesar_texto_qr_profesor(
                        lectura["texto"],
                        fecha_sel,
                        profesores_map,
                        estado_por_prof,
                        ts_lectura=lectura.get("ts"),
                        profs_con_clase=profs_con_clase,
                    )

            with st.expander("¿Problemas con la cámara en vivo? Subir o tomar foto del QR", expanded=False):
                st.caption(
                    "Si abriste la app por HTTP en red local o tu navegador bloqueó la cámara en vivo, "
                    "sube o toma una foto del QR aquí."
                )
                img_subida = st.file_uploader(
                    "Foto del QR (PNG, JPG, WEBP)",
                    type=["png", "jpg", "jpeg", "webp"],
                    label_visibility="collapsed",
                    key="qr_upload_prof_respaldo",
                )
                if img_subida is not None:
                    _procesar_imagen_qr_profesor(
                        img_subida.getvalue(),
                        fecha_sel,
                        profesores_map,
                        estado_por_prof,
                        profs_con_clase=profs_con_clase,
                    )

    with col_estado:
        with st.container(border=True):
            total_p = len(profesores)
            presentes_p = sum(1 for p in profesores if estado_por_prof.get(p["id"]) == "Presente")
            st.markdown(f"#### :material/fact_check: Estado del {fecha_sel.strftime('%d/%m/%Y')}")
            st.caption(f"**{presentes_p} de {total_p}** profesores marcados como Presente")

            for p in profesores:
                pid = p["id"]
                est = estado_por_prof.get(pid)
                etiqueta_hor = "" if pid in profs_con_clase else " :gray[(Sin clases hoy)]"
                if est == "Presente":
                    badge = ":green[**Presente**]"
                    ico = ":material/check_circle:"
                elif est == "Justificado":
                    badge = ":orange[**Justificado**]"
                    ico = ":material/info:"
                elif est == "Ausente":
                    badge = ":red[**Ausente**]"
                    ico = ":material/cancel:"
                else:
                    badge = ":gray[Sin registrar]"
                    ico = ":material/radio_button_unchecked:"
                st.markdown(f"{ico} {p.get('nombre', 'Sin Nombre')}{etiqueta_hor} — {badge}")

        st.info(
            "Por seguridad, el código QR de cada profesor cambia automáticamente cada **2 minutos**. "
            "Cada profesor lo encuentra en su menú lateral en **Mi QR**.",
            icon=":material/verified_user:",
        )


_SVG_RELOJ = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>'
)

_MI_QR_CSS = """
<style>
.mi-qr-wrap {
    display: flex;
    justify-content: center;
    padding: 8px 0 18px 0;
}
.mi-qr-card {
    width: 100%;
    max-width: 440px;
    background: #FFFFFF;
    border-radius: 20px;
    border: 1px solid #E5E7EB;
    box-shadow: 0 12px 36px rgba(0, 0, 0, 0.08), 0 2px 8px rgba(0, 0, 0, 0.04);
    padding: 28px 28px 22px 28px;
    text-align: center;
    box-sizing: border-box;
}
.mi-qr-name {
    font-size: 24px;
    font-weight: 800;
    color: #111827;
    line-height: 1.25;
    margin: 0 0 10px 0;
    word-break: break-word;
}
.mi-qr-pill {
    display: inline-block;
    background: #F1F3F6;
    color: #374151;
    border-radius: 999px;
    padding: 5px 14px;
    font-size: 13px;
    font-weight: 500;
    margin: 0 0 14px 0;
    line-height: 1.35;
}
.mi-qr-desc {
    font-size: 13.5px;
    color: #4B5563;
    line-height: 1.5;
    margin: 0 auto 20px auto;
    max-width: 340px;
}
.mi-qr-frame {
    background: #FFFFFF;
    border: 1.5px solid #E2E5EB;
    border-radius: 16px;
    padding: 18px;
    margin: 0 auto 18px auto;
    display: flex;
    align-items: center;
    justify-content: center;
    box-sizing: border-box;
}
.mi-qr-img {
    display: block;
    width: 100%;
    max-width: 300px;
    height: auto;
    aspect-ratio: 1 / 1;
    image-rendering: pixelated;
}
.mi-qr-bar-track {
    width: 100%;
    height: 8px;
    background: #E5E7EB;
    border-radius: 999px;
    overflow: hidden;
    margin: 0 0 12px 0;
}
.mi-qr-bar-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #991B1B 0%, #C8102E 100%);
    transition: width 0.5s linear;
}
.mi-qr-timer {
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: 7px;
    font-size: 13px;
    color: #4B5563;
    font-weight: 500;
}
.mi-qr-timer svg {
    width: 16px;
    height: 16px;
    color: #6B7280;
    flex-shrink: 0;
}
.mi-qr-timer strong {
    color: #111827;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
}

.mi-qr-live-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #22C55E;
    box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.22);
    flex-shrink: 0;
}

/* Optimización móvil: tarjeta sin desperdicio de espacio y QR grande y nítido que cabe en 1 pantalla */
@media (max-width: 640px) {
    .mi-qr-wrap {
        padding: 0 0 8px 0;
    }
    .mi-qr-card {
        max-width: 100%;
        border-radius: 18px;
        padding: 18px 14px 16px 14px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.08);
    }
    .mi-qr-name {
        font-size: 19px;
        margin-bottom: 6px;
    }
    .mi-qr-pill {
        font-size: 11.5px;
        padding: 4px 11px;
        margin-bottom: 8px;
    }
    .mi-qr-desc {
        font-size: 12px;
        margin-bottom: 12px;
    }
    .mi-qr-frame {
        padding: 12px;
        border-radius: 14px;
        margin-bottom: 12px;
    }
    .mi-qr-img {
        max-width: min(74vw, 310px);
    }
    .mi-qr-bar-track {
        margin-bottom: 10px;
    }
    .mi-qr-timer {
        justify-content: center;
        font-size: 12px;
    }
}

/* Atajo "Volver al Inicio": solo en celular, para no tener que abrir el panel
   lateral. En escritorio el menu esta siempre visible, asi que ahi sobra y se
   oculta. */
.st-key-miqr_volver_inicio { display: none; }
@media (max-width: 768px) {
    .st-key-miqr_volver_inicio { display: block; margin-bottom: 8px; }
}
</style>
"""


@st.fragment(run_every="2s")
def _render_qr_dinamico_fragment(pid: str, nombre: str, cats_txt: str) -> None:
    """Fragmento auto-actualizable que muestra la tarjeta QR limpia y la renueva cada 2 minutos."""
    restante = segundos_restantes_qr()
    mins, segs = divmod(restante, 60)
    pct = max(0, min(100, round((restante / QR_INTERVALO_SEG) * 100, 1)))
    png_bytes = generar_qr_puro_png(pid)
    qr_b64 = base64.b64encode(png_bytes).decode("ascii")

    st.markdown(
        f"""
        <div class="mi-qr-wrap">
            <div class="mi-qr-card">
                <h2 class="mi-qr-name">{html_escape(nombre)}</h2>
                <div class="mi-qr-pill">Categorías asignadas: {html_escape(cats_txt)}</div>
                <p class="mi-qr-desc">
                    Muestra este código al llegar para registrar tu asistencia. Se renueva automáticamente.
                </p>
                <div class="mi-qr-frame">
                    <img class="mi-qr-img" src="data:image/png;base64,{qr_b64}" alt="Código QR de asistencia">
                </div>
                <div class="mi-qr-bar-track">
                    <div class="mi-qr-bar-fill" style="width: {pct}%;"></div>
                </div>
                <div class="mi-qr-timer">
                    <span class="mi-qr-live-dot"></span>
                    {_SVG_RELOJ}
                    <span>Se renueva automáticamente en <strong>{mins:02d}:{segs:02d}</strong></span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_mi_qr_page() -> None:
    """Apartado dedicado del Profesor: muestra su código QR dinámico (rota cada 2 minutos)."""
    user = st.session_state.user
    if user.get("rol") != "Profesor":
        st.error("Este apartado es exclusivo para profesores.", icon=":material/error:")
        return

    st.markdown(_MI_QR_CSS, unsafe_allow_html=True)
    st.title(":material/qr_code_2: Mi QR de Asistencia")

    # Atajo al inicio. El CSS lo muestra solo en celular: en el telefono el
    # menu lateral esta colapsado y asi se vuelve sin tener que abrirlo.
    with st.container(key="miqr_volver_inicio"):
        if st.button("Volver al Inicio", icon=":material/home:",
                     width="stretch", key="btn_miqr_inicio"):
            st.session_state["_nav_target"] = "Inicio"
            st.rerun()

    pid = user.get("id")
    nombre = user.get("nombre", "Profesor")
    categorias = obtener_categorias()
    cats = [c.get("nombre", "") for c in categorias if c.get("profesor_id") == pid]
    cats_txt = ", ".join(cats) if cats else "Sin categoría asignada"

    _render_qr_dinamico_fragment(pid, nombre, cats_txt)


def _render_asistencia_profesores(categorias: list) -> None:
    """Sección exclusiva para Administradores: asistencia diaria, escaneo QR e historial de profesores."""
    if st.session_state.user.get("rol") != "Administrador":
        st.error("Solo el Administrador puede acceder al control de asistencia de profesores.", icon=":material/error:")
        return

    if not asistencia_profesores_habilitada():
        st.warning(
            "Para activar el control de asistencia de profesores, ejecuta primero la migración "
            "`supabase/migrations/20261201_asistencia_profesores.sql` en el SQL Editor de Supabase.",
            icon=":material/database:",
        )
        ruta_sql = Path(__file__).resolve().parent.parent / "supabase" / "migrations" / "20261201_asistencia_profesores.sql"
        if ruta_sql.exists():
            with st.expander("Ver SQL de la migración para copiar y ejecutar en Supabase"):
                st.code(ruta_sql.read_text(encoding="utf-8"), language="sql")
        if st.button("Ya ejecuté la migración · Verificar", icon=":material/refresh:", type="primary", key="btn_retry_asist_prof"):
            asistencia_profesores_habilitada.clear()
            st.rerun()
        return

    profesores = sorted(obtener_profesores(), key=lambda x: x.get("nombre", "").lower())
    if not profesores:
        st.info("No hay profesores registrados en el sistema. Crea cuentas de profesores en 'Administración'.")
        return

    categorias_por_prof: dict[str, list[str]] = {}
    for c in categorias:
        pid = c.get("profesor_id")
        if pid:
            categorias_por_prof.setdefault(pid, []).append(c.get("nombre", ""))

    subvista = st.segmented_control(
        "Subvista Profesores",
        options=["Registrar Asistencia", "Escanear QR", "Historial de Profesores"],
        default="Registrar Asistencia",
        required=True,
        label_visibility="collapsed",
        key="asist_prof_subvista",
    )

    if subvista == "Escanear QR":
        _render_escanear_qr_profesores(profesores, categorias)
    elif subvista == "Historial de Profesores":
        _render_historial_profesores(categorias_por_prof)
    else:
        _render_tomar_asistencia_profesores(profesores, categorias_por_prof)


def _norm_rut_asist(rut: str) -> str:
    return clave_rut(rut)


def _cargar_df_asistencia(archivo):
    """Lee el Excel de asistencia. Devuelve (df, error, aviso, info). Nunca lanza excepción."""
    return leer_excel(
        archivo, NOMBRES_COLUMNAS_ASISTENCIA,
        requeridas=["fecha_sesion", "rut_jugador", "categoria", "estado"],
        alias={"fecha_sesion": ["fecha"], "rut_jugador": ["rut"], "categoria": ["categoría"],
               "observacion": ["observación", "observaciones"]},
        nombre_hoja="Asistencia", max_filas=MAX_FILAS,
    )


def _validar_fila_asist(row, jugadores_por_rut: dict, cat_por_nombre: dict, conteo_dups: dict):
    """Devuelve (registro | None, motivo). Nunca lanza excepción."""
    try:
        dt_ses = parsear_fecha(row.get("fecha_sesion", ""), maximo=min(date(2035, 12, 31), hoy_chile()))
        rut_raw = limpiar_celda(row.get("rut_jugador", ""))
        cat_raw = limpiar_celda(row.get("categoria", ""))
        est_raw = clave_texto(row.get("estado", ""))
        obs_raw = limpiar_celda(row.get("observacion", ""))
        jug = jugadores_por_rut.get(_norm_rut_asist(rut_raw))

        if not dt_ses:
            return None, "fecha_sesion: Ingresa una fecha válida (DD/MM/AAAA, desde 2023 y no futura)"
        if not rut_raw:
            return None, "rut_jugador: Campo obligatorio"
        if not jug:
            return None, "rut_jugador: Jugador no encontrado en alumnos activos"
        if not cat_raw:
            return None, "categoria: Campo obligatorio"
        cat_obj = cat_por_nombre.get(clave_texto(cat_raw))
        if not cat_obj or cat_obj["id"] != jug.get("categoria_id"):
            return None, f"categoria: La categoría no coincide con la del jugador (pertenece a {jug.get('categoria', 'otra')})"
        est_match = next((e for e in ESTADOS_ASISTENCIA_VALIDOS if clave_texto(e) == est_raw), None)
        if not est_match:
            return None, "estado: Debe ser Presente, Ausente o Justificado"
        if conteo_dups.get((dt_ses.isoformat(), _norm_rut_asist(rut_raw)), 0) > 1:
            return None, "rut_jugador: Registro duplicado para esta fecha"
        if len(obs_raw) > 300:
            return None, "observacion: Máximo 300 caracteres"
        if obs_raw.startswith(("=", "+", "-", "@")):
            return None, "observacion: No puede empezar con = + - @"
        return {
            "fecha_iso": dt_ses.isoformat(),
            "categoria_id": cat_obj["id"],
            "jugador_id": jug["id"],
            "estado": est_match,
            "observacion": obs_raw,
        }, ""
    except Exception as e:  # noqa: BLE001 - una fila rara nunca debe tumbar la pantalla
        logging.getLogger(__name__).exception(f"Error validando fila de asistencia: {e}")
        return None, "Dato no reconocido en la fila; revísala"


def _cb_guardar_asistencia(validos: list[dict], nombre_cat: dict, huella: str) -> None:
    """Callback del botón Guardar (no lo interrumpe un segundo clic). Idempotente."""
    ss = st.session_state
    if ss.get("carga_asist_huella_guardada") == huella or ss.get("carga_asist_guardando"):
        return
    ss["carga_asist_guardando"] = True
    agrupado: dict[tuple[str, str], list[dict]] = {}
    for item in validos:
        agrupado.setdefault((item["fecha_iso"], item["categoria_id"]), []).append({
            "jugador_id": item["jugador_id"], "estado": item["estado"], "observacion": item["observacion"],
        })
    total, ok_ses, err = 0, 0, []
    try:
        for (f_iso, cid), regs in agrupado.items():
            try:
                ok = guardar_asistencia(f_iso, cid, regs)
            except Exception as e:  # noqa: BLE001
                logging.getLogger(__name__).error(f"Asistencia {f_iso}/{cid}: {e}")
                ok = False
            if ok:
                total += len(regs)
                ok_ses += 1
            else:
                err.append(f"{nombre_cat.get(cid, cid)} {f_iso}")
    finally:
        ss["carga_asist_guardando"] = False
    if total:
        ss["carga_asist_huella_guardada"] = huella
        from backend.notificaciones import notificar_carga_masiva
        notificar_carga_masiva("registros de asistencia", total)
    ss["carga_asist_resultado"] = {"guardados": total, "sesiones_ok": ok_ses,
                                   "sesiones_err": len(err), "detalle_err": err}


def _step_asist(n: int, titulo: str, caption: str = "") -> None:
    st.markdown(
        f'<div class="step-header">'
        f'<span class="step-num">{n}</span>'
        f'<span class="step-title">{titulo}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if caption:
        st.markdown(f'<p class="step-caption">{caption}</p>', unsafe_allow_html=True)


def _render_carga_masiva_asistencia(categorias: list[dict]) -> None:
    """Vista de carga masiva de asistencia desde Excel con validación en vivo."""
    cat_ids_permitidas = {c["id"] for c in categorias}
    cat_por_nombre = {clave_texto(c.get("nombre", "")): c for c in categorias}
    todos_jugadores = obtener_jugadores()
    jugadores_alcance = [
        j for j in todos_jugadores
        if j.get("estado", "Activo") != "Inactivo" and j.get("categoria_id") in cat_ids_permitidas
    ]

    with st.container(border=True):
        st.subheader(":material/upload_file: Carga Masiva de Asistencia")
        st.caption(
            "Carga múltiples registros de asistencia en lote usando la plantilla oficial con autocompletado "
            "de profesor/jugador y validación automática."
        )

        _step_asist(1, "Descarga la plantilla",
                    "Incluye el catálogo actualizado de alumnos activos, listas desplegables y la columna "
                    "<b>resultado_validacion</b> en vivo (OK en verde o error en rojo si la categoría no coincide).")
        try:
            st.download_button(
                label=":material/download: Descargar Plantilla de Asistencia",
                data=generar_plantilla_asistencia(jugadores_alcance, categorias),
                file_name="Plantilla_Asistencia.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                key="dl_plantilla_asistencia",
            )
        except Exception as e:  # noqa: BLE001
            logging.getLogger(__name__).error(f"Error al generar plantilla de asistencia: {e}")
            st.error("No se pudo generar la plantilla de asistencia. Intenta recargar la página.",
                     icon=":material/error:")

        res = st.session_state.pop("carga_asist_resultado", None)
        if res:
            if res["guardados"]:
                st.success(f"Se guardaron {res['guardados']} registro(s) de asistencia en "
                           f"{res['sesiones_ok']} sesión(es).", icon=":material/check_circle:")
            if res["sesiones_err"]:
                st.error(f"No se pudieron guardar {res['sesiones_err']} sesión(es): "
                         + ", ".join(res["detalle_err"]), icon=":material/error:")

        _step_asist(2, "Sube el Excel completado")
        archivo = st.file_uploader("Selecciona el archivo de asistencia (.xlsx)", type=["xlsx"], key="up_asist_excel")
        if archivo is None:
            return

        huella = huella_archivo(archivo)
        if huella and huella == st.session_state.get("carga_asist_huella_guardada"):
            st.info("Este archivo ya se guardó. Para cargar otro, quítalo y sube uno nuevo.",
                    icon=":material/task_alt:")
            return
        df_base, error, aviso, info = _cargar_df_asistencia(archivo)
        for m in info:
            st.info(m, icon=":material/info:")
        if error:
            st.error(error, icon=":material/error:")
            return
        if aviso:
            st.warning(aviso, icon=":material/warning:")
            return

        _step_asist(3, "Revisa, corrige y guarda",
                    "Puedes corregir cualquier celda directamente en la tabla antes de guardar. "
                    "Si una asistencia ya existía para ese día, se actualiza (no se duplica).")

        # Los selectbox solo aceptan valores de la lista: normalizar lo escrito distinto
        mapa_est = {clave_texto(e): e for e in ESTADOS_ASISTENCIA_VALIDOS}
        df_base["estado"] = df_base["estado"].map(lambda v: mapa_est.get(clave_texto(v), v))
        mapa_cat = {clave_texto(c["nombre"]): c["nombre"] for c in categorias}
        df_base["categoria"] = df_base["categoria"].map(lambda v: mapa_cat.get(clave_texto(v), v))

        opciones_cat = [c["nombre"] for c in categorias]
        extras_cat = [v for v in df_base["categoria"].unique() if v and v not in opciones_cat]
        extras_est = [v for v in df_base["estado"].unique() if v and v not in ESTADOS_ASISTENCIA_VALIDOS]
        col_cfg = {
            "_index": st.column_config.Column(COL_FILA, disabled=True, width="small"),
            "categoria": st.column_config.SelectboxColumn("categoria", options=opciones_cat + extras_cat, width="medium"),
            "estado": st.column_config.SelectboxColumn("estado", options=ESTADOS_ASISTENCIA_VALIDOS + extras_est, width="small"),
        }
        df_editado = st.data_editor(
            df_base,
            key=f"carga_asist_editor_{huella[:12]}",
            width="stretch",
            num_rows="dynamic",
            hide_index=False,
            column_config=col_cfg,
        )

        jugadores_por_rut = {
            _norm_rut_asist(j.get("rut", "")): j
            for j in jugadores_alcance
            if j.get("rut")
        }

        conteo_dups: dict[tuple[str, str], int] = {}
        for _, row in df_editado.iterrows():
            dt_t = parsear_fecha(row.get("fecha_sesion", ""))
            rk = _norm_rut_asist(row.get("rut_jugador", ""))
            if dt_t and rk:
                k_dup = (dt_t.isoformat(), rk)
                conteo_dups[k_dup] = conteo_dups.get(k_dup, 0) + 1

        validos: list[dict] = []
        problemas: list[dict] = []
        for pos, (idx, row) in enumerate(df_editado.iterrows(), start=1):
            if all(not limpiar_celda(row.get(c, "")) for c in ["fecha_sesion", "rut_jugador", "categoria", "estado"]):
                continue
            reg, motivo = _validar_fila_asist(row, jugadores_por_rut, cat_por_nombre, conteo_dups)
            if reg:
                validos.append(reg)
            else:
                rut_raw = limpiar_celda(row.get("rut_jugador", ""))
                jug = jugadores_por_rut.get(_norm_rut_asist(rut_raw))
                problemas.append({
                    "Fila Excel": fila_de(idx, pos),
                    "Fecha": limpiar_celda(row.get("fecha_sesion", "")) or "(vacío)",
                    "RUT": rut_raw or "(vacío)",
                    "Jugador": jug["nombre"] if jug else "(no encontrado)",
                    "resultado_validacion": motivo,
                })

        cA, cB = st.columns(2)
        cA.metric("Listas para guardar (OK)", len(validos))
        cB.metric("Con problemas", len(problemas))

        if problemas:
            st.warning("Estas filas tienen observaciones y NO se guardarán. Corrígelas en la tabla de arriba:",
                       icon=":material/warning:")
            st.dataframe(pd.DataFrame(problemas), width="stretch", hide_index=True)

        st.button(
            f"Guardar {len(validos)} asistencia(s)",
            type="primary",
            width="stretch",
            disabled=len(validos) == 0,
            key="btn_guardar_asist_masivo",
            on_click=_cb_guardar_asistencia,
            args=(validos, {c["id"]: c["nombre"] for c in categorias}, huella),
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
    rol = st.session_state.user.get("rol")

    # Un profesor solo trabaja con las categorias que tiene asignadas: el resto
    # no debe aparecer en sus selectores ni filtros. Los datos ya estan
    # restringidos por RLS; esto alinea la interfaz con ese alcance.
    if rol == "Profesor":
        uid = st.session_state.user.get("id")
        categorias = [c for c in categorias if c.get("profesor_id") == uid]

    opciones_vista = ["Tomar Asistencia", "Historial de Asistencia", "Carga Masiva (Excel)"]
    if rol == "Administrador":
        opciones_vista.append("Asistencia Profesores")

    # Selector de vista persistente: evita volver a 'Tomar Asistencia' al filtrar en Historial
    vista = st.segmented_control(
        "Vista",
        options=opciones_vista,
        default="Tomar Asistencia",
        required=True,
        label_visibility="collapsed",
        key="asistencia_vista",
    )

    if vista == "Asistencia Profesores":
        _render_asistencia_profesores(categorias)
        return

    if not categorias:
        st.warning("No hay categorías creadas. Ve a 'Categorías' para crear una.")
        return

    if vista == "Historial de Asistencia":
        _render_historial_asistencia(categorias)
    elif vista == "Carga Masiva (Excel)":
        _render_carga_masiva_asistencia(categorias)
    else:
        _render_tomar_asistencia(categorias)


if __name__ == "__main__":
    if "authenticated" not in st.session_state or not st.session_state.authenticated:
        st.switch_page("app.py")
    else:
        render_asistencia()
