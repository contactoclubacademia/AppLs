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
from pathlib import Path

import streamlit as st
from datetime import datetime, timedelta

from backend.database import autenticar_usuario


# ---------------------------------------------------------------------------
# CSS DE PANTALLA COMPLETA – estrategia: block-container = tarjeta blanca
# ---------------------------------------------------------------------------
_LOGIN_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:ital,wght@0,400;0,500;0,600;0,700;0,800;0,900;1,400&display=swap');

/* ── Tipografía global en login (sin pisar iconos Material) ── */
html, body, [class*="css"], .stApp :not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {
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

/* ── Inputs ── */
div.block-container .stTextInput > div > div > input {
    border: 2px solid #E5E7EB !important;
    border-radius: 10px !important;
    padding: 12px 42px 12px 16px !important;
    font-size: 14px !important;
    color: #1A1A1A !important;
    background: #F9FAFB !important;
    font-family: 'Poppins', sans-serif !important;
    transition: all 0.2s ease !important;
    height: 48px !important;
    box-sizing: border-box !important;
}
div.block-container .stTextInput > div > div > input:focus {
    border-color: #C8102E !important;
    box-shadow: 0 0 0 3px rgba(200, 16, 46, 0.13) !important;
    background: #FFFFFF !important;
    outline: none !important;
}
div.block-container .stTextInput > div > div > input::placeholder {
    color: #9CA3AF !important;
    font-weight: 400 !important;
}

/* ── Ocultar "Press Enter to submit form" de Streamlit ── */
[data-testid="InputInstructions"] {
    display: none !important;
}
/* Por si cambia de selector en futuras versiones de Streamlit */
.stTextInput small,
.stTextInput [class*="instructions"],
.stTextInput [class*="InputInstructions"] {
    display: none !important;
}

/* ── Ícono del ojo (campo contraseña): alineación correcta ── */
div.block-container .stTextInput > div {
    position: relative !important;
}
div.block-container .stTextInput > div > div {
    align-items: center !important;
}
/* El botón/ícono del ojo que Streamlit pone dentro del input */
div.block-container .stTextInput > div > div > button[kind="icon"],
div.block-container .stTextInput > div > div > div > button {
    position: absolute !important;
    right: 12px !important;
    top: 50% !important;
    transform: translateY(-50%) !important;
    background: transparent !important;
    border: none !important;
    padding: 0 !important;
    color: #6B7280 !important;
    cursor: pointer !important;
    z-index: 2 !important;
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
        st.markdown(
            '''
            <p class="login-form-title">Bienvenido</p>
            <p class="login-form-sub">Ingresa con tu cuenta para continuar.</p>
            ''',
            unsafe_allow_html=True,
        )

        # Mensaje de éxito si viene de registro o recuperación
        if st.session_state.pop("registro_exitoso", False):
            st.success("¡Cuenta creada exitosamente! Ingresa con tu nueva contraseña.", icon=":material/check_circle:")
        if st.session_state.pop("recuperacion_exitosa", False):
            st.success("¡Contraseña actualizada! Ya puedes iniciar sesión con tu nueva clave.", icon=":material/check_circle:")

        # 3) Flujo de Estado: 0=Login, 1=Pedir Correo, 2=Pedir OTP
        if "recuperacion_fase" not in st.session_state:
            st.session_state.recuperacion_fase = 0

        if st.session_state.recuperacion_fase == 0:
            # --- FORMULARIO DE LOGIN NORMAL ---
            with st.form("form_login", clear_on_submit=False):
                email = st.text_input("Correo Electrónico", placeholder="tucorreo@ejemplo.com", key="login_email")
                password = st.text_input("Contraseña", type="password", placeholder="••••••••", key="login_password")
                enviado = st.form_submit_button("INICIAR SESIÓN", use_container_width=True)
            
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
                                    st.rerun()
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
            if st.button("¿Problemas para ingresar? Restablecer contraseña", type="tertiary", use_container_width=True):
                st.session_state.recuperacion_fase = 1
                st.rerun()
            
        elif st.session_state.recuperacion_fase == 1:
            # --- FASE 1: CONTACTAR ADMIN ---
            st.markdown("<h4 style='text-align:center; color:#C8102E; margin-bottom:5px;'>Recuperar Contraseña</h4>", unsafe_allow_html=True)
            st.markdown(
                "<p style='font-size:13px; color:#4B5563; text-align:center;'>"
                "Por motivos de seguridad, para restablecer tu contraseña debes "
                "comunicarte directamente con la administración de la academia. Ellos te asignarán una nueva clave provisional de inmediato.</p>", 
                unsafe_allow_html=True
            )
        
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("Volver al inicio", type="primary", use_container_width=True):
                st.session_state.recuperacion_fase = 0
                st.rerun()


if __name__ == "__main__":
    import streamlit as st
    st.switch_page("app.py")
