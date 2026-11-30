import streamlit as st


def inject_css() -> None:
    """Inyecta el CSS corporativo (rojo/negro) y oculta el chrome de Streamlit."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap');

        html, body, [class*="css"] { font-family: 'Poppins', sans-serif; }

        /* -------- Ocultar elementos por defecto de Streamlit --------
           IMPORTANTE: NO ocultamos el <header> completo. El botón que
           colapsa/expande el sidebar vive dentro de ese header; si se
           oculta entero (visibility:hidden), ese botón deja de poder
           usarse y el sidebar queda "atascado". En su lugar, ocultamos
           solo las piezas puntuales (menú hamburguesa, botón Deploy,
           barra de herramientas, franja decorativa, indicador de
           estado) y dejamos el header transparente. */
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        .stDeployButton {display: none;}
        [data-testid="stToolbar"] {visibility: hidden; height: 0;}
        [data-testid="stDecoration"] {visibility: hidden; height: 0;}
        [data-testid="stStatusWidget"] {visibility: hidden; height: 0;}

        /* -------- FIX: flechita para abrir/cerrar el sidebar --------
           `visibility` se hereda en CSS: al ocultar stToolbar/stDecoration
           con `visibility: hidden`, cualquier elemento que Streamlit haya
           anidado ahí adentro se oculta también, aunque no lo hayamos
           apuntado directamente. El botón para reabrir el sidebar es
           justamente uno de esos elementos, y Streamlit le ha cambiado
           el nombre (data-testid) varias veces entre versiones
           (collapsedControl -> stSidebarCollapseButton ->
           stSidebarCollapsedControl -> stExpandSidebarButton). Como un
           hijo SIEMPRE puede sobreescribir la visibilidad heredada de su
           padre, aquí lo forzamos a visible cubriendo todos los nombres
           posibles, sin importar en qué versión de Streamlit corra la
           app ni dónde haya quedado anidado. */
        [data-testid="stExpandSidebarButton"],
        [data-testid="stSidebarCollapseButton"],
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            visibility: visible !important;
            opacity: 1 !important;
            height: auto !important;
            width: auto !important;
            display: flex !important;
            z-index: 999999 !important;
            margin-top: 25px !important;
            margin-left: 10px !important;
        }
        [data-testid="stExpandSidebarButton"] *,
        [data-testid="stSidebarCollapseButton"] *,
        [data-testid="stSidebarCollapsedControl"] *,
        [data-testid="collapsedControl"] * {
            visibility: visible !important;
        }

        /* -------- Forzar tema claro y texto legible --------
           Streamlit define el color de texto real vía variables CSS
           (--text-color). Si el navegador/SO está en modo oscuro,
           ese texto sale blanco y se vuelve invisible sobre nuestros
           fondos claros. Fijamos ambas cosas: la variable y el color
           heredado, como respaldo. La forma oficial y más robusta de
           fijar esto es el archivo .streamlit/config.toml (ver README
           al final de este archivo). */
        :root {
            --text-color: #1A1A1A;
            --background-color: #FFFFFF;
            --secondary-background-color: #F4F5F7;
            --primary-color: #C8102E;
        }

        /* ── Fondo principal: gradiente sutil en vez de gris plano ── */
        .stApp {
            background:
                radial-gradient(ellipse at 0% 0%, rgba(200,16,46,0.04) 0%, transparent 50%),
                radial-gradient(ellipse at 100% 100%, rgba(200,16,46,0.03) 0%, transparent 50%),
                linear-gradient(160deg, #F0F1F4 0%, #F5F6F8 50%, #EDEEF2 100%);
            color: #1A1A1A;
        }

        div.block-container {
            padding-top: 1.2rem !important;
            padding-bottom: 1rem !important;
            margin-top: 0 !important;
            max-width: 1200px;
        }

        /* Forzar texto legible en el contenido principal */
        .main p, .main span, .main label,
        .main h1, .main h2, .main h3, .main h4, .main h5, .main h6 {
            color: #1A1A1A;
        }

        /* Header fantasma invisible */
        [data-testid="stHeader"], .stApp > header {
            background: transparent !important;
            height: 0px !important;
            min-height: 0px !important;
        }

        /* Ajustar el primer título */
        div.block-container h1 {
            margin-top: -1rem !important;
            padding-top: 0 !important;
        }

        /* ── Tarjetas / contenedores con borde: más profundidad ── */
        [data-testid="stVerticalBlock"] > [data-testid="stVerticalBlock"] {
            border-radius: 14px !important;
        }
        /* Contenedores con border=True de Streamlit */
        [data-testid="stVerticalBlockBorderWrapper"] > div {
            background: #FFFFFF !important;
            border-radius: 14px !important;
            border: 1px solid #E4E6EA !important;
            box-shadow:
                0 2px 8px rgba(0, 0, 0, 0.06),
                0 8px 24px rgba(0, 0, 0, 0.05),
                inset 0 1px 0 rgba(255,255,255,0.8) !important;
            transition: box-shadow 0.2s ease !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"] > div:hover {
            box-shadow:
                0 4px 12px rgba(0, 0, 0, 0.09),
                0 12px 32px rgba(0, 0, 0, 0.07),
                inset 0 1px 0 rgba(255,255,255,0.9) !important;
        }


        /* ==================== SIDEBAR ==================== */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #1A1A1A 0%, #0D0D0D 100%);
            border-right: 3px solid #C8102E;
        }
        [data-testid="stSidebarNav"] {display: none !important;}
        [data-testid="stSidebar"] * { color: #EAEAEA; }

        .sidebar-header {
            text-align: center;
            padding: 6px 0 22px 0;
            border-bottom: 1px solid #333333;
            margin-bottom: 18px;
        }
        .sidebar-logo { font-size: 40px; line-height: 1; }
        .sidebar-brand {
            font-size: 19px; font-weight: 800; letter-spacing: 1px;
            color: #FFFFFF; margin-top: 6px;
        }
        .sidebar-brand span { color: #C8102E; }
        .sidebar-user { margin-top: 16px; font-size: 14px; font-weight: 600; color: #FFFFFF; }
        .sidebar-role {
            display: inline-block; margin-top: 5px; font-size: 11px;
            padding: 3px 12px; background-color: #C8102E; color: white;
            border-radius: 12px; letter-spacing: .4px; font-weight: 600;
        }
        .sidebar-spacer { margin-top: 30px; }
        .sidebar-footer-note { font-size: 11px; color: #7A7A7A; text-align: center; margin-top: 10px; }

        /* ==================== SIDEBAR NAV (st.radio como menú) ==================== */
        /* Ocultar el circulo del radio */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label > div:first-child {
            display: none !important;
        }
        /* Marco principal estético para los módulos */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] {
            gap: 4px !important;
            padding: 14px 10px !important;
            border-radius: 12px !important;
            background-color: #161616 !important;
            border: 1px solid #2A2A2A !important;
            position: relative;
            margin: 0 8px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.3);
        }
        
        /* Acentos en las esquinas (arriba izquierda y abajo derecha) */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"]::after {
            content: '';
            position: absolute;
            top: -1px; left: -1px;
            width: 25px; height: 25px;
            border-top: 2px solid #C8102E;
            border-left: 2px solid #C8102E;
            border-top-left-radius: 12px;
            pointer-events: none;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"]::before {
            content: '';
            position: absolute;
            bottom: -1px; right: -1px;
            width: 25px; height: 25px;
            border-bottom: 2px solid #C8102E;
            border-right: 2px solid #C8102E;
            border-bottom-right-radius: 12px;
            pointer-events: none;
        }
        /* Estilo base de cada opción (el contenedor label) */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label {
            padding: 14px 16px !important;
            border-radius: 8px !important;
            cursor: pointer;
            transition: all 0.2s ease;
            margin: 0 !important;
            background-color: transparent;
            width: 100% !important;
            display: flex !important;
            align-items: center !important;
        }

        /* Hover */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label:hover {
            background-color: #222222 !important;
        }
        /* Opción seleccionada */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {
            background-color: #D32F2F !important;
        }
        
        /* Contenedor del texto e icono (el párrafo interno) */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label p {
            font-size: 15.5px !important;
            color: #CCCCCC;
            font-weight: 500;
            display: flex !important;
            align-items: center !important;
            justify-content: flex-start !important;
            margin: 0 !important;
            padding-left: 4px !important;
        }

        
        /* Texto e icono seleccionado */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) p,
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) span {
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }

        /* Estilizar específicamente el icono material */
        [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label span.material-symbols-rounded {
            font-size: 21px !important;
            margin-right: 12px !important;
        }

        [data-testid="stSidebar"] .stButton>button {
            background-color: transparent;
            color: #FF7A7A;
            border: 1.5px solid #C8102E;
            border-radius: 8px;
            font-weight: 600;
            padding: 10px 0;
            width: 100%;
            transition: all .2s ease;
        }
        [data-testid="stSidebar"] .stButton>button:hover {
            background-color: #C8102E;
            color: #FFFFFF;
            border-color: #C8102E;
        }

        /* ==================== HEADERS DE PÁGINA ==================== */
        .page-header {
            border-left: 6px solid #C8102E;
            padding: 4px 0 4px 18px;
            margin-bottom: 26px;
        }
        .page-header h1 { margin: 0; font-size: 25px; font-weight: 700; color: #1A1A1A; }
        .page-header p  { margin: 2px 0 0 0; color: #6B7280; font-size: 14px; }

        .topbar-chip {
            display: inline-block; float: right; background: #FFFFFF;
            padding: 7px 16px; border-radius: 20px; border: 1px solid #E2E4E8;
            font-size: 12px; color: #374151; font-weight: 500;
        }
        .topbar-dot {
            display: inline-block; width: 8px; height: 8px; border-radius: 50%;
            background: #22C55E; margin-right: 6px;
        }

        /* ==================== LOGIN ====================
           El diseño completo del login (fondo, tarjeta, inputs, botón)
           es autogestionado por pages/login.py via CSS inyectado.
           Aquí solo dejamos un reset mínimo para no interferir. */
        /* No se aplican estilos globales al formulario en la pantalla de login;
           el login.py inyecta su propio CSS de pantalla completa. */

        /* ==================== BOTONES ==================== */
        .stButton>button, .stFormSubmitButton>button {
            background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%);
            color: #FFFFFF; border: none; border-radius: 8px;
            padding: 10px 22px; font-weight: 600; letter-spacing: .3px;
            transition: all .2s ease;
            box-shadow: 0 4px 12px rgba(200,16,46,0.25);
        }
        .stButton>button:hover, .stFormSubmitButton>button:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 18px rgba(200,16,46,0.35);
        }
        /* Boton deshabilitado: gris con texto legible (antes quedaba rojo con texto oscuro) */
        .stButton>button:disabled, .stFormSubmitButton>button:disabled {
            background: #E2E4E8 !important; color: #6B7280 !important;
            box-shadow: none; transform: none; cursor: not-allowed;
        }

        /* ==================== INPUTS ==================== */
        .stTextInput>div>div>input,
        .stNumberInput>div>div>input,
        .stDateInput>div>div>input {
            border-radius: 8px; border: 1.5px solid #E2E4E8;
        }
        .stTextInput>div>div>input:focus,
        .stNumberInput>div>div>input:focus {
            border-color: #C8102E; box-shadow: 0 0 0 1px #C8102E;
        }
        div[data-baseweb="select"] > div { border-radius: 8px; border: 1.5px solid #E2E4E8; }

        /* ==================== DATAFRAME / MÉTRICAS ==================== */
        [data-testid="stDataFrame"] {
            border-radius: 12px; overflow: hidden;
            border: 1px solid #E2E4E8; box-shadow: 0 2px 10px rgba(0,0,0,0.04);
        }
        [data-testid="stMetric"] {
            background: #FFFFFF; padding: 14px 16px; border-radius: 12px;
            border: 1px solid #E2E4E8; box-shadow: 0 2px 8px rgba(0,0,0,0.04);
        }
        [data-testid="stMetricLabel"] { color: #6B7280; }

        /* ==================== ASISTENCIA ==================== */
        .jugador-row { padding: 8px 0; }
        .jugador-sub { color: #9CA3AF; font-size: 12px; }
        .asistencia-header-row {
            display: flex; justify-content: space-between;
            font-weight: 700; color: #1A1A1A; font-size: 12px;
            text-transform: uppercase; letter-spacing: .6px;
            padding-bottom: 8px; border-bottom: 2px solid #1A1A1A; margin-bottom: 4px;
        }
        .asistencia-divider { border: none; border-top: 1px solid #EDEDED; margin: 2px 0 4px 0; }

        div[data-testid="stAlert"] { border-radius: 10px; }

        /* ==================== RESPONSIVE (TELÉFONO) ====================
           Ajustes seguros de Streamlit nativo para no romper la interfaz */
        @media (max-width: 768px) {
            /* Asegurar que el botón para abrir el menú en celular se vea bien */
            [data-testid="collapsedControl"] {
                top: 15px !important;
                left: 10px !important;
                background-color: #FFFFFF !important;
                border: 1px solid #E2E4E8 !important;
                border-radius: 8px !important;
                box-shadow: 0 2px 8px rgba(0,0,0,0.1) !important;
            }
            [data-testid="collapsedControl"] svg {
                fill: #C8102E !important;
            }

            .main .block-container,
            [data-testid="stAppViewBlockContainer"] {
                padding-top: 3.5rem !important; /* Más espacio arriba para que el contenido no tape el botón */
                padding-left: 1rem;
                padding-right: 1rem;
                padding-bottom: 2rem;
            }
            .main .block-container h1,
            [data-testid="stAppViewBlockContainer"] h1 {
                margin-top: 0 !important;
            }
            .topbar-chip {
                position: fixed;
                top: 15px;
                right: 10px;
                margin: 0;
                font-size: 10px;
                padding: 6px 10px;
                z-index: 99;
                box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            }
            .page-header { margin-bottom: 15px; }
            .page-header h1 { font-size: 17px !important; }
            .page-header p { font-size: 11.5px !important; }
            
            /* Títulos generales de Streamlit (Markdown) reducidos para celular */
            h1, .stMarkdown h1 { font-size: 18px !important; }
            h2, .stMarkdown h2 { font-size: 16px !important; }
            h3, .stMarkdown h3 { font-size: 15px !important; }
            h4, .stMarkdown h4 { font-size: 14px !important; }
            
            /* Pestañas (Tabs) más pequeñas */
            .stTabs button p { font-size: 13px !important; }

            .login-wrapper { padding-top: 50px; }
            .login-card { padding: 25px 15px 10px 15px; }
            .login-title { font-size: 18px !important; margin-top: 5px; }
            .login-subtitle { font-size: 12px !important; }
            
            div[data-testid="stForm"] { padding: 15px 15px 20px 15px; }
            .asistencia-header-row { display: none; }
            div[data-testid="stRadio"] label p { font-size: 12.5px !important; }
            .sidebar-brand { font-size: 16px; }
        }


        /* ==================== STATS CARDS ==================== */
        .stats-card {
            background-color: #FFFFFF; padding: 15px; border-radius: 8px;
            border: 1px solid #E2E4E8; margin-top: 20px;
        }
        .stats-card h4 { margin-top: 0; color: #1A1A1A; }
        .stats-row {
            display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px;
        }
        .stats-item {
            display: flex; align-items: center; gap: 8px; font-size: 16px;
        }
        .total-recaudado {
            background-color: #FFFFFF; padding: 12px; border-radius: 8px;
            border: 1px solid #E2E4E8; text-align: right; font-weight: bold;
            font-size: 16px; margin-top: 15px; color: #1A1A1A;
        }
        .total-recaudado span { color: #C8102E; }

        </style>
        """,
        unsafe_allow_html=True,
    )



