"""
=============================================================================
 MÓDULO: REGISTRO DE APODERADO (vía link de invitación)
=============================================================================
Permite al apoderado crear su cuenta usando el token único (?token=<token>).
Alineado visualmente con el login corporativo, 100% responsive en celular y
sin dependencia de fuentes Material externas para alertas.
=============================================================================
"""

from __future__ import annotations

import re
from html import escape as html_escape

import streamlit as st

from backend.database import crear_cuenta_apoderado, validar_token_apoderado_detallado
from backend.recuperacion import validar_nueva_contrasena
from pages.login import _fondo_data_uri, _logo_data_uri

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_SVG_LOCK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/>'
    '<path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>'
)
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

_REG_APO_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap');

html, body, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp label, .stApp input, .stApp button {
    font-family: 'Poppins', sans-serif !important;
}
.stApp {
    min-height: 100vh !important;
    background-color: #0B0F12 !important;
    background-image:
        radial-gradient(ellipse at center, rgba(0, 0, 0, 0.14) 0%, rgba(0, 0, 0, 0.52) 100%),
        linear-gradient(180deg, rgba(0, 0, 0, 0.28) 0%, rgba(0, 0, 0, 0.18) 50%, rgba(0, 0, 0, 0.36) 100%),
        url("__REG_BG_URI__") !important;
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
    max-width: 500px !important;
    width: 92vw !important;
    margin: 28px auto 48px auto !important;
    padding: 0 !important;
    background: #FFFFFF !important;
    border-radius: 22px !important;
    box-shadow: 0 30px 75px rgba(0, 0, 0, 0.62), 0 0 0 1px rgba(255, 255, 255, 0.12) !important;
    overflow: visible !important;
    box-sizing: border-box !important;
}
div.block-container [data-testid="stElementContainer"]:has(style):not(:has(.reg-header)) {
    display: none !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}
div.block-container > [data-testid="stVerticalBlock"],
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
    gap: 0 !important;
}
.reg-header {
    background:
        radial-gradient(circle at 50% 25%, rgba(200, 16, 46, 0.28) 0%, transparent 62%),
        linear-gradient(155deg, #1A1A1E 0%, #0E0E11 100%);
    padding: 26px 28px 22px 28px;
    text-align: center;
    border-bottom: 4px solid #C8102E;
    border-radius: 22px 22px 0 0;
}
.reg-logo {
    width: 78px;
    height: auto;
    display: block;
    margin: 0 auto 10px auto;
    filter: drop-shadow(0 8px 18px rgba(0, 0, 0, 0.55));
}
.reg-brand {
    color: #FFFFFF !important;
    font-size: 18px !important;
    font-weight: 800 !important;
    letter-spacing: 0.9px;
    text-transform: uppercase;
    margin: 0 !important;
    line-height: 1.25;
}
.reg-sub {
    color: #FDA4AF !important;
    font-size: 12px !important;
    font-weight: 500 !important;
    margin: 4px 0 0 0 !important;
}

.st-key-reg_body {
    padding: 24px 32px 26px 32px !important;
}

.reg-welcome {
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    padding: 12px 14px;
    margin: 0 0 16px 0;
}
.reg-welcome-title {
    font-size: 14.5px !important;
    font-weight: 700 !important;
    color: #111827 !important;
    margin: 0 !important;
    line-height: 1.3;
}
.reg-welcome-desc {
    font-size: 12.5px !important;
    color: #4B5563 !important;
    margin: 3px 0 0 0 !important;
    line-height: 1.4;
}
.reg-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 9px;
}
.reg-chip {
    display: inline-flex;
    align-items: center;
    background: #FFF1F3;
    border: 1px solid #F7C8D0;
    color: #8E0B20;
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

.reg-alert {
    display: flex;
    align-items: flex-start;
    gap: 9px;
    border-radius: 10px;
    padding: 10px 12px;
    margin: 0 0 14px 0;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    line-height: 1.45 !important;
}
.reg-alert svg {
    width: 17px;
    height: 17px;
    flex-shrink: 0;
    margin-top: 1px;
}
.reg-alert-info    { background: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; }
.reg-alert-success { background: #ECFDF5; color: #166534; border: 1px solid #A7F3D0; }
.reg-alert-warning { background: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; }
.reg-alert-error   { background: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; }

.reg-state-box {
    text-align: center;
    padding: 8px 4px 14px 4px;
}
.reg-state-ico {
    width: 60px;
    height: 60px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto 14px auto;
}
.reg-state-ico svg { width: 30px; height: 30px; }
.reg-state-ico-ok   { background: #DCFCE7; border: 2px solid #86EFAC; color: #15803D; }
.reg-state-ico-info { background: #DBEAFE; border: 2px solid #93C5FD; color: #1D4ED8; }
.reg-state-ico-warn { background: #FEF3C7; border: 2px solid #FCD34D; color: #B45309; }
.reg-state-ico-err  { background: #FEE2E2; border: 2px solid #FCA5A5; color: #B91C1C; }
.reg-state-title {
    font-size: 20px !important;
    font-weight: 800 !important;
    color: #111827 !important;
    margin: 0 0 8px 0 !important;
}
.reg-state-desc {
    font-size: 13px !important;
    color: #4B5563 !important;
    line-height: 1.55 !important;
    margin: 0 !important;
}

/* Inputs unificados */
div.block-container [data-testid="stForm"] {
    background: transparent !important;
    border: none !important;
    padding: 0 !important;
    box-shadow: none !important;
}
div.block-container .stTextInput {
    margin-bottom: 12px !important;
}
div.block-container .stTextInput > label {
    font-size: 11px !important;
    font-weight: 700 !important;
    color: #C8102E !important;
    text-transform: uppercase !important;
    letter-spacing: 0.75px !important;
    margin-bottom: 4px !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"],
div.block-container .stTextInput [data-baseweb="input"] {
    border: 1.5px solid #E2E5EC !important;
    border-radius: 10px !important;
    background: #F9FAFB !important;
    min-height: 45px !important;
    height: 45px !important;
    box-shadow: none !important;
    overflow: hidden !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"]:focus-within,
div.block-container .stTextInput [data-baseweb="input"]:focus-within {
    border-color: #C8102E !important;
    box-shadow: 0 0 0 3px rgba(200, 16, 46, 0.13) !important;
    background: #FFFFFF !important;
}
div.block-container .stTextInput [data-baseweb="base-input"] {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}
div.block-container .stTextInput input {
    border: none !important;
    background: transparent !important;
    box-shadow: none !important;
    padding: 10px 14px !important;
    font-size: 14px !important;
    color: #1A1A1A !important;
    height: 100% !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"] button {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    color: #6B7280 !important;
    padding: 0 12px !important;
    height: 100% !important;
}
[data-testid="InputInstructions"] { display: none !important; }

.reg-hint {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px !important;
    color: #6B7280 !important;
    margin: -4px 0 12px 0 !important;
    line-height: 1.35 !important;
}
.reg-hint svg { width: 13px; height: 13px; color: #9CA3AF; flex-shrink: 0; }

div.block-container .stFormSubmitButton > button,
.st-key-reg_btn_login button {
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    height: 48px !important;
    font-size: 13.5px !important;
    font-weight: 700 !important;
    letter-spacing: 1.5px !important;
    text-transform: uppercase !important;
    box-shadow: 0 6px 20px rgba(200, 16, 46, 0.40) !important;
    margin-top: 8px !important;
}
div.block-container .stFormSubmitButton > button:hover,
.st-key-reg_btn_login button:hover {
    transform: translateY(-1px) !important;
    box-shadow: 0 10px 26px rgba(200, 16, 46, 0.55) !important;
}
div.block-container .stFormSubmitButton > button p,
.st-key-reg_btn_login button p {
    color: #FFFFFF !important;
}

.reg-footer {
    font-size: 11.5px !important;
    color: #9CA3AF !important;
    text-align: center;
    margin: 16px 0 0 0 !important;
}

@media (max-width: 640px) {
    .stApp { background-attachment: scroll !important; }
    div.block-container,
    [data-testid="stMainBlockContainer"] {
        width: 94vw !important;
        margin: 12px auto 32px auto !important;
        border-radius: 18px !important;
    }
    .reg-header {
        padding: 20px 18px 16px 18px;
        border-radius: 18px 18px 0 0;
    }
    .reg-logo { width: 64px; }
    .reg-brand { font-size: 16px !important; }
    .st-key-reg_body { padding: 18px 18px 22px 18px !important; }
    div.block-container .stTextInput input { font-size: 16px !important; }
}
</style>
"""


def _render_alert(tipo: str, texto: str) -> None:
    t = tipo if tipo in _SVG_ICONS else "info"
    st.markdown(
        f'<div class="reg-alert reg-alert-{t}">{_SVG_ICONS[t]}<span>{html_escape(texto)}</span></div>',
        unsafe_allow_html=True,
    )


def _boton_ir_login(correo_prefill: str = "", texto: str = "IR A INICIAR SESIÓN") -> None:
    with st.container(key="reg_btn_login"):
        if st.button(texto, type="primary", width="stretch", key="btn_reg_ir_login"):
            if correo_prefill:
                st.session_state["login_email"] = correo_prefill
            st.session_state.pop("login_password", None)
            st.session_state.pop("reg_apo_creado", None)
            st.session_state.recuperacion_fase = 0
            st.query_params.pop("token", None)
            st.rerun()


def render_registro_apoderado(token: str) -> None:
    """Pantalla de creación de cuenta para el apoderado invitado."""
    st.markdown(_REG_APO_CSS.replace("__REG_BG_URI__", _fondo_data_uri()), unsafe_allow_html=True)

    st.markdown(
        f'''
        <div class="reg-header">
            <img class="reg-logo" src="{_logo_data_uri()}" alt="Logo Academia Deportiva La Serena">
            <p class="reg-brand">Academia Deportiva La Serena</p>
            <p class="reg-sub">Activación de cuenta · Portal Apoderado</p>
        </div>
        ''',
        unsafe_allow_html=True,
    )

    with st.container(key="reg_body"):
        # Si ya tiene otra sesión abierta en este navegador (ej. Admin probando el link)
        if st.session_state.get("authenticated") and st.session_state.get("user"):
            usr_actual = st.session_state.user.get("nombre", "tu cuenta")
            _render_alert(
                "info",
                f"Tienes otra sesión iniciada ({usr_actual}). Estás viendo el formulario de invitación.",
            )
            if st.button("← Volver a mi panel", type="tertiary", width="stretch", key="btn_reg_volver_panel"):
                st.query_params.pop("token", None)
                st.rerun()

        # Pantalla de éxito inmediata tras crear la cuenta
        creado_info = st.session_state.get("reg_apo_creado")
        if creado_info and creado_info.get("token") == token:
            correo_ok = creado_info.get("email", "")
            st.markdown(
                f'''
                <div class="reg-state-box">
                    <div class="reg-state-ico reg-state-ico-ok">{_SVG_ICONS["success"]}</div>
                    <p class="reg-state-title">¡Cuenta creada!</p>
                    <p class="reg-state-desc">
                        Tu acceso al <strong>Portal Apoderado</strong> ya está activo con el correo
                        <strong>{html_escape(correo_ok)}</strong>.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            _boton_ir_login(correo_prefill=correo_ok)
            return

        # Validar token con diagnóstico detallado
        validacion = validar_token_apoderado_detallado(token)
        estado_tok = validacion["estado"]

        if estado_tok == "ya_registrado":
            st.markdown(
                f'''
                <div class="reg-state-box">
                    <div class="reg-state-ico reg-state-ico-info">{_SVG_ICONS["info"]}</div>
                    <p class="reg-state-title">Tu cuenta ya está activa</p>
                    <p class="reg-state-desc">
                        Este enlace ya fue utilizado para crear tu cuenta. Puedes ingresar directamente
                        o usar <strong>¿Olvidaste tu contraseña?</strong> si necesitas restablecer tu clave.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            _boton_ir_login()
            return

        if estado_tok == "expirado":
            st.markdown(
                f'''
                <div class="reg-state-box">
                    <div class="reg-state-ico reg-state-ico-warn">{_SVG_ICONS["warning"]}</div>
                    <p class="reg-state-title">Enlace expirado</p>
                    <p class="reg-state-desc">
                        Este link de invitación superó su vigencia de <strong>7 días</strong>.
                        Solicita al administrador que te genere uno nuevo.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            _boton_ir_login()
            return

        if estado_tok != "valido" or not validacion.get("apoderado"):
            st.markdown(
                f'''
                <div class="reg-state-box">
                    <div class="reg-state-ico reg-state-ico-err">{_SVG_ICONS["error"]}</div>
                    <p class="reg-state-title">Enlace no válido</p>
                    <p class="reg-state-desc">
                        Este enlace ya fue usado, fue reemplazado por uno más reciente o no existe.
                        Si ya creaste tu cuenta, inicia sesión con tu correo. Si no, pide al
                        administrador un enlace nuevo.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )
            _boton_ir_login()
            return

        apoderado = validacion["apoderado"]
        jugadores = validacion.get("jugadores") or []
        nombre_apoderado = apoderado.get("nombre", "Apoderado")
        correo_default = (apoderado.get("correo") or "").strip().lower()

        chips_html = ""
        if jugadores:
            etiqueta_jug = "Jugador:" if len(jugadores) == 1 else "Jugadores:"
            chips_items = "".join(f'<span class="reg-chip">{html_escape(j)}</span>' for j in jugadores)
            chips_html = f'<div class="reg-chips"><span style="font-size:11.5px;color:#6B7280;align-self:center;">{etiqueta_jug}</span>{chips_items}</div>'

        st.markdown(
            f'''
            <div class="reg-welcome">
                <p class="reg-welcome-title">¡Hola, {html_escape(nombre_apoderado)}!</p>
                <p class="reg-welcome-desc">Completa tu correo y crea una contraseña para acceder al portal.</p>
                {chips_html}
            </div>
            ''',
            unsafe_allow_html=True,
        )

        with st.form("form_registro_apoderado", clear_on_submit=False):
            email = st.text_input(
                "Correo Electrónico *",
                value=correo_default,
                placeholder="tucorreo@ejemplo.com",
                key="reg_apo_email",
            )
            pw1 = st.text_input(
                "Contraseña *",
                type="password",
                placeholder="Mínimo 8 caracteres",
                key="reg_apo_pw1",
            )
            pw2 = st.text_input(
                "Confirmar Contraseña *",
                type="password",
                placeholder="Repite tu contraseña",
                key="reg_apo_pw2",
            )
            st.markdown(
                f'<p class="reg-hint">{_SVG_LOCK}<span>Mínimo 8 caracteres, con al menos una letra y un número.</span></p>',
                unsafe_allow_html=True,
            )
            privacidad_aceptada = st.checkbox(
                "Declaro que soy el tutor legal del menor y **acepto la Política de Privacidad**. "
                "Autorizo el tratamiento de mis datos personales y los de mi pupilo/a para fines de gestión de la academia (Ley 19.628).",
                key="reg_apo_priv",
            )
            enviado = st.form_submit_button("CREAR MI CUENTA", width="stretch", type="primary")

            if enviado:
                email_limpio = (email or "").strip().lower()
                err_clave = validar_nueva_contrasena(pw1, pw2)
                if not _EMAIL_RE.match(email_limpio):
                    _render_alert("warning", "Ingresa un correo electrónico válido.")
                elif err_clave:
                    _render_alert("warning", err_clave)
                elif not privacidad_aceptada:
                    _render_alert("warning", "Debes aceptar la Política de Privacidad para crear tu cuenta.")
                else:
                    with st.spinner("Creando tu cuenta de apoderado..."):
                        res = crear_cuenta_apoderado(
                            apoderado_id=apoderado["id"],
                            email=email_limpio,
                            password=pw1,
                            nombre=nombre_apoderado,
                            token=token,
                        )
                    if res["ok"]:
                        st.session_state["reg_apo_creado"] = {
                            "token": token,
                            "email": email_limpio,
                        }
                        st.rerun()
                    else:
                        _render_alert("error", res["mensaje"])

        st.markdown(
            '<p class="reg-footer">¿Problemas con tu acceso? Contacta a la administración de la academia.</p>',
            unsafe_allow_html=True,
        )
