"""
=============================================================================
 MODULO: ADMINISTRACION
=============================================================================
Dashboard de resumen y gestión de usuarios (profesores) y sus permisos.
Solo accesible por Administradores.
=============================================================================
"""


from html import escape as html_escape
from urllib.parse import urlsplit, urlunsplit

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from backend.database import (
    actualizar_cuenta,
    actualizar_usuario,
    cambiar_estado_cuenta,
    construir_link_invitacion,
    construir_link_wsp,
    crear_usuario,
    destruir_datos_apoderado,
    destruir_datos_jugador,
    eliminar_usuario,
    generar_token_registro,
    guardar_config_smtp_db,
    guardar_plantilla_wsp_db,
    obtener_apoderados_con_estado,
    obtener_categorias,
    obtener_jugadores,
    obtener_pagos,
    obtener_plantilla_wsp_db,
    obtener_pagos_fecha_futura,
    obtener_usuarios,
    purgar_comprobantes_antiguos,
    restablecer_clave_cuenta,
)
from backend.email_utils import enviar_correo, obtener_config_smtp, probar_conexion
from backend.plantilla_excel import exportar_excel_corporativo
from backend.recuperacion import validar_nueva_contrasena
from backend.utils import (
    fecha_hora_chile,
    MODULOS_PROFESOR_CONFIGURABLES,
    MODULOS_SOLO_ADMIN,
    celular_chileno,
    correo_valido,
    formatear_celular_chileno,
    normalizar_rut_simple,
    validar_celular_chileno,
    validar_nombre_completo,
    validar_rut,
)
from backend.inscripciones import (
    aprobar_solicitud_inscripcion,
    contar_solicitudes_pendientes,
    guardar_config_inscripcion,
    inscripciones_habilitadas,
    listar_solicitudes_inscripcion,
    obtener_config_inscripcion,
    rechazar_solicitud_inscripcion,
)
from ui.componentes.copiar_texto import boton_copiar_link

_PLANTILLA_WSP_DEFAULT = (
    "Hola {nombre_apoderado}, te invitamos al *Portal Academia La Serena*.\n\n"
    "Desde aquí podrás ver los pagos y asistencia de *{nombre_jugador}*.\n\n"
    "Accede aquí:\n{link_registro}\n\n"
    "Este enlace vence en 7 días. ¡Te esperamos!"
)


def _resolver_app_url() -> str:
    """Resuelve la URL base de la aplicación: secrets APP_URL > st.context.url > localhost."""
    try:
        sec_url = str(st.secrets.get("APP_URL", "")).strip()
        if sec_url:
            return sec_url.rstrip("/")
    except Exception:
        pass
    try:
        ctx_url = getattr(st.context, "url", None)
        if ctx_url:
            p = urlsplit(str(ctx_url))
            if p.scheme in ("http", "https") and p.netloc:
                return urlunsplit((p.scheme, p.netloc, p.path.rstrip("/"), "", "")).rstrip("/")
    except Exception:
        pass
    return "http://localhost:8501"


def _formatear_nombres_jugadores(nombres: list[str]) -> str:
    limpios = [n.strip() for n in (nombres or []) if n and n.strip()]
    if not limpios:
        return "tu hijo/a"
    if len(limpios) == 1:
        return limpios[0]
    return ", ".join(limpios[:-1]) + f" y {limpios[-1]}"


_SOLICITUDES_POR_PAGINA_PEND = 5
_SOLICITUDES_POR_PAGINA_HIST = 10


def _ir_pagina_solicitudes(nueva_pag: int) -> None:
    """Actualiza la página activa en la bandeja de solicitudes de inscripción."""
    st.session_state["sol_insc_pag"] = nueva_pag


def _render_solicitudes_inscripcion(categorias: list[dict]) -> None:
    """Bandeja de pre-inscripciones públicas: link compartible, interruptor y aprobación."""
    app_url = _resolver_app_url()
    link_publico = f"{app_url.rstrip('/')}/?inscripcion=1"

    # 1. Tarjeta superior: enlace público compartible + activar/pausar
    with st.container(border=True):
        st.markdown("#### :material/assignment_ind: Formulario Público de Inscripción")
        st.caption(
            "Comparte este enlace para que nuevos apoderados registren sus datos y los de sus hijos. "
            "Nada entra a la base oficial hasta que tú lo apruebes abajo."
        )
        boton_copiar_link(link_publico, etiqueta="Copiar link público", key="copy_link_inscripcion_pub")

        if "_cfg_insc_cache" not in st.session_state:
            st.session_state["_cfg_insc_cache"] = obtener_config_inscripcion()
        cfg_insc = st.session_state["_cfg_insc_cache"]

        c_tog, c_btn_cfg = st.columns([2.2, 1.0], vertical_alignment="bottom")
        with c_tog:
            abiertas_val = st.toggle(
                "Inscripciones públicas abiertas",
                value=bool(cfg_insc.get("abiertas", True)),
                key="tog_insc_abiertas",
            )
        mensaje_pausa_val = cfg_insc.get("mensaje_pausa", "")
        if not abiertas_val:
            mensaje_pausa_val = st.text_input(
                "Mensaje mostrado mientras están pausadas",
                value=mensaje_pausa_val,
                key="txt_insc_pausa",
            )
        with c_btn_cfg:
            if st.button("Guardar estado", type="secondary", width="stretch", key="btn_save_cfg_insc"):
                err_cfg = guardar_config_inscripcion(abiertas_val, mensaje_pausa_val)
                if err_cfg:
                    st.error(f"No se pudo guardar la configuración: {err_cfg}")
                else:
                    st.session_state["_cfg_insc_cache"] = {
                        "abiertas": abiertas_val,
                        "mensaje_pausa": mensaje_pausa_val,
                    }
                    st.success("Estado de inscripciones actualizado.")

    # 2. Verificar que la tabla exista en Supabase
    if not inscripciones_habilitadas():
        st.warning(
            "Todavía falta crear la tabla `solicitudes_inscripcion` en tu Supabase. "
            "Ejecuta el archivo `supabase/migrations/20261208_solicitudes_inscripcion.sql` en tu **SQL Editor** y luego pulsa Reintentar.",
            icon=":material/database:",
        )
        if st.button("Ya ejecuté el SQL · Reintentar", type="primary", key="btn_retry_insc_tabla"):
            inscripciones_habilitadas.clear()
            st.rerun()
        return

    # Mostrar resultado de la última aprobación (con botón Copiar link + WhatsApp)
    ult_aprob = st.session_state.get("ultima_solicitud_aprobada")
    if ult_aprob:
        with st.container(border=True):
            st.success(ult_aprob["mensaje"], icon=":material/check_circle:")
            if ult_aprob.get("ya_tenia_cuenta"):
                st.info(
                    f"**{ult_aprob['nombre_apoderado']}** ya tenía cuenta activa en el Portal Apoderado; "
                    "los nuevos alumnos ya quedaron vinculados a su acceso.",
                    icon=":material/info:",
                )
            else:
                if ult_aprob.get("correo_enviado"):
                    st.info(
                        f"Correo de activación enviado automáticamente a **{ult_aprob.get('correo_apoderado', '')}**.",
                        icon=":material/mark_email_read:",
                    )
                elif ult_aprob.get("error_correo"):
                    st.warning(
                        f"Inscripción aprobada, pero no se pudo enviar el correo automático ({ult_aprob['error_correo']}). "
                        "Copia o envía el enlace por WhatsApp abajo.",
                        icon=":material/warning:",
                    )
                if ult_aprob.get("link_invitacion"):
                    boton_copiar_link(
                        ult_aprob["link_invitacion"],
                        etiqueta="Copiar link de activación",
                        key=f"copy_aprob_{ult_aprob.get('apoderado_id', 'x')}",
                    )
                if ult_aprob.get("url_wsp"):
                    wsp_safe = html_escape(ult_aprob["url_wsp"], quote=True)
                    st.markdown(
                        f'<a href="{wsp_safe}" target="_blank" rel="noopener noreferrer" '
                        'style="display:block;text-align:center;background:#16A34A;color:#FFFFFF;'
                        'padding:10px 14px;border-radius:10px;text-decoration:none;font-weight:700;'
                        'font-size:13.5px;margin-top:8px;">'
                        'Abrir WhatsApp con enlace de activación</a>',
                        unsafe_allow_html=True,
                    )
            if st.button("Ocultar aviso", type="tertiary", key="btn_hide_ult_aprob"):
                st.session_state.pop("ultima_solicitud_aprobada", None)
                st.rerun()

    # 3. Bandeja de solicitudes
    c_f1, c_f2 = st.columns([2, 1], vertical_alignment="bottom")
    with c_f1:
        estado_filtro = st.selectbox(
            "Filtrar solicitudes por estado",
            ["Pendiente", "Aprobada", "Rechazada", "Todas"],
            index=0,
            key="filtro_sol_insc_estado",
        )
    with c_f2:
        if st.button("Actualizar lista", icon=":material/refresh:", type="secondary", width="stretch", key="btn_ref_sol_insc"):
            st.rerun()

    solicitudes = listar_solicitudes_inscripcion(estado=estado_filtro)
    if not solicitudes:
        st.info(f"No hay solicitudes en estado **{estado_filtro}**.")
        return

    # Paginación para evitar listas interminables hacia abajo
    por_pagina = _SOLICITUDES_POR_PAGINA_PEND if estado_filtro == "Pendiente" else _SOLICITUDES_POR_PAGINA_HIST
    if st.session_state.get("sol_insc_pag_ctx") != estado_filtro:
        st.session_state["sol_insc_pag_ctx"] = estado_filtro
        st.session_state["sol_insc_pag"] = 1

    total_sol = len(solicitudes)
    total_pags = max(1, (total_sol + por_pagina - 1) // por_pagina)
    pag_actual = int(st.session_state.get("sol_insc_pag", 1))
    pag_actual = max(1, min(pag_actual, total_pags))
    st.session_state["sol_insc_pag"] = pag_actual

    idx_ini = (pag_actual - 1) * por_pagina
    idx_fin = min(idx_ini + por_pagina, total_sol)
    solicitudes_pag = solicitudes[idx_ini:idx_fin]

    if estado_filtro == "Pendiente":
        if not categorias:
            st.warning("Debes crear al menos una categoría en el módulo **Categorías** antes de aprobar alumnos.")

        cat_ids = [c["id"] for c in categorias]
        cat_label = {
            c["id"]: f"{c.get('nombre', 'Sin nombre')} ({c.get('profesor_nombre', 'Sin profesor')})"
            for c in categorias
        }

        for pos, sol in enumerate(solicitudes_pag):
            sid = sol["id"]
            jugs = sol.get("jugadores") or []
            fecha_crea = fecha_hora_chile(sol.get("creado_en"))
            titulo = f"{sol.get('apoderado_nombre', 'Apoderado')} ({sol.get('apoderado_rut', '')}) · {len(jugs)} alumno(s) · {fecha_crea}"

            with st.expander(titulo, expanded=(pos == 0)):
                st.markdown("**Datos del Apoderado** *(editables antes de confirmar)*")
                ca1, ca2 = st.columns(2)
                with ca1:
                    ed_rut = st.text_input("RUT Apoderado", value=sol.get("apoderado_rut", ""), key=f"sol_rut_{sid}")
                    ed_correo = st.text_input("Correo", value=sol.get("apoderado_correo", ""), key=f"sol_mail_{sid}")
                    ed_emerg = st.text_input("Teléfono Emergencia", value=sol.get("telefono_emergencia", ""), key=f"sol_emg_{sid}")
                with ca2:
                    ed_nom = st.text_input("Nombre Apoderado", value=sol.get("apoderado_nombre", ""), key=f"sol_nom_{sid}")
                    ed_tel = st.text_input("Teléfono / WhatsApp", value=sol.get("apoderado_telefono", ""), key=f"sol_tel_{sid}")

                if sol.get("comentarios"):
                    st.info(f"**Comentarios del apoderado:** {sol['comentarios']}", icon=":material/comment:")

                st.markdown("**Alumnos a inscribir y asignación de categoría**")
                jugs_editados: list[dict] = []
                for idx, j in enumerate(jugs):
                    cj1, cj2, cj3, cj4 = st.columns([1.1, 1.5, 1.0, 1.6])
                    with cj1:
                        jr = st.text_input("RUT", value=j.get("rut", ""), key=f"sol_jr_{sid}_{idx}")
                    with cj2:
                        jn = st.text_input("Nombre Alumno", value=j.get("nombre", ""), key=f"sol_jn_{sid}_{idx}")
                    with cj3:
                        jf = st.text_input("Nacimiento", value=str(j.get("fecha_nacimiento", "")), key=f"sol_jf_{sid}_{idx}")
                    with cj4:
                        cat_sel = st.selectbox(
                            "Categoría *",
                            options=cat_ids,
                            format_func=lambda cid: cat_label.get(cid, cid),
                            key=f"sol_jc_{sid}_{idx}",
                            disabled=not cat_ids,
                        ) if cat_ids else None
                    jugs_editados.append({
                        "rut": jr,
                        "nombre": jn,
                        "fecha_nacimiento": jf,
                        "categoria_id": cat_sel,
                    })

                enviar_mail_auto = st.checkbox(
                    "Enviar automáticamente el correo de bienvenida con enlace de activación (SMTP)",
                    value=True,
                    key=f"sol_smtp_{sid}",
                )

                act1, act2 = st.columns([1.4, 1.6], vertical_alignment="bottom")
                with act1:
                    if st.button(
                        "Aprobar e inscribir",
                        icon=":material/check_circle:",
                        type="primary",
                        width="stretch",
                        disabled=not cat_ids,
                        key=f"btn_aprobar_sol_{sid}",
                    ):
                        with st.spinner("Registrando apoderado, alumnos y enlace de acceso..."):
                            res_ap = aprobar_solicitud_inscripcion(
                                solicitud_id=sid,
                                datos_apoderado={
                                    "rut": ed_rut,
                                    "nombre": ed_nom,
                                    "correo": ed_correo,
                                    "telefono": ed_tel,
                                    "telefono_emergencia": ed_emerg,
                                },
                                jugadores_con_categoria=jugs_editados,
                                app_url=app_url,
                                enviar_correo_auto=enviar_mail_auto,
                            )
                        if res_ap["ok"]:
                            st.session_state["ultima_solicitud_aprobada"] = res_ap
                            st.rerun()
                        else:
                            st.error(res_ap["mensaje"])

                with act2:
                    c_mot, c_rej = st.columns([1.6, 1.0], vertical_alignment="bottom")
                    with c_mot:
                        motivo_rej = st.text_input(
                            "Motivo rechazo (opcional)",
                            placeholder="Ej: Datos duplicados o sin cupo",
                            label_visibility="collapsed",
                            key=f"sol_mot_{sid}",
                        )
                    with c_rej:
                        if st.button(
                            "Rechazar",
                            icon=":material/cancel:",
                            type="secondary",
                            width="stretch",
                            key=f"btn_rechazar_sol_{sid}",
                        ):
                            res_rj = rechazar_solicitud_inscripcion(sid, motivo=motivo_rej)
                            if res_rj["ok"]:
                                st.session_state.msg_admin = "Solicitud rechazada."
                                st.rerun()
                            else:
                                st.error(res_rj["mensaje"])
    else:
        filas = []
        for sol in solicitudes_pag:
            jugs_noms = ", ".join(j.get("nombre", "") for j in (sol.get("jugadores") or []))
            filas.append({
                "Fecha": fecha_hora_chile(sol.get("creado_en")),
                "Estado": sol.get("estado", ""),
                "Apoderado": sol.get("apoderado_nombre", ""),
                "RUT": sol.get("apoderado_rut", ""),
                "Correo": sol.get("apoderado_correo", ""),
                "Alumnos": jugs_noms,
                "Motivo / Notas": sol.get("motivo_rechazo") or sol.get("comentarios") or "",
            })
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")

    # Barra de paginación inferior (compacta y responsive en una fila)
    st.markdown(
        """
        <style>
        .st-key-sol_insc_pag_bar {
            margin-top: 10px;
            padding-top: 10px;
            border-top: 1px solid #ECEEF2;
        }
        .st-key-sol_insc_pag_bar [data-testid="stHorizontalBlock"] {
            display: flex !important;
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            gap: 8px !important;
        }
        .st-key-sol_insc_pag_bar [data-testid="stColumn"]:nth-child(1),
        .st-key-sol_insc_pag_bar [data-testid="stColumn"]:nth-child(3) {
            flex: 1 1 0 !important;
            min-width: 0 !important;
        }
        .st-key-sol_insc_pag_bar [data-testid="stColumn"]:nth-child(2) {
            flex: 1.5 1 0 !important;
            min-width: 0 !important;
        }
        .sol-pag-info {
            text-align: center;
            line-height: 1.25;
        }
        .sol-pag-info strong {
            display: block;
            font-size: 13px;
            color: #111827;
        }
        .sol-pag-info span {
            display: block;
            font-size: 11.5px;
            color: #6B7280;
            margin-top: 2px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container(key="sol_insc_pag_bar"):
        p_prev, p_info, p_next = st.columns([1, 1.5, 1], vertical_alignment="center")
        with p_prev:
            st.button(
                "Anterior",
                icon=":material/chevron_left:",
                type="secondary",
                width="stretch",
                disabled=pag_actual <= 1,
                key="btn_sol_pag_prev",
                on_click=_ir_pagina_solicitudes,
                args=(pag_actual - 1,),
            )
        with p_info:
            st.markdown(
                f'<div class="sol-pag-info">'
                f'<strong>Página {pag_actual} de {total_pags}</strong>'
                f'<span>Mostrando {idx_ini + 1}–{idx_fin} de {total_sol}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        with p_next:
            st.button(
                "Siguiente",
                icon=":material/chevron_right:",
                icon_position="right",
                type="secondary",
                width="stretch",
                disabled=pag_actual >= total_pags,
                key="btn_sol_pag_next",
                on_click=_ir_pagina_solicitudes,
                args=(pag_actual + 1,),
            )


def _render_editar_cuenta(usuarios: list[dict]) -> None:
    """Edición de cuentas existentes: datos, rol, clave y activar/desactivar.

    Permite arreglar sin programador cuentas antiguas (p. ej. administradores
    sin nombre/teléfono) y reemplazar el "eliminar" por un simple bloqueo.
    """
    st.markdown("---")
    st.subheader(":material/manage_accounts: Editar cuenta")
    if not usuarios:
        st.info("No hay cuentas para editar.")
        return

    mi_id = st.session_state.user.get("id")

    # Las etiquetas y el orden de las opciones NO pueden cambiar mientras hay una
    # cuenta elegida: si cambian (p. ej. aparece "(desactivada)" o se edita el
    # nombre), Streamlit trata el selector como uno nuevo, lo vacía y el clic
    # siguiente (Reactivar, Restablecer contraseña) se pierde. Se congelan en
    # session_state y solo se refrescan cuando no hay nada elegido.
    etiquetas = st.session_state.setdefault("_cuentas_etiquetas", {})
    if not st.session_state.get("_cuenta_editar_id"):
        etiquetas.clear()
    for x in usuarios:
        if x.get("id") and x["id"] not in etiquetas:
            etiquetas[x["id"]] = f"{x.get('nombre') or 'Sin nombre'} · {x.get('correo', '')}"

    def _fmt(uid):
        return etiquetas.get(uid, uid)

    # Sin cuenta preseleccionada: antes arrancaba en la PRIMERA cuenta y, si el
    # selector perdía su estado en una recarga, una acción (p. ej. restablecer
    # contraseña) se aplicaba a otra cuenta. La elección se guarda aparte para
    # sobrevivir recargas y cambios de página.
    ids = sorted((x["id"] for x in usuarios if "id" in x), key=lambda i: etiquetas.get(i, i).lower())
    elegido = st.session_state.get("_cuenta_editar_id")
    idx = ids.index(elegido) if elegido in ids else None

    def _al_elegir():
        st.session_state["_cuenta_editar_id"] = st.session_state.get("edit_cuenta_sel")

    uid_sel = st.selectbox(
        "Cuenta a editar",
        ids,
        index=idx,
        format_func=_fmt,
        placeholder="Elige la cuenta que quieres editar…",
        key="edit_cuenta_sel",
        on_change=_al_elegir,
    )
    u = next((x for x in usuarios if x.get("id") == uid_sel), None)
    if not u:
        return
    st.session_state["_cuenta_editar_id"] = uid_sel
    etiqueta_cta = f"{u.get('nombre') or 'Sin nombre'} ({u.get('correo', '')})"
    estado_cta = " · :red[**desactivada**]" if u.get("desactivada") else " · activa"
    st.info(f"Editando: **{etiqueta_cta}** · {u.get('rol', '')}{estado_cta}", icon=":material/person:")
    es_yo = uid_sel == mi_id

    c_datos, c_clave = st.columns(2)

    with c_datos:
        with st.form(f"form_editar_cuenta_{uid_sel}"):
            st.markdown("#### Datos y rol")
            e_nombre = st.text_input("Nombre completo *", value=u.get("nombre") or "")
            e_tel = st.text_input("Teléfono *", value=u.get("telefono") or "", placeholder="+56 9 1234 5678")
            roles = ["Profesor", "Administrador"]
            rol_actual = u.get("rol") if u.get("rol") in roles else "Profesor"
            e_rol = st.selectbox(
                "Rol *", roles, index=roles.index(rol_actual), disabled=es_yo,
                help="No puedes cambiar tu propio rol." if es_yo else None,
            )
            if es_yo:
                e_rol = "Administrador"
            guardar_cta = st.form_submit_button("Guardar cambios", type="primary", width="stretch")
            if guardar_cta:
                # Solo se exige formato válido en lo que se cambió: así se pueden
                # editar cuentas antiguas sin obligar a corregir todo de una vez.
                err = None
                if not e_nombre.strip() or not e_tel.strip():
                    err = "Nombre y teléfono son obligatorios."
                elif " ".join(e_nombre.split()) != (u.get("nombre") or ""):
                    err = validar_nombre_completo(e_nombre, "El nombre")
                if not err and e_tel.strip() != (u.get("telefono") or "").strip():
                    err = validar_celular_chileno(e_tel, "El teléfono")
                if err:
                    st.error(err, icon=":material/error:")
                else:
                    tel_final = e_tel.strip()
                    if celular_chileno(tel_final):
                        tel_final = formatear_celular_chileno(tel_final)
                    if actualizar_cuenta(uid_sel, " ".join(e_nombre.split()), tel_final, e_rol):
                        st.session_state.msg_admin = "Cuenta actualizada."
                        st.rerun()

    with c_clave:
        with st.form(f"form_clave_cuenta_{uid_sel}", clear_on_submit=True):
            st.markdown("#### Restablecer contraseña")
            c1 = st.text_input("Nueva contraseña", type="password", key=f"cta_pw1_{uid_sel}",
                               placeholder="Mínimo 8 caracteres, con letras y números")
            c2 = st.text_input("Confirmar contraseña", type="password", key=f"cta_pw2_{uid_sel}")
            st.caption(f"Se aplicará a: **{etiqueta_cta}**")
            if st.form_submit_button("Restablecer contraseña", width="stretch"):
                # Sin strip: los espacios forman parte de la contraseña.
                err_pw = validar_nueva_contrasena(c1, c2)
                if err_pw:
                    st.error(err_pw, icon=":material/error:")
                elif restablecer_clave_cuenta(uid_sel, c1):
                    st.session_state.msg_admin = f"Contraseña de {u.get('nombre') or 'la cuenta'} restablecida."
                    st.rerun()

        st.markdown("#### Acceso")
        if es_yo:
            st.caption("No puedes desactivar tu propia cuenta.")
        elif u.get("desactivada"):
            st.warning("Esta cuenta está desactivada: no puede iniciar sesión.", icon=":material/block:")
            if st.button("Reactivar cuenta", key=f"btn_reactivar_{uid_sel}", type="primary", width="stretch"):
                if cambiar_estado_cuenta(uid_sel, desactivar=False):
                    st.session_state.msg_admin = "Cuenta reactivada."
                    st.rerun()
        else:
            st.caption("Desactivar bloquea el ingreso sin borrar la cuenta ni su historial (se puede revertir).")
            if st.button(f"Desactivar a {u.get('nombre') or u.get('correo', 'esta cuenta')}", key=f"btn_desactivar_{uid_sel}", width="stretch"):
                if cambiar_estado_cuenta(uid_sel, desactivar=True):
                    st.session_state.msg_admin = "Cuenta desactivada."
                    st.rerun()


def _rut_valido_normalizado(rut) -> bool:
    return validar_rut(normalizar_rut_simple(rut))


def _bloque_calidad(titulo: str, df: pd.DataFrame, clave: str, ayuda: str = "") -> None:
    """Muestra una lista de datos a corregir con su contador y descarga a Excel."""
    n = len(df)
    icono = ":material/check_circle:" if n == 0 else ":material/warning:"
    with st.expander(f"{icono} {titulo} ({n})", expanded=False):
        if ayuda:
            st.caption(ayuda)
        if n == 0:
            st.success("Sin problemas en esta lista.", icon=":material/check_circle:")
            return
        st.dataframe(df, hide_index=True, width="stretch")
        st.download_button(
            "Descargar en Excel",
            data=exportar_excel_corporativo({titulo[:31]: df}, titulo=titulo),
            file_name=f"datos_a_corregir_{clave}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            icon=":material/download:",
            key=f"dl_calidad_{clave}",
        )


def _render_calidad_datos() -> None:
    """Informe "Datos a corregir": detecta datos mal digitados en toda la base."""
    st.subheader(":material/fact_check: Datos a corregir")
    st.write(
        "Lista los registros con datos que probablemente están mal digitados "
        "(RUT con dígito verificador incorrecto, teléfonos o correos inválidos, etc.). "
        "Corrígelos desde Plantillas o desde esta misma sección de Administración."
    )
    if st.button("Actualizar informe", icon=":material/refresh:", key="btn_refrescar_calidad"):
        obtener_jugadores.clear()
        obtener_apoderados_con_estado.clear()
        obtener_usuarios.clear()
        obtener_pagos_fecha_futura.clear()
        st.rerun()

    with st.spinner("Revisando los datos..."):
        jugadores = [j for j in obtener_jugadores() if "BORRADO" not in str(j.get("rut") or "").upper()]
        apoderados = [a for a in obtener_apoderados_con_estado() if "BORRADO" not in str(a.get("rut") or "").upper()]
        cuentas = [u for u in obtener_usuarios() if u.get("rol") != "Apoderado"]
        pagos_futuros = obtener_pagos_fecha_futura()

    # 1) RUT de jugadores
    filas = [
        {"Jugador": j.get("nombre"), "RUT": j.get("rut"), "Estado": j.get("estado"),
         "Categoría": j.get("categoria"), "Apoderado": j.get("apoderado_nombre")}
        for j in jugadores if not _rut_valido_normalizado(j.get("rut"))
    ]
    _bloque_calidad(
        "Jugadores con RUT inválido", pd.DataFrame(filas), "rut_jugadores",
        "El dígito verificador no corresponde al número. Se corrige en Plantillas → editar jugador.",
    )

    # 2) RUT de apoderados
    filas = [
        {"Apoderado": a.get("nombre"), "RUT": a.get("rut"), "Teléfono": a.get("telefono"),
         "Jugadores activos": ", ".join(a.get("jugadores_activos") or [])}
        for a in apoderados if not _rut_valido_normalizado(a.get("rut"))
    ]
    _bloque_calidad("Apoderados con RUT inválido", pd.DataFrame(filas), "rut_apoderados")

    # 3) Teléfonos de apoderados
    filas = [
        {"Apoderado": a.get("nombre"), "Teléfono": a.get("telefono"), "RUT": a.get("rut"),
         "Jugadores activos": ", ".join(a.get("jugadores_activos") or [])}
        for a in apoderados if not celular_chileno(a.get("telefono"))
    ]
    _bloque_calidad(
        "Apoderados con teléfono inválido", pd.DataFrame(filas), "telefono_apoderados",
        "Debe ser un celular chileno: 9 dígitos que empiecen con 9 (se acepta +56). "
        "Sin un celular válido no funcionan los enlaces de WhatsApp.",
    )

    # 4) Correos de apoderados
    filas = [
        {"Apoderado": a.get("nombre"), "Correo": a.get("correo"), "RUT": a.get("rut")}
        for a in apoderados if not correo_valido(a.get("correo"))
    ]
    _bloque_calidad("Apoderados con correo inválido o vacío", pd.DataFrame(filas), "correo_apoderados")

    # 5) Cuentas incompletas
    filas = [
        {"Nombre": u.get("nombre"), "Correo": u.get("correo"), "Teléfono": u.get("telefono"), "Rol": u.get("rol")}
        for u in cuentas if not (u.get("nombre") or "").strip() or not (u.get("telefono") or "").strip()
    ]
    _bloque_calidad(
        "Cuentas sin nombre o sin teléfono", pd.DataFrame(filas), "cuentas_incompletas",
        "Complétalas en Profesores y Cuentas → Editar cuenta.",
    )

    # 6) Jugadores activos sin categoría
    filas = [
        {"Jugador": j.get("nombre"), "RUT": j.get("rut"), "Apoderado": j.get("apoderado_nombre")}
        for j in jugadores if j.get("estado") == "Activo" and not j.get("categoria_id")
    ]
    _bloque_calidad(
        "Jugadores activos sin categoría", pd.DataFrame(filas), "sin_categoria",
        "No aparecen en ninguna lista de asistencia. Asígnales categoría en Plantillas.",
    )

    # 7) Pagos con fecha futura
    filas = [
        {"Jugador": p.get("jugador_nombre"), "RUT": p.get("jugador_rut"), "Concepto": p.get("concepto_nombre"),
         "Periodo": p.get("periodo"), "Monto": p.get("monto"), "Método": p.get("metodo_pago"),
         "Fecha de pago": p.get("fecha_pago")}
        for p in pagos_futuros
    ]
    _bloque_calidad(
        "Pagos con fecha futura", pd.DataFrame(filas), "pagos_fecha_futura",
        "Suelen ser errores de digitación del año. Se corrigen en Pagos → Historial → editar pago.",
    )


def render_administracion() -> None:

    # Seguridad básica
    if st.session_state.user.get("rol") != "Administrador":
        st.error("No tienes permisos para acceder a este módulo.")
        return

    st.title(":material/shield_person: Administración y Panel de Control")
    
    # Contenedor SIEMPRE presente: si el mensaje se dibujara solo a veces, las
    # pestañas de abajo cambiarían de posición entre recargas y, como tienen key,
    # el navegador dejaba copias viejas apiladas (pestañas duplicadas).
    with st.container():
        if "msg_admin" in st.session_state:
            st.success(st.session_state.msg_admin)
            del st.session_state.msg_admin

    tab1, tab2, tab3, tab_apoderados, tab_legal, tab_correos, tab_calidad = st.tabs(["Dashboard", "Profesores y Cuentas", "Control de Accesos", "Portal Apoderado", "Cumplimiento Legal", "Correos Automáticos", "Datos a Corregir"],
        key="tabs_admin", on_change="rerun")

    with tab1:
        _LOOKER_DEFAULT = "https://lookerstudio.google.com/embed/reporting/92d59a3c-c1e0-40a5-b0b2-75dc213f757d"
        looker_raw = str(st.secrets.get("LOOKER_URL", _LOOKER_DEFAULT)).strip()
        if not looker_raw or "59c571af-52d8-4d7d-a9ac-6ae517461b12" in looker_raw:
            looker_raw = _LOOKER_DEFAULT
        looker_norm = looker_raw.replace("://datastudio.google.com/", "://lookerstudio.google.com/")
        if "/reporting/" in looker_norm and "/embed/reporting/" not in looker_norm:
            looker_embed = looker_norm.replace("/reporting/", "/embed/reporting/", 1)
        else:
            looker_embed = looker_norm
        looker_full = looker_embed.replace("/embed/reporting/", "/reporting/", 1)

        col_bi_t, col_bi_btn = st.columns([3, 1], vertical_alignment="center")
        with col_bi_t:
            st.subheader("Data Warehouse & BI")
        with col_bi_btn:
            st.link_button(
                "Abrir en Looker Studio",
                url=looker_full,
                icon=":material/open_in_new:",
                width="stretch",
            )

        st.info(
            "Si el tablero no carga aquí, ábrelo directamente con el botón de arriba. "
            "Para habilitar la inserción: en Looker Studio → Archivo → "
            "Configuración de inserción del informe → Activar.",
            icon=":material/info:",
        )

        st.markdown("---")
        components.html(
            f"""
            <div id="looker-wrapper" style="position:relative;width:100%;height:800px;border-radius:12px;overflow:hidden;background:#f5f6f8;">
                <iframe src="{looker_embed}"
                        style="width:100%;height:100%;border:none;"
                        sandbox="allow-scripts allow-same-origin allow-popups allow-forms"
                        loading="lazy"
                        onload="
                            document.getElementById('looker-fallback').style.display='none';
                        "
                        onerror="
                            document.getElementById('looker-fallback').style.display='flex';
                        ">
                </iframe>
                <div id="looker-fallback" style="
                    display:none;position:absolute;inset:0;
                    background:#f5f6f8;
                    flex-direction:column;align-items:center;justify-content:center;
                    font-family:Poppins,sans-serif;color:#374151;text-align:center;padding:40px;">
                    <div style="font-size:48px;margin-bottom:16px;">📊</div>
                    <div style="font-size:18px;font-weight:600;margin-bottom:8px;">Dashboard no disponible para inserción</div>
                    <div style="font-size:14px;color:#6b7280;max-width:400px;">
                        El propietario del informe tiene deshabilitada la visualización embebida.
                        Usa el botón «Abrir en Looker Studio» para verlo directamente.
                    </div>
                </div>
            </div>
            """,
            height=820,
        )

    with tab2:
        st.subheader("Gestión de Cuentas")
        usuarios = [u for u in obtener_usuarios() if u.get("rol") != "Apoderado"]
        
        c_form, c_lista = st.columns([1, 1.5])
        with c_form:
            if "form_key_admin" not in st.session_state:
                st.session_state["form_key_admin"] = 0
                
            with st.form(f"form_crear_usuario_{st.session_state['form_key_admin']}", clear_on_submit=False):
                st.markdown("#### Nueva Cuenta")
                n_rol = st.selectbox(
                    "Rol *",
                    ["Profesor", "Administrador"],
                    help="Un Administrador ve y gestiona todo el sistema. Un Profesor solo marca asistencia.",
                )
                n_email = st.text_input("Correo (Login) *")
                n_pass = st.text_input("Contraseña *", type="password")
                n_pass2 = st.text_input("Confirmar Contraseña *", type="password")
                n_nombre = st.text_input("Nombre Completo *")
                n_telefono = st.text_input("Teléfono de Contacto *", placeholder="+56 9 1234 5678")

                # Un profesor solo puede usar Asistencia (lo demás lo bloquea la
                # base de datos); un administrador no necesita permisos explícitos.
                permisos_defecto = ["Control de Asistencia"] if n_rol == "Profesor" else []

                submitted = st.form_submit_button("Crear Cuenta", type="primary", width="stretch")
                if submitted:
                    # La contraseña NO se recorta (strip): los espacios son parte de ella.
                    err_nuevo = None
                    if not n_email.strip() or not n_nombre.strip() or not n_telefono.strip():
                        err_nuevo = "Completa los campos obligatorios (*)."
                    elif not correo_valido(n_email):
                        err_nuevo = "El correo no tiene un formato válido."
                    else:
                        err_nuevo = (
                            validar_nueva_contrasena(n_pass, n_pass2)
                            or validar_nombre_completo(n_nombre, "El nombre")
                            or validar_celular_chileno(n_telefono, "El teléfono")
                        )
                    if err_nuevo:
                        st.error(err_nuevo, icon=":material/error:")
                    else:
                        nuevo = {
                            "username": n_email.strip().lower(),
                            "password": n_pass,
                            "nombre": " ".join(n_nombre.split()),
                            "telefono": formatear_celular_chileno(n_telefono),
                            "rol": n_rol,
                            "permisos": permisos_defecto
                        }
                        if crear_usuario(nuevo):
                            st.session_state.msg_admin = f"Cuenta '{n_email}' creada con éxito."
                            obtener_usuarios.clear()
                            st.session_state.form_key_admin += 1
                            st.rerun()

        with c_lista:
            with st.container(border=True):
                st.markdown("#### Cuentas Existentes")
                if usuarios:
                    # Ocultar contraseñas para la vista
                    df_usr = pd.DataFrame(usuarios)
                    if "password" in df_usr.columns:
                        df_usr["password"] = "*****"
                    if "permisos" in df_usr.columns:
                        df_usr["permisos"] = df_usr["permisos"].apply(lambda x: ", ".join(x) if isinstance(x, list) else str(x))
                    
                    if "telefono" not in df_usr.columns:
                        df_usr["telefono"] = ""
                    df_usr["telefono"] = df_usr["telefono"].fillna("")
                    
                    if "correo" not in df_usr.columns:
                        df_usr["correo"] = "Sin correo"
                    
                    if "desactivada" in df_usr.columns:
                        df_usr["estado"] = df_usr["desactivada"].map(lambda d: "Desactivada" if d else "Activa")

                    columnas = ["nombre", "correo", "telefono", "rol", "estado", "permisos"]
                    # width="stretch" habilita el scroll horizontal automático cuando es necesario
                    st.dataframe(df_usr[[c for c in columnas if c in df_usr.columns]], hide_index=True, width="stretch")
                
                st.markdown("---")
                st.markdown("#### Eliminar Cuenta")
                lista_nombres = [u["id"] for u in usuarios if u["id"] != st.session_state.user.get("id")]

                def formato_usuario_eliminar(usr_id):
                    if usr_id == "-- Seleccionar --": return usr_id
                    return next((u.get("nombre", "Sin Nombre") for u in usuarios if u.get("id") == usr_id), usr_id)

                usr_eliminar = st.selectbox("Seleccionar cuenta a eliminar", ["-- Seleccionar --"] + lista_nombres, format_func=formato_usuario_eliminar)
                st.caption("Para conservar el historial, mejor usa «Desactivar cuenta» (sección de abajo): bloquea el ingreso sin borrar nada.")
                if st.button("Eliminar Cuenta Seleccionada", type="secondary"):
                    if usr_eliminar == "-- Seleccionar --":
                        st.warning("Selecciona una cuenta para eliminar.")
                    elif eliminar_usuario(usr_eliminar):
                        st.session_state.msg_admin = "Usuario eliminado."
                        obtener_usuarios.clear()
                        st.rerun()

        _render_editar_cuenta(usuarios)

    with tab3:
        st.subheader("Control de Accesos a Módulos")
        st.write("Selecciona a un Profesor para habilitar o deshabilitar sus módulos.")
        
        profesores = [u for u in usuarios if u.get("rol") == "Profesor"]
        
        if not profesores:
            st.info("No hay cuentas de profesores creadas. Crea una en la pestaña anterior.")
        else:
            def formato_profesor(usr_id):
                return next((u.get("nombre", "Sin Nombre") for u in profesores if u.get("id") == usr_id), usr_id)
            
            usr_sel = st.selectbox("Profesor", [u.get("id") for u in profesores if "id" in u], format_func=formato_profesor)
            if usr_sel:
                datos_usr = next(u for u in profesores if u.get("id") == usr_sel)
                permisos_actuales = datos_usr.get("permisos") or []
                
                st.markdown(f"**Modificando a:** {datos_usr.get('nombre', 'Sin Nombre')}")
                
                # Solo se pueden habilitar los módulos que la base de datos deja
                # usar a un Profesor (RLS). Los demás se muestran bloqueados para
                # que quede claro por qué no se pueden activar.
                modulos_disponibles = MODULOS_PROFESOR_CONFIGURABLES

                with st.form("form_permisos"):
                    nuevos_permisos = []
                    for mod in modulos_disponibles:
                        # Checkbox premarcado si ya tiene el permiso
                        tiene = st.checkbox(mod, value=(mod in permisos_actuales))
                        if tiene:
                            nuevos_permisos.append(mod)
                    for mod in MODULOS_SOLO_ADMIN:
                        st.checkbox(mod, value=False, disabled=True, key=f"perm_bloq_{mod}")
                    st.caption(
                        "Registrar Jugador, Plantillas, Categorias y Pagos requieren rol "
                        "Administrador. Inicio y Mi QR están siempre disponibles para el Profesor."
                    )

                    if st.form_submit_button("Guardar Permisos", type="primary"):
                        if actualizar_usuario(usr_sel, {"permisos": nuevos_permisos}):
                            st.session_state.msg_admin = "Permisos actualizados."
                            obtener_usuarios.clear()
                            st.rerun()

    with tab_apoderados:
        n_pend_sol = contar_solicitudes_pendientes() if inscripciones_habilitadas() else 0
        lbl_sol = f"Solicitudes de Inscripción ({n_pend_sol})" if n_pend_sol > 0 else "Solicitudes de Inscripción"
        sub_apo = st.segmented_control(
            "Sección Portal Apoderado",
            options=["solicitudes", "invitaciones"],
            format_func=lambda v: lbl_sol if v == "solicitudes" else "Invitaciones Directas",
            default="solicitudes" if n_pend_sol > 0 else "invitaciones",
            required=True,
            label_visibility="collapsed",
            key="admin_apo_subvista",
        )

        if sub_apo == "solicitudes":
            _render_solicitudes_inscripcion(obtener_categorias())
        else:
            st.subheader("Invitaciones a Apoderados")
            st.write("Genera enlaces de acceso únicos (válidos por 7 días): cópialos con un clic o envíalos por WhatsApp.")

            apoderados_todos = obtener_apoderados_con_estado()
            apoderados = [a for a in apoderados_todos if "BORRADO" not in str(a.get("rut") or "")]

            if not apoderados:
                st.info("No hay apoderados registrados. Asegúrate de registrar jugadores primero.")
            else:
                iconos = {"activa": "[Activa]", "pendiente": "[Pendiente]", "expirada": "[Expirada]", "sin_cuenta": "[Sin Cuenta]"}
                textos = {"activa": "", "pendiente": "", "expirada": "", "sin_cuenta": ""}

                if "_plantilla_wsp_cache" not in st.session_state:
                    st.session_state["_plantilla_wsp_cache"] = obtener_plantilla_wsp_db() or _PLANTILLA_WSP_DEFAULT

                c_inv, c_lista_apo = st.columns([1, 1.5])

                with c_inv:
                    def format_apo(a_id):
                        a = next((x for x in apoderados if x["id"] == a_id), None)
                        if not a:
                            return a_id
                        return f"{iconos.get(a.get('estado_cuenta', 'sin_cuenta'), '')} {a.get('nombre', 'Sin Nombre')} ({a.get('rut', 'Sin RUT')})"

                    with st.container(border=True):
                        st.markdown("#### Generar Invitación")

                        apo_sel_id = st.selectbox(
                            "Seleccionar Apoderado *",
                            [a["id"] for a in apoderados],
                            format_func=format_apo,
                            key="inv_apo_sel",
                        )

                        apo_preview = next((x for x in apoderados if x["id"] == apo_sel_id), None)
                        if apo_preview:
                            jugs_prev = apo_preview.get("jugadores_activos") or []
                            if jugs_prev:
                                st.caption(f"Jugador(es) activo(s): **{', '.join(jugs_prev)}**")
                            else:
                                st.caption("Sin jugadores activos asociados actualmente.")

                        with st.expander(":material/edit: Personalizar mensaje de WhatsApp", expanded=False):
                            st.caption("Variables disponibles: `{nombre_apoderado}`, `{nombre_jugador}`, `{link_registro}`")
                            plantilla_invitacion = st.text_area(
                                "Mensaje",
                                value=st.session_state["_plantilla_wsp_cache"],
                                height=165,
                                label_visibility="collapsed",
                                key="txt_plantilla_wsp",
                            )
                            if st.button("Guardar plantilla predeterminada", type="secondary", width="stretch", key="btn_save_plantilla_wsp"):
                                err_pl = guardar_plantilla_wsp_db(plantilla_invitacion)
                                if err_pl:
                                    st.error(f"No se pudo guardar la plantilla: {err_pl}")
                                else:
                                    st.session_state["_plantilla_wsp_cache"] = plantilla_invitacion
                                    st.success("Plantilla guardada en la nube como predeterminada.")

                        if st.button(":material/link: Generar enlace de invitación", type="primary", width="stretch", key="btn_generar_inv_apo"):
                            apo_data = next((x for x in apoderados if x["id"] == apo_sel_id), None)
                            if apo_data:
                                if apo_data.get("estado_cuenta") == "activa":
                                    st.warning(f"{apo_data.get('nombre', 'Sin Nombre')} ya tiene una cuenta activa.")
                                else:
                                    with st.spinner("Generando enlace seguro..."):
                                        token = generar_token_registro(apo_sel_id)
                                    if token:
                                        app_url = _resolver_app_url()
                                        link_directo = construir_link_invitacion(token, app_url)
                                        nombre_apo = apo_data.get("nombre", "Sin Nombre")
                                        nombre_jug = _formatear_nombres_jugadores(apo_data.get("jugadores_activos") or [])
                                        tel_apo = (apo_data.get("telefono") or "").strip()
                                        plantilla_actual = st.session_state.get("txt_plantilla_wsp") or st.session_state["_plantilla_wsp_cache"]
                                        url_wsp = (
                                            construir_link_wsp(
                                                telefono=tel_apo,
                                                token=token,
                                                nombre_apoderado=nombre_apo,
                                                nombre_jugador=nombre_jug,
                                                app_url=app_url,
                                                plantilla_msj=plantilla_actual,
                                            )
                                            if tel_apo
                                            else ""
                                        )
                                        st.session_state["invitacion_generada"] = {
                                            "apoderado_id": apo_sel_id,
                                            "nombre": nombre_apo,
                                            "jugador": nombre_jug,
                                            "link": link_directo,
                                            "url_wsp": url_wsp,
                                            "sin_jugadores": not bool(apo_data.get("jugadores_activos")),
                                        }
                                        st.rerun()
                                    else:
                                        st.error("No se pudo generar el enlace de invitación. Verifica que no tenga ya una cuenta activa.")

                        inv_actual = st.session_state.get("invitacion_generada")
                        if inv_actual:
                            st.markdown("---")
                            st.success(
                                f"Enlace listo para **{inv_actual['nombre']}** (válido por 7 días, un solo uso).",
                                icon=":material/check_circle:",
                            )
                            if inv_actual.get("sin_jugadores"):
                                st.warning(
                                    "Este apoderado no tiene jugadores activos actualmente: podrá crear su cuenta, pero necesitará un jugador activo para entrar al portal.",
                                    icon=":material/warning:",
                                )
                            boton_copiar_link(inv_actual["link"], etiqueta="Copiar link", key=f"copy_inv_{inv_actual['apoderado_id']}")
                            # Respaldo si el botón no carga: st.code trae su propio ícono de copiar
                            st.code(inv_actual["link"], language=None)
                            if inv_actual.get("url_wsp"):
                                wsp_safe = html_escape(inv_actual["url_wsp"], quote=True)
                                st.markdown(
                                    f'<a href="{wsp_safe}" target="_blank" rel="noopener noreferrer" '
                                    'style="display:block;text-align:center;background:#16A34A;color:#FFFFFF;'
                                    'padding:10px 14px;border-radius:10px;text-decoration:none;font-weight:700;'
                                    'font-size:13.5px;margin-top:8px;">'
                                    'Abrir WhatsApp con mensaje listo</a>',
                                    unsafe_allow_html=True,
                                )
                            else:
                                st.caption("Este apoderado no tiene teléfono registrado: puedes copiar y enviar el enlace manualmente.")

                    with st.form("form_reset_clave_apo"):
                        st.markdown("#### :material/lock_reset: Restablecer Clave")
                        st.info("Si un apoderado olvidó su clave, puedes forzar una nueva clave aquí.")
                        apo_reset_id = st.selectbox("Apoderado", [a["id"] for a in apoderados], format_func=format_apo, key="reset_apo_sel")
                        nueva_clave = st.text_input("Nueva Contraseña", type="password", placeholder="Mínimo 8 caracteres, con letras y números")
                        nueva_clave2 = st.text_input("Confirmar Nueva Contraseña", type="password")
                        btn_reset = st.form_submit_button("Restablecer", type="primary", width="stretch")

                        if btn_reset and apo_reset_id:
                            apo_data = next((x for x in apoderados if x["id"] == apo_reset_id), None)
                            # La contraseña no se recorta (strip): los espacios cuentan.
                            err_clave = validar_nueva_contrasena(nueva_clave, nueva_clave2)
                            if apo_data and apo_data.get("estado_cuenta") != "activa":
                                st.error("El apoderado no tiene una cuenta activa.")
                            elif err_clave:
                                st.warning(err_clave)
                            else:
                                from backend.database import restablecer_contrasena_admin
                                with st.spinner("Restableciendo..."):
                                    if restablecer_contrasena_admin(apo_reset_id, nueva_clave):
                                        st.success(f"¡Clave restablecida con éxito para {apo_data['nombre']}!")
                                    else:
                                        st.error("Hubo un problema al restablecer la clave.")

                with c_lista_apo:
                    with st.container(border=True):
                        st.markdown("#### Estado de Cuentas")

                        filtro_estado = st.selectbox(
                            "Filtrar por estado",
                            ["Todas", "Activa", "Pendiente", "Expirada", "Sin Cuenta"],
                            index=1,  # Por defecto muestra Activa
                            key="filtro_estado_apo",
                        )

                        df_apo = pd.DataFrame(apoderados)
                        if not df_apo.empty:
                            if "estado_cuenta" not in df_apo.columns:
                                df_apo["estado_cuenta"] = "sin_cuenta"
                            df_apo["estado_cuenta"] = df_apo["estado_cuenta"].fillna("sin_cuenta")
                            if filtro_estado != "Todas":
                                estado_map = {"Activa": "activa", "Pendiente": "pendiente", "Expirada": "expirada", "Sin Cuenta": "sin_cuenta"}
                                df_apo = df_apo[df_apo["estado_cuenta"] == estado_map[filtro_estado]]

                            if df_apo.empty:
                                st.info(f"No hay apoderados en estado: {filtro_estado}")
                            else:
                                df_apo["Estado"] = df_apo["estado_cuenta"].map(lambda x: f"{iconos.get(x, '')} {textos.get(x, x)}")
                                for col in ["nombre", "telefono", "rut"]:
                                    if col not in df_apo.columns:
                                        df_apo[col] = ""
                                df_apo = df_apo.rename(columns={"nombre": "Nombre", "telefono": "Teléfono", "rut": "RUT"})
                                st.dataframe(df_apo[["Nombre", "RUT", "Teléfono", "Estado"]], hide_index=True, width="stretch")
                        else:
                            st.info("No hay apoderados registrados.")

        with tab_legal:
            st.subheader(":material/gavel: Cumplimiento Legal (Ley 19.628)")
            st.info("Para cumplir con el principio de Minimización de Datos, no debes almacenar las imágenes de comprobantes bancarios indefinidamente. Utiliza esta herramienta para borrar los archivos físicos de los comprobantes que ya fueron procesados (aprobados o rechazados). Se mantendrá el registro en la base de datos de que el pago existió, pero la imagen será destruida de forma irreversible.")
            
            with st.container(border=True):
                meses = st.number_input("Purgar imágenes con una antigüedad mayor a (meses):", min_value=1, max_value=24, value=3)
                
                if st.button("Ejecutar Purga de Comprobantes", type="primary"):
                    with st.spinner("Purgando comprobantes y eliminando archivos físicos del servidor..."):
                        eliminados = purgar_comprobantes_antiguos(meses=meses)
                        st.success(f"Se han destruido permanentemente {eliminados} archivos de comprobantes de la nube.", icon=":material/delete_forever:")

            st.markdown("---")
            st.subheader("Derecho al Olvido (Borrado Permanente)")
            st.warning("Esta acción aplica una **Anonimización Destructiva** al **Apoderado y a todos sus jugadores**. Se reemplazarán sus datos personales por valores genéricos y se eliminarán sus accesos permanentemente. Esta acción no se puede deshacer, pero preservará la contabilidad y estadísticas del club.")
            
            with st.container(border=True):
                apoderados_lista = [a for a in obtener_apoderados_con_estado() if "BORRADO" not in a.get("rut", "")]
                if not apoderados_lista:
                    st.info("No hay apoderados para borrar.")
                else:
                    apoderado_id = st.selectbox("Seleccionar Apoderado a destruir (incluye a sus hijos)", [a["id"] for a in apoderados_lista], format_func=lambda x: next((f"{a['nombre']} ({a.get('rut', '')})" for a in apoderados_lista if a["id"] == x), x), key="del_apo")
                    
                    confirm1 = st.checkbox("Entiendo que esta acción destruirá los datos personales y el acceso de esta familia de forma irreversible.", key="chk_apo")
                    if st.button("Ejecutar Destrucción Total de Familia", type="primary", disabled=not confirm1):
                        with st.spinner("Anonimizando familia y destruyendo accesos..."):
                            if destruir_datos_apoderado(apoderado_id):
                                st.success("Los datos de la familia han sido destruidos exitosamente.")
                                obtener_apoderados_con_estado.clear()
                                obtener_jugadores.clear()
                                st.rerun()
                            else:
                                st.error("Ocurrió un error al intentar destruir los datos.")

    with tab_correos:
        st.subheader("Correos automáticos (SMTP)")
        st.write("Configura la cuenta que envía los correos automáticos de la academia.")
        col_form, col_guia = st.columns([2, 1])
        with col_form:

            cfg_actual = obtener_config_smtp() or {}
            if cfg_actual:
                st.success(
                    f"Cuenta activa: {cfg_actual['from_email']} ({cfg_actual['host']}:{cfg_actual['port']}) · origen: {cfg_actual['origen']}",
                    icon=":material/check_circle:",
                )
            else:
                st.info("Aún no hay una cuenta de correo configurada.")

            seguridades = ["STARTTLS", "SSL", "Ninguna"]
            with st.container(border=True):
                c_a, c_b = st.columns([2, 1])
                with c_a:
                    smtp_host = st.text_input("Servidor SMTP *", value=cfg_actual.get("host", "smtp.gmail.com"), key="smtp_host")
                with c_b:
                    smtp_puerto = st.number_input("Puerto *", min_value=1, max_value=65535, value=int(cfg_actual.get("port", 587)), key="smtp_puerto")

                smtp_seg = st.selectbox(
                    "Seguridad", seguridades,
                    index=seguridades.index(cfg_actual.get("security", "STARTTLS")) if cfg_actual.get("security") in seguridades else 0,
                    key="smtp_seg",
                    help="Gmail: STARTTLS con puerto 587, o SSL con puerto 465.",
                )
                c_c, c_d = st.columns(2)
                with c_c:
                    smtp_usuario = st.text_input("Usuario (login) *", value=cfg_actual.get("user", ""), placeholder="correo@gmail.com", key="smtp_usuario")
                with c_d:
                    smtp_pass = st.text_input(
                        "Contraseña *", type="password", key="smtp_pass",
                        placeholder="Dejar vacío para mantener la actual" if cfg_actual else "",
                        help="En Gmail usa una 'contraseña de aplicación', no la contraseña normal.",
                    )
                c_e, c_f = st.columns(2)
                with c_e:
                    smtp_rem_nombre = st.text_input("Nombre del remitente", value=cfg_actual.get("from_name") or "Academia La Serena", key="smtp_rem_nombre")
                with c_f:
                    smtp_rem_correo = st.text_input("Correo del remitente *", value=cfg_actual.get("from_email", ""), placeholder="correo@gmail.com", key="smtp_rem_correo")

                cfg_form = {
                    "host": smtp_host.strip(),
                    "port": int(smtp_puerto),
                    "security": smtp_seg,
                    "user": smtp_usuario.strip(),
                    "password": smtp_pass or cfg_actual.get("password", ""),
                    "from_name": smtp_rem_nombre.strip(),
                    "from_email": smtp_rem_correo.strip(),
                }
                completo_smtp = all([cfg_form["host"], cfg_form["user"], cfg_form["password"], cfg_form["from_email"]])

                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Probar conexión", width="stretch", key="smtp_probar"):
                        if not completo_smtp:
                            st.error("Completa los campos obligatorios (*).", icon=":material/error:")
                        else:
                            with st.spinner("Conectando al servidor..."):
                                err = probar_conexion(cfg_form)
                            if err:
                                st.error(f"No se pudo conectar: {err}", icon=":material/error:")
                            else:
                                st.success("Conexión y autenticación correctas.", icon=":material/check_circle:")
                with b2:
                    if st.button("Guardar configuración", type="primary", width="stretch", key="smtp_guardar"):
                        if not completo_smtp:
                            st.error("Completa los campos obligatorios (*).", icon=":material/error:")
                        else:
                            err = guardar_config_smtp_db(cfg_form)
                            if err is None:
                                st.session_state.msg_admin = "Configuración de correo guardada (contraseña cifrada)."
                                st.rerun()
                            else:
                                st.error(f"No se pudo guardar: {err}", icon=":material/error:")

            with st.container(border=True):
                st.markdown("#### Enviar correo de prueba")
                st.caption("Usa la cuenta activa (la última guardada).")
                destino_prueba = st.text_input("Enviar a", placeholder="tucorreo@dominio.cl", key="smtp_destino_prueba")
                if st.button("Enviar prueba", key="smtp_enviar_prueba"):
                    if not cfg_actual:
                        st.error("Primero guarda la configuración.", icon=":material/error:")
                    elif "@" not in destino_prueba:
                        st.error("Ingresa un correo de destino válido.", icon=":material/error:")
                    else:
                        with st.spinner("Enviando..."):
                            err = enviar_correo(cfg_actual, destino_prueba.strip(), "Prueba de correo - Academia La Serena",
                                                "Este es un correo de prueba. La configuración SMTP funciona correctamente.")
                        if err:
                            st.error(f"No se pudo enviar: {err}", icon=":material/error:")
                        else:
                            st.success(f"Correo de prueba enviado a {destino_prueba}.", icon=":material/check_circle:")

        with col_guia:
            with st.container(border=True):
                st.markdown("#### Cómo obtener la contraseña de Gmail")
                st.markdown(
                    "1. Entra a la cuenta de Gmail que enviará los correos.\n"
                    "2. Ve a **Gestionar tu cuenta de Google → Seguridad**.\n"
                    "3. Activa la **Verificación en dos pasos** (si no está activa, Google no permite el siguiente paso).\n"
                    "4. Abre [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).\n"
                    "5. Escribe un nombre, por ejemplo *Academia App*, y pulsa **Crear**.\n"
                    "6. Google muestra una clave de **16 letras**. Cópiala ahora: no se vuelve a mostrar.\n"
                    "7. Pégala en el campo **Contraseña** (con o sin espacios).\n"
                    "8. Pulsa **Probar conexión** y luego **Guardar configuración**."
                )
                st.caption("Datos para Gmail: servidor `smtp.gmail.com`, puerto `587`, seguridad `STARTTLS`. Usuario y remitente: el correo completo.")
                st.warning("No uses la contraseña normal de la cuenta: Gmail la rechaza. Si cambias la contraseña de la cuenta, la clave de aplicación se revoca y hay que crear otra.", icon=":material/warning:")

    with tab_calidad:
        _render_calidad_datos()

if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_administracion()
