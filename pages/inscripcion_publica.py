"""
=============================================================================
 MÓDULO: FORMULARIO PÚBLICO DE PRE-INSCRIPCIÓN (APODERADO + ALUMNOS)
=============================================================================
Accesible mediante ?inscripcion=1 o desde el enlace en el Login.
Permite a un apoderado ingresar sus datos y los de 1 o más hijos para que
la Administración revise, asigne categoría y apruebe su incorporación.
=============================================================================
"""

from __future__ import annotations

from datetime import date
from backend.utils import hoy_chile
from html import escape as html_escape

import streamlit as st

from backend.inscripciones import (
    crear_solicitud_inscripcion,
    inscripciones_habilitadas,
    normalizar_rut,
    obtener_config_inscripcion,
)
from backend.utils import (
    correo_valido,
    validar_celular_chileno,
    validar_nombre_completo,
    validar_rut,
)
from pages.login import _fondo_data_uri, _logo_data_uri

_SVG_ICONS = {
    "info": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/>'
        '<line x1="12" y1="8" x2="12.01" y2="8"/></svg>'
    ),
    "success": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/>'
        '<polyline points="22 4 12 14.01 9 11.01"/></svg>'
    ),
    "warning": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/>'
        '<line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
    ),
    "error": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/>'
        '<line x1="9" y1="9" x2="15" y2="15"/></svg>'
    ),
}

_INSC_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap');

html, body, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp label, .stApp input, .stApp textarea, .stApp button {
    font-family: 'Poppins', sans-serif !important;
}
.stApp {
    min-height: 100vh !important;
    background-color: #0B0F12 !important;
    background-image:
        radial-gradient(ellipse at center, rgba(0, 0, 0, 0.16) 0%, rgba(0, 0, 0, 0.58) 100%),
        linear-gradient(180deg, rgba(0, 0, 0, 0.30) 0%, rgba(0, 0, 0, 0.18) 50%, rgba(0, 0, 0, 0.44) 100%),
        url("__INSC_BG_URI__") !important;
    background-position: center center !important;
    background-size: cover !important;
    background-repeat: no-repeat !important;
    background-attachment: fixed !important;
}
[data-testid="stHeader"], #MainMenu, footer,
[data-testid="stToolbar"], [data-testid="stDecoration"],
[data-testid="stSidebar"],
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    display: none !important;
}
/* Scroll vertical nativo y fluido en PC y celular (sin atrapar en flex/overflow:hidden) */
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
    display: block !important;
    height: auto !important;
    min-height: 100vh !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    -webkit-overflow-scrolling: touch !important;
}
div.block-container,
[data-testid="stMainBlockContainer"] {
    max-width: 680px !important;
    width: 92vw !important;
    margin: 28px auto 48px auto !important;
    padding: 0 !important;
    background: #FFFFFF !important;
    border-radius: 22px !important;
    box-shadow: 0 30px 75px rgba(0, 0, 0, 0.62), 0 0 0 1px rgba(255, 255, 255, 0.12) !important;
    overflow: visible !important;
    box-sizing: border-box !important;
}
/* Ocultar contenedores de <style> vacíos para que no creen una franja blanca arriba del header */
div.block-container [data-testid="stElementContainer"]:has(style):not(:has(.insc-header)):not(:has(.insc-sec-head)) {
    display: none !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}
div.block-container > [data-testid="stVerticalBlock"],
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
    gap: 0 !important;
}

.insc-header {
    background:
        radial-gradient(circle at 50% 25%, rgba(200, 16, 46, 0.30) 0%, transparent 62%),
        linear-gradient(155deg, #1A1A1E 0%, #0E0E11 100%);
    padding: 26px 28px 22px 28px;
    text-align: center;
    border-bottom: 4px solid #C8102E;
    border-radius: 22px 22px 0 0;
}
.insc-logo {
    width: 76px;
    height: auto;
    display: block;
    margin: 0 auto 10px auto;
    filter: drop-shadow(0 8px 18px rgba(0, 0, 0, 0.55));
}
.insc-brand {
    color: #FFFFFF !important;
    font-size: 19px !important;
    font-weight: 800 !important;
    letter-spacing: 0.9px;
    text-transform: uppercase;
    margin: 0 !important;
    line-height: 1.25;
}
.insc-sub {
    color: #FDA4AF !important;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    margin: 5px 0 0 0 !important;
}
.st-key-insc_body {
    padding: 24px 32px 30px 32px !important;
}
.st-key-insc_body > [data-testid="stVerticalBlock"] {
    gap: 0.75rem !important;
}

.insc-sec-head {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 8px 0 4px 0;
    padding-bottom: 8px;
    border-bottom: 1.5px solid #ECEEF2;
}
.insc-sec-num {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%);
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 700;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-shadow: 0 2px 8px rgba(200, 16, 46, 0.30);
}
.insc-sec-title {
    font-size: 15.5px !important;
    font-weight: 700 !important;
    color: #111827 !important;
    margin: 0 !important;
}
.insc-sec-sub {
    font-size: 11.5px !important;
    color: #6B7280 !important;
    margin: 0 0 0 auto !important;
}
.insc-child-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: #FFF1F3;
    border: 1px solid #F7C8D0;
    color: #8E0B20;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    padding: 4px 11px;
    border-radius: 999px;
    margin-bottom: 6px;
}
.insc-alert {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    border-radius: 12px;
    padding: 11px 14px;
    margin: 0 0 4px 0;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    line-height: 1.48 !important;
}
.insc-alert svg { width: 18px; height: 18px; flex-shrink: 0; margin-top: 1px; }
.insc-alert-info    { background: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; }
.insc-alert-success { background: #ECFDF5; color: #166534; border: 1px solid #A7F3D0; }
.insc-alert-warning { background: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; }
.insc-alert-error   { background: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; }

.insc-state-box {
    text-align: center;
    padding: 14px 8px 18px 8px;
}
.insc-state-ico {
    width: 64px;
    height: 64px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto 14px auto;
}
.insc-state-ico svg { width: 32px; height: 32px; }
.insc-state-ico-ok   { background: #DCFCE7; border: 2px solid #86EFAC; color: #15803D; }
.insc-state-ico-warn { background: #FEF3C7; border: 2px solid #FCD34D; color: #B45309; }
.insc-state-title {
    font-size: 21px !important;
    font-weight: 800 !important;
    color: #111827 !important;
    margin: 0 0 8px 0 !important;
}
.insc-state-desc {
    font-size: 13.5px !important;
    color: #4B5563 !important;
    line-height: 1.58 !important;
    margin: 0 !important;
}

/* Tarjetas de cada alumno */
.st-key-insc_body [data-testid="stVerticalBlockBorderWrapper"] {
    background: #FAFAFC !important;
    border: 1.5px solid #E8EAEF !important;
    border-radius: 14px !important;
    padding: 4px 2px !important;
}

/* Inputs limpios */
div.block-container .stTextInput > label,
div.block-container .stDateInput > label,
div.block-container .stTextArea > label {
    font-size: 11px !important;
    font-weight: 700 !important;
    color: #C8102E !important;
    text-transform: uppercase !important;
    letter-spacing: 0.7px !important;
    margin-bottom: 4px !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"],
div.block-container .stDateInput [data-baseweb="input"],
div.block-container .stTextArea [data-baseweb="textarea"] {
    border: 1.5px solid #DFE3EC !important;
    border-radius: 10px !important;
    background: #FFFFFF !important;
    box-shadow: none !important;
    min-height: 44px !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"]:focus-within,
div.block-container .stDateInput [data-baseweb="input"]:focus-within,
div.block-container .stTextArea [data-baseweb="textarea"]:focus-within {
    border-color: #C8102E !important;
    box-shadow: 0 0 0 3px rgba(200, 16, 46, 0.12) !important;
    background: #FFFFFF !important;
}
div.block-container .stTextInput [data-baseweb="base-input"] {
    background: transparent !important;
    border: none !important;
}
div.block-container .stTextInput input,
div.block-container .stDateInput input {
    border: none !important;
    background: transparent !important;
    font-size: 14px !important;
    color: #1A1A1A !important;
}
[data-testid="InputInstructions"] { display: none !important; }

/* Checkbox privacidad legible */
div.block-container .stCheckbox {
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    padding: 10px 12px;
}
div.block-container .stCheckbox label p {
    font-size: 12.5px !important;
    line-height: 1.48 !important;
    color: #374151 !important;
}

.st-key-insc_btn_submit button,
.st-key-insc_btn_login button {
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 12px !important;
    height: 50px !important;
    font-size: 13.5px !important;
    font-weight: 700 !important;
    letter-spacing: 1.2px !important;
    text-transform: uppercase !important;
    box-shadow: 0 6px 20px rgba(200, 16, 46, 0.36) !important;
    margin-top: 4px !important;
}
.st-key-insc_btn_submit button:hover,
.st-key-insc_btn_login button:hover {
    transform: translateY(-1px) !important;
    box-shadow: 0 10px 26px rgba(200, 16, 46, 0.50) !important;
}
.st-key-insc_btn_submit button p,
.st-key-insc_btn_login button p {
    color: #FFFFFF !important;
}

.st-key-insc_hijos_ctrl [data-testid="stHorizontalBlock"] {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: 10px !important;
}
.st-key-insc_hijos_ctrl [data-testid="stColumn"] {
    flex: 1 1 50% !important;
    width: 50% !important;
    min-width: 0 !important;
}
.st-key-insc_hijos_ctrl button {
    border-radius: 10px !important;
    font-size: 12.5px !important;
    font-weight: 600 !important;
    min-height: 42px !important;
    background: #FFFFFF !important;
    border: 1.5px solid #D9DCE3 !important;
    color: #1F2937 !important;
}
.st-key-insc_hijos_ctrl button:hover:not(:disabled) {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF8F9 !important;
}
.st-key-insc_hijos_ctrl button p {
    color: inherit !important;
    white-space: nowrap !important;
}

/* Botón terciario inferior */
div.block-container button[kind="tertiary"],
div.block-container [data-testid="stBaseButton-tertiary"] {
    color: #6B7280 !important;
    font-size: 13px !important;
    font-weight: 500 !important;
}
div.block-container button[kind="tertiary"]:hover,
div.block-container [data-testid="stBaseButton-tertiary"]:hover {
    color: #C8102E !important;
}

/* ==================== OPTIMIZACIÓN 100% CELULAR ==================== */
@media (max-width: 640px) {
    .stApp {
        background-attachment: scroll !important;
    }
    div.block-container,
    [data-testid="stMainBlockContainer"] {
        width: 95vw !important;
        margin: 10px auto 32px auto !important;
        border-radius: 18px !important;
        box-shadow: 0 14px 36px rgba(0, 0, 0, 0.50) !important;
    }
    .insc-header {
        padding: 20px 16px 16px 16px;
        border-radius: 18px 18px 0 0;
    }
    .insc-logo { width: 62px; }
    .insc-brand { font-size: 16.5px !important; }
    .insc-sub { font-size: 11.5px !important; }
    .st-key-insc_body { padding: 18px 16px 24px 16px !important; }
    .insc-sec-sub { display: none !important; }
    /* 16px evita que iOS Safari haga zoom automático al enfocar inputs */
    div.block-container .stTextInput input,
    div.block-container .stDateInput input,
    div.block-container textarea {
        font-size: 16px !important;
    }
    div.block-container .stTextInput [data-testid="stTextInputRootElement"],
    div.block-container .stDateInput [data-baseweb="input"] {
        min-height: 46px !important;
    }
    .st-key-insc_hijos_ctrl button {
        font-size: 12px !important;
        padding: 6px 8px !important;
        min-height: 44px !important;
    }
    .st-key-insc_btn_submit button,
    .st-key-insc_btn_login button {
        height: 50px !important;
        font-size: 13px !important;
        letter-spacing: 0.8px !important;
    }
}
</style>
"""


def _render_alert(tipo: str, texto: str) -> None:
    t = tipo if tipo in _SVG_ICONS else "info"
    st.markdown(
        f'<div class="insc-alert insc-alert-{t}">{_SVG_ICONS[t]}<span>{html_escape(texto)}</span></div>',
        unsafe_allow_html=True,
    )


def _ir_a_login() -> None:
    st.session_state.pop("insc_enviada_ok", None)
    st.session_state.recuperacion_fase = 0
    st.query_params.pop("inscripcion", None)
    st.rerun()


def render_inscripcion_publica() -> None:
    """Renderiza el cuestionario público de pre-inscripción de apoderado y alumnos."""
    st.markdown(_INSC_CSS.replace("__INSC_BG_URI__", _fondo_data_uri()), unsafe_allow_html=True)

    st.markdown(
        f'''
        <div class="insc-header">
            <img class="insc-logo" src="{_logo_data_uri()}" alt="Logo Academia Deportiva La Serena">
            <p class="insc-brand">Academia Deportiva La Serena</p>
            <p class="insc-sub">Solicitud de Inscripción · Nuevo Apoderado y Alumnos</p>
        </div>
        ''',
        unsafe_allow_html=True,
    )

    with st.container(key="insc_body"):
        # Si el administrador o un usuario logueado abrió el enlace para probarlo
        if st.session_state.get("authenticated") and st.session_state.get("user"):
            usr_nom = st.session_state.user.get("nombre", "tu cuenta")
            _render_alert("info", f"Estás viendo el formulario público con sesión iniciada ({usr_nom}).")
            if st.button("← Volver a mi panel", type="tertiary", width="stretch", key="btn_insc_volver_panel"):
                st.query_params.pop("inscripcion", None)
                st.rerun()

        # Verificar tabla habilitada
        if not inscripciones_habilitadas():
            st.markdown(
                f'''
                <div class="insc-state-box">
                    <div class="insc-state-ico insc-state-ico-warn">{_SVG_ICONS["warning"]}</div>
                    <p class="insc-state-title">Inscripciones aún no activadas</p>
                    <p class="insc-state-desc">
                        El formulario de pre-inscripción en línea todavía no ha sido habilitado por la administración.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            with st.container(key="insc_btn_login"):
                if st.button("IR A INICIAR SESIÓN", type="primary", width="stretch", key="btn_insc_off_login"):
                    _ir_a_login()
            return

        # Verificar si están pausadas por el Administrador
        cfg_insc = obtener_config_inscripcion()
        if not cfg_insc.get("abiertas", True):
            st.markdown(
                f'''
                <div class="insc-state-box">
                    <div class="insc-state-ico insc-state-ico-warn">{_SVG_ICONS["warning"]}</div>
                    <p class="insc-state-title">Inscripciones pausadas</p>
                    <p class="insc-state-desc">{html_escape(cfg_insc["mensaje_pausa"])}</p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            with st.container(key="insc_btn_login"):
                if st.button("IR A INICIAR SESIÓN", type="primary", width="stretch", key="btn_insc_pausa_login"):
                    _ir_a_login()
            return

        # Pantalla de confirmación tras envío exitoso
        res_ok = st.session_state.get("insc_enviada_ok")
        if res_ok:
            hijos_txt = ", ".join(res_ok.get("jugadores") or [])
            st.markdown(
                f'''
                <div class="insc-state-box">
                    <div class="insc-state-ico insc-state-ico-ok">{_SVG_ICONS["success"]}</div>
                    <p class="insc-state-title">¡Solicitud enviada!</p>
                    <p class="insc-state-desc">
                        Recibimos los datos de <strong>{html_escape(res_ok.get("apoderado", ""))}</strong>
                        ({html_escape(hijos_txt)}).<br><br>
                        La administración revisará tu solicitud, asignará la categoría correspondiente y te enviará
                        un enlace al correo <strong>{html_escape(res_ok.get("correo", ""))}</strong> para activar tu contraseña.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            with st.container(key="insc_btn_login"):
                if st.button("IR A INICIAR SESIÓN", type="primary", width="stretch", key="btn_insc_ok_login"):
                    _ir_a_login()
            if st.button("Enviar otra solicitud", type="tertiary", width="stretch", key="btn_insc_otra"):
                st.session_state.pop("insc_enviada_ok", None)
                st.session_state["insc_num_hijos"] = 1
                st.session_state["insc_form_ver"] = st.session_state.get("insc_form_ver", 0) + 1
                st.rerun()
            return

        # Estado del formulario dinámico (cantidad de hijos)
        if "insc_num_hijos" not in st.session_state:
            st.session_state["insc_num_hijos"] = 1
        if "insc_form_ver" not in st.session_state:
            st.session_state["insc_form_ver"] = 0

        ver = st.session_state["insc_form_ver"]
        num_hijos = int(st.session_state["insc_num_hijos"])

        _render_alert(
            "info",
            "Completa tus datos y los de tus alumnos. Tu solicitud quedará pendiente hasta que la administración la confirme y te envíe tu acceso al portal.",
        )

        # Sección 1: Datos del Apoderado (filas simétricas sin campos huérfanos)
        st.markdown(
            '<div class="insc-sec-head"><span class="insc-sec-num">1</span>'
            '<p class="insc-sec-title">Datos del Apoderado</p>'
            '<span class="insc-sec-sub">Contacto principal</span></div>',
            unsafe_allow_html=True,
        )
        apo_nombre = st.text_input("Nombre Completo *", placeholder="Ej: María González Pérez", key=f"insc_apo_nom_{ver}")
        if apo_nombre.strip():
            _err_nom = validar_nombre_completo(apo_nombre, "El nombre")
            if _err_nom:
                st.caption(f":red[{_err_nom}]")
        c1, c2 = st.columns(2)
        with c1:
            apo_rut = st.text_input("RUT del Apoderado *", placeholder="12345678-9", key=f"insc_apo_rut_{ver}")
            if apo_rut.strip() and not validar_rut(normalizar_rut(apo_rut)):
                st.caption(":red[RUT inválido. Ejemplo: 12345678-9]")
        with c2:
            apo_correo = st.text_input("Correo Electrónico *", placeholder="tucorreo@ejemplo.com", key=f"insc_apo_mail_{ver}")
            if apo_correo.strip() and not correo_valido(apo_correo):
                st.caption(":red[Correo inválido. Ejemplo: nombre@dominio.cl]")

        c3, c4 = st.columns(2)
        with c3:
            apo_tel = st.text_input("Teléfono / WhatsApp *", placeholder="+56 9 1234 5678", key=f"insc_apo_tel_{ver}")
            if apo_tel.strip() and validar_celular_chileno(apo_tel):
                st.caption(":red[Debe ser un celular chileno: 9 dígitos que empiecen con 9]")
        with c4:
            tel_emerg = st.text_input("Teléfono de Emergencia *", placeholder="+56 9 8765 4321", key=f"insc_apo_emerg_{ver}")
            if tel_emerg.strip() and validar_celular_chileno(tel_emerg):
                st.caption(":red[Debe ser un celular chileno: 9 dígitos que empiecen con 9]")

        # Sección 2: Datos de los Alumnos (1..6 alumnos, filas limpias y balanceadas)
        st.markdown(
            '<div class="insc-sec-head"><span class="insc-sec-num">2</span>'
            '<p class="insc-sec-title">Datos del Alumno(a)</p>'
            '<span class="insc-sec-sub">Puedes agregar varios alumnos</span></div>',
            unsafe_allow_html=True,
        )

        jugadores_form: list[dict] = []
        hoy = hoy_chile()
        for i in range(num_hijos):
            with st.container(border=True):
                st.markdown(f'<span class="insc-child-badge">Alumno #{i + 1}</span>', unsafe_allow_html=True)
                j_nom = st.text_input("Nombre Completo *", placeholder="Ej: Mateo González Pérez", key=f"insc_j_nom_{ver}_{i}")
                if j_nom.strip():
                    _err_nom_j = validar_nombre_completo(j_nom, "El nombre")
                    if _err_nom_j:
                        st.caption(f":red[{_err_nom_j}]")
                jc1, jc2 = st.columns(2)
                with jc1:
                    j_rut = st.text_input("RUT del Alumno *", placeholder="21988505-9", key=f"insc_j_rut_{ver}_{i}")
                    if j_rut.strip() and not validar_rut(normalizar_rut(j_rut)):
                        st.caption(":red[RUT inválido. Ejemplo: 21988505-9]")
                with jc2:
                    # Vacía y sin min/max: antes partía en 01/01/2015 y, si se escribía
                    # una fecha fuera de rango, Streamlit devolvía la anterior y se
                    # enviaba 2015-01-01 sin aviso. El backend valida el rango.
                    j_fnac = st.date_input(
                        "Fecha de Nacimiento *",
                        value=None,
                        # Sin limites explicitos Streamlit solo admite los ultimos 10 años
                        min_value=date(2004, 1, 1),
                        max_value=hoy,
                        format="DD/MM/YYYY",
                        key=f"insc_j_fnac_{ver}_{i}",
                    )
                    if j_fnac and j_fnac > hoy:
                        st.caption(":red[La fecha de nacimiento no puede ser futura.]")
                    elif j_fnac and j_fnac.year < 2004:
                        st.caption(":red[Revisa el año de nacimiento.]")

                jugadores_form.append({
                    "rut": j_rut,
                    "nombre": j_nom,
                    "fecha_nacimiento": j_fnac.isoformat() if j_fnac else "",
                })

        with st.container(key="insc_hijos_ctrl"):
            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button(
                    "Agregar otro alumno",
                    icon=":material/add:",
                    type="secondary",
                    width="stretch",
                    disabled=num_hijos >= 6,
                    key="btn_insc_add_hijo",
                ):
                    st.session_state["insc_num_hijos"] = min(6, num_hijos + 1)
                    st.rerun()
            with bc2:
                if st.button(
                    "Quitar último",
                    icon=":material/remove:",
                    type="secondary",
                    width="stretch",
                    disabled=num_hijos <= 1,
                    key="btn_insc_del_hijo",
                ):
                    st.session_state["insc_num_hijos"] = max(1, num_hijos - 1)
                    st.rerun()

        privacidad_ok = st.checkbox(
            "Declaro que soy el tutor legal del menor y **acepto la Política de Privacidad**. "
            "Autorizo el tratamiento de mis datos personales y los de mi pupilo/a para fines de gestión de la academia (Ley 19.628).",
            key=f"insc_priv_{ver}",
        )

        with st.container(key="insc_btn_submit"):
            enviar = st.button("ENVIAR SOLICITUD DE INSCRIPCIÓN", type="primary", width="stretch", key="btn_insc_enviar")

        if enviar:
            with st.spinner("Enviando solicitud de inscripción..."):
                res = crear_solicitud_inscripcion({
                    "apoderado_rut": apo_rut,
                    "apoderado_nombre": apo_nombre,
                    "apoderado_correo": apo_correo,
                    "apoderado_telefono": apo_tel,
                    "telefono_emergencia": tel_emerg,
                    "jugadores": jugadores_form,
                    "privacidad_aceptada": privacidad_ok,
                })
            if res["ok"]:
                st.session_state["insc_enviada_ok"] = {
                    "apoderado": apo_nombre.strip(),
                    "correo": apo_correo.strip().lower(),
                    "jugadores": [j["nombre"].strip() for j in jugadores_form],
                }
                st.rerun()
            else:
                tipo_err = "warning" if res.get("motivo") not in ("error_interno", "no_habilitado") else "error"
                _render_alert(tipo_err, res["mensaje"])

        if st.button("← Ya tengo cuenta · Iniciar sesión", type="tertiary", width="stretch", key="btn_insc_ir_login"):
            _ir_a_login()
