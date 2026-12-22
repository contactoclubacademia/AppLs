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
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            visibility: visible !important;
            opacity: 1 !important;
            height: auto !important;
            width: auto !important;
            display: flex !important;
            z-index: 999999 !important;
            margin-top: 12px !important;
            margin-left: 10px !important;
            /* El boton vive dentro del stHeader (altura 0) y su contenedor
               queda tirado a top:-20, asi que el boton caia en top:-8,
               recortado contra el borde superior. En ese layout flex el
               margin-top no lo mueve; se baja con position:relative + top
               para dejarlo a ~16px del borde, bien separado. En celular el
               bloque responsive lo pasa a position:fixed y manda el. */
            position: relative !important;
            top: 24px !important;
        }
        [data-testid="stSidebarCollapseButton"] {
            visibility: visible !important;
            opacity: 1 !important;
            display: flex !important;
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
           fondos claros. Fijamos color-scheme y variables como respaldo. */
        :root {
            color-scheme: light !important;
            --text-color: #1A1A1A;
            --background-color: #FFFFFF;
            --secondary-background-color: #F4F5F7;
            --primary-color: #C8102E;
        }

        /* ── Fondo principal: gradiente sutil en vez de gris plano ── */
        .stApp {
            color-scheme: light !important;
            background:
                radial-gradient(ellipse at 0% 0%, rgba(200,16,46,0.04) 0%, transparent 50%),
                radial-gradient(ellipse at 100% 100%, rgba(200,16,46,0.03) 0%, transparent 50%),
                linear-gradient(160deg, #F0F1F4 0%, #F5F6F8 50%, #EDEEF2 100%);
            color: #1A1A1A;
        }

        /* Padding horizontal compacto para aprovechar bien laptops 1280/1366px
           y pantallas con escalado DPI de Windows (125%-150%) */
        div.block-container,
        [data-testid="stMainBlockContainer"] {
            padding: 1.5rem 2rem 2rem 2rem !important;
            margin-top: 0 !important;
            max-width: 1280px;
            width: 100% !important;
            box-sizing: border-box !important;
        }
        @media (max-width: 1200px) {
            div.block-container,
            [data-testid="stMainBlockContainer"] {
                padding: 1.25rem 1.25rem 1.75rem 1.25rem !important;
            }
        }

        /* Evitar que columnas de Streamlit desborden o corten contenido interno.
           OJO con el @media: este "min-width: 0 !important" le gana al
           min-width con que Streamlit apila las columnas, así que dejaba
           las columnas lado a lado y apretadas hasta cortarse (el login
           partido en dos mitades, los formularios de Administración con
           las etiquetas una palabra por línea). Sólo debe correr donde de
           verdad hay sitio: 769px hacia arriba, el mismo corte donde
           termina la capa móvil de más abajo. */
        @media (min-width: 769px) {
            [data-testid="stColumn"] {
                min-width: 0 !important;
            }
        }

        /* Header fantasma invisible */
        [data-testid="stHeader"], .stApp > header {
            background: transparent !important;
            height: 0px !important;
            min-height: 0px !important;
        }

        /* Ajustar el primer título sin margen negativo que lo corte arriba */
        div.block-container h1,
        [data-testid="stMainBlockContainer"] h1 {
            margin-top: 0 !important;
            padding-top: 0.15rem !important;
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

        /* ==================== NOTIFICACIONES (panel del sidebar) ====================
           Todo cuelga de .st-key-panel_notif (la key del expander en
           ui/notificaciones.py), así no afecta a otros expanders. */
        .st-key-panel_notif {
            background: #1E1E1E !important;
            border: 1px solid #2E2E2E !important;
            border-radius: 12px !important;
            margin-bottom: 12px !important;
            overflow: hidden;
            transition: border-color .15s ease;
        }
        .st-key-panel_notif:hover { border-color: #3D3D3D !important; }
        .st-key-panel_notif details,
        .st-key-panel_notif details[open] {
            background: transparent !important;
            border: none !important;
        }
        .st-key-panel_notif summary,
        .st-key-panel_notif details[open] > summary,
        .st-key-panel_notif summary:hover,
        .st-key-panel_notif summary:focus,
        .st-key-panel_notif summary:focus-visible,
        .st-key-panel_notif summary:active {
            padding: 10px 14px !important;
            background: transparent !important;
            color: #F5F5F5 !important;
            outline: none !important;
            box-shadow: none !important;
        }
        .st-key-panel_notif details[open] > summary {
            border-bottom: 1px solid #2E2E2E !important;
        }
        .st-key-panel_notif summary p {
            font-size: 13.5px !important;
            font-weight: 600 !important;
            color: #F5F5F5 !important;
        }
        .st-key-panel_notif summary [data-testid="stIconMaterial"] {
            font-size: 19px !important;
            color: #F5F5F5 !important;
        }
        .st-key-panel_notif summary svg { fill: #A3A3A3 !important; color: #A3A3A3 !important; }
        /* Contador rojo sólido en vez del badge suave por defecto */
        .st-key-panel_notif summary p span:has(> span),
        .st-key-panel_notif summary p > span[class] {
            background: #C8102E !important;
            color: #FFFFFF !important;
            font-size: 11px !important;
            font-weight: 700 !important;
            padding: 1px 7px !important;
            border-radius: 999px !important;
            margin-left: 6px !important;
            line-height: 1.5 !important;
        }
        .st-key-panel_notif summary p span * { color: #FFFFFF !important; }
        .st-key-panel_notif [data-testid="stExpanderDetails"] {
            max-height: 430px;
            overflow-y: auto;
            padding: 8px 10px 12px 10px !important;
            scrollbar-width: thin;
            scrollbar-color: #3A3A3A transparent;
        }

        /* Cabecera: "3 sin leer" + "Marcar todas" */
        .st-key-notif_cabecera {
            justify-content: space-between !important;
            align-items: center !important;
            padding: 0 2px 2px 2px;
        }
        .st-key-notif_cabecera > div { width: auto !important; margin: 0 !important; }
        .st-key-notif_cabecera [data-testid="stMarkdownContainer"],
        .st-key-notif_cabecera [data-testid="stMarkdownContainer"] p { margin: 0 !important; line-height: 1 !important; }
        .ntf-resumen { font-size: 11.5px; font-weight: 600; color: #9A9A9A; letter-spacing: .2px; }
        .st-key-notif_cabecera button {
            padding: 2px 6px !important;
            min-height: 0 !important;
        }
        .st-key-notif_cabecera button p,
        .st-key-notif_cabecera button [data-testid="stIconMaterial"] {
            font-size: 11.5px !important;
            font-weight: 600 !important;
            color: #E25563 !important;
        }
        .st-key-notif_cabecera button:hover p,
        .st-key-notif_cabecera button:hover [data-testid="stIconMaterial"] { color: #FF6B78 !important; }

        /* Separador por día */
        .ntf-grupo {
            font-size: 10px; font-weight: 700; letter-spacing: 1px;
            text-transform: uppercase; color: #6E6E6E;
            margin: 4px 2px 0 2px;
        }

        /* Fila: tarjeta + botón "marcar leída" */
        [class*="st-key-ntf_fila_"] { flex-wrap: nowrap !important; gap: 4px !important; }
        [class*="st-key-ntf_fila_"] > div:first-child { min-width: 0; flex: 1 1 auto !important; }
        [class*="st-key-ntf_fila_"] [data-testid="stMarkdownContainer"] > div:first-child { margin: 0 !important; }
        [class*="st-key-ntf_fila_"] button {
            width: 28px !important; height: 28px !important;
            min-height: 0 !important; padding: 0 !important;
            border-radius: 8px !important;
            border: 1px solid transparent !important;
            background: transparent !important;
        }
        [class*="st-key-ntf_fila_"] button [data-testid="stIconMaterial"] {
            font-size: 17px !important; color: #7A7A7A !important;
        }
        [class*="st-key-ntf_fila_"] button:hover {
            background: rgba(34, 197, 94, .12) !important;
            border-color: rgba(34, 197, 94, .35) !important;
        }
        [class*="st-key-ntf_fila_"] button:hover [data-testid="stIconMaterial"] { color: #4ADE80 !important; }

        .ntf-card {
            display: flex; gap: 10px; align-items: flex-start;
            padding: 9px 10px; border-radius: 10px;
            background: #252525; border: 1px solid #2F2F2F;
            position: relative;
        }
        .ntf-card.ntf-nueva {
            background: #2A2A2A; border-color: #383838;
            box-shadow: inset 3px 0 0 var(--ntf-c);
        }
        .ntf-card.ntf-leida { background: transparent; border-color: transparent; }
        .ntf-card.ntf-leida .ntf-titulo { color: #B0B0B0 !important; font-weight: 500; }
        .ntf-card.ntf-leida .ntf-msg { color: #767676 !important; }
        .ntf-card.ntf-leida .ntf-ico { opacity: .55; }

        .ntf-azul    { --ntf-c: #3B82F6; --ntf-bg: rgba(59,130,246,.16); }
        .ntf-ambar   { --ntf-c: #F59E0B; --ntf-bg: rgba(245,158,11,.16); }
        .ntf-verde   { --ntf-c: #22C55E; --ntf-bg: rgba(34,197,94,.16); }
        .ntf-violeta { --ntf-c: #A78BFA; --ntf-bg: rgba(167,139,250,.16); }
        .ntf-rojo    { --ntf-c: #F43F5E; --ntf-bg: rgba(244,63,94,.16); }
        .ntf-gris    { --ntf-c: #A3A3A3; --ntf-bg: rgba(163,163,163,.14); }

        .ntf-ico {
            flex: 0 0 30px; width: 30px; height: 30px; border-radius: 9px;
            display: flex; align-items: center; justify-content: center;
            background: var(--ntf-bg);
        }
        .ntf-ico svg { width: 17px; height: 17px; fill: var(--ntf-c) !important; }
        .ntf-body { flex: 1 1 auto; min-width: 0; line-height: 1.35; }
        .ntf-meta { display: flex; align-items: center; gap: 6px; margin-bottom: 1px; }
        .ntf-tipo {
            font-size: 9.5px; font-weight: 700; letter-spacing: .6px;
            text-transform: uppercase; color: var(--ntf-c) !important;
        }
        .ntf-hora { font-size: 10.5px; color: #7A7A7A !important; margin-left: auto; white-space: nowrap; }
        .ntf-titulo {
            font-size: 12.5px; font-weight: 600; color: #F2F2F2 !important;
            display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
            overflow: hidden; overflow-wrap: anywhere;
        }
        .ntf-msg {
            font-size: 11.5px; color: #A0A0A0 !important; margin-top: 1px;
            display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
            overflow: hidden;
        }

        .ntf-vacio { text-align: center; padding: 18px 8px 10px 8px; }
        .ntf-vacio-ico {
            width: 40px; height: 40px; margin: 0 auto 8px auto; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            background: rgba(34,197,94,.14);
        }
        .ntf-vacio-ico svg { width: 22px; height: 22px; fill: #4ADE80 !important; }
        .ntf-vacio-titulo { font-size: 13px; font-weight: 600; color: #F2F2F2 !important; }
        .ntf-vacio-texto { font-size: 11.5px; color: #8A8A8A !important; margin-top: 2px; }
        .ntf-pie { font-size: 10.5px; color: #6E6E6E !important; text-align: center; margin-top: 8px; }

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
            /* Sin margen lateral: así el recuadro queda a ras del separador
               de la cabecera y del botón de cerrar sesión. Con los 8px que
               tenía quedaba más estrecho que todo lo demás y se veía
               descentrado dentro del menú. */
            margin: 0;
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

        [data-testid="stSidebar"] .stButton > button {
            background: transparent !important;
            color: #FF7A7A !important;
            border: 1.5px solid #C8102E !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            padding: 10px 0 !important;
            width: 100% !important;
            box-shadow: none !important;
            transition: all .2s ease !important;
        }
        [data-testid="stSidebar"] .stButton > button p,
        [data-testid="stSidebar"] .stButton > button span {
            color: #FF7A7A !important;
        }
        [data-testid="stSidebar"] .stButton > button:hover {
            background: #C8102E !important;
            color: #FFFFFF !important;
            border-color: #C8102E !important;
        }
        [data-testid="stSidebar"] .stButton > button:hover p,
        [data-testid="stSidebar"] .stButton > button:hover span {
            color: #FFFFFF !important;
        }

        /* ==================== PASOS DE CARGA MASIVA ==================== */
        .step-header {
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 20px 0 10px 0;
            padding-bottom: 8px;
            border-bottom: 2px solid #F0F1F4;
        }
        .step-header:first-of-type { margin-top: 8px; }
        .step-num {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 32px;
            height: 32px;
            min-width: 32px;
            border-radius: 50%;
            background: #C8102E;
            color: #FFFFFF;
            font-size: 15px;
            font-weight: 700;
            font-family: 'Poppins', sans-serif;
        }
        .step-title {
            font-size: 15px;
            font-weight: 600;
            color: #1A1A1E;
        }
        .step-caption {
            font-size: 12.5px;
            color: #6B7280;
            margin: 0 0 10px 44px;
            line-height: 1.5;
        }

        /* ==================== HEADERS DE PÁGINA ==================== */
        .page-header {
            border-left: 6px solid #C8102E;
            padding: 4px 0 4px 18px;
            margin-bottom: 26px;
        }
        .page-header h1 { margin: 0; font-size: 25px; font-weight: 700; color: #1A1A1A; }
        .page-header p  { margin: 2px 0 0 0; color: #6B7280; font-size: 14px; }

        /* Fondo de la barra superior fija: sólo existe en celular
           (ver bloque RESPONSIVE). En escritorio no se dibuja. */
        .mobile-appbar { display: none; }

        .topbar-chip {
            display: flex;
            align-items: center;
            width: fit-content;
            max-width: 100%;
            margin-left: auto;
            margin-bottom: 4px;
            background: #FFFFFF;
            padding: 7px 16px;
            border-radius: 20px;
            border: 1px solid #E2E4E8;
            font-size: 12px;
            color: #374151;
            font-weight: 500;
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
        }
        .topbar-dot {
            display: inline-block; width: 8px; height: 8px; border-radius: 50%;
            background: #22C55E; margin-right: 6px; flex-shrink: 0;
        }

        /* ==================== BADGE DE NOTIFICACIONES ==================== */
        .notif-badge {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-width: 20px;
            height: 20px;
            padding: 0 6px;
            margin-left: 8px;
            background: #C8102E;
            color: #FFFFFF;
            font-size: 11px;
            font-weight: 700;
            border-radius: 10px;
            line-height: 1;
            animation: notif-pulse 2s ease-in-out infinite;
        }
        @keyframes notif-pulse {
            0%, 100% { box-shadow: 0 0 0 0 rgba(200, 16, 46, 0.4); }
            50% { box-shadow: 0 0 0 6px rgba(200, 16, 46, 0); }
        }

        /* ==================== LOGIN ====================
           El diseño completo del login (fondo, tarjeta, inputs, botón)
           es autogestionado por pages/login.py via CSS inyectado.
           Aquí solo dejamos un reset mínimo para no interferir. */
        /* No se aplican estilos globales al formulario en la pantalla de login;
           el login.py inyecta su propio CSS de pantalla completa. */

        /* ==================== BOTONES (SOLO ÁREA PRINCIPAL) ==================== */
        [data-testid="stMain"] .stButton > button[kind="primary"],
        [data-testid="stMain"] .stButton > button[data-testid="stBaseButton-primary"],
        [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"],
        [data-testid="stMain"] .stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"],
        [data-testid="stMain"] .stFormSubmitButton > button:not([kind="secondary"]):not([data-testid="stBaseButton-secondaryFormSubmit"]) {
            background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%);
            color: #FFFFFF; border: none; border-radius: 8px;
            padding: 9px 16px; font-weight: 600; letter-spacing: .2px;
            transition: all .2s ease;
            box-shadow: 0 4px 12px rgba(200,16,46,0.25);
        }
        [data-testid="stMain"] .stButton > button[kind="primary"]:hover,
        [data-testid="stMain"] .stButton > button[data-testid="stBaseButton-primary"]:hover,
        [data-testid="stMain"] .stFormSubmitButton > button[kind="primary"]:hover,
        [data-testid="stMain"] .stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 18px rgba(200,16,46,0.35);
        }
        [data-testid="stMain"] .stButton > button[kind="secondary"],
        [data-testid="stMain"] .stButton > button[data-testid="stBaseButton-secondary"],
        [data-testid="stMain"] .stFormSubmitButton > button[kind="secondary"],
        [data-testid="stMain"] .stFormSubmitButton > button[data-testid="stBaseButton-secondaryFormSubmit"] {
            background: #FFFFFF;
            color: #1F2937;
            border: 1.5px solid #D1D5DB;
            border-radius: 8px;
            padding: 8px 14px;
            font-weight: 600;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
            transition: all .2s ease;
        }
        [data-testid="stMain"] .stButton > button[kind="secondary"]:hover,
        [data-testid="stMain"] .stButton > button[data-testid="stBaseButton-secondary"]:hover,
        [data-testid="stMain"] .stFormSubmitButton > button[kind="secondary"]:hover,
        [data-testid="stMain"] .stFormSubmitButton > button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {
            border-color: #C8102E;
            color: #C8102E;
            background: #FFF9FA;
        }
        /* Permitir salto de linea limpio si la columna es angosta */
        .stButton > button,
        .stFormSubmitButton > button {
            white-space: normal;
            line-height: 1.3;
            min-height: 38px;
        }
        /* Boton deshabilitado: gris con texto legible (antes quedaba rojo con texto oscuro) */
        .stButton>button:disabled, .stFormSubmitButton>button:disabled {
            background: #E2E4E8 !important; color: #6B7280 !important;
            border-color: #D1D5DB !important;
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
        /* Sin overflow:hidden: la tabla es un canvas con scroll propio y el
           recorte redondeado provocaba repintados rotos (filas en blanco o
           cortadas) al subir/bajar con el mouse. */
        [data-testid="stDataFrame"] {
            border-radius: 8px;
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

        /* ==================== CARGA DE ARCHIVOS: TEXTO EN ESPAÑOL ====================
           El boton del cargador de archivos de Streamlit viene en ingles
           ("Upload"). No hay API para traducirlo, asi que se oculta la etiqueta
           (solo el texto, no el icono) y se escribe en español con ::after.
           El icono es un glifo aparte (stIconMaterial), por eso no se toca. */
        [data-testid="stFileUploaderDropzone"] [data-testid="stMarkdownContainer"] p {
            font-size: 0 !important;
        }
        [data-testid="stFileUploaderDropzone"] [data-testid="stMarkdownContainer"] p::after {
            content: "Subir archivo";
            font-size: 0.875rem;
            font-weight: 600;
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

        /* ==================== RESPONSIVE / EXPERIENCIA MÓVIL ====================
           Capa GLOBAL de celular: vale para todas las vistas, porque
           app.py llama a inject_css() en cada rerun antes de enrutar.

           Dos cortes:
             - 768px -> tablet y teléfono en horizontal
             - 640px -> teléfono. Coincide con el breakpoint interno de
               Streamlit (theme.breakpoints.columns = 640px), donde cada
               columna de st.columns pasa a min-width:100% y se apila.
               Todo lo que dependa de ese apilado va en ese corte.

           Las páginas con componentes propios (asistencia, categorias,
           inicio_profesor, login) traen su propio bloque; aquí sólo va
           lo transversal.
           ------------------------------------------------------------- */
        @media (max-width: 768px) {

            /* ---- Barra superior fija tipo "app bar" ----
               El botón del menú y el chip de usuario van fijos arriba.
               Sin un fondo detrás, el contenido se veía pasar por debajo
               al hacer scroll. La pinta app.py sólo cuando hay sesión
               abierta, así no aparece en el login. */
            .mobile-appbar {
                display: block;
                position: fixed;
                top: 0;
                left: 0;
                right: 0;
                height: calc(54px + env(safe-area-inset-top, 0px));
                /* Opaca a propósito: translúcida con blur se leía el
                   título de la página por debajo al hacer scroll. */
                background: #F7F8FA;
                border-bottom: 1px solid rgba(26, 26, 26, 0.09);
                z-index: 98;
                pointer-events: none;
            }

            /* Botón flotante para abrir el menú lateral */
            [data-testid="stExpandSidebarButton"],
            [data-testid="stSidebarCollapsedControl"],
            [data-testid="collapsedControl"] {
                position: fixed !important;
                top: calc(8px + env(safe-area-inset-top, 0px)) !important;
                left: 10px !important;
                margin: 0 !important;
                background-color: #FFFFFF !important;
                border: 1px solid #E2E4E8 !important;
                border-radius: 12px !important;
                box-shadow: 0 3px 10px rgba(0, 0, 0, 0.10) !important;
                min-width: 42px !important;
                min-height: 42px !important;
                align-items: center !important;
                justify-content: center !important;
            }
            [data-testid="stExpandSidebarButton"] svg,
            [data-testid="collapsedControl"] svg {
                fill: #C8102E !important;
                color: #C8102E !important;
            }

            /* Lienzo: deja sitio a la barra fija y respeta notch / barra
               de inicio del teléfono */
            .main .block-container,
            div.block-container,
            [data-testid="stMainBlockContainer"],
            [data-testid="stAppViewBlockContainer"] {
                padding-top: calc(3.9rem + env(safe-area-inset-top, 0px)) !important;
                padding-left: 0.85rem !important;
                padding-right: 0.85rem !important;
                padding-bottom: calc(2.2rem + env(safe-area-inset-bottom, 0px)) !important;
            }
            .main .block-container h1,
            [data-testid="stMainBlockContainer"] h1,
            [data-testid="stAppViewBlockContainer"] h1 {
                margin-top: 0 !important;
            }

            .topbar-chip {
                position: fixed;
                top: calc(12px + env(safe-area-inset-top, 0px));
                right: 10px;
                margin: 0;
                max-width: calc(100vw - 74px);
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
                font-size: 11px;
                padding: 7px 11px;
                z-index: 99;
                box-shadow: 0 3px 10px rgba(0, 0, 0, 0.08);
            }

            /* ---- Una columna por fila hasta 768px ----
               Streamlit sólo apila por su cuenta bajo 640px, así que entre
               641 y 768 las vistas de dos columnas (Administración, el
               escaneo QR, los formularios) quedaban lado a lado en menos
               de 200px por columna: etiquetas partidas una palabra por
               línea y tablas cortadas.

               SIN !important y con especificidad (0,2,0): le gana a la
               clase de emotion de Streamlit (0,1,0) pero pierde contra los
               ajustes por componente de cada página, que sí usan
               !important (los accesos rápidos del profesor, los filtros,
               las filas de asistencia) y deben seguir yendo de a dos. */
            [data-testid="stMain"] [data-testid="stHorizontalBlock"] {
                flex-wrap: wrap;
            }
            [data-testid="stMain"] [data-testid="stColumn"] {
                flex-basis: 100%;
                min-width: 100%;
            }

            /* El gap de 1.25rem estaba pensado como separación horizontal;
               al apilarse se vuelve vertical y estira muchísimo la vista. */
            [data-testid="stMain"] [data-testid="stHorizontalBlock"] {
                gap: 0.55rem !important;
            }

            /* ---- Métricas de a dos por fila ----
               Apiladas de a una (4 métricas = 4 pantallazos) no se podían
               comparar. En rejilla de 2 se leen de un vistazo. */
            [data-testid="stMain"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) {
                display: flex !important;
                flex-wrap: wrap !important;
                gap: 8px !important;
            }
            [data-testid="stMain"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"] {
                flex: 1 1 calc(50% - 4px) !important;
                width: calc(50% - 4px) !important;
                min-width: calc(50% - 4px) !important;
            }

            /* ---- Nada debe desbordar a lo ancho ----
               Una sola palabra larga (un correo, una URL de comprobante)
               bastaba para provocar scroll horizontal en toda la página. */
            .stApp { overflow-x: hidden; }
            [data-testid="stMain"] .stMarkdown p,
            [data-testid="stMain"] .stMarkdown li,
            [data-testid="stMain"] .stMarkdown h1,
            [data-testid="stMain"] .stMarkdown h2,
            [data-testid="stMain"] .stMarkdown h3,
            [data-testid="stMain"] [data-testid="stMetricLabel"],
            [data-testid="stMain"] label p {
                overflow-wrap: break-word;
                word-break: break-word;
            }

            /* ---- Campos: 16px obligatorio ----
               Safari en iPhone hace zoom al enfocar un input con fuente
               menor a 16px y deja el viewport descuadrado al salir. */
            [data-testid="stMain"] input,
            [data-testid="stMain"] textarea,
            [data-testid="stMain"] select,
            [data-testid="stMain"] [data-baseweb="input"] input,
            [data-testid="stMain"] [data-baseweb="textarea"] textarea,
            [data-testid="stMain"] [data-baseweb="select"] input {
                font-size: 16px !important;
            }
            /* Altura cómoda para el dedo en inputs y desplegables */
            [data-testid="stMain"] [data-baseweb="input"],
            [data-testid="stMain"] [data-baseweb="select"] > div,
            [data-testid="stMain"] [data-testid="stDateInput"] [data-baseweb="input"] {
                min-height: 44px !important;
            }
            /* Etiquetas algo más chicas para ganar alto de pantalla */
            [data-testid="stMain"] [data-testid="stWidgetLabel"] p {
                font-size: 13.5px !important;
                margin-bottom: 2px !important;
            }

            /* ---- Botones táctiles ---- */
            [data-testid="stMain"] .stButton > button,
            [data-testid="stMain"] .stFormSubmitButton > button,
            [data-testid="stMain"] .stDownloadButton > button,
            [data-testid="stMain"] .stLinkButton > a {
                min-height: 44px;
                border-radius: 11px;
                touch-action: manipulation;
            }
            /* En celular no hay hover: el efecto de "levantar" el botón
               sólo quedaba pegado después de tocarlo. */
            [data-testid="stMain"] .stButton > button:hover,
            [data-testid="stMain"] .stFormSubmitButton > button:hover {
                transform: none !important;
            }
            /* La etiqueta de un botón nunca debe partirse a mitad de
               palabra ("Guardar configuraci/ón", "Ver Hor/ario Sem/anal"):
               que corte entre palabras y sólo rompa una palabra suelta si
               de verdad no cabe entera. */
            [data-testid="stMain"] .stButton > button p,
            [data-testid="stMain"] .stFormSubmitButton > button p,
            [data-testid="stMain"] .stDownloadButton > button p {
                word-break: normal;
                overflow-wrap: break-word;
                hyphens: none;
            }

            /* ---- Encabezados ---- */
            .page-header { margin-bottom: 14px; }
            .page-header h1 { font-size: 18px !important; }
            .page-header p { font-size: 12px !important; }
            h1, .stMarkdown h1 { font-size: 20px !important; }
            h2, .stMarkdown h2 { font-size: 17px !important; }
            h3, .stMarkdown h3 { font-size: 15.5px !important; }
            h4, .stMarkdown h4 { font-size: 14.5px !important; }

            /* ---- Pestañas ----
               Streamlit ya agrega flechas de scroll cuando no caben; acá
               las compactamos, activamos inercia al deslizar y corregimos
               el degradado de esas flechas, que venía en blanco puro y se
               notaba como una mancha sobre el fondo gris de la app. */
            [data-baseweb="tab-list"] {
                gap: 0.75rem !important;
                scrollbar-width: none;
                -webkit-overflow-scrolling: touch;
                scroll-snap-type: x proximity;
            }
            [data-baseweb="tab-list"]::-webkit-scrollbar { display: none; }
            [data-testid="stTab"] {
                flex: 0 0 auto !important;
                scroll-snap-align: start;
            }
            /* Sólo la etiqueta de la pestaña: con `.stTabs button p` se
               achicaba también el texto de todos los botones que viven
               DENTRO de cada pestaña. */
            [data-testid="stTab"] p {
                font-size: 13px !important;
                white-space: nowrap !important;
            }
            [data-testid="stTabsScrollRight"] {
                background-image: linear-gradient(to right, rgba(243, 244, 247, 0), #F3F4F7 45%) !important;
            }
            [data-testid="stTabsScrollLeft"] {
                background-image: linear-gradient(to left, rgba(243, 244, 247, 0), #F3F4F7 45%) !important;
            }

            /* ---- Tarjetas y formularios: menos aire lateral ----
               En 360px de ancho, 1rem de padding por lado se comía el
               contenido. */
            [data-testid="stVerticalBlockBorderWrapper"] > div {
                border-radius: 13px !important;
            }
            div[data-testid="stForm"] { padding: 14px 13px 16px 13px; }

            /* ---- Expanders: cabecera cómoda de tocar ---- */
            [data-testid="stExpander"] summary,
            [data-testid="stExpander"] details > summary {
                min-height: 48px !important;
                padding-top: 8px !important;
                padding-bottom: 8px !important;
            }
            [data-testid="stExpander"] summary p { font-size: 14px !important; }
            [data-testid="stExpanderDetails"] {
                padding-left: 2px !important;
                padding-right: 2px !important;
            }

            /* ---- Desplegables abiertos: opciones táctiles ---- */
            [data-baseweb="popover"] [role="option"],
            [data-baseweb="menu"] li {
                min-height: 44px !important;
                display: flex !important;
                align-items: center !important;
                font-size: 15px !important;
            }

            /* ---- Popovers (horario semanal, añadir bloque) ----
               Streamlit ya les limita ancho y alto en pantallas chicas,
               pero deja 1.8rem de padding por lado: casi 60px de los 360
               de un teléfono se iban en aire. */
            [data-testid="stPopoverBody"] {
                padding-left: 14px !important;
                padding-right: 14px !important;
                padding-top: 14px !important;
                padding-bottom: 14px !important;
            }

            /* ---- Alertas y avisos más compactos ---- */
            div[data-testid="stAlert"] { border-radius: 10px; padding: 10px 12px; }
            div[data-testid="stAlert"] p { font-size: 13.5px !important; line-height: 1.45 !important; }

            /* ---- Tablas ----
               No se les toca el alto: Streamlit ya lo calcula y hace scroll
               interno; forzar un max-height recortaba filas sin dar barra
               para llegar a ellas. */
            [data-testid="stDataFrame"] { border-radius: 10px; }

            /* ---- Imágenes e iframes nunca más anchos que la pantalla ----
               El dashboard embebido venía con height=800 fijo, que en un
               teléfono obligaba a un scroll interminable. */
            [data-testid="stImage"] img { max-width: 100% !important; height: auto !important; }
            [data-testid="stIFrame"], iframe { max-width: 100% !important; }
            [data-testid="stIFrame"] { height: 72vh !important; }

            /* ---- Barras de progreso algo más visibles ---- */
            [data-testid="stProgressBarTrack"] { height: 10px !important; }

            /* ---- Menú lateral ----
               OJO: no se toca el ancho de [data-testid="stSidebar"]. Para
               cerrarlo, Streamlit le pone min-width:0 y max-width:0 más un
               translateX(-anchoGuardado). Si aquí se fija un max-width, al
               cerrarlo queda una franja del menú pegada en pantalla: el
               translate la corre, pero el ancho forzado la deja asomando.
               Streamlit ya lo limita solo a min(600px, 90% de la pantalla). */
            [data-testid="stSidebarUserContent"] {
                padding-top: calc(1rem + env(safe-area-inset-top, 0px)) !important;
                padding-bottom: calc(1rem + env(safe-area-inset-bottom, 0px)) !important;
            }
            /* El aspa de cerrar debe quedar siempre alcanzable */
            [data-testid="stSidebarCollapseButton"] button {
                min-width: 40px !important;
                min-height: 40px !important;
            }
            .sidebar-header { padding-bottom: 16px; margin-bottom: 14px; }
            .sidebar-brand { font-size: 16px; }
            /* Navegación: cada módulo como fila táctil de 50px */
            [data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] > label {
                min-height: 50px !important;
                padding: 12px 14px !important;
            }
            div[data-testid="stRadio"] label p { font-size: 14.5px !important; }

            /* ---- Cabecera de la lista de asistencia: sólo tiene sentido
                   con las tres columnas lado a lado ---- */
            .asistencia-header-row { display: none; }

            /* ---- Login (su CSS propio se inyecta después y manda) ---- */
            .login-wrapper { padding-top: 50px; }
            .login-card { padding: 25px 15px 10px 15px; }
            .login-title { font-size: 18px !important; margin-top: 5px; }
            .login-subtitle { font-size: 12px !important; }
        }

        /* ---------------- TELÉFONO (st.columns ya apilado) ---------------- */
        @media (max-width: 640px) {

            [data-testid="stMetric"] { padding: 11px 12px; border-radius: 11px; }
            [data-testid="stMetricLabel"] p { font-size: 11.5px !important; line-height: 1.3 !important; }
            [data-testid="stMetricValue"] { font-size: 21px !important; }
            [data-testid="stMetricDelta"] { font-size: 11.5px !important; }
            [data-testid="stMetricDelta"] svg { width: 14px !important; height: 14px !important; }

            /* ---- Tarjetas de resumen propias de las páginas ---- */
            .stats-card { padding: 12px; border-radius: 12px; }
            .stats-row { gap: 8px; }
            .stats-item { font-size: 14px; }
            .total-recaudado {
                text-align: center;
                font-size: 15px;
                padding: 12px;
                border-radius: 12px;
            }

            /* Chip de usuario algo más chico aún */
            .topbar-chip { font-size: 10.5px; max-width: calc(100vw - 70px); }

            /* Separadores con menos aire: cada st.markdown("---") sumaba
               casi 3rem de hueco muerto. */
            [data-testid="stMain"] hr { margin: 0.7rem 0 !important; }

            /* Subida de archivos (comprobantes) usable con una mano */
            [data-testid="stFileUploaderDropzone"] {
                flex-direction: column !important;
                align-items: stretch !important;
                gap: 8px !important;
                padding: 14px 12px !important;
                text-align: center;
            }
            [data-testid="stFileUploaderDropzone"] button {
                width: 100% !important;
                min-height: 44px !important;
            }
        }


        </style>
        """,
        unsafe_allow_html=True,
    )



