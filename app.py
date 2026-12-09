"""
=============================================================================
 SISTEMA DE GESTION — ACADEMIA LA SERENA
=============================================================================
Aplicacion multipage (Streamlit Multipage App) con arquitectura modular.
Interfaz corporativa en rojo y negro, con autenticacion por rol,
registro de jugadores, plantillas y control de asistencia.

INSTALACION DE DEPENDENCIAS
-----------------------------------------------------------------------------
    pip install -r requirements.txt

EJECUCION
-----------------------------------------------------------------------------
    streamlit run app.py

CREDENCIALES
-----------------------------------------------------------------------------
    Las credenciales se gestionan desde el modulo de Administracion.
    Consultar al administrador del sistema para obtener acceso.

ARQUITECTURA MODULAR
-----------------------------------------------------------------------------
    app.py                 -> Punto de entrada, config, sidebar, routing
    pages/login.py         -> Pantalla de autenticacion
    pages/registro.py      -> Registrar Jugador
    pages/plantillas.py    -> Plantillas y Registros
    pages/asistencia.py    -> Control de Asistencia
    pages/categorias.py    -> Categorias
    pages/pagos.py         -> Registro de Pagos
    database.py            -> Capa de datos (Supabase)
    estilos.py             -> Estilos CSS corporativos
=============================================================================
"""

import json

import streamlit as st
import streamlit.components.v1 as components
from html import escape as html_escape

from backend.database import autenticar_usuario
from backend.notificaciones import (
    contar_no_leidas,
    marcar_todas_leidas,
    obtener_notificaciones,
)
from backend.sesion import (
    COOKIE_PAGINA,
    SESION_TTL_SEG,
    construir_ops_guardar_sesion,
    construir_ops_limpiar_sesion,
    restaurar_sesion_desde_cookie,
)
from ui.componentes.sesion_cookie import aplicar_ops_cookies
from ui.estilos import inject_css


def _auto_cerrar_sidebar_movil(seleccion: str) -> None:
    """Cierra el panel lateral al cambiar de seccion, solo en celular (<=768px).

    Streamlit no permite colapsar el sidebar desde Python. Se compara la
    seleccion actual con la anterior (guardada en el window padre): cuando
    cambia y la pantalla es de celular, se pulsa el boton de colapsar. Corre
    dentro del iframe del componente, despues del rerun, para que el colapso
    se mantenga; en PC no hace nada.
    """
    components.html(
        f"""
<script>
(function() {{
    var win = window.parent, doc = win.document;
    var actual = {json.dumps(str(seleccion))};
    if (win.__navPrev === undefined) {{ win.__navPrev = actual; return; }}
    if (win.__navPrev !== actual) {{
        win.__navPrev = actual;
        if (win.innerWidth <= 768) {{
            var b = doc.querySelector('[data-testid="stSidebarCollapseButton"] button');
            if (b) b.click();
        }}
    }}
}})();
</script>
""",
        height=0,
    )

# =============================================================================
# CONFIGURACION GENERAL DE LA APP
# =============================================================================


def _init_session_state() -> None:
    """Inicialización UNA sola vez por sesión."""
    defaults = {
        "authenticated": False,
        "user": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _inject_global_css() -> None:
    """CSS global en cada rerun (Streamlit reconstruye el DOM)."""
    inject_css()



def _render_topbar() -> None:
    user = st.session_state.user
    nombre_safe = html_escape(str(user['nombre']))
    rol_safe = html_escape(str(user['rol']))
    es_admin = user.get("rol") == "Administrador"

    n_no_leidas = 0
    if es_admin:
        try:
            n_no_leidas = contar_no_leidas()
        except Exception:
            pass

    badge_html = ""
    if es_admin and n_no_leidas > 0:
        badge_html = (
            f'<span class="notif-badge">{n_no_leidas if n_no_leidas <= 99 else "99+"}</span>'
        )

    st.markdown(f"""
        <div class="mobile-appbar"></div>
        <div class="topbar-chip">
            <span class="topbar-dot"></span>{nombre_safe} · {rol_safe}{badge_html}
        </div>
    """, unsafe_allow_html=True)


def _route(seleccion: str) -> None:
    """Routing con imports al top (lazy load opcional)."""
    routes = {
        "Inicio": ("pages.inicio_profesor", "render_inicio_profesor"),
        "Registrar Jugador": ("pages.registro", "render_registro"),
        "Plantillas": ("pages.plantillas", "render_plantillas"),
        "Control de Asistencia": ("pages.asistencia", "render_asistencia"),
        "Mi QR": ("pages.asistencia", "render_mi_qr_page"),
        "Categorias": ("pages.categorias", "render_categorias"),
        "Pagos": ("pages.pagos", "render_pagos"),
        "Administración": ("pages.administracion", "render_administracion"),
        "Portal Apoderado": ("pages.portal_apoderado", "render_portal_apoderado"),
    }
    if seleccion in routes:
        module_path, func_name = routes[seleccion]
        module = __import__(module_path, fromlist=[func_name])
        getattr(module, func_name)()


def _render_notificaciones_sidebar() -> None:
    """Muestra el panel de notificaciones en el sidebar para el administrador."""
    from backend.notificaciones import marcar_leida

    n_no_leidas = 0
    try:
        n_no_leidas = contar_no_leidas()
    except Exception:
        return

    badge = f"  **({n_no_leidas})**" if n_no_leidas else ""
    label = f":material/notifications_active: Notificaciones{badge}" if n_no_leidas else ":material/notifications: Notificaciones"

    with st.expander(label, expanded=False):
        if n_no_leidas > 0:
            if st.button(":material/done_all: Marcar todas leídas", use_container_width=True, key="btn_marcar_todas"):
                marcar_todas_leidas()
                st.rerun()

        notifs = obtener_notificaciones()
        if not notifs:
            st.caption("Sin notificaciones nuevas.")
        else:
            for n in notifs[:15]:
                leida = n.get("leida", False)
                titulo = n.get("titulo", "")
                mensaje = n.get("mensaje", "")
                created = n.get("created_at", "")
                hace = ""
                if created:
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                        hace = _tiempo_relativo(dt)
                    except Exception:
                        pass

                indicador = "🔴 " if not leida else ""
                peso = "600" if not leida else "400"
                st.markdown(
                    f'<div style="padding:5px 0;border-bottom:1px solid #333;{"opacity:0.55;" if leida else ""}">'
                    f'<span style="font-size:12px;font-weight:{peso};">'
                    f'{indicador}{titulo}</span>'
                    f'<br><span style="font-size:11px;color:#999;">{mensaje}</span>'
                    f'<br><span style="font-size:10px;color:#666;">{hace}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                if not leida:
                    if st.button("Leída", key=f"ml_{n['id']}", type="tertiary"):
                        marcar_leida(n["id"])
                        st.rerun()


def _tiempo_relativo(dt) -> str:
    """Convierte un datetime a texto relativo (hace X minutos/horas/días)."""
    from datetime import datetime, timezone
    ahora = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        from datetime import timezone as tz
        dt = dt.replace(tzinfo=tz.utc)
    diff = ahora - dt
    segundos = int(diff.total_seconds())
    if segundos < 60:
        return "hace un momento"
    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return f"hace {horas}h"
    dias = horas // 24
    if dias == 1:
        return "ayer"
    if dias < 30:
        return f"hace {dias} días"
    return dt.strftime("%d/%m/%Y")


def render_sidebar() -> str:
    """Renderiza el menu lateral segun el rol del usuario. Retorna la opcion elegida."""
    from pages.login import _logo_data_uri
    rol = st.session_state.user["rol"]

    with st.sidebar:
        nombre_sidebar = html_escape(str(st.session_state.user['nombre']))
        rol_sidebar = html_escape(str(rol))
        st.markdown(
            f"""
            <div class="sidebar-header">
                <img src="{_logo_data_uri()}" alt="Logo" style="width:72px;height:auto;display:block;margin:0 auto 10px auto;">
                <div class="sidebar-brand">Academia La Serena</div>
                <div class="sidebar-user">{nombre_sidebar}</div>
                <div class="sidebar-role">{rol_sidebar}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ── Panel de notificaciones (solo Administrador) ──
        if rol == "Administrador":
            _render_notificaciones_sidebar()

        opciones_disponibles = st.session_state.user.get("permisos") or []

        # Módulos válidos del sistema
        modulos_validos = ["Inicio", "Registrar Jugador", "Plantillas", "Control de Asistencia", "Mi QR", "Categorias", "Pagos", "Administración", "Portal Apoderado"]

        if rol == "Administrador":
            opciones = ["Registrar Jugador", "Plantillas", "Control de Asistencia", "Categorias", "Pagos", "Administración"]
        elif rol == "Apoderado":
            opciones = ["Portal Apoderado"]
        else:
            opciones = list(opciones_disponibles)
            if not opciones:
                opciones = ["Control de Asistencia"] # Fallback
            if rol == "Profesor":
                if "Inicio" not in opciones:
                    opciones.insert(0, "Inicio")
                if "Mi QR" not in opciones:
                    opciones.append("Mi QR")

        # Filtrar solo opciones válidas
        opciones = [opt for opt in opciones if opt in modulos_validos]
        
        if not opciones:
            st.error("Tu usuario no tiene módulos asignados.")
            return None

        nav_target = st.session_state.pop("_nav_target", None)
        if nav_target and nav_target in opciones:
            st.session_state.current_page = nav_target
            st.session_state["main_nav_radio"] = nav_target

        if "current_page" not in st.session_state or st.session_state.current_page not in opciones:
            st.session_state.current_page = opciones[0]
        if "main_nav_radio" not in st.session_state or st.session_state["main_nav_radio"] not in opciones:
            st.session_state["main_nav_radio"] = st.session_state.current_page

        # Iconos para cada opción (Material Icons nativos)
        iconos_nav = {
            "Inicio": ":material/home:",
            "Registrar Jugador": ":material/person_add:",
            "Plantillas": ":material/table_chart:",
            "Control de Asistencia": ":material/calendar_month:",
            "Mi QR": ":material/qr_code_2:",
            "Categorias": ":material/category:",
            "Pagos": ":material/payments:",
            "Administración": ":material/admin_panel_settings:",
            "Portal Apoderado": ":material/shield_person:"
        }

        seleccion = st.radio(
            "Navegación",
            opciones,
            format_func=lambda x: f"{iconos_nav.get(x, '')}\u00A0\u00A0{x}",
            label_visibility="collapsed",
            # Por defecto st.radio usa width="content": el recuadro del menu
            # encogia al ancho del texto y toda la holgura quedaba a la
            # derecha, dejandolo descentrado en el sidebar (muy visible con
            # el Apoderado, que solo tiene un modulo).
            width="stretch",
            key="main_nav_radio",
        )

        st.session_state.current_page = seleccion

        # En celular, cerrar el panel lateral solo al elegir una seccion (en PC
        # queda abierto). Streamlit no expone una API para colapsar el sidebar,
        # asi que se detecta el cambio de seleccion desde el componente y se
        # pulsa el boton de colapsar. Va dentro del componente (no en un
        # st.markdown con <script>, que Streamlit no ejecuta) y corre despues
        # del rerun, cuando el colapso ya se mantiene.
        _auto_cerrar_sidebar_movil(seleccion)

        st.markdown("<div class='sidebar-spacer'></div>", unsafe_allow_html=True)
        
        # Opciones extra
        st.markdown("<div style='margin-top: auto;'>", unsafe_allow_html=True)
        
        if st.button("Cerrar Sesión", type="secondary", width="stretch"):
            st.session_state.authenticated = False
            st.session_state.user = None
            st.session_state.pop("access_token", None)
            st.session_state.pop("refresh_token", None)
            st.session_state.pop("supabase_client", None)
            st.session_state.pop("_supabase_session_set", None)
            st.session_state.pop("current_page", None)
            st.session_state.pop("main_nav_radio", None)
            st.session_state.pop("_last_cookie_page", None)
            st.session_state.pop("_sync_session_cookie", None)
            st.session_state["_clear_session_cookie"] = True
            st.session_state["_sesion_cerrada_manualmente"] = True
            try:
                from backend.database import get_supabase
                get_supabase().auth.sign_out()
            except Exception:
                pass
            st.rerun()

    return st.session_state.current_page


def main() -> None:
    # PRIMERA instruccion de Streamlit: set_page_config con sidebar EXPANDIDO
    st.set_page_config(
        page_title="Academia La Serena - Sistema de Gestion",
        page_icon="assets/favicon.png",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    _init_session_state()
    _inject_global_css()

    query_params = st.query_params
    # Si la URL trae ?token=..., mostrar siempre la pantalla de invitación del apoderado
    # (incluso si este navegador tenía otra sesión abierta o cookie persistente).
    if "token" in query_params:
        st.markdown(
            """
            <style>
                [data-testid="stSidebar"] { display: none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        from pages.registro_apoderado import render_registro_apoderado
        render_registro_apoderado(str(query_params["token"]))
        return

    # Si la URL trae ?inscripcion=..., mostrar el cuestionario público de pre-inscripción
    if "inscripcion" in query_params:
        st.markdown(
            """
            <style>
                [data-testid="stSidebar"] { display: none !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        from pages.inscripcion_publica import render_inscripcion_publica
        render_inscripcion_publica()
        return

    if not st.session_state.authenticated:
        # Restaurar sesión persistente desde cookie cifrada al refrescar (F5)
        if (
            "rec_code" not in query_params
            and not st.session_state.get("_sesion_cerrada_manualmente", False)
            and not st.session_state.get("_clear_session_cookie", False)
        ):
            _, limpiar_cookie = restaurar_sesion_desde_cookie()
            if limpiar_cookie:
                st.session_state["_clear_session_cookie"] = True
                st.session_state["_sesion_cerrada_manualmente"] = True

    if not st.session_state.authenticated:
        # Ocultar sidebar en la pantalla de login
        st.markdown(
            """
            <style>
                [data-testid="stSidebar"] { display: none !important; }
                div.block-container h1 { margin-top: 0 !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )
        from pages.login import render_login
        render_login()
        if st.session_state.pop("_clear_session_cookie", False):
            nonce = st.session_state.get("_cookie_nonce", 0) + 1
            st.session_state["_cookie_nonce"] = nonce
            aplicar_ops_cookies(construir_ops_limpiar_sesion(), nonce=nonce)
        return

    # Renderizar topbar con info de usuario
    _render_topbar()

    seleccion = render_sidebar()

    # Sincronizar cookie cifrada de sesión y página activa en el navegador
    ops_cookie: list[dict] = []
    if st.session_state.pop("_sync_session_cookie", False):
        ops_cookie = construir_ops_guardar_sesion(pagina=seleccion)
        if seleccion:
            st.session_state["_last_cookie_page"] = seleccion
    elif seleccion and seleccion != st.session_state.get("_last_cookie_page"):
        ops_cookie = [{
            "action": "set",
            "name": COOKIE_PAGINA,
            "value": seleccion,
            "max_age": SESION_TTL_SEG,
        }]
        st.session_state["_last_cookie_page"] = seleccion

    if ops_cookie:
        with st.sidebar:
            nonce = st.session_state.get("_cookie_nonce", 0) + 1
            st.session_state["_cookie_nonce"] = nonce
            aplicar_ops_cookies(ops_cookie, nonce=nonce)

    # Routing a modulos
    _route(seleccion)



if __name__ == "__main__":
    main()