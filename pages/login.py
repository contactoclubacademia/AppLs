"""
=============================================================================
 MODULO: LOGIN / AUTENTICACION
=============================================================================
Pantalla de login de pantalla completa con tarjeta dividida.
Estrategia CSS: .stApp usa la imagen de fondo del estadio; un stHorizontalBlock
centrado forma la tarjeta dividida (panel de marca oscuro + formulario blanco).
No se usa position:fixed para envolver widgets de Streamlit (incompatible).
=============================================================================
"""

import base64
import functools
from datetime import datetime, timedelta
from html import escape as html_escape
from pathlib import Path

import streamlit as st

from backend.database import autenticar_usuario
from backend.recuperacion import (
    OTP_DIGITOS,
    solicitar_codigo_recuperacion,
    verificar_y_cambiar_contrasena,
)


# ---------------------------------------------------------------------------
# CSS DE PANTALLA COMPLETA – estrategia: block-container = tarjeta blanca
# ---------------------------------------------------------------------------
_LOGIN_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:ital,wght@0,400;0,500;0,600;0,700;0,800;0,900;1,400&display=swap');

/* ── Tipografía global en login (sin pisar iconos Material) ── */
html, body, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp label, .stApp input, .stApp button {
    font-family: 'Poppins', sans-serif !important;
}

/* ── Fondo de pantalla completa con foto del estadio ── */
.stApp {
    min-height: 100vh !important;
    background-color: #0B0F12 !important;
    background-image:
        radial-gradient(ellipse at center, rgba(0, 0, 0, 0.08) 0%, rgba(0, 0, 0, 0.42) 100%),
        linear-gradient(180deg, rgba(0, 0, 0, 0.24) 0%, rgba(0, 0, 0, 0.10) 50%, rgba(0, 0, 0, 0.28) 100%),
        url("__LOGIN_BG_URI__") !important;
    background-position: center center !important;
    background-size: cover !important;
    background-repeat: no-repeat !important;
    background-attachment: fixed !important;
}

/* ── Ocultar chrome y botón de sidebar de Streamlit ── */
[data-testid="stHeader"],
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    display: none !important;
}
#MainMenu                       { visibility: hidden !important; }
footer                          { visibility: hidden !important; }
[data-testid="stToolbar"]       { visibility: hidden !important; height: 0 !important; }
[data-testid="stDecoration"]    { display: none !important; }

/* ── Lienzo: centrado vertical y horizontal seguro (sin recortar arriba en pantallas bajas) ── */
[data-testid="stMain"] {
    min-height: 100vh !important;
    display: flex !important;
    flex-direction: column !important;
    overflow-y: auto !important;
}
div.block-container,
[data-testid="stMainBlockContainer"] {
    max-width: 890px !important;
    width: 92vw !important;
    margin: auto !important;
    padding: 1.5rem 0 !important;
    position: relative;
    z-index: 10;
    box-sizing: border-box !important;
}
div.block-container [data-testid="stHorizontalBlock"],
[data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] {
    gap: 0 !important;
    align-items: stretch !important;
    border-radius: 22px !important;
    overflow: hidden !important;
    background: #FFFFFF !important;
    box-shadow: 0 32px 80px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255,255,255,0.12) !important;
    animation: cardIn 0.55s cubic-bezier(0.16, 1, 0.3, 1) both !important;
}
div.block-container [data-testid="stColumn"],
[data-testid="stMainBlockContainer"] [data-testid="stColumn"] {
    display: flex !important;
    flex-direction: column !important;
    padding: 0 !important;
    min-width: 0 !important;
}
@media (min-width: 761px) {
    div.block-container [data-testid="stColumn"],
    [data-testid="stMainBlockContainer"] [data-testid="stColumn"] {
        flex: 1 1 50% !important;
        width: 50% !important;
        max-width: 50% !important;
    }
}
div.block-container [data-testid="stColumn"] > div,
[data-testid="stMainBlockContainer"] [data-testid="stColumn"] > div {
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
}
@keyframes cardIn {
    from { opacity: 0; transform: translateY(28px) scale(0.97); }
    to   { opacity: 1; transform: translateY(0) scale(1); }
}

/* ── Panel de marca (izquierda) ──
   El degradado oscuro se pinta sobre la COLUMNA (abajo), no solo sobre este
   panel, para que llene toda la altura del card aunque el lado del formulario
   crezca (p. ej. al aparecer un error). Antes el panel no estiraba y quedaba
   una franja blanca abajo a la izquierda. El panel queda transparente para no
   superponer dos degradados. */
.st-key-login_brand {
    flex: 1 1 auto !important;
    height: 100% !important;
    background: transparent !important;
    min-height: 450px;
    padding: 36px 32px !important;
    box-sizing: border-box !important;
    display: flex; flex-direction: column; justify-content: center; align-items: center;
}
/* La columna izquierda lleva el degradado y rellena cualquier hueco. */
div.block-container [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child,
[data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {
    background:
        radial-gradient(circle at 50% 35%, rgba(200,16,46,0.24) 0%, transparent 60%),
        linear-gradient(160deg, #1A1A1E 0%, #0E0E11 100%) !important;
}
.login-brand-logo {
    width: 148px; max-width: 65%; height: auto;
    filter: drop-shadow(0 10px 26px rgba(0,0,0,0.65));
    margin: 0 auto 20px auto; display: block;
}
.login-brand-name {
    color: #FFFFFF !important; text-align: center !important;
    font-size: 21px !important; font-weight: 800 !important;
    letter-spacing: 1.2px !important; text-transform: uppercase !important;
    line-height: 1.25 !important; margin: 0 !important;
}
.login-brand-rule {
    width: 38px; height: 2.5px; border-radius: 2px; margin: 14px auto;
    background: linear-gradient(90deg, #C8102E, #FF4D6D);
}
.login-brand-tag {
    color: rgba(255,255,255,0.64) !important; text-align: center !important;
    font-size: 12.5px !important; font-weight: 400 !important; line-height: 1.55 !important; margin: 0 !important;
}
.login-brand-since {
    color: rgba(255,255,255,0.38) !important; text-align: center !important;
    font-size: 10.5px !important; letter-spacing: 2px; text-transform: uppercase; margin-top: 24px !important;
}

/* ── Panel de formulario (derecha) ── */
.st-key-login_form {
    flex: 1 1 auto !important;
    height: 100% !important;
    background: #FFFFFF !important;
    min-height: 450px;
    padding: 36px 36px 32px 36px !important;
    box-sizing: border-box !important;
    display: flex; flex-direction: column; justify-content: center;
}
.login-form-title {
    font-size: 25px !important; font-weight: 800 !important; color: #1A1A1A !important;
    margin: 0 0 4px 0 !important; text-align: left !important;
}
.login-form-sub {
    font-size: 13px !important; color: #6B7280 !important; font-weight: 400 !important;
    margin: 0 0 24px 0 !important; text-align: left !important;
}

/* ── Tipografía del encabezado ── */
.login-academy-name {
    font-size: 21px !important;
    font-weight: 900 !important;
    color: #1A1A1A !important;
    letter-spacing: 0.5px !important;
    line-height: 1.2 !important;
    margin: 0 0 8px 0 !important;
    text-align: center !important;
    text-transform: uppercase !important;
}
.login-subtitle-text {
    font-size: 13px !important;
    color: #6B7280 !important;
    font-weight: 500 !important;
    margin: 0 0 0 0 !important;
    text-align: center !important;
}
.login-divider {
    width: 50px;
    height: 3px;
    background: linear-gradient(90deg, #C8102E, #FF4D6D);
    border-radius: 2px;
    margin: 18px auto 26px auto;
}

/* ── Labels de los inputs ── */
div.block-container .stTextInput > label,
div.block-container [data-testid="stTextInput"] > label {
    font-size: 11px !important;
    font-weight: 700 !important;
    color: #C8102E !important;
    text-transform: uppercase !important;
    letter-spacing: 0.8px !important;
    margin-bottom: 4px !important;
}

/* ── Inputs (borde unificado en el contenedor para que el ojo de contraseña quede integrado sin corte) ── */
div.block-container .stTextInput [data-testid="stTextInputRootElement"],
div.block-container .stTextInput [data-baseweb="input"] {
    border: 1.5px solid #E2E5EC !important;
    border-radius: 10px !important;
    background: #F9FAFB !important;
    min-height: 46px !important;
    height: 46px !important;
    box-shadow: none !important;
    transition: border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.2s ease !important;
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
    border-radius: 0 !important;
    box-shadow: none !important;
    background: transparent !important;
    padding: 10px 14px !important;
    font-size: 14px !important;
    color: #1A1A1A !important;
    font-family: 'Poppins', sans-serif !important;
    height: 100% !important;
    box-sizing: border-box !important;
}
div.block-container .stTextInput input:focus {
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
    outline: none !important;
}
div.block-container .stTextInput input::placeholder {
    color: #9CA3AF !important;
    font-weight: 400 !important;
}

/* ── Ocultar "Press Enter to submit form" de Streamlit ── */
[data-testid="InputInstructions"] {
    display: none !important;
}
.stTextInput small,
.stTextInput [class*="instructions"],
.stTextInput [class*="InputInstructions"] {
    display: none !important;
}

/* ── Ícono del ojo (campo contraseña): integrado y limpio ── */
div.block-container .stTextInput button[kind="icon"],
div.block-container .stTextInput [data-testid="stTextInputRootElement"] button {
    position: static !important;
    transform: none !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    color: #6B7280 !important;
    padding: 0 12px !important;
    height: 100% !important;
    cursor: pointer !important;
}
div.block-container .stTextInput [data-testid="stTextInputRootElement"] button:hover {
    color: #C8102E !important;
    background: transparent !important;
}


/* ── Botón Terciario (Enlace de texto) ── */
div.block-container button[kind="tertiary"],
div.block-container [data-testid="stBaseButton-tertiary"] {
    background: transparent !important;
    border: none !important;
    padding: 4px 0 !important;
    height: auto !important;
    color: #6B7280 !important;
    box-shadow: none !important;
    min-height: 0 !important;
    text-transform: none !important;
    letter-spacing: normal !important;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    text-decoration: none !important;
    justify-content: center !important;
    margin-top: 8px !important;
}
div.block-container button[kind="tertiary"]:hover,
div.block-container [data-testid="stBaseButton-tertiary"]:hover {
    color: #C8102E !important;
    background: transparent !important;
    text-decoration: underline !important;
}
div.block-container button[kind="tertiary"]:active,
div.block-container [data-testid="stBaseButton-tertiary"]:active {
    color: #8B0000 !important;
}
div.block-container button[kind="tertiary"] p,
div.block-container [data-testid="stBaseButton-tertiary"] p {
    font-size: 12.5px !important;
    font-weight: 500 !important;
    line-height: 1.4 !important;
}
@media (min-width: 400px) {
    div.block-container button[kind="tertiary"] p,
    div.block-container [data-testid="stBaseButton-tertiary"] p {
        white-space: nowrap !important;
    }
}

/* ── Botón de submit ── */
div.block-container .stFormSubmitButton > button {
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    padding: 0 22px !important;
    height: 50px !important;
    font-size: 14px !important;
    font-weight: 700 !important;
    letter-spacing: 2px !important;
    text-transform: uppercase !important;
    width: 100% !important;
    margin-top: 10px !important;
    box-shadow: 0 6px 22px rgba(200, 16, 46, 0.45) !important;
    transition: all 0.22s ease !important;
    font-family: 'Poppins', sans-serif !important;
}
div.block-container .stFormSubmitButton > button:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 12px 30px rgba(200, 16, 46, 0.6) !important;
}
div.block-container .stFormSubmitButton > button:active {
    transform: translateY(0) !important;
}

/* ── Alertas dentro del card: aspecto limpio y profesional ── */
div.block-container [data-testid="stAlert"] {
    border-radius: 10px !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    margin-top: 10px !important;
    padding: 10px 14px !important;
    font-family: 'Poppins', sans-serif !important;
    line-height: 1.5 !important;
}
/* Error: borde sutil rojo */
div.block-container [data-testid="stAlert"][data-baseweb="notification"][kind="error"],
div.block-container [data-testid="stAlert"].st-emotion-cache-1k5yxzy {
    border-left: none !important;
}
/* Quitar el borde izquierdo grueso de todos los alerts en el card */
div.block-container [data-testid="stAlert"] > div {
    border-left: none !important;
}

/* ── Ocultar borde del stForm ── */
div.block-container [data-testid="stForm"] {
    background: transparent !important;
    border: none !important;
    padding: 0 !important;
    box-shadow: none !important;
}

/* ── Textos del pie de tarjeta ── */
.login-footer-hint {
    font-size: 12px;
    color: #9CA3AF;
    text-align: center;
    margin-top: 20px;
    line-height: 1.6;
}
.login-founded {
    font-size: 11px;
    color: #B0B7C3;
    text-align: center;
    margin-top: 6px;
    font-style: italic;
}

/* ── Barra de pie de página (fuera de la tarjeta) ── */
.login-page-footer {
    position: fixed;
    bottom: 0; left: 0; right: 0;
    background: rgba(0, 0, 0, 0.55);
    color: rgba(255, 255, 255, 0.65);
    font-size: 11.5px;
    text-align: center;
    padding: 11px 20px;
    z-index: 9999;
    backdrop-filter: blur(6px);
    font-family: 'Poppins', sans-serif;
    letter-spacing: 0.2px;
}

/* ── Quitar márgenes extra de Streamlit dentro del card ── */
div.block-container .element-container {
    gap: 0 !important;
}
div.block-container [data-testid="stVerticalBlock"]:not(:has([data-testid="stExpander"])) {
    gap: 0 !important;
}
div.block-container .stTextInput {
    margin-bottom: 14px !important;
}

/* ── Estilos para el Expander de Recuperación ── */
div.block-container [data-testid="stExpander"] details summary {
    justify-content: center !important;
}
div.block-container [data-testid="stExpander"] details summary p {
    font-size: 13px !important;
    font-weight: 600 !important;
    color: #6B7280 !important;
}

/* ── Vistas de recuperación de contraseña ── */
.rec-stepper {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 14px 0;
}
.rec-step {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    font-weight: 600;
    color: #9CA3AF;
    white-space: nowrap;
}
.rec-step-num {
    width: 22px;
    height: 22px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 700;
    background: #F3F4F6;
    color: #9CA3AF;
    border: 1.5px solid #E5E7EB;
    flex-shrink: 0;
}
.rec-step.is-active {
    color: #111827;
}
.rec-step.is-active .rec-step-num {
    background: #C8102E;
    color: #FFFFFF;
    border-color: #C8102E;
    box-shadow: 0 2px 8px rgba(200, 16, 46, 0.30);
}
.rec-step.is-done {
    color: #15803D;
}
.rec-step.is-done .rec-step-num {
    background: #DCFCE7;
    color: #15803D;
    border-color: #86EFAC;
}
.rec-step-line {
    flex: 1;
    height: 2px;
    border-radius: 99px;
    background: #E5E7EB;
    min-width: 18px;
}
.rec-step-line.is-done {
    background: linear-gradient(90deg, #86EFAC 0%, #C8102E 100%);
}

.rec-mail-card {
    display: flex;
    align-items: center;
    gap: 11px;
    background: #F9FAFB;
    border: 1px solid #E5E7EB;
    border-radius: 12px;
    padding: 10px 12px;
    margin: 0 0 14px 0;
}
.rec-mail-ico {
    width: 34px;
    height: 34px;
    border-radius: 9px;
    background: #FFF1F3;
    border: 1px solid #F7C8D0;
    color: #C8102E;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.rec-mail-ico svg {
    width: 17px;
    height: 17px;
}
.rec-mail-body {
    min-width: 0;
    flex: 1;
}
.rec-mail-addr {
    font-size: 13px !important;
    font-weight: 700 !important;
    color: #111827 !important;
    line-height: 1.25 !important;
    margin: 0 !important;
    word-break: break-all;
}
.rec-mail-meta {
    font-size: 11.5px !important;
    color: #6B7280 !important;
    line-height: 1.3 !important;
    margin: 2px 0 0 0 !important;
}

.rec-alert {
    display: flex;
    align-items: flex-start;
    gap: 9px;
    border-radius: 10px;
    padding: 9px 12px;
    margin: 0 0 12px 0;
    font-size: 12px !important;
    font-weight: 500 !important;
    line-height: 1.45 !important;
}
.rec-alert svg {
    width: 16px;
    height: 16px;
    flex-shrink: 0;
    margin-top: 1px;
}
.rec-alert-info    { background: #EFF6FF; color: #1E40AF; border: 1px solid #BFDBFE; }
.rec-alert-success { background: #ECFDF5; color: #166534; border: 1px solid #A7F3D0; }
.rec-alert-warning { background: #FFFBEB; color: #92400E; border: 1px solid #FDE68A; }
.rec-alert-error   { background: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; }

.rec-hint {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px !important;
    font-weight: 400 !important;
    color: #6B7280 !important;
    margin: -6px 0 10px 0 !important;
    line-height: 1.35 !important;
}
.rec-hint svg {
    width: 13px;
    height: 13px;
    color: #9CA3AF;
    flex-shrink: 0;
}

/* Campo OTP: contenedor unificado sutil, dígitos grandes y centrados */
div.block-container .st-key-rec_otp_input [data-testid="stTextInputRootElement"],
div.block-container .st-key-rec_otp_input [data-baseweb="input"] {
    height: 50px !important;
    min-height: 50px !important;
    background: #FFF9FA !important;
    border-color: #E5CDD1 !important;
}
div.block-container .st-key-rec_otp_input [data-testid="stTextInputRootElement"]:focus-within,
div.block-container .st-key-rec_otp_input [data-baseweb="input"]:focus-within {
    background: #FFFFFF !important;
    border-color: #C8102E !important;
}
div.block-container .st-key-rec_otp_input input,
[data-testid="stMainBlockContainer"] .st-key-rec_otp_input input {
    text-align: center !important;
    letter-spacing: 10px !important;
    text-indent: 10px !important;
    font-size: 21px !important;
    font-weight: 700 !important;
    padding: 10px 14px !important;
}
div.block-container .st-key-rec_otp_input input::placeholder,
[data-testid="stMainBlockContainer"] .st-key-rec_otp_input input::placeholder {
    color: #C4C9D2 !important;
    font-weight: 600 !important;
}

/* Fila de acciones secundarias (Reenviar código / Cambiar correo) aislada del split card */
div.block-container .st-key-rec_actions [data-testid="stHorizontalBlock"],
[data-testid="stMainBlockContainer"] .st-key-rec_actions [data-testid="stHorizontalBlock"] {
    background: transparent !important;
    box-shadow: none !important;
    border-radius: 0 !important;
    animation: none !important;
    overflow: visible !important;
    flex-wrap: nowrap !important;
    gap: 10px !important;
    margin-top: 10px !important;
}
div.block-container .st-key-rec_actions [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
div.block-container .st-key-rec_actions [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child,
[data-testid="stMainBlockContainer"] .st-key-rec_actions [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
[data-testid="stMainBlockContainer"] .st-key-rec_actions [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {
    background: transparent !important;
    flex: 1 1 50% !important;
    width: auto !important;
    max-width: none !important;
    min-width: 0 !important;
}
div.block-container .st-key-rec_actions button[kind="secondary"],
div.block-container .st-key-rec_actions [data-testid="stBaseButton-secondary"] {
    background: #FFFFFF !important;
    color: #374151 !important;
    border: 1.5px solid #D9DCE3 !important;
    border-radius: 10px !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    min-height: 38px !important;
    padding: 6px 10px !important;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03) !important;
    text-transform: none !important;
    letter-spacing: 0 !important;
    transition: all 0.18s ease !important;
}
div.block-container .st-key-rec_actions button[kind="secondary"]:hover,
div.block-container .st-key-rec_actions [data-testid="stBaseButton-secondary"]:hover {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF8F9 !important;
}
div.block-container .st-key-rec_actions button[kind="secondary"] p,
div.block-container .st-key-rec_actions [data-testid="stBaseButton-secondary"] p {
    color: inherit !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    margin: 0 !important;
    white-space: nowrap !important;
}
.rec-done-box {
    text-align: center;
    padding: 14px 4px 18px 4px;
}
.rec-done-icon {
    width: 64px;
    height: 64px;
    border-radius: 50%;
    background: #DCFCE7;
    border: 2px solid #86EFAC;
    color: #15803D;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto 16px auto;
}
.rec-done-icon svg {
    width: 32px;
    height: 32px;
}
.rec-done-title {
    font-size: 22px !important;
    font-weight: 800 !important;
    color: #111827 !important;
    margin: 0 0 8px 0 !important;
}
.rec-done-desc {
    font-size: 13px !important;
    color: #4B5563 !important;
    line-height: 1.55 !important;
    margin: 0 !important;
}
.st-key-rec_btn_volver_login button {
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    height: 48px !important;
    font-size: 13.5px !important;
    font-weight: 700 !important;
    letter-spacing: 1.5px !important;
    text-transform: uppercase !important;
    box-shadow: 0 6px 22px rgba(200, 16, 46, 0.4) !important;
    margin-top: 8px !important;
}
.st-key-rec_btn_volver_login button:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 12px 28px rgba(200, 16, 46, 0.55) !important;
}
.st-key-rec_btn_volver_login button p {
    color: #FFFFFF !important;
}

/* ── Responsive móvil: las columnas se apilan ── */
@media (max-width: 760px) {
    [data-testid="stMain"] { display: block !important; min-height: auto !important; }
    div.block-container,
    [data-testid="stMainBlockContainer"] { padding: 16px 0 24px 0 !important; }

    /* Marca arriba y formulario abajo, cada uno a ancho completo.
       El "min-width: 0 !important" de la regla base le ganaba al
       min-width con que Streamlit apila las columnas, así que las dos
       mitades se quedaban lado a lado y el formulario salía cortado.
       Aquí se revierte sólo para el celular. */
    div.block-container [data-testid="stHorizontalBlock"],
    [data-testid="stMainBlockContainer"] [data-testid="stHorizontalBlock"] {
        flex-wrap: wrap !important;
    }
    div.block-container [data-testid="stColumn"],
    [data-testid="stMainBlockContainer"] [data-testid="stColumn"] {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
        max-width: 100% !important;
    }
    .st-key-login_brand { min-height: auto; padding: 24px 20px !important; border-bottom: 3px solid #C8102E; }
    .login-brand-logo { width: 100px; margin-bottom: 12px; }
    .login-brand-name { font-size: 17px !important; }
    .login-brand-rule { margin: 10px auto; }
    .login-brand-since { margin-top: 12px !important; }
    .st-key-login_form { min-height: auto; padding: 24px 22px 24px 22px !important; }
    .login-form-title { font-size: 22px !important; }
    .login-form-sub { margin-bottom: 18px !important; }
}
</style>
"""
_FOOTER_HTML = ""


@functools.lru_cache(maxsize=4)
def _asset_data_uri(filename: str, mime: str) -> str:
    """Lee un archivo en assets/ y lo devuelve como data URI base64."""
    ruta = Path(__file__).resolve().parent.parent / "assets" / filename
    try:
        return f"data:{mime};base64," + base64.b64encode(ruta.read_bytes()).decode()
    except OSError:
        return ""


def _logo_data_uri() -> str:
    """Logo oficial (assets/logo.png, fondo transparente) embebido como data URI."""
    return _asset_data_uri("logo.png", "image/png")


def _fondo_data_uri() -> str:
    """Fondo oficial del login (assets/fondo_login.jpg) embebido como data URI."""
    return _asset_data_uri("fondo_login.jpg", "image/jpeg")


# ---------------------------------------------------------------------------
# CACHE de intentos fallidos
# ---------------------------------------------------------------------------
@st.cache_resource
def obtener_registro_bloqueos():
    """Almacena los intentos fallidos a nivel de servidor (sobrevive a recargas de página)."""
    return {}


# ---------------------------------------------------------------------------
# HELPERS VISUALES DE RECUPERACIÓN (SVG inline, sin depender de fuentes externas)
# ---------------------------------------------------------------------------
_SVG_MAIL = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="2" y="4" width="20" height="16" rx="2"/>'
    '<path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>'
)
_SVG_LOCK = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/>'
    '<path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>'
)
_SVG_ALERT_ICONS = {
    "info": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/>'
        '<line x1="12" y1="8" x2="12.01" y2="8"/></svg>'
    ),
    "success": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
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


def _render_rec_stepper(paso: int) -> None:
    """Indicador visual compacto de 2 pasos para recuperación de contraseña."""
    cls_1 = "rec-step is-active" if paso == 1 else "rec-step is-done"
    num_1 = "1" if paso == 1 else "&#10003;"
    cls_line = "rec-step-line is-done" if paso >= 2 else "rec-step-line"
    cls_2 = "rec-step is-active" if paso == 2 else "rec-step"
    st.markdown(
        f'''
        <div class="rec-stepper">
            <div class="{cls_1}"><span class="rec-step-num">{num_1}</span>Correo</div>
            <div class="{cls_line}"></div>
            <div class="{cls_2}"><span class="rec-step-num">2</span>Código y clave</div>
        </div>
        ''',
        unsafe_allow_html=True,
    )


def _obtener_url_base_app() -> str:
    """Obtiene la URL pública/local actual de la app para incluir el botón en el correo."""
    try:
        ctx_url = getattr(st.context, "url", None)
        if ctx_url:
            return str(ctx_url)
    except Exception:
        pass
    try:
        return str(st.secrets.get("APP_URL", ""))
    except Exception:
        return ""


def _render_rec_alert(tipo: str, texto: str) -> None:
    """Renderiza una alerta compacta con ícono SVG nítido y ancho completo."""
    tipo_ok = tipo if tipo in _SVG_ALERT_ICONS else "info"
    st.markdown(
        f'<div class="rec-alert rec-alert-{tipo_ok}">{_SVG_ALERT_ICONS[tipo_ok]}'
        f'<span>{html_escape(texto)}</span></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# RENDER PRINCIPAL
# ---------------------------------------------------------------------------
def render_login() -> None:
    """Pantalla de login de pantalla completa. El block-container centra la tarjeta."""

    bloqueos = obtener_registro_bloqueos()

    # 1) Inyectar CSS con la imagen de fondo embebida
    st.markdown(_LOGIN_CSS.replace("__LOGIN_BG_URI__", _fondo_data_uri()), unsafe_allow_html=True)

    # 2) Layout dividido: panel de marca (izquierda) + formulario (derecha)
    col_brand, col_form = st.columns(2, gap="small")

    with col_brand:
        with st.container(key="login_brand"):
            st.markdown(
                f'''
                <img class="login-brand-logo" src="{_logo_data_uri()}" alt="Logo Academia Deportiva La Serena">
                <p class="login-brand-name">Academia Deportiva<br>La Serena</p>
                <div class="login-brand-rule"></div>
                <p class="login-brand-tag">Portal de gesti&#243;n de jugadores,<br>asistencia y pagos</p>
                <p class="login-brand-since">Desde 1987 &middot; Chile</p>
                ''',
                unsafe_allow_html=True,
            )

    with col_form:
      with st.container(key="login_form"):
        # Si viene desde el botón del correo (?rec_email=...&rec_code=...), cargar Paso 2 directo
        qp_email = (st.query_params.get("rec_email") or "").strip().lower()
        qp_code = (st.query_params.get("rec_code") or "").strip()
        if qp_email and qp_code and len(qp_code) == OTP_DIGITOS and qp_code.isdigit():
            st.session_state["rec_email"] = qp_email
            st.session_state["rec_otp_input"] = qp_code
            st.session_state["rec_banner"] = (
                "success",
                "Código cargado desde tu correo. Solo ingresa tu nueva contraseña.",
            )
            st.session_state.recuperacion_fase = 2
            st.query_params.pop("rec_email", None)
            st.query_params.pop("rec_code", None)

        # Flujo de estado: 0=Login, 1=Pedir correo, 2=Código OTP + nueva clave, 3=Confirmación
        if "recuperacion_fase" not in st.session_state:
            st.session_state.recuperacion_fase = 0

        fase = st.session_state.recuperacion_fase

        if fase == 0:
            st.markdown(
                '''
                <p class="login-form-title">Bienvenido</p>
                <p class="login-form-sub">Ingresa con tu cuenta para continuar.</p>
                ''',
                unsafe_allow_html=True,
            )

            # Mensajes de éxito si viene de registro o recuperación
            if st.session_state.pop("registro_exitoso", False):
                st.success("¡Cuenta creada exitosamente! Ingresa con tu nueva contraseña.", icon=":material/check_circle:")
            if st.session_state.pop("recuperacion_exitosa", False):
                st.success("¡Contraseña actualizada! Ya puedes iniciar sesión con tu nueva clave.", icon=":material/check_circle:")

            # --- FORMULARIO DE LOGIN NORMAL ---
            with st.form("form_login", clear_on_submit=False):
                email = st.text_input("Correo Electrónico", placeholder="tucorreo@ejemplo.com", key="login_email")
                password = st.text_input("Contraseña", type="password", placeholder="••••••••", key="login_password")
                enviado = st.form_submit_button("INICIAR SESIÓN", width="stretch")

                if enviado:
                    email_limpio = email.strip().lower()
                    if not email_limpio:
                        st.warning("Ingresa tu correo electrónico para continuar.")
                    else:
                        if email_limpio not in bloqueos:
                            bloqueos[email_limpio] = {"intentos": 0, "bloqueado_hasta": None, "ultimo_intento": None}

                        estado = bloqueos[email_limpio]
                        ahora = datetime.now()

                        if estado["intentos"] > 0 and estado.get("ultimo_intento") and not estado["bloqueado_hasta"]:
                            if (ahora - estado["ultimo_intento"]).total_seconds() > 600:
                                estado["intentos"] = 0
                                estado["ultimo_intento"] = None

                        if estado["bloqueado_hasta"] and ahora < estado["bloqueado_hasta"]:
                            restante = int((estado["bloqueado_hasta"] - ahora).total_seconds())
                            st.error(f"Acceso bloqueado. Intenta de nuevo en {restante // 60}m {restante % 60}s.")
                        else:
                            if estado["bloqueado_hasta"] and ahora >= estado["bloqueado_hasta"]:
                                estado["intentos"] = 0
                                estado["bloqueado_hasta"] = None
                                estado["ultimo_intento"] = None

                            if not password:
                                st.warning("Ingresa tu contraseña para continuar.")
                            else:
                                from backend.database import obtener_jugadores_de_apoderado
                                usuario = autenticar_usuario(email_limpio, password)
                                if usuario:
                                    # Verificar si el apoderado quedó inactivo (sin jugadores activos)
                                    if usuario.get("rol") == "Apoderado":
                                        jugadores_activos = obtener_jugadores_de_apoderado(usuario["apoderado_id"])
                                        if not jugadores_activos:
                                            st.error("Tu cuenta está desactivada porque no tienes jugadores activos en la academia.")
                                            return  # Detenemos la ejecución sin iniciar sesión

                                    estado["intentos"] = 0
                                    estado["bloqueado_hasta"] = None
                                    estado["ultimo_intento"] = None
                                    st.session_state.authenticated = True
                                    st.session_state.user = usuario
                                    st.session_state["_sync_session_cookie"] = True
                                    st.session_state["_sesion_cerrada_manualmente"] = False
                                    st.rerun()
                                elif st.session_state.pop("_login_cuenta_desactivada", False):
                                    st.error("Tu cuenta está desactivada. Contacta al administrador de la academia.",
                                             icon=":material/block:")
                                else:
                                    estado["intentos"] += 1
                                    estado["ultimo_intento"] = ahora
                                    intentos_restantes = 5 - estado["intentos"]
                                    if intentos_restantes <= 0:
                                        estado["bloqueado_hasta"] = ahora + timedelta(minutes=5)
                                        st.error("Demasiados intentos fallidos. Cuenta bloqueada por 5 minutos.")
                                    else:
                                        plural = "s" if intentos_restantes != 1 else ""
                                        st.error(f"Correo o contraseña incorrectos. ({intentos_restantes} intento{plural} restante{plural}).")

            # Botón para ir a recuperar contraseña
            if st.button("¿Olvidaste tu contraseña? Recupérala aquí", type="tertiary", width="stretch", key="btn_go_recuperar"):
                correo_actual = (st.session_state.get("login_email") or "").strip().lower()
                if correo_actual:
                    st.session_state["rec_email"] = correo_actual
                st.session_state.pop("rec_banner", None)
                st.session_state.recuperacion_fase = 1
                st.rerun()

            # Acceso discreto al cuestionario de pre-inscripción (solo si está habilitado y abierto)
            try:
                from backend.inscripciones import inscripciones_habilitadas, obtener_config_inscripcion
                if inscripciones_habilitadas() and obtener_config_inscripcion().get("abiertas", True):
                    if st.button(
                        "¿Nuevo en la academia? Solicita tu inscripción aquí",
                        type="tertiary",
                        width="stretch",
                        key="btn_go_inscripcion",
                    ):
                        st.query_params["inscripcion"] = "1"
                        st.rerun()
            except Exception:
                pass

        elif fase == 1:
            # --- FASE 1: SOLICITAR CÓDIGO DE RECUPERACIÓN POR CORREO ---
            _render_rec_stepper(1)
            st.markdown(
                '''
                <p class="login-form-title">Recuperar contraseña</p>
                <p class="login-form-sub">Ingresa tu correo y te enviaremos un código de 6 dígitos.</p>
                ''',
                unsafe_allow_html=True,
            )

            with st.form("form_rec_correo", clear_on_submit=False):
                email_rec = st.text_input(
                    "Correo Electrónico",
                    value=st.session_state.get("rec_email", ""),
                    placeholder="tucorreo@ejemplo.com",
                    key="rec_email_input",
                )
                enviar_cod = st.form_submit_button("ENVIAR CÓDIGO", width="stretch")

                if enviar_cod:
                    email_limpio = (email_rec or "").strip().lower()
                    with st.spinner("Enviando código de verificación..."):
                        res = solicitar_codigo_recuperacion(email_limpio, app_url=_obtener_url_base_app())

                    if res["ok"]:
                        st.session_state["rec_email"] = email_limpio
                        st.session_state.pop("rec_banner", None)
                        st.session_state.pop("rec_otp_input", None)
                        st.session_state.recuperacion_fase = 2
                        st.rerun()
                    elif res.get("motivo") == "cooldown":
                        st.session_state["rec_email"] = email_limpio
                        st.session_state["rec_banner"] = (
                            "warning",
                            f"Ya enviamos un código hace poco. Ingrésalo abajo o espera {res.get('esperar_seg', 60)} s para reenviar.",
                        )
                        st.session_state.recuperacion_fase = 2
                        st.rerun()
                    elif res.get("motivo") == "formato_invalido":
                        _render_rec_alert("warning", res["mensaje"])
                    else:
                        _render_rec_alert("error", res["mensaje"])

            if st.button("← Volver a iniciar sesión", type="tertiary", width="stretch", key="btn_rec_f1_volver"):
                st.session_state.pop("rec_banner", None)
                st.session_state.recuperacion_fase = 0
                st.rerun()

        elif fase == 2:
            # --- FASE 2: INGRESAR CÓDIGO OTP Y NUEVA CONTRASEÑA ---
            rec_email = st.session_state.get("rec_email", "")
            if not rec_email:
                st.session_state.recuperacion_fase = 1
                st.rerun()

            _render_rec_stepper(2)
            st.markdown(
                f'''
                <p class="login-form-title">Crea tu nueva clave</p>
                <div class="rec-mail-card">
                    <div class="rec-mail-ico">{_SVG_MAIL}</div>
                    <div class="rec-mail-body">
                        <p class="rec-mail-addr">{html_escape(rec_email)}</p>
                        <p class="rec-mail-meta">Si la cuenta existe, enviamos un código de {OTP_DIGITOS} dígitos (válido 15 min · revisa Spam).</p>
                    </div>
                </div>
                ''',
                unsafe_allow_html=True,
            )

            banner = st.session_state.pop("rec_banner", None)
            if banner:
                _render_rec_alert(banner[0], banner[1])

            with st.form("form_rec_otp", clear_on_submit=False):
                codigo_otp = st.text_input(
                    f"Código de verificación ({OTP_DIGITOS} dígitos)",
                    placeholder="000000",
                    max_chars=OTP_DIGITOS,
                    key="rec_otp_input",
                )
                nueva_pw = st.text_input(
                    "Nueva Contraseña",
                    type="password",
                    placeholder="Mínimo 8 caracteres",
                    key="rec_pw1_input",
                )
                confirma_pw = st.text_input(
                    "Confirmar Contraseña",
                    type="password",
                    placeholder="Repite tu nueva contraseña",
                    key="rec_pw2_input",
                )
                st.markdown(
                    f'<p class="rec-hint">{_SVG_LOCK}<span>Mínimo 8 caracteres, con al menos una letra y un número.</span></p>',
                    unsafe_allow_html=True,
                )
                confirmar_cambio = st.form_submit_button("ACTUALIZAR CONTRASEÑA", width="stretch")

                if confirmar_cambio:
                    with st.spinner("Verificando código y actualizando clave..."):
                        res = verificar_y_cambiar_contrasena(rec_email, codigo_otp, nueva_pw, confirma_pw)

                    if res["ok"]:
                        # Desbloquear intentos fallidos de login si la cuenta estaba bloqueada
                        bloqueos.pop(rec_email, None)
                        st.session_state.pop("rec_otp_input", None)
                        st.session_state.pop("rec_pw1_input", None)
                        st.session_state.pop("rec_pw2_input", None)
                        st.session_state.pop("rec_banner", None)
                        st.session_state.recuperacion_fase = 3
                        st.rerun()
                    elif res.get("motivo") in ("codigo_formato", "clave_invalida"):
                        _render_rec_alert("warning", res["mensaje"])
                    else:
                        _render_rec_alert("error", res["mensaje"])

            # Acciones secundarias: reenviar código o cambiar correo
            with st.container(key="rec_actions"):
                c_reenviar, c_cambiar = st.columns(2)
                with c_reenviar:
                    if st.button("Reenviar código", type="secondary", width="stretch", key="btn_rec_reenviar"):
                        with st.spinner("Reenviando código..."):
                            res_re = solicitar_codigo_recuperacion(rec_email, app_url=_obtener_url_base_app())
                        if res_re["ok"]:
                            st.session_state["rec_banner"] = ("success", "Enviamos un nuevo código de 6 dígitos a tu correo.")
                        elif res_re.get("motivo") == "cooldown":
                            st.session_state["rec_banner"] = ("warning", res_re["mensaje"])
                        else:
                            st.session_state["rec_banner"] = ("error", res_re["mensaje"])
                        st.rerun()
                with c_cambiar:
                    if st.button("Cambiar correo", type="secondary", width="stretch", key="btn_rec_cambiar_correo"):
                        st.session_state.pop("rec_banner", None)
                        st.session_state.recuperacion_fase = 1
                        st.rerun()

            if st.button("← Volver a iniciar sesión", type="tertiary", width="stretch", key="btn_rec_f2_volver"):
                st.session_state.pop("rec_banner", None)
                st.session_state.recuperacion_fase = 0
                st.rerun()

        elif fase == 3:
            # --- FASE 3: CONFIRMACIÓN DE CONTRASEÑA ACTUALIZADA ---
            st.markdown(
                '''
                <div class="rec-done-box">
                    <div class="rec-done-icon">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"
                             stroke-linecap="round" stroke-linejoin="round">
                            <polyline points="20 6 9 17 4 12"></polyline>
                        </svg>
                    </div>
                    <p class="rec-done-title">¡Contraseña actualizada!</p>
                    <p class="rec-done-desc">
                        Tu clave se restableció correctamente. Ya puedes iniciar sesión con tu nueva contraseña.
                    </p>
                </div>
                ''',
                unsafe_allow_html=True,
            )

            with st.container(key="rec_btn_volver_login"):
                if st.button("IR A INICIAR SESIÓN", type="primary", width="stretch", key="btn_rec_f3_login"):
                    correo_ok = st.session_state.pop("rec_email", "")
                    if correo_ok:
                        st.session_state["login_email"] = correo_ok
                    st.session_state.pop("login_password", None)
                    st.session_state.recuperacion_fase = 0
                    st.rerun()


if __name__ == "__main__":
    import streamlit as st
    st.switch_page("app.py")
