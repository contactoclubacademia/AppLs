"""
=============================================================================
 MÓDULO: PORTAL DEL APODERADO
=============================================================================
Vista personal del apoderado: estado de pagos, subida de comprobantes con
OCR (Tesseract), historial de asistencia y datos de la categoría.

Rol requerido: Apoderado
=============================================================================
"""

import io
from datetime import date, datetime
from html import escape as html_escape

import base64

import streamlit as st

from backend.database import (
    obtener_jugadores_de_apoderado,
    obtener_pagos_apoderado,
    obtener_comprobantes_apoderado,
    obtener_asistencia_jugador_apoderado,
    guardar_comprobante_pendiente,
    obtener_horarios_categoria
)
from backend.cobros import (CONCEPTO_MATRICULA, CONCEPTO_MENSUALIDAD,
                            anio_de_periodo,
                            obtener_cargos_jugador, obtener_entregas_uniforme,
                            periodo_de, periodo_matricula)
from backend.utils import MESES, clp, fecha_hora_chile, hoy_chile


_DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

# =============================================================================
# CSS DEL PORTAL
# =============================================================================
# El portal es la vista que los apoderados abren casi siempre desde el
# celular, así que los dos bloques densos (los 12 meses del año y el horario
# semanal de 7 días) se arman como rejillas HTML propias en vez de st.columns.
# Motivo: bajo 640px Streamlit fuerza min-width:100% en cada columna, de modo
# que un st.columns(4) con 12 meses se convertía en 12 filas a pantalla
# completa, y el st.columns(7) del horario en otras 7. Con rejilla propia
# controlamos cuántas celdas entran por fila en cada tamaño de pantalla.
_PORTAL_CSS = """
<style>
/* ==================== ESTADO DE PAGOS: REJILLA DE MESES ==================== */
.pa-mes-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(132px, 1fr));
    gap: 10px;
    margin-top: 6px;
}
.pa-mes {
    border-radius: 12px;
    padding: 10px 12px;
    border: 1px solid #E5E7EB;
    background: #F9FAFB;
    min-width: 0;
}
.pa-mes-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}
.pa-mes-nombre {
    font-size: 13.5px;
    font-weight: 700;
    color: #111827;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.pa-mes-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    flex-shrink: 0;
    background: #9CA3AF;
}
.pa-mes-estado {
    font-size: 12px;
    font-weight: 600;
    margin-top: 5px;
    line-height: 1.3;
}
.pa-mes-monto {
    font-size: 11.5px;
    color: #4B5563;
    margin-top: 2px;
}

/* Un color por estado, para reconocerlo de un vistazo sin leer */
.pa-mes--pagado    { background: #E7F6EC; border-color: #9ADFA9; }
.pa-mes--pagado    .pa-mes-estado { color: #166534; }
.pa-mes--pagado    .pa-mes-dot    { background: #16A34A; }

.pa-mes--abono     { background: #FEF6E7; border-color: #FBD38D; }
.pa-mes--abono     .pa-mes-estado { color: #92400E; }
.pa-mes--abono     .pa-mes-dot    { background: #D97706; }

.pa-mes--revision  { background: #EAF2FD; border-color: #A8C7F0; }
.pa-mes--revision  .pa-mes-estado { color: #1E40AF; }
.pa-mes--revision  .pa-mes-dot    { background: #2563EB; }

.pa-mes--rechazado { background: #FDECEC; border-color: #F6B6B6; }
.pa-mes--rechazado .pa-mes-estado { color: #991B1B; }
.pa-mes--rechazado .pa-mes-dot    { background: #DC2626; }

.pa-mes--impago    { background: #FFF5F6; border-color: #F3C3C9; }
.pa-mes--impago    .pa-mes-estado { color: #9F1239; }
.pa-mes--impago    .pa-mes-dot    { background: #E11D48; }

.pa-mes--futuro    { background: #F4F5F7; border-color: #E2E4E8; }
.pa-mes--futuro    .pa-mes-estado { color: #6B7280; }
.pa-mes--futuro    .pa-mes-dot    { background: #CBD5E1; }

/* ==================== HORARIO SEMANAL ==================== */
.pa-sem-desktop { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; }
.pa-sem-mobile  { display: none; }

.pa-sem-dia {
    background: #FFFFFF;
    border: 1px solid #E2E4E8;
    border-radius: 11px;
    padding: 8px 6px;
    text-align: center;
    min-width: 0;
}
.pa-sem-dia--activo { border-color: #C8102E; background: #FFF9FA; }
.pa-sem-nombre {
    font-size: 12px;
    font-weight: 700;
    color: #111827;
    margin-bottom: 6px;
}
.pa-sem-slot {
    font-size: 12px;
    font-weight: 600;
    color: #6E1423;
    background: #F6E7EA;
    border-radius: 7px;
    padding: 4px 2px;
    margin-bottom: 4px;
    line-height: 1.35;
}
.pa-sem-libre { font-size: 11px; color: #9CA3AF; }

/* Versión celular: una fila por día con entrenamiento. Los días libres no
   se listan, así el apoderado ve sólo lo que le sirve. */
.pa-sem-row {
    display: flex;
    align-items: center;
    gap: 10px;
    background: #FFFFFF;
    border: 1px solid #E2E4E8;
    border-left: 4px solid #C8102E;
    border-radius: 11px;
    padding: 10px 12px;
    margin-bottom: 7px;
}
.pa-sem-row-dia {
    font-size: 13.5px;
    font-weight: 700;
    color: #111827;
    min-width: 82px;
}
.pa-sem-row-horas {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}
.pa-sem-chip {
    font-size: 12.5px;
    font-weight: 600;
    color: #6E1423;
    background: #F6E7EA;
    border-radius: 999px;
    padding: 4px 10px;
    white-space: nowrap;
}

/* ==================== SUBIDA DE COMPROBANTE ==================== */
/* Zona de arrastre generosa en escritorio (la foto se arrastra desde el
   explorador); en celular manda el bloque responsive de abajo. */
[data-testid="stFileUploaderDropzone"] {
    padding: 3.5rem 1rem !important;
    min-height: 200px !important;
}
[data-testid="stFileUploaderDropzone"] button {
    transform: scale(1.3);
    margin-right: 15px;
}

/* ==================== TELÉFONO ==================== */
@media (max-width: 640px) {
    .pa-mes-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 8px;
    }
    .pa-mes { padding: 9px 10px; border-radius: 11px; }
    .pa-mes-nombre { font-size: 13px; }
    .pa-mes-estado { font-size: 11.5px; }

    .pa-sem-desktop { display: none; }
    .pa-sem-mobile  { display: block; }

    /* En celular, el dropzone gigante con el botón escalado 1.3 dejaba el
       texto cortado y el botón fuera de la tarjeta. */
    [data-testid="stFileUploaderDropzone"] {
        padding: 14px 12px !important;
        min-height: 0 !important;
    }
    [data-testid="stFileUploaderDropzone"] button {
        transform: none !important;
        margin-right: 0 !important;
    }
}
</style>
"""


# ---------------------------------------------------------------------------
# HELPER: OCR con Tesseract
# ---------------------------------------------------------------------------

def _extraer_datos_ocr(imagen_bytes: bytes) -> dict:
    """Intenta extraer texto del comprobante usando pytesseract.
    Retorna un dict con monto, banco, fecha y num_operacion detectados (pueden ser '').
    """
    datos = {"monto": "", "banco": "", "fecha": "", "num_operacion": ""}
    try:
        import pytesseract
        from PIL import Image
        import re
        import os
        import sys

        # Si estamos en Windows, configurar la ruta de tesseract (Streamlit Cloud usa Linux)
        if sys.platform.startswith('win'):
            tesseract_path = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
            if os.path.exists(tesseract_path):
                pytesseract.pytesseract.tesseract_cmd = tesseract_path

        img = Image.open(io.BytesIO(imagen_bytes))
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        os.environ["TESSDATA_PREFIX"] = os.path.join(base_dir, "assets")
        tessdata_dir_config = f'--tessdata-dir "{os.path.join(os.getcwd(), "assets")}"'
        texto = pytesseract.image_to_string(img, lang="spa", config=tessdata_dir_config)

        # Buscar monto (ej: $25.000, Monto: 25000)
        # Prioridad 1: Buscar explícitamente con signo $
        monto_match = re.search(r"\$\s*([\d]{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)", texto)
        
        if not monto_match:
            # Prioridad 2: Buscar con la palabra Monto o Total saltando caracteres basura (ej si $ se lee como S)
            monto_match = re.search(r"(?:monto|total|pagado)[^\d]*([\d]{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})?)", texto, re.IGNORECASE)
            
        if not monto_match:
            # Prioridad 3: Buscar número con formato de miles (ej: 25.000) asegurándose de capturar el número completo y que NO sea RUT
            monto_match = re.search(r"(?<![.,\d])([1-9]\d{0,2}(?:[.,]\d{3})+)(?![.,\d])(?!-[0-9Kk])", texto)
        
        if monto_match:
            monto_str = monto_match.group(1).replace(".", "").replace(",", "")
            datos["monto"] = monto_str

        # Buscar banco conocido
        bancos = ["BancoEstado", "Banco Estado", "Santander", "BCI", "Chile",
                  "Scotiabank", "BICE", "Itaú", "Itau", "Falabella", "Ripley",
                  "Security", "Consorcio", "Internacional", "Coopeuch", "Mercado Pago",
                  "Mach", "Tenpo"]
        for banco in bancos:
            if banco.lower() in texto.lower():
                datos["banco"] = banco
                break

        # Buscar fecha (ej: 15/09/2026, 15-09-2026, 2026-09-15)
        fecha_match = re.search(
            r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|\d{4}[/\-]\d{2}[/\-]\d{2})", texto
        )
        if fecha_match:
            datos["fecha"] = fecha_match.group(1)

        # Buscar número de operación (varias etiquetas posibles)
        op_match = re.search(
            r"(?:(?:N[°ºo]?\s*)?(?:operaci[oó]n|transacci[oó]n|folio|comprobante)[:\s]+)(\d{4,})",
            texto, re.IGNORECASE
        )
        if op_match:
            datos["num_operacion"] = op_match.group(1)
        else:
            # Fallback: primer número largo en el texto
            num_match = re.search(r"\b(\d{8,})\b", texto)
            if num_match:
                datos["num_operacion"] = num_match.group(1)

    except ImportError:
        pass  # pytesseract no instalado — devuelve dict vacío
    except Exception:
        pass

    return datos


# ---------------------------------------------------------------------------
# HELPERS VISUALES
# ---------------------------------------------------------------------------


def _mes_nombre(mes_num: int) -> str:
    if 1 <= mes_num <= 12:
        return MESES[mes_num - 1]
    return str(mes_num)


# ---------------------------------------------------------------------------
# RENDER PRINCIPAL
# ---------------------------------------------------------------------------

def render_portal_apoderado() -> None:
    """Portal personal del apoderado."""

    user = st.session_state.user
    if user.get("rol") != "Apoderado":
        st.error("Acceso restringido. Este módulo es solo para apoderados.")
        return

    apoderado_id = user.get("apoderado_id")
    if not apoderado_id:
        st.error("Tu cuenta no está vinculada a un perfil de apoderado. Contacta al administrador.")
        return

    # Mensajes de éxito/error de operaciones anteriores.
    # Contenedor SIEMPRE presente: si el mensaje se dibujara solo a veces, las
    # pestañas de abajo cambiarían de posición entre recargas y, como tienen key,
    # el navegador dejaba copias viejas apiladas (pestañas duplicadas).
    with st.container():
        if "msg_portal_ok" in st.session_state:
            _msg_ok = st.session_state.pop("msg_portal_ok")
            st.success(_msg_ok, icon=":material/check_circle:")
            # El formulario está abajo: el aviso flotante se ve sin hacer scroll
            st.toast(_msg_ok, icon=":material/check_circle:")
        if "msg_portal_err" in st.session_state:
            st.error(st.session_state.pop("msg_portal_err"), icon=":material/error:")

    st.markdown(_PORTAL_CSS, unsafe_allow_html=True)
    st.title(":material/shield_person: Portal del Apoderado")
    st.caption(f"Bienvenido/a, **{user['nombre']}**")

    # Cargar jugadores
    jugadores = obtener_jugadores_de_apoderado(apoderado_id)
    if not jugadores:
        st.info("No tienes jugadores activos registrados. Contacta al administrador.", icon=":material/info:")
        return

    # Selector de hijo si tiene más de uno
    if len(jugadores) > 1:
        jugador_sel = st.selectbox(
            "Seleccionar hijo/a",
            jugadores,
            format_func=lambda j: f"{j['nombre']} — {j['categoria_nombre']}",
            key="portal_jugador_sel"
        )
    else:
        jugador_sel = jugadores[0]

    tab_pagos, tab_asistencia, tab_categoria = st.tabs([
        ":material/payments: Mis Pagos",
        ":material/calendar_month: Asistencia",
        ":material/sports_soccer: Mi Categoría",
    ], key="tabs_portal", on_change="rerun")

    # =========================================================================
    # TAB 1: MIS PAGOS
    # =========================================================================
    with tab_pagos:
        _render_tab_pagos(apoderado_id, jugador_sel)

    # =========================================================================
    # TAB 2: ASISTENCIA
    # =========================================================================
    with tab_asistencia:
        _render_tab_asistencia(jugador_sel)

    # =========================================================================
    # TAB 3: CATEGORÍA
    # =========================================================================
    with tab_categoria:
        _render_tab_categoria(jugador_sel)

    # =========================================================================
    # DERECHOS ARCOP / LEGAL (LEY 19.628)
    # =========================================================================
    st.markdown("---")
    st.caption("**Protección de Datos Personales (Ley 19.628)**")
    st.caption("Tienes derecho a acceder, rectificar, cancelar u oponerte al tratamiento de tus datos y los de tu pupilo/a. Para solicitar la **eliminación permanente** (Derecho al Olvido) de nuestros registros, por favor contacta a la administración de la academia.")


# ---------------------------------------------------------------------------
# TAB 1: PAGOS
# ---------------------------------------------------------------------------

def _render_tab_pagos(apoderado_id: str, jugador: dict) -> None:
    st.subheader(f":material/payments: Pagos de {jugador['nombre']}")

    # Cargar pagos aprobados y comprobantes enviados
    pagos_ok    = obtener_pagos_apoderado(apoderado_id)
    comprobantes = obtener_comprobantes_apoderado(apoderado_id)

    # Filtrar los del jugador seleccionado
    pagos_jug = [p for p in pagos_ok if p["jugador_id"] == jugador["id"]]
    comp_jug  = [c for c in comprobantes if c["jugador_id"] == jugador["id"]]

    # Vista del año actual
    anio_actual = hoy_chile().year
    mes_actual  = hoy_chile().month

    # Solo los comprobantes de mensualidad marcan un mes: el de matrícula no es de ningún mes
    comp_mens = [c for c in comp_jug if c.get("concepto_id", CONCEPTO_MENSUALIDAD) == CONCEPTO_MENSUALIDAD]
    pendiente_set = {(_mes_nombre(c["mes"]), c["anio"]) for c in comp_mens if c["estado"] == "pendiente"}
    rechazado_map = {(_mes_nombre(c["mes"]), c["anio"]): c for c in comp_mens if c["estado"] == "rechazado"}

    # Los cargos del jugador traen su propio monto congelado y su estado ya
    # calculado por la base. Antes aqui habia un 30000 escrito a mano que podia
    # contradecir lo que veia el administrador.
    cargos = obtener_cargos_jugador(jugador["id"])
    cargos_por_periodo = {c["fk_tiempo_periodo"]: c for c in cargos
                          if c["concepto_id"] == CONCEPTO_MENSUALIDAD}
    # La matrícula es un cobro único por jugador
    # (solo la del periodo "No aplica": si quedara un cargo de matrícula con
    # otro periodo, p. ej. de la antigua matrícula por temporada, no se toma)
    cargo_matricula = next((c for c in cargos if c["concepto_id"] == CONCEPTO_MATRICULA
                            and c["fk_tiempo_periodo"] == periodo_matricula()), None)

    # ---------- Matricula y uniforme ----------
    _render_matricula_uniforme(jugador, cargo_matricula)

    # ---------- Deuda de periodos anteriores ----------
    # Saldos pendientes de mensualidades de años previos: el cuadro del año
    # actual no los muestra y quedarían invisibles para la familia. La matrícula
    # se muestra aparte, en su propia tarjeta.
    deuda_previa = sorted(
        (c for c in cargos
         if c["concepto_id"] == CONCEPTO_MENSUALIDAD
         and float(c.get("saldo") or 0) > 0 and anio_de_periodo(c["fk_tiempo_periodo"]) < anio_actual),
        key=lambda c: c["fk_tiempo_periodo"],
    )
    if deuda_previa:
        total_previo = sum(float(c["saldo"]) for c in deuda_previa)
        with st.container(border=True):
            st.markdown("#### Deuda de periodos anteriores")
            st.error(
                f"Tienes **${clp(total_previo)}** pendientes de años anteriores. "
                "Para regularizarlos, sube el comprobante más abajo o contacta a la administración.",
                icon=":material/error:",
            )
            for c in deuda_previa:
                per = c["fk_tiempo_periodo"]
                etiqueta_prev = f"{_mes_nombre(int(str(per)[4:6]))} {anio_de_periodo(per)}"
                st.markdown(
                    f"- **{etiqueta_prev}** — saldo ${clp(float(c['saldo']))} "
                    f"(de ${clp(float(c['monto']))})"
                )

    with st.container(border=True):
        st.markdown("#### Estado de pagos — año actual")
        celdas = []
        for idx, mes_name in enumerate(MESES):
            key = (mes_name, anio_actual)

            # El estado lo decide el cargo de ese mes, con su monto congelado.
            # Si la academia no emitio cargo para ese mes, no hay nada que deber.
            cargo_mes = cargos_por_periodo.get(periodo_de(anio_actual, idx + 1))
            monto_txt = ""
            if cargo_mes is not None and cargo_mes["estado"] == "pagado":
                clase, estado = "pagado", "Pagado"
            elif cargo_mes is not None and cargo_mes["estado"] == "parcial":
                clase, estado = "abono", "Abono"
                monto_txt = f"${clp(float(cargo_mes['pagado']))} de ${clp(float(cargo_mes['monto']))}"
            elif key in pendiente_set:
                clase, estado = "revision", "En revisión"
            elif key in rechazado_map:
                clase, estado = "rechazado", "Rechazado"
            elif cargo_mes is not None:
                clase, estado = "impago", "Sin pagar"
                monto_txt = f"${clp(float(cargo_mes['monto']))}"
            elif idx + 1 <= mes_actual:
                clase, estado = "futuro", "Sin cobro"
            else:
                clase, estado = "futuro", "Pendiente"

            monto_html = f'<div class="pa-mes-monto">{monto_txt}</div>' if monto_txt else ""
            celdas.append(
                f'<div class="pa-mes pa-mes--{clase}">'
                f'<div class="pa-mes-top">'
                f'<span class="pa-mes-nombre">{html_escape(mes_name)}</span>'
                f'<span class="pa-mes-dot"></span>'
                f"</div>"
                f'<div class="pa-mes-estado">{estado}</div>'
                f"{monto_html}"
                f"</div>"
            )
        st.markdown(
            f'<div class="pa-mes-grid">{"".join(celdas)}</div>',
            unsafe_allow_html=True,
        )

    # Mostrar motivo de rechazo si hay alguno este mes
    mes_actual_nombre = MESES[mes_actual - 1]
    if (mes_actual_nombre, anio_actual) in rechazado_map:
        comp_rech = rechazado_map[(mes_actual_nombre, anio_actual)]
        st.warning(
            f"Tu comprobante de **{mes_actual_nombre}** fue rechazado. "
            f"Motivo: _{comp_rech.get('motivo_rechazo', 'Sin especificar')}_\n\n"
            "Puedes subir uno nuevo abajo.",
            icon=":material/warning:"
        )

    st.markdown("---")

    # ---------- Formulario de subida de comprobante ----------
    _render_form_comprobante(apoderado_id, jugador, cargo_matricula=cargo_matricula)

    # ---------- Comprobantes enviados e historial de pagos ----------
    def _anio_pago(p):
        return p.get("anio", 0)

    def _etiqueta_pago(p):
        if p.get("concepto_id") == CONCEPTO_MATRICULA:
            return "Matrícula"
        return f"{p['mes_nombre']} {p['anio']}"

    # Filtro por año: evita listas larguisimas y deja cada mes claro. Dentro de
    # un año los comprobantes/pagos ya son pocos, asi que no hace falta paginar.
    anio_sel_hist = None
    if comp_jug or pagos_jug:
        anios_hist = sorted(
            {c["anio"] for c in comp_jug if c.get("anio")}
            | {_anio_pago(p) for p in pagos_jug if _anio_pago(p)},
            reverse=True,
        )
        if len(anios_hist) > 1:
            anio_sel_hist = st.selectbox(
                "Ver pagos y comprobantes del año",
                anios_hist,
                index=0,
                key="portal_hist_anio",
            )
        elif anios_hist:
            anio_sel_hist = anios_hist[0]

    # ---------- Comprobantes enviados ----------
    if comp_jug:
        comp_ver = [c for c in comp_jug
                    if anio_sel_hist is None or c.get("anio") == anio_sel_hist]
        st.markdown(f"#### Comprobantes enviados ({len(comp_ver)})")
        if not comp_ver:
            st.caption("No hay comprobantes para el año seleccionado.")
        for c in comp_ver:
            etiqueta = ("Matrícula" if c.get("concepto_id") == CONCEPTO_MATRICULA
                        else f"{_mes_nombre(c['mes'])} {c['anio']}")
            monto_comp_txt = f"${clp(c['monto_extraido'])}" if c.get("monto_extraido") else "$?"
            with st.expander(
                f"{etiqueta} — "
                f"{monto_comp_txt} — "
                f"{c.get('estado', '').capitalize()}",
                expanded=False
            ):
                col1, col2 = st.columns(2)
                col1.markdown(f"**Estado:** {c['estado'].capitalize()}")
                col1.markdown(f"**Banco:** {c.get('banco_extraido') or '—'}")
                col1.markdown(f"**N° operación:** {c.get('num_operacion') or '—'}")
                col2.markdown(f"**Fecha comprobante:** {c.get('fecha_extraido') or '—'}")
                col2.markdown(f"**Enviado el:** {fecha_hora_chile(c.get('creado_en'))}")
                if c.get("motivo_rechazo"):
                    st.error(f"Motivo de rechazo: {c['motivo_rechazo']}")
                if c.get("imagen_url"):
                    col_img, _ = st.columns([1, 2])
                    with col_img:
                        st.image(c["imagen_url"], caption="Comprobante", width=250)

    # ---------- Historial de pagos aprobados ----------
    if pagos_jug:
        pagos_ver = [p for p in pagos_jug
                     if anio_sel_hist is None or _anio_pago(p) == anio_sel_hist]
        st.markdown(f"#### Historial de pagos aprobados ({len(pagos_ver)})")
        if not pagos_ver:
            st.caption("No hay pagos para el año seleccionado.")
        for p in pagos_ver:
            st.markdown(
                f":material/check_circle: **{_etiqueta_pago(p)}** — "
                f"${clp(p['monto'])} — {p['metodo_pago'] or 'Sin método'} — "
                f"Pagado el {p['fecha_pago']}"
            )


def _render_matricula_uniforme(jugador: dict, cargo_matricula) -> None:
    """Tarjeta con el estado de la matrícula (pago único) y del uniforme.

    El derecho al uniforme no se guarda en ninguna parte: se deriva de tener
    la matrícula saldada, así no puede contradecir a lo que ve la academia.
    """
    entregas = obtener_entregas_uniforme()
    entregado_el = entregas.get(jugador["id"])

    with st.container(border=True):
        st.markdown("#### Matrícula y uniforme")
        c1, c2 = st.columns(2)

        with c1:
            if cargo_matricula is None:
                st.markdown("**Matrícula**")
                st.caption("Aún no se registra la matrícula de este alumno. Consulta con la academia.")
            elif cargo_matricula["estado"] == "pagado":
                if cargo_matricula.get("saldado_fuera_sistema"):
                    st.success("**Matrícula pagada** (antes de usar el sistema)",
                               icon=":material/check_circle:")
                else:
                    st.success(
                        f"**Matrícula pagada** — ${clp(float(cargo_matricula['monto']))}",
                        icon=":material/check_circle:",
                    )
            elif cargo_matricula["estado"] == "parcial":
                st.warning(
                    f"**Matrícula con abono** — ${clp(float(cargo_matricula['pagado']))} "
                    f"de ${clp(float(cargo_matricula['monto']))}. "
                    f"Falta ${clp(float(cargo_matricula['saldo']))}.",
                    icon=":material/payments:",
                )
            else:
                st.error(
                    f"**Matrícula pendiente** — ${clp(float(cargo_matricula['monto']))}",
                    icon=":material/error:",
                )

        with c2:
            if entregado_el:
                st.success(f"**Uniforme entregado** el {entregado_el}",
                           icon=":material/checkroom:")
            elif cargo_matricula is not None and cargo_matricula["estado"] == "pagado":
                st.info(
                    "**Tienes derecho al uniforme.** Puedes retirarlo en la academia.",
                    icon=":material/redeem:",
                )
            else:
                st.caption(
                    "El uniforme se entrega una vez pagada la matrícula completa."
                )


def _render_form_comprobante(apoderado_id: str, jugador: dict, cargo_matricula=None) -> None:
    """Formulario para subir un comprobante con OCR."""
    with st.container(border=True):
        st.subheader(":material/upload_file: Subir comprobante de pago")

        anio_actual = hoy_chile().year
        mes_actual  = hoy_chile().month

        # Hacemos el uploader principal al inicio y que ocupe todo el ancho
        st.markdown("#### Paso 1: Sube la foto del comprobante")
        st.write("Sube una foto clara del comprobante. El sistema intentará leer los datos automáticamente.")
        
        # El tipo y el tamaño se validan aquí (no en el widget) para dar el
        # mensaje en español: los del widget salen en inglés. La versión en la
        # key vacía el cargador después de un envío exitoso.
        _ver_up = st.session_state.get("comp_uploader_ver", 0)
        archivo = st.file_uploader(
            "Foto del comprobante (JPG, PNG, WEBP) *",
            type=["jpg", "jpeg", "png", "webp", "pdf", "heic", "heif"],
            key=f"comp_archivo_{_ver_up}",
            max_upload_size=25,
            label_visibility="collapsed"
        )
        if archivo:
            _ext = archivo.name.rsplit(".", 1)[-1].lower() if "." in archivo.name else ""
            if _ext not in ("jpg", "jpeg", "png", "webp"):
                st.error(
                    "Solo se aceptan fotos o capturas de pantalla (JPG, PNG o WEBP). "
                    "Si tienes el comprobante en PDF o en formato HEIC del iPhone, "
                    "toma una captura de pantalla y súbela.",
                    icon=":material/error:",
                )
                return
            if archivo.size > 5 * 1024 * 1024:
                st.error(
                    f"La imagen pesa {archivo.size / 1024 / 1024:.1f} MB y el máximo es 5 MB. "
                    "Sube una captura de pantalla o una foto con menor resolución.",
                    icon=":material/error:",
                )
                return

        if not archivo:
            # Limpiar el estado si no hay archivo
            if "last_archivo_id" in st.session_state:
                st.session_state.pop("last_archivo_id", None)
                st.session_state.pop("ocr_exitoso", None)
                st.session_state.pop("comp_monto", None)
                st.session_state.pop("comp_banco", None)
                st.session_state.pop("comp_fecha", None)
                st.session_state.pop("comp_num_op", None)
                st.rerun()
            
            # La imagen es obligatoria: sin ella el administrador no puede verificar el pago
            st.caption(
                "La foto del comprobante es obligatoria. Si tienes problemas para subirla, "
                "contacta a la administración."
            )
            return

        st.markdown("---")
        st.markdown("#### Paso 2: Revisa y completa los datos")

        if archivo:
            img_bytes = archivo.getvalue()  # read() queda vacio tras un rerun
            
            # Mostrar la imagen más pequeña centrada en una columna
            col_img, _ = st.columns([1, 2])
            with col_img:
                # Incrustada en la pagina: st.image la sirve desde /media, que con
                # la version actual de Starlette responde error 500 en imagenes
                _mime = "jpeg" if _ext in ("jpg", "jpeg") else _ext
                _b64 = base64.b64encode(img_bytes).decode()
                st.markdown(
                    f'<img src="data:image/{_mime};base64,{_b64}" width="250" alt="Comprobante">',
                    unsafe_allow_html=True,
                )
                st.caption("Vista previa del comprobante")

            if st.session_state.get("last_archivo_id") != archivo.file_id:
                with st.spinner("Leyendo datos del comprobante..."):
                    datos_ocr = _extraer_datos_ocr(img_bytes)
                
                st.session_state["comp_monto"] = datos_ocr.get("monto", "")
                st.session_state["comp_banco"] = datos_ocr.get("banco", "")
                st.session_state["comp_fecha"] = datos_ocr.get("fecha", "")
                st.session_state["comp_num_op"] = datos_ocr.get("num_operacion", "")
                st.session_state["ocr_exitoso"] = any([datos_ocr.get("monto"), datos_ocr.get("banco"), datos_ocr.get("fecha")])
                st.session_state["last_archivo_id"] = archivo.file_id
                st.rerun()
                
            if st.session_state.get("ocr_exitoso"):
                st.success("Datos extraídos automáticamente. Revisa y corrige si es necesario.", icon=":material/auto_fix_high:")
            else:
                st.info("No se pudieron extraer datos automáticamente. Completa los campos manualmente.", icon=":material/info:")

        mat_ya_pagada = bool(cargo_matricula is not None and cargo_matricula.get("estado") == "pagado")
        if mat_ya_pagada:
            concepto_comp = CONCEPTO_MENSUALIDAD
            st.caption("La matrícula de este alumno ya está pagada; este comprobante corresponde a una mensualidad.")
        else:
            concepto_comp = st.radio(
                "¿Qué estás pagando? *",
                [CONCEPTO_MENSUALIDAD, CONCEPTO_MATRICULA],
                format_func=lambda c: "Mensualidad" if c == CONCEPTO_MENSUALIDAD else "Matrícula",
                horizontal=True,
                key="comp_concepto",
            )

        if concepto_comp == CONCEPTO_MATRICULA:
            # La matricula es un pago unico y no corresponde a ningun mes. Se
            # guarda el periodo actual solo porque la tabla lo exige; quien
            # distingue el cobro es el concepto.
            if cargo_matricula is not None and float(cargo_matricula.get("saldo") or 0) > 0:
                st.info(
                    f"La matrícula es un pago único. Saldo pendiente actual: **${clp(float(cargo_matricula['saldo']))}**.",
                    icon=":material/payments:",
                )
            else:
                st.caption("La matrícula es un pago único, no corresponde a un mes.")
            mes_sel = MESES[mes_actual - 1]
            anio_sel = anio_actual
        else:
            c1, c2 = st.columns(2)
            with c1:
                mes_sel = st.selectbox(
                    "Mes a pagar *",
                    MESES,
                    index=mes_actual - 1,
                    key="comp_mes"
                )
            with c2:
                anio_sel = st.number_input(
                    "Año *",
                    min_value=2020,
                    max_value=anio_actual + 1,
                    value=anio_actual,
                    key="comp_anio"
                )

        st.markdown("##### Detalles del pago")
        c3, c4 = st.columns(2)
        with c3:
            monto_inp = st.text_input("Monto ($) *", key="comp_monto", placeholder="Ej: 25000")
            banco_inp = st.text_input("Banco / Plataforma", key="comp_banco", placeholder="Ej: BancoEstado, Mercado Pago...")
        with c4:
            fecha_inp = st.text_input("Fecha del comprobante", key="comp_fecha", placeholder="Ej: 15/09/2026")
            num_op_inp = st.text_input("N° Operación / Folio", key="comp_num_op", placeholder="Ej: 00012345678")

        btn_enviar = st.button(
            ":material/send: Enviar comprobante al administrador",
            type="primary",
            width="stretch",
            key="btn_enviar_comp"
        )

        if btn_enviar:
            if not archivo:
                st.error("Debes subir la foto del comprobante.", icon=":material/error:")
            elif not monto_inp.strip():
                st.error("Ingresa el monto del comprobante.", icon=":material/error:")
            else:
                mes_num = MESES.index(mes_sel) + 1

                try:
                    monto_num = float(monto_inp.strip().replace(".", "").replace(",", "."))
                except ValueError:
                    monto_num = None

                # Parsear fecha si es posible
                fecha_dt = None
                if fecha_inp.strip():
                    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
                        try:
                            fecha_dt = datetime.strptime(fecha_inp.strip(), fmt).date().isoformat()
                            break
                        except ValueError:
                            continue

                # Subir imagen
                # Usamos getvalue() en lugar de read() por si ya se leyó
                from backend.database import subir_comprobante_imagen
                img_url, img_path = subir_comprobante_imagen(archivo.getvalue(), archivo.name, apoderado_id)

                if not img_path:
                    # Sin imagen guardada el administrador no puede verificar el pago
                    st.error(
                        "No se pudo subir la foto del comprobante. Intenta nuevamente.",
                        icon=":material/error:",
                    )
                    return

                datos = {
                    "apoderado_id":  apoderado_id,
                    "jugador_id":    jugador["id"],
                    "mes":           mes_num,
                    "anio":          int(anio_sel),
                    "concepto_id":   concepto_comp,
                    "monto_extraido": monto_num,
                    "banco_extraido": banco_inp.strip() or None,
                    "fecha_extraido": fecha_dt,
                    "num_operacion":  num_op_inp.strip() or None,
                    "imagen_url":    img_url,
                    "imagen_path":   img_path,
                    "estado":        "pendiente",
                }

                if guardar_comprobante_pendiente(datos):
                    obtener_comprobantes_apoderado.clear()
                    from backend.notificaciones import notificar_comprobante_pendiente
                    apo_nombre = st.session_state.get("user", {}).get("nombre", "Apoderado")
                    _etq_comp = (
                        "Matrícula" if concepto_comp == CONCEPTO_MATRICULA
                        else f"{mes_sel} {int(anio_sel)}"
                    )
                    notificar_comprobante_pendiente(apo_nombre, jugador.get("nombre", ""), _etq_comp)
                    st.session_state["msg_portal_ok"] = (
                        f"Comprobante de {_etq_comp} enviado correctamente. "
                        "El administrador lo revisará pronto."
                    )
                    st.session_state.pop("comp_monto", None)
                    st.session_state.pop("comp_banco", None)
                    st.session_state.pop("comp_fecha", None)
                    st.session_state.pop("comp_num_op", None)
                    st.session_state.pop("last_archivo_id", None)
                    st.session_state.pop("ocr_exitoso", None)
                    st.session_state["comp_uploader_ver"] = _ver_up + 1
                    st.rerun()
                else:
                    st.error(
                        "No se pudo enviar el comprobante. "
                        "Es posible que ya hayas enviado uno para este mes.",
                        icon=":material/error:"
                    )


# ---------------------------------------------------------------------------
# TAB 2: ASISTENCIA
# ---------------------------------------------------------------------------

def _render_tab_asistencia(jugador: dict) -> None:
    st.subheader(f":material/calendar_month: Asistencia de {jugador['nombre']}")

    asistencias = obtener_asistencia_jugador_apoderado(jugador["id"])
    if not asistencias:
        st.info("No hay registros de asistencia aún.", icon=":material/info:")
        return

    total     = len(asistencias)
    presentes = sum(1 for a in asistencias if a["estado"] == "Presente")
    pct       = (presentes / total * 100) if total else 0

    # Métricas de resumen
    c1, c2, c3 = st.columns(3)
    c1.metric("Total clases", total)
    c2.metric("Presentes", presentes)
    c3.metric("Asistencia", f"{pct:.0f}%")

    st.progress(pct / 100)

    # Tabla de asistencias
    import pandas as pd
    df = pd.DataFrame(asistencias)
    df["estado_icon"] = df["estado"].map(
        {"Presente": "Presente", "Ausente": "Ausente", "Justificado": "Justificado"}
    ).fillna(df["estado"])
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce").dt.strftime("%d/%m/%Y").fillna(df["fecha"])
    if "observacion" not in df.columns:
        df["observacion"] = ""
    df = df.rename(columns={"fecha": "Fecha", "estado_icon": "Estado", "observacion": "Observación"})
    st.dataframe(
        df[["Fecha", "Estado", "Observación"]], hide_index=True, width="stretch",
        column_config={"Observación": st.column_config.TextColumn(width="large")},
    )


# ---------------------------------------------------------------------------
# TAB 3: CATEGORÍA
# ---------------------------------------------------------------------------

def _render_horario_semanal(horarios: list) -> None:
    """Pinta el horario semanal en dos versiones y deja que el CSS elija.

    En escritorio, rejilla de 7 columnas (vista de semana completa).
    En celular, una fila por día con entrenamiento: siete columnas apiladas
    obligaban a recorrer toda la pantalla para encontrar los dos o tres días
    que de verdad importan.
    """
    # Agrupar los bloques por día (1 = lunes ... 7 = domingo) como pares
    # (inicio, fin) ya escapados, porque cada vista los junta distinto.
    por_dia: dict[int, list[tuple[str, str]]] = {}
    for h in horarios:
        try:
            dia = int(h["dia_semana"])
        except (TypeError, ValueError, KeyError):
            continue
        if not 1 <= dia <= 7:
            continue
        inicio = html_escape(str(h["hora_inicio"])[:5])
        fin = html_escape(str(h["hora_fin"])[:5])
        por_dia.setdefault(dia, []).append((inicio, fin))

    # ---- Escritorio: semana completa, incluidos los días libres ----
    celdas = []
    for i, nombre in enumerate(_DIAS_SEMANA, start=1):
        tramos = por_dia.get(i, [])
        clase = "pa-sem-dia pa-sem-dia--activo" if tramos else "pa-sem-dia"
        if tramos:
            cuerpo = "".join(
                f'<div class="pa-sem-slot">{ini}<br>{fin}</div>' for ini, fin in tramos
            )
        else:
            cuerpo = '<div class="pa-sem-libre">Libre</div>'
        celdas.append(
            f'<div class="{clase}">'
            f'<div class="pa-sem-nombre">{html_escape(nombre[:3])}</div>'
            f"{cuerpo}"
            f"</div>"
        )
    desktop = f'<div class="pa-sem-desktop">{"".join(celdas)}</div>'

    # ---- Celular: sólo los días con entrenamiento ----
    filas = []
    for i, nombre in enumerate(_DIAS_SEMANA, start=1):
        tramos = por_dia.get(i, [])
        if not tramos:
            continue
        chips = "".join(
            f'<span class="pa-sem-chip">{ini} - {fin}</span>' for ini, fin in tramos
        )
        filas.append(
            f'<div class="pa-sem-row">'
            f'<div class="pa-sem-row-dia">{html_escape(nombre)}</div>'
            f'<div class="pa-sem-row-horas">{chips}</div>'
            f"</div>"
        )
    mobile = f'<div class="pa-sem-mobile">{"".join(filas)}</div>'

    st.markdown(desktop + mobile, unsafe_allow_html=True)


def _render_tab_categoria(jugador: dict) -> None:
    st.subheader(f":material/sports_soccer: {jugador['categoria_nombre']}")

    with st.container(border=True):
        col1, col2 = st.columns(2)
        col1.markdown(f"**Jugador:** {jugador['nombre']}")
        col1.markdown(f"**Categoría:** {jugador['categoria_nombre']}")
        col2.markdown(f"**Entrenador/a:** {jugador['profesor_nombre']}")
        if jugador.get("fecha_nacimiento"):
            col2.markdown(f"**Fecha nacimiento:** {jugador['fecha_nacimiento']}")

    st.markdown("#### Horario Semanal")
    horarios = obtener_horarios_categoria(jugador["categoria_id"])
    if horarios:
        _render_horario_semanal(horarios)
    else:
        st.info("Esta categoría no tiene un horario configurado aún.")

    st.write("")
    st.info(
        "Para consultas sobre horarios o actividades, contacta al administrador.",
        icon=":material/info:"
    )


if __name__ == "__main__":
    import streamlit as st
    st.switch_page("../app.py")
