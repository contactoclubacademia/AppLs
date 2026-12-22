"""
=============================================================================
 MODULO: GESTION DE CATEGORIAS
=============================================================================
Modulo: crear, eliminar, reasignar profesor y planificar horario semanal de
las categorias de edad (solo Administrador).
=============================================================================
"""

import datetime
from html import escape as html_escape

import streamlit as st

from backend.database import (
    actualizar_profesor_categoria,
    agregar_horario_categoria,
    crear_categoria,
    desvincular_jugadores_categoria,
    eliminar_categoria,
    eliminar_horario_categoria,
    mover_jugadores_activos_categoria,
    obtener_categorias,
    obtener_horarios_categoria,
    obtener_jugadores,
    obtener_profesores,
)
from backend.utils import verificar_permisos

_DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
_DIAS_CORTO = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]

_SVG_SITEMAP = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="2" width="6" height="5" rx="1"/>'
    '<rect x="2" y="17" width="6" height="5" rx="1"/>'
    '<rect x="9" y="17" width="6" height="5" rx="1"/>'
    '<rect x="16" y="17" width="6" height="5" rx="1"/>'
    '<path d="M12 7v5M5 17v-3h14v3M12 12v5"/></svg>'
)
_SVG_PROFE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/>'
    '<circle cx="12" cy="7" r="4"/></svg>'
)
_SVG_GRUPO = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>'
    '<circle cx="9" cy="7" r="4"/>'
    '<path d="M23 21v-2a4 4 0 0 0-3-3.87"/>'
    '<path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>'
)

_CATEGORIAS_CSS = """
<style>
/* ==================== BANNER INTRODUCTORIO ==================== */
.cat-banner {
    display: flex;
    align-items: center;
    gap: 10px;
    background: #F6ECEE;
    border: 1px solid #CFA1A9;
    border-radius: 10px;
    padding: 12px 16px;
    margin: 4px 0 16px 0;
    color: #2D1216;
    font-size: 14.5px;
    font-weight: 500;
}
.cat-banner svg {
    width: 19px;
    height: 19px;
    color: #7F1D1D;
    flex-shrink: 0;
}

/* ==================== TARJETA CREAR CATEGORIA ==================== */
.st-key-cat_create_card {
    background: #FFFFFF !important;
    border-radius: 14px !important;
    border: 1px solid #E2E4E8 !important;
    box-shadow: 0 3px 12px rgba(0, 0, 0, 0.04) !important;
    padding: 4px 8px !important;
}
.st-key-cat_create_card [data-testid="stForm"] {
    border: none !important;
    padding: 0 !important;
    box-shadow: none !important;
    background: transparent !important;
}
.cat-section-title {
    font-size: 18px;
    font-weight: 700;
    color: #111827;
    margin: 0 0 8px 0;
    display: flex;
    align-items: center;
    gap: 8px;
}

/* ==================== 3 KPI CARDS ADAPTATIVAS ==================== */
.cat-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 14px;
    margin: 14px 0 18px 0;
}
.cat-kpi-card {
    display: flex;
    align-items: center;
    gap: 14px;
    background: #FFFFFF;
    border: 1px solid #E2E4E8;
    border-radius: 14px;
    padding: 14px 18px;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
}
.cat-kpi-icon {
    width: 44px;
    height: 44px;
    border-radius: 10px;
    background: #F3F4F6;
    border: 1px solid #E5E7EB;
    color: #374151;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.cat-kpi-icon svg { width: 21px; height: 21px; }
.cat-kpi-label {
    font-size: 13px;
    color: #4B5563;
    font-weight: 500;
    line-height: 1.25;
}
.cat-kpi-val {
    font-size: 24px;
    font-weight: 800;
    color: #111827;
    line-height: 1.15;
    margin-top: 2px;
}

/* ==================== BUSCADOR ==================== */
.st-key-cat_buscar [data-testid="stTextInputRootElement"] {
    border-radius: 10px !important;
    border: 1.5px solid #D9DCE3 !important;
    background: #FFFFFF !important;
    padding-left: 10px !important;
    align-items: center !important;
}
.st-key-cat_buscar [data-baseweb="base-input"],
.st-key-cat_buscar input {
    border: none !important;
    box-shadow: none !important;
    background: transparent !important;
}
.st-key-cat_buscar input { padding-left: 4px !important; }

/* ==================== TARJETA DE CADA CATEGORIA ==================== */
div[class*="st-key-cat_card_"] {
    background: #FFFFFF !important;
    border-radius: 14px !important;
    border: 1px solid #E2E4E8 !important;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04) !important;
    margin-bottom: 10px !important;
}
.cat-row-info {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px 10px;
    padding: 4px 0 8px 0;
    line-height: 1.4;
}
.cat-row-name {
    font-size: 16px;
    font-weight: 700;
    color: #111827;
}
.cat-row-prof {
    font-size: 13.5px;
    color: #4B5563;
    font-weight: 400;
}
.cat-pill-players {
    display: inline-block;
    background: #EFEFEF;
    color: #374151;
    border: 1px solid #E2E4E8;
    border-radius: 999px;
    padding: 3px 11px;
    font-size: 12px;
    font-weight: 600;
    line-height: 1.4;
}

/* Botón Gestionar / Cerrar y Basurero (override del rojo global) */
div[class*="st-key-cat_toggle_"] button {
    background: #FFFFFF !important;
    color: #1F2937 !important;
    border: 1.5px solid #D1D5DB !important;
    border-radius: 8px !important;
    padding: 6px 12px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
div[class*="st-key-cat_toggle_"] button:hover {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF9FA !important;
    transform: none !important;
}
div[class*="st-key-cat_toggle_"] button p,
div[class*="st-key-cat_toggle_"] button span {
    color: inherit !important;
    font-size: 13px !important;
    white-space: nowrap !important;
}
div[class*="st-key-cat_del_top_"] button {
    background: #FBF1F2 !important;
    color: #991B1B !important;
    border: 1px solid #F0CDD2 !important;
    border-radius: 8px !important;
    padding: 6px 8px !important;
    box-shadow: none !important;
}
div[class*="st-key-cat_del_top_"] button:hover {
    background: #FEE2E2 !important;
    border-color: #DC2626 !important;
    transform: none !important;
}
div[class*="st-key-cat_del_top_"] button span { color: inherit !important; }

/* ==================== INTERIOR EXPANDIDO ==================== */
.cat-inner-sep {
    border: none;
    border-top: 1px solid #ECEEF2;
    margin: 8px 0 12px 0;
}
.cat-subhead {
    font-size: 16px;
    font-weight: 700;
    color: #111827;
    margin: 0 0 2px 0;
}
.cat-subcap {
    font-size: 12.5px;
    color: #6B7280;
    margin: 0 0 10px 0;
}
.cat-prof-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: #F8F9FA;
    border: 1px solid #E5E7EB;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 13px;
    color: #374151;
    margin-bottom: 10px;
}

/* Botón sutil Eliminar categoría dentro del detalle */
div[class*="st-key-cat_del_inner_"] button {
    background: #F3F4F6 !important;
    color: #4B5563 !important;
    border: 1px solid #D1D5DB !important;
    border-radius: 8px !important;
    padding: 7px 14px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
div[class*="st-key-cat_del_inner_"] button:hover {
    background: #FEE2E2 !important;
    color: #991B1B !important;
    border-color: #FCA5A5 !important;
    transform: none !important;
}
div[class*="st-key-cat_del_inner_"] button p,
div[class*="st-key-cat_del_inner_"] button span {
    color: inherit !important;
    font-size: 13px !important;
}

/* ==================== HORARIO SEMANAL ==================== */
.hor-day-hdr {
    text-align: center;
    font-size: 13px;
    font-weight: 700;
    color: #1F2937;
    line-height: 1.2;
}
.hor-day-sub {
    text-align: center;
    font-size: 11px;
    color: #6B7280;
    margin-bottom: 6px;
}
.hor-libre-box {
    background: #EAECEF;
    color: #6B7280;
    border-radius: 10px;
    padding: 16px 4px;
    text-align: center;
    font-size: 12px;
    font-weight: 500;
}
div[class*="st-key-hblk_"] {
    background: #FDF7F8 !important;
    border: 1.5px solid #B86B77 !important;
    border-radius: 10px !important;
    padding: 6px 6px 4px 6px !important;
    margin-bottom: 6px !important;
}
.hor-blk-time {
    text-align: center;
    font-size: 12px;
    font-weight: 700;
    color: #2D1216;
    line-height: 1.3;
    margin-bottom: 2px;
}
div[class*="st-key-del_h_"] button {
    background: transparent !important;
    color: #7F1D1D !important;
    border: none !important;
    padding: 2px 4px !important;
    font-size: 11.5px !important;
    min-height: 24px !important;
    box-shadow: none !important;
}
div[class*="st-key-del_h_"] button:hover {
    background: #FEE2E2 !important;
    border-radius: 6px !important;
    transform: none !important;
}
div[class*="st-key-del_h_"] button p,
div[class*="st-key-del_h_"] button span {
    color: inherit !important;
    font-size: 11.5px !important;
}
div[class*="st-key-pop_add_hor_"] button {
    background: #FFFFFF !important;
    color: #1F2937 !important;
    border: 1.5px solid #D1D5DB !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    box-shadow: none !important;
}
div[class*="st-key-pop_add_hor_"] button:hover {
    border-color: #C8102E !important;
    color: #C8102E !important;
    background: #FFF9FA !important;
}
div[class*="st-key-pop_add_hor_"] button p,
div[class*="st-key-pop_add_hor_"] button span {
    color: inherit !important;
}

/* Grilla adaptable para horario semanal: 7 días en pantallas anchas, auto-ajuste en laptops/tablets */
div[class*="st-key-hor_grid_"] [data-testid="stHorizontalBlock"] {
    display: grid !important;
    grid-template-columns: repeat(auto-fit, minmax(76px, 1fr)) !important;
    gap: 6px !important;
}
div[class*="st-key-hor_grid_"] [data-testid="stColumn"] {
    width: 100% !important;
    min-width: 0 !important;
}

/* ==================== RESPONSIVE (LAPTOP ANGOSTO, TABLET Y MÓVIL) ==================== */
@media (max-width: 1120px) {
    /* En laptops con sidebar abierto, apilar panel de profesor y horario para que no se aplasten */
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-hor_grid_"]) {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 16px !important;
    }
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-hor_grid_"]) > [data-testid="stColumn"] {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
    }
}
@media (max-width: 900px) {
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-cat_toggle_"]) {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 8px !important;
    }
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-cat_toggle_"]) > [data-testid="stColumn"]:nth-child(1) {
        flex: 1 1 100% !important;
        width: 100% !important;
        min-width: 100% !important;
        height: auto !important;
    }
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-cat_toggle_"]) > [data-testid="stColumn"]:nth-child(2) {
        flex: 1 1 calc(100% - 54px) !important;
        min-width: 0 !important;
    }
    div[class*="st-key-cat_card_"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-cat_toggle_"]) > [data-testid="stColumn"]:nth-child(3) {
        flex: 0 0 44px !important;
        width: 44px !important;
        min-width: 44px !important;
    }
}
@media (max-width: 820px) {
    .cat-kpi-card { padding: 10px 12px; gap: 10px; }
    .cat-kpi-icon { width: 36px; height: 36px; }
    .cat-kpi-label { font-size: 11.5px; }
    .cat-kpi-val { font-size: 20px; }
}
@media (max-width: 560px) {
    .cat-kpi-grid {
        grid-template-columns: 1fr;
        gap: 8px;
    }
    div[class*="st-key-hor_grid_"] [data-testid="stHorizontalBlock"] {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    }
}
</style>
"""


def _render_kpi_cards(n_cats: int, n_profs: int, n_jugs: int) -> None:
    """Renderiza las 3 tarjetas métricas de categorías, profesores asignados y jugadores."""
    st.markdown(
        f"""
        <div class="cat-kpi-grid">
            <div class="cat-kpi-card">
                <div class="cat-kpi-icon">{_SVG_SITEMAP}</div>
                <div>
                    <div class="cat-kpi-label">Categorías Activas:</div>
                    <div class="cat-kpi-val">{n_cats}</div>
                </div>
            </div>
            <div class="cat-kpi-card">
                <div class="cat-kpi-icon">{_SVG_PROFE}</div>
                <div>
                    <div class="cat-kpi-label">Profesores Asignados:</div>
                    <div class="cat-kpi-val">{n_profs}</div>
                </div>
            </div>
            <div class="cat-kpi-card">
                <div class="cat-kpi-icon">{_SVG_GRUPO}</div>
                <div>
                    <div class="cat-kpi-label">Jugadores Totales:</div>
                    <div class="cat-kpi-val">{n_jugs}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_crear_categoria(categorias: list, nombres_profesores: list, mapa_profesores: dict) -> None:
    """Tarjeta superior para crear una nueva categoría y asignarle profesor."""
    with st.container(border=True, key="cat_create_card"):
        st.markdown('<p class="cat-section-title">Crear nueva categoría</p>', unsafe_allow_html=True)

        if "msg_crear_exito" in st.session_state:
            st.success(st.session_state.msg_crear_exito, icon=":material/check_circle:")
            del st.session_state.msg_crear_exito

        with st.form("form_crear_cat", clear_on_submit=True):
            cc1, cc2, cc3 = st.columns([1.2, 1.3, 1.0], vertical_alignment="bottom")
            with cc1:
                nombre_nueva = st.text_input("Nombre de la categoría *", placeholder="Ej: Sub-14")
            with cc2:
                prof_sel = st.selectbox(
                    "Seleccionar profesor asignado",
                    nombres_profesores,
                    index=None,
                    placeholder="Selecciona un profesor",
                )
            with cc3:
                crear = st.form_submit_button("Crear Categoría", width="stretch", type="primary")

            if crear:
                nombre_limpio = nombre_nueva.strip()
                if not nombre_limpio:
                    st.error("Ingresa un nombre para la categoría.", icon=":material/error:")
                elif any(c["nombre"].strip().lower() == nombre_limpio.lower() for c in categorias):
                    st.error(f"Ya existe una categoría llamada '{nombre_limpio}'.", icon=":material/error:")
                else:
                    profesor_final = mapa_profesores.get(prof_sel) if prof_sel else None
                    if crear_categoria(nombre_limpio, profesor_final):
                        st.session_state.msg_crear_exito = f"Categoría {nombre_limpio} creada correctamente."
                        obtener_categorias.clear()
                        st.rerun()


def _render_horario_semanal(cat: dict) -> None:
    """Planificador de horario semanal por día dentro de una categoría."""
    cat_id = cat["id"]
    st.markdown('<p class="cat-subhead">Horario Semanal</p>', unsafe_allow_html=True)
    st.markdown('<p class="cat-subcap">Planificador de entrenamientos por día</p>', unsafe_allow_html=True)

    horarios = obtener_horarios_categoria(cat_id)
    with st.container(key=f"hor_grid_{cat_id}"):
        cols_dias = st.columns(7, gap="small")
        for i, col in enumerate(cols_dias):
            dia_num = i + 1
            bloques = [h for h in horarios if h["dia_semana"] == dia_num]
            with col:
                sub = "Libre" if not bloques else f"{len(bloques)} bloque" + ("s" if len(bloques) > 1 else "")
                st.markdown(
                    f'<div class="hor-day-hdr">{_DIAS_CORTO[i]}</div>'
                    f'<div class="hor-day-sub">{sub}</div>',
                    unsafe_allow_html=True,
                )
                if not bloques:
                    st.markdown('<div class="hor-libre-box">Libre</div>', unsafe_allow_html=True)
                else:
                    for h in bloques:
                        hi = str(h["hora_inicio"])[:5]
                        hf = str(h["hora_fin"])[:5]
                        with st.container(key=f"hblk_{h['id']}"):
                            st.markdown(f'<div class="hor-blk-time">{hi}<br>- {hf}</div>', unsafe_allow_html=True)
                            if st.button("", icon=":material/close:", key=f"del_h_{h['id']}", help="Quitar bloque", width="stretch"):
                                if eliminar_horario_categoria(h["id"]):
                                    obtener_horarios_categoria.clear()
                                    st.rerun()

    st.write("")
    with st.popover("Añadir bloque de horario", icon=":material/add:", width="stretch", key=f"pop_add_hor_{cat_id}"):
        with st.form(f"form_add_horario_{cat_id}", clear_on_submit=True):
            st.markdown("**Nuevo horario**")
            dia_sel = st.selectbox("Día", _DIAS_SEMANA)
            c_hi, c_hf = st.columns(2)
            with c_hi:
                hi = st.time_input("Inicio", datetime.time(16, 0))
            with c_hf:
                hf = st.time_input("Fin", datetime.time(18, 0))

            if st.form_submit_button("Agregar bloque", type="primary", width="stretch"):
                dia_idx = _DIAS_SEMANA.index(dia_sel) + 1
                if hi >= hf:
                    st.error("La hora de inicio debe ser menor a la de fin.")
                elif agregar_horario_categoria(cat_id, dia_idx, hi.strftime("%H:%M:%S"), hf.strftime("%H:%M:%S")):
                    obtener_horarios_categoria.clear()
                    st.rerun()


def _render_confirmacion_eliminar(cat: dict, n_jugadores: int) -> None:
    """Confirmación segura de eliminación, advirtiendo si hay jugadores vinculados."""
    cat_id = cat["id"]

    # Con jugadores ACTIVOS no se puede eliminar: quedarían sin categoría y
    # fuera de toda lista de asistencia. Hay que moverlos o darlos de baja.
    if n_jugadores > 0:
        st.error(
            f"Mueve o da de baja a sus {n_jugadores} jugadores antes de eliminarla.",
            icon=":material/block:",
        )
        otras = [c for c in obtener_categorias() if c["id"] != cat_id]
        if otras:
            st.caption("Atajo: pasa a todos sus jugadores activos a otra categoría.")
            c_dest, c_mover = st.columns([2, 1], vertical_alignment="bottom")
            with c_dest:
                destino = st.selectbox(
                    "Mover jugadores a",
                    otras,
                    format_func=lambda c: c["nombre"],
                    key=f"mover_dest_{cat_id}",
                )
            with c_mover:
                if st.button("Mover jugadores", key=f"btn_mover_{cat_id}", width="stretch", type="primary"):
                    movidos = mover_jugadores_activos_categoria(cat_id, destino["id"])
                    if movidos >= 0:
                        st.session_state.msg_lista_exito = (
                            f"{movidos} jugador(es) movidos de {cat['nombre']} a {destino['nombre']}. "
                            "Ya puedes eliminar la categoría."
                        )
                        obtener_categorias.clear()
                        st.rerun()
        else:
            st.caption("No hay otra categoría a la cual moverlos: crea una primero o da de baja a los jugadores desde Plantillas.")
        if st.button("Cerrar", key=f"cancel_eliminar_{cat_id}", width="stretch"):
            st.session_state[f"confirmar_eliminar_{cat_id}"] = False
            st.rerun()
        return

    aviso = f"¿Confirmas eliminar la categoría **{cat['nombre']}**?"
    aviso += (
        "\n\nSe borrarán sus **horarios**. El **historial de asistencia** se conserva "
        "y quedará registrado como *Sin Categoría*."
    )

    st.warning(aviso, icon=":material/warning:")
    cc1, cc2 = st.columns(2)
    with cc1:
        if st.button("Sí, eliminar", key=f"confirm_eliminar_{cat_id}", width="stretch", type="primary"):
            if n_jugadores > 0:
                desvincular_jugadores_categoria(cat_id)
            if eliminar_categoria(cat_id):
                extra = f" y {n_jugadores} jugador(es) desvinculados" if n_jugadores > 0 else ""
                st.session_state.msg_lista_exito = f"Categoría {cat['nombre']} eliminada{extra}."
                if st.session_state.get("cat_abierta_id") == cat_id:
                    st.session_state["cat_abierta_id"] = None
                obtener_categorias.clear()
                obtener_jugadores.clear()
                obtener_horarios_categoria.clear()
            st.session_state[f"confirmar_eliminar_{cat_id}"] = False
            st.rerun()
    with cc2:
        if st.button("Cancelar", key=f"cancel_eliminar_{cat_id}", width="stretch"):
            st.session_state[f"confirmar_eliminar_{cat_id}"] = False
            st.rerun()


def _render_tarjeta_categoria(
    cat: dict,
    n_jugadores: int,
    nombres_profesores: list,
    mapa_profesores: dict,
) -> None:
    """Tarjeta de categoría: resumen compacto arriba y gestión de profesor + horario al expandir."""
    cat_id = cat["id"]
    prof_actual = cat.get("profesor_nombre") or "Sin profesor asignado"
    if prof_actual == "Sin Profesor":
        prof_actual = "Sin profesor asignado"

    abierta = st.session_state.get("cat_abierta_id") == cat_id
    confirmando = st.session_state.get(f"confirmar_eliminar_{cat_id}", False)
    etiqueta_jug = "1 jugador" if n_jugadores == 1 else f"{n_jugadores} jugadores"

    with st.container(border=True, key=f"cat_card_{cat_id}"):
        col_info, col_btn, col_del = st.columns([3.8, 1.45, 0.65], vertical_alignment="center")
        with col_info:
            st.markdown(
                f"""
                <div class="cat-row-info">
                    <span class="cat-row-name">{html_escape(cat['nombre'])}</span>
                    <span class="cat-row-prof">· {html_escape(prof_actual)}</span>
                    <span class="cat-pill-players">{html_escape(etiqueta_jug)}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with col_btn:
            lbl = "Cerrar" if abierta else "Gestionar"
            ico = ":material/expand_less:" if abierta else ":material/expand_more:"
            if st.button(lbl, icon=ico, key=f"cat_toggle_{cat_id}", width="stretch"):
                st.session_state["cat_abierta_id"] = None if abierta else cat_id
                st.rerun()
        with col_del:
            if st.button("", icon=":material/delete_outline:", key=f"cat_del_top_{cat_id}", help="Eliminar categoría", width="stretch"):
                st.session_state[f"confirmar_eliminar_{cat_id}"] = not confirmando
                st.rerun()

        if confirmando:
            _render_confirmacion_eliminar(cat, n_jugadores)

        if abierta:
            st.markdown('<hr class="cat-inner-sep">', unsafe_allow_html=True)
            col_prof, col_hor = st.columns([1.25, 2.1], gap="medium")

            with col_prof:
                st.markdown('<p class="cat-subhead">Gestión de Profesor</p>', unsafe_allow_html=True)
                st.markdown(
                    f'<div class="cat-prof-badge"><b>Actual:</b>&nbsp;{html_escape(prof_actual)}</div>',
                    unsafe_allow_html=True,
                )

                opciones_prof = ["Sin profesor asignado"] + nombres_profesores
                idx_def = opciones_prof.index(prof_actual) if prof_actual in opciones_prof else 0
                c_sel, c_save = st.columns([1.55, 1.0], vertical_alignment="bottom")
                with c_sel:
                    nuevo_prof = st.selectbox(
                        "Profesor asignado",
                        opciones_prof,
                        index=idx_def,
                        label_visibility="collapsed",
                        key=f"sel_prof_{cat_id}",
                    )
                with c_save:
                    if st.button("Guardar", type="primary", key=f"save_prof_{cat_id}", width="stretch"):
                        prof_id = None if nuevo_prof == "Sin profesor asignado" else mapa_profesores.get(nuevo_prof)
                        if actualizar_profesor_categoria(cat_id, prof_id):
                            st.session_state.msg_lista_exito = f"Profesor actualizado para {cat['nombre']}."
                            obtener_categorias.clear()
                            st.rerun()
                        else:
                            st.error("No se pudo actualizar el profesor.", icon=":material/error:")

                st.write("")
                if st.button(
                    "Eliminar categoría",
                    icon=":material/delete_outline:",
                    key=f"cat_del_inner_{cat_id}",
                ):
                    st.session_state[f"confirmar_eliminar_{cat_id}"] = True
                    st.rerun()

            with col_hor:
                _render_horario_semanal(cat)


def render_categorias() -> None:
    """Modulo: crear, eliminar y asignar profesor a las categorias (solo Administrador)."""
    if not verificar_permisos("Categorias"):
        return

    st.markdown(_CATEGORIAS_CSS, unsafe_allow_html=True)
    st.title(":material/category: Categorías de Edad")

    st.markdown(
        """
        <div class="cat-banner">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                 stroke-linecap="round" stroke-linejoin="round">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                <polyline points="14 2 14 8 20 8"/>
                <line x1="16" y1="13" x2="8" y2="13"/>
                <line x1="16" y1="17" x2="8" y2="17"/>
            </svg>
            <span>Gestiona categorías de edad: crea, elimina o asigna profesor. Nada es fijo.</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    profesores = obtener_profesores()
    nombres_profesores = [p["nombre"] for p in profesores]
    mapa_profesores = {p["nombre"]: p["id"] for p in profesores}

    categorias = obtener_categorias()
    jugadores = obtener_jugadores()

    _render_crear_categoria(categorias, nombres_profesores, mapa_profesores)

    # Conteos una sola vez sin consultas por cada categoría
    jugadores_por_cat: dict[str, int] = {}
    total_jugadores_activos = 0
    for j in jugadores:
        if j.get("estado", "Activo") == "Activo":
            total_jugadores_activos += 1
            cid = j.get("categoria_id")
            if cid:
                jugadores_por_cat[cid] = jugadores_por_cat.get(cid, 0) + 1

    profs_asignados = len({c.get("profesor_id") for c in categorias if c.get("profesor_id")})
    _render_kpi_cards(len(categorias), profs_asignados, total_jugadores_activos)

    h_left, h_right = st.columns([2.4, 1.4], vertical_alignment="center")
    with h_left:
        st.subheader(":material/list: Categorías actuales")
    with h_right:
        busqueda = st.text_input(
            "Buscar categoría",
            placeholder="Buscar categoría o profesor...",
            icon=":material/search:",
            label_visibility="collapsed",
            key="cat_buscar",
        )

    if "msg_lista_exito" in st.session_state:
        st.success(st.session_state.msg_lista_exito, icon=":material/check_circle:")
        del st.session_state.msg_lista_exito
    if "msg_lista_error" in st.session_state:
        st.error(st.session_state.msg_lista_error, icon=":material/error:")
        del st.session_state.msg_lista_error

    if not categorias:
        st.info("Aún no hay categorías creadas. Usa el formulario de arriba para crear la primera.")
        return

    termino = (busqueda or "").strip().lower()
    if termino:
        filtradas = [
            c for c in categorias
            if termino in c["nombre"].lower()
            or termino in (c.get("profesor_nombre") or "").lower()
        ]
    else:
        filtradas = categorias

    if not filtradas:
        st.info("No hay categorías que coincidan con tu búsqueda.")
        return

    for cat in filtradas:
        _render_tarjeta_categoria(
            cat,
            jugadores_por_cat.get(cat["id"], 0),
            nombres_profesores,
            mapa_profesores,
        )


if __name__ == "__main__":
    if "authenticated" not in st.session_state or not st.session_state.authenticated:
        st.switch_page("app.py")
    else:
        render_categorias()
