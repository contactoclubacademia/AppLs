"""
=============================================================================
 MODULO: REGISTRO DE PAGOS
=============================================================================
Modulo: registro y visualizacion de pagos de mensualidades (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""

import io
import re
import urllib.parse
from datetime import date, datetime

import pandas as pd
import streamlit as st

from backend.utils import clp, format_cat, MESES, verificar_permisos
from backend.database import (obtener_jugadores, obtener_categorias,
                      guardar_pago, obtener_pagos, actualizar_pago, eliminar_pago,
                      obtener_estado_pagos_mes, obtener_comprobantes_pendientes_admin,
                      aprobar_comprobante, rechazar_comprobante)
from backend.cobros import (CONCEPTO_MATRICULA, CONCEPTO_MENSUALIDAD,
                            PERIODO_NO_APLICA, actualizar_monto_concepto,
                            anular_entrega_uniforme, generar_cargos_mes,
                            monto_por_defecto, obtener_cargos_jugador,
                            obtener_conceptos, obtener_entregas_uniforme,
                            obtener_estado_cobros, periodo_de,
                            registrar_entrega_uniforme)

def render_pagos() -> None:
    """Modulo: registro y visualizacion de pagos de mensualidades (solo Administrador)."""

    # Verificación de permisos
    if not verificar_permisos("Pagos"):
        return


    st.title(":material/attach_money: Registro de Pagos")

    with st.container(border=True):
        st.subheader(":material/description: Registra y gestiona los pagos de mensualidades de los jugadores")

    jugadores = obtener_jugadores()
    if not jugadores:
        st.info("No hay jugadores registrados en el sistema. Registra un jugador primero.")
        return

    if "msg_pago_exito" in st.session_state:
        st.success(st.session_state.msg_pago_exito, icon=":material/check_circle:")
        del st.session_state.msg_pago_exito

    # Cargar datos una sola vez para todas las tabs
    lista_categorias = obtener_categorias()


    (tab_registro, tab_historial, tab_modificar, tab_morosos,
     tab_matriculas, tab_comprobantes) = st.tabs([
        "Registrar Pago", "Historial de Pagos", "Modificar / Eliminar", "Morosos",
        "Matrículas y Uniformes", "Comprobantes Pendientes"
    ])

    with tab_registro:
        with st.container(border=True):
            st.subheader(":material/add_circle: Ingresar nuevo pago")

            c1, c2 = st.columns(2)
            with c1:
                cat_filtro = st.selectbox("Filtrar por categoria para buscar jugador", lista_categorias, index=None, placeholder="Todas las categorias", key="pago_cat_filtro", format_func=format_cat)

            jugadores_filtrados = jugadores
            if cat_filtro is not None:
                jugadores_filtrados = [j for j in jugadores if j["categoria"] == (cat_filtro["nombre"] if isinstance(cat_filtro, dict) else cat_filtro)]

            if not jugadores_filtrados:
                st.warning("No hay jugadores en la categoria seleccionada.", icon=":material/warning:")
                opciones_jugador = []
            else:
                opciones_jugador = [f"{j.get('nombre', 'Sin Nombre')} ({j.get('rut', 'Sin RUT')}) - {j.get('categoria', 'Sin Categoría')}" for j in jugadores_filtrados]

            if opciones_jugador:
                with c2:
                    jugador_seleccionado_str = st.selectbox("Seleccionar Jugador *", opciones_jugador, index=None, placeholder="Escribe nombre o RUT...", key="pago_jugador_sel")

                if jugador_seleccionado_str is None:
                    st.info("Selecciona un jugador para registrar un pago.")
                    jugador_sel = None
                else:
                    idx_sel = opciones_jugador.index(jugador_seleccionado_str)
                    jugador_sel = jugadores_filtrados[idx_sel]

            if opciones_jugador and jugador_sel is not None:
                with st.container(border=True):
                    st.subheader(":material/person: Informacion del Jugador")
                    col_a, col_b = st.columns(2)
                    with col_a:
                        st.write(f"**Nombre:** {jugador_sel.get('nombre', 'Sin Nombre')}")
                        st.write(f"**RUT:** {jugador_sel.get('rut', 'Sin RUT')}")
                    with col_b:
                        st.write(f"**Categoria:** {jugador_sel.get('categoria', 'Sin Categoria')}")
                        st.write(f"**Apoderado:** {jugador_sel.get('apoderado_nombre', 'Sin Apoderado')} ({jugador_sel.get('apoderado_telefono', '')})")

                if "pago_form_key" not in st.session_state:
                    st.session_state.pago_form_key = 0
                fk = st.session_state.pago_form_key

                with st.container(border=True):
                    # El concepto decide si el cobro tiene mes (mensualidad) o
                    # si es el pago unico de matricula.
                    concepto_sel = st.radio(
                        "Concepto del pago *",
                        [CONCEPTO_MENSUALIDAD, CONCEPTO_MATRICULA],
                        format_func=lambda c: "Mensualidad" if c == CONCEPTO_MENSUALIDAD else "Matrícula",
                        horizontal=True,
                        key=f"pago_concepto_{fk}",
                    )
                    es_matricula = concepto_sel == CONCEPTO_MATRICULA

                    col_m1, col_m2 = st.columns(2)
                    with col_m1:
                        if es_matricula:
                            # La matricula no pertenece a ningun mes
                            mes_sel, anio_sel = None, None
                            periodo_sel = PERIODO_NO_APLICA
                        else:
                            mes_actual_idx = datetime.now().month - 1
                            mes_sel = st.selectbox("Mes Correspondiente *", MESES, index=mes_actual_idx, key=f"pago_mes_{fk}")
                            anio_sel = st.selectbox("Año Correspondiente *", [datetime.now().year - 1, datetime.now().year, datetime.now().year + 1], index=1, key=f"pago_anio_{fk}")
                            periodo_sel = periodo_de(anio_sel, MESES.index(mes_sel) + 1)

                        # El monto a pagar sale del CARGO emitido, que lleva
                        # congelado el precio que regia cuando se emitio. Solo
                        # si no existe cargo se cae al precio de catalogo.
                        cargo = next(
                            (c for c in obtener_cargos_jugador(jugador_sel["id"])
                             if c["concepto_id"] == concepto_sel
                             and c["fk_tiempo_periodo"] == periodo_sel),
                            None,
                        )
                        if cargo:
                            monto_a_pagar = int(float(cargo["monto"]))
                            ya_pagado = float(cargo["pagado"])
                            if cargo["estado"] == "pagado":
                                st.success(f"Este cobro ya está saldado (${clp(ya_pagado)}).", icon=":material/check_circle:")
                            elif ya_pagado > 0:
                                st.info(f"Abonado hasta ahora: ${clp(ya_pagado)} de ${clp(monto_a_pagar)}", icon=":material/info:")
                            st.markdown(f"**Monto del cargo:** ${clp(monto_a_pagar)}")
                        else:
                            monto_a_pagar = int(monto_por_defecto(concepto_sel))
                            st.warning(
                                f"No hay cargo emitido para este concepto y periodo. "
                                f"Se usará el precio vigente (${clp(monto_a_pagar)}).",
                                icon=":material/warning:",
                            )
                        monto = st.number_input(
                            "Monto pagado ($) *",
                            min_value=0, value=0, step=5000, key=f"pago_pagado_{fk}"
                        )
                    with col_m2:
                        fecha_pago = st.date_input("Fecha de pago *", value=date.today(), key=f"pago_fecha_{fk}")
                        metodos_pago = ["Efectivo", "Transferencia", "Otro"]
                        metodo_pago = st.selectbox("Método de pago *", metodos_pago, key=f"pago_metodo_{fk}")

                    saldo = int(monto_a_pagar) - int(monto)
                    if monto == 0:
                        st.warning(f"Aún no se ingresa el monto pagado. Pendiente: ${clp(int(monto_a_pagar))}", icon=":material/info:")
                    elif saldo > 0:
                        st.error(f"Debe: ${clp(saldo)} (pago incompleto)", icon=":material/error:")
                    elif saldo == 0:
                        st.success("Pago completo. No debe nada.", icon=":material/check_circle:")
                    else:
                        st.info(f"Pagó ${clp(-saldo)} de más respecto al monto a pagar.", icon=":material/info:")

                    guardar_btn = st.button("REGISTRAR PAGO", width="stretch", type="primary", disabled=monto <= 0, key=f"pago_btn_{fk}")

                    if guardar_btn:
                        pago_dict = {
                            "jugador_id": jugador_sel["id"],
                            "concepto_id": concepto_sel,
                            "mes_correspondiente": mes_sel,
                            "anio_correspondiente": anio_sel,
                            "monto": int(monto),
                            "metodo_pago": metodo_pago,
                            "fecha_pago": fecha_pago.strftime("%Y-%m-%d")
                        }
                        if guardar_pago(pago_dict):
                            estado = "completo" if saldo <= 0 else f"incompleto (debe ${clp(saldo)})"
                            concepto_txt = "Matrícula" if es_matricula else f"la mensualidad de {mes_sel}"
                            st.session_state.msg_pago_exito = f"Pago de ${clp(monto)} por {concepto_txt} para el jugador {jugador_sel['nombre']} registrado correctamente ({estado})."
                            st.session_state.pago_form_key += 1
                            obtener_pagos.clear()
                            st.rerun()
                        else:
                            st.error("Ocurrio un error al registrar el pago.", icon=":material/error:")
            elif not opciones_jugador:
                st.info("No hay jugadores elegibles para registro de pagos en este filtro.")

    with tab_historial:
        st.subheader(":material/history: Historial completo de pagos")
        
        with st.container(border=True):
            st.subheader(":material/filter_list: Filtros de Fecha")
            col_f1, col_f2 = st.columns(2)
            with col_f1:
                mes_actual_idx = datetime.now().month - 1
                mes_hist = st.selectbox("Mes a visualizar", ["Todos"] + MESES, index=mes_actual_idx + 1, key="mes_hist")
            with col_f2:
                anio_actual = datetime.now().year
                anios = [str(a) for a in range(2024, anio_actual + 2)]
                anio_hist = st.selectbox("Año a visualizar", ["Todos"] + anios, index=anios.index(str(anio_actual)) + 1, key="anio_hist")

            mes_q_hist = None if mes_hist == "Todos" else mes_hist
            anio_q_hist = None if anio_hist == "Todos" else anio_hist
            
        pagos_lista = obtener_pagos(mes=mes_q_hist, anio=anio_q_hist)
        
        if not pagos_lista:
            st.info("Aun no se han registrado pagos en este periodo.")
        else:
            with st.container(border=True):
                st.subheader(":material/search: Filtrar y Buscar")
                
                cf1, cf2 = st.columns(2)
                with cf1:
                    filtro_hist_cat = st.selectbox("Filtrar historial por categoria", ["Todas"] + lista_categorias, key="pago_hist_cat_filtro", format_func=format_cat)
                
                pagos_mostrar = pagos_lista
                if filtro_hist_cat != "Todas":
                    pagos_mostrar = [p for p in pagos_mostrar if p.get("categoria") == (filtro_hist_cat["nombre"] if isinstance(filtro_hist_cat, dict) else filtro_hist_cat)]
                
                # Generar lista de jugadores únicos para el autocompletado
                opciones_jugadores = sorted(list(set([f"{p.get('jugador_nombre', '')} - {p.get('jugador_rut', '')}" for p in pagos_mostrar])))

                with cf2:
                    buscador_jugador = st.selectbox(
                        "Buscar Jugador (Autocompletado)", 
                        options=opciones_jugadores,
                        index=None,
                        placeholder="Empieza a escribir un nombre o RUT...",
                        key="pago_hist_buscar_autocomp"
                    )

                if buscador_jugador:
                    pagos_mostrar = [
                        p for p in pagos_mostrar 
                        if f"{p.get('jugador_nombre', '')} - {p.get('jugador_rut', '')}" == buscador_jugador
                    ]

                if not pagos_mostrar:
                    st.warning("No hay pagos registrados que coincidan con los filtros y la búsqueda actual.", icon=":material/warning:")
                else:
                    with st.container(border=True):
                        st.subheader(":material/list: Listado de Pagos")
                        df_pagos = pd.DataFrame(pagos_mostrar)[
                            ["jugador_nombre", "jugador_rut", "categoria", "mes_correspondiente", "monto", "metodo_pago", "fecha_pago"]
                        ]
                        df_pagos.columns = [
                            "Jugador", "RUT", "Categoria", "Mes", "Monto ($)", "Método", "Fecha Pago"
                        ]

                        df_pagos["Monto ($)"] = df_pagos["Monto ($)"].apply(lambda x: f"${clp(x)}")

                        st.dataframe(df_pagos, width="stretch", hide_index=True)
                        
                        excel_buffer = io.BytesIO()
                        with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                            df_pagos.to_excel(writer, index=False, sheet_name="Pagos")
                        
                        st.write("")
                        st.download_button(
                            label=":material/download: Descargar Pagos en Excel",
                            data=excel_buffer.getvalue(),
                            file_name="Historial_Pagos.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            type="secondary"
                        )

                        total_recaudado = sum(p["monto"] for p in pagos_mostrar)
                        st.markdown(
                            f"""
                            <div class="total-recaudado">
                                Total Recaudado: <span>${clp(total_recaudado)}</span>
                            </div>
                            """,
                            unsafe_allow_html=True
                        )

    with tab_modificar:
        st.subheader(":material/edit: Buscar y Modificar Pagos")
        
        with st.container(border=True):
            st.subheader(":material/filter_list: Seleccionar Periodo")
            col_fm1, col_fm2 = st.columns(2)
            with col_fm1:
                mes_actual_idx = datetime.now().month - 1
                mes_mod = st.selectbox("Mes", ["Todos"] + MESES, index=mes_actual_idx + 1, key="mes_mod")
            with col_fm2:
                anio_actual = datetime.now().year
                anios = [str(a) for a in range(2024, anio_actual + 2)]
                anio_mod = st.selectbox("Año", ["Todos"] + anios, index=anios.index(str(anio_actual)) + 1, key="anio_mod")

            # We can re-use the exact same list to avoid double querying the DB if filters match
            if mes_hist == mes_mod and anio_hist == anio_mod:
                pagos_lista_mod = pagos_lista
            else:
                mes_q_mod = None if mes_mod == "Todos" else mes_mod
                anio_q_mod = None if anio_mod == "Todos" else anio_mod
                pagos_lista_mod = obtener_pagos(mes=mes_q_mod, anio=anio_q_mod)

        if not pagos_lista_mod:
            st.info("Aun no hay pagos registrados para modificar en este periodo.")
        else:
            opciones_pagos = {f"{p['jugador_nombre']} - {p['mes_correspondiente']} ({str(p['fecha_pago']).split('T')[0]}) - ${clp(p['monto'])}": p for p in pagos_lista_mod}
            pago_sel_str = st.selectbox(
                "Buscar Pago a Modificar", 
                options=list(opciones_pagos.keys()), 
                index=None, 
                placeholder="Escribe el nombre del jugador o el mes..."
            )
            
            if pago_sel_str:
                p_data = opciones_pagos[pago_sel_str]
                
                with st.container(border=True):
                    st.write(f"**Modificando pago de:** {p_data['jugador_nombre']} ({p_data['jugador_rut']})")
                    
                    with st.form(f"form_editar_pago_{p_data['id']}"):
                        col_m1, col_m2 = st.columns(2)
                        with col_m1:
                            idx_mes = MESES.index(p_data["mes_correspondiente"]) if p_data["mes_correspondiente"] in MESES else 0
                            nuevo_mes = st.selectbox("Mes Correspondiente *", MESES, index=idx_mes)
                            
                            anio_db = p_data.get("anio_correspondiente")
                            if not anio_db:
                                anio_db = int(str(p_data.get("fecha_pago", datetime.now().strftime("%Y-%m-%d"))).split("-")[0])
                            
                            anios = [anio_db - 1, anio_db, anio_db + 1]
                            nuevo_anio = st.selectbox("Año Correspondiente *", anios, index=1)
                            
                            nuevo_monto = st.number_input("Monto pagado ($) *", min_value=0, value=int(p_data["monto"]), step=5000)
                        
                        with col_m2:
                            try:
                                default_date = datetime.strptime(str(p_data["fecha_pago"]).split(" ")[0].split("T")[0], "%Y-%m-%d").date()
                            except (ValueError, TypeError):
                                default_date = date.today()
                            nueva_fecha = st.date_input("Fecha de pago *", value=default_date)
                            
                            metodos_pago = ["Efectivo", "Transferencia", "Otro"]
                            idx_metodo = metodos_pago.index(p_data.get("metodo_pago", "Efectivo")) if p_data.get("metodo_pago", "Efectivo") in metodos_pago else 0
                            nuevo_metodo = st.selectbox("Método de pago *", metodos_pago, index=idx_metodo)

                        st.markdown("---")
                        st.write(":material/warning: **Confirmación requerida**")
                        confirmar = st.checkbox("Confirmo que deseo modificar o eliminar este registro de pago", key=f"conf_{p_data['id']}")
                        
                        c5, c6 = st.columns(2)
                        with c5:
                            btn_guardar = st.form_submit_button("Guardar Cambios", type="primary", width="stretch")
                        with c6:
                            btn_eliminar = st.form_submit_button("Eliminar Pago", type="secondary", width="stretch")
                            
                        if btn_guardar:
                            if not confirmar:
                                st.error("Debes marcar la casilla de confirmación para guardar.", icon=":material/error:")
                            else:
                                nuevos_datos = {
                                    "mes_correspondiente": nuevo_mes,
                                    "anio_correspondiente": nuevo_anio,
                                    "monto": int(nuevo_monto),
                                    "metodo_pago": nuevo_metodo,
                                    "fecha_pago": nueva_fecha.strftime("%Y-%m-%d")
                                }
                                if actualizar_pago(p_data["id"], nuevos_datos):
                                    st.session_state.msg_pago_exito = f"El pago de {p_data['jugador_nombre']} fue actualizado correctamente."
                                    obtener_pagos.clear()
                                    st.rerun()
                                    
                        if btn_eliminar:
                            if not confirmar:
                                st.error("Debes marcar la casilla de confirmación para eliminar el pago.", icon=":material/error:")
                            else:
                                if eliminar_pago(p_data["id"]):
                                    st.session_state.msg_pago_exito = f"El pago de {p_data['jugador_nombre']} fue eliminado del sistema."
                                    obtener_pagos.clear()
                                    st.rerun()

    # ─────────────────────────────────────────────────────────────────
    # PESTAÑA: MOROSOS
    # ─────────────────────────────────────────────────────────────────
    with tab_morosos:
        st.subheader(":material/warning: Gestion de Morosidad")

        # ── Configuracion de periodo y mensualidad ─────────────────────────
        with st.container(border=True):
            st.subheader(":material/settings: Configuracion del periodo")
            hoy = datetime.now()
            mes_def = hoy.month - 1 if hoy.month > 1 else 12
            anio_def = hoy.year if hoy.month > 1 else hoy.year - 1

            col_cfg1, col_cfg2, col_cfg3 = st.columns(3)
            with col_cfg1:
                mes_morosos = st.selectbox(
                    "Mes a revisar",
                    options=list(range(1, 13)),
                    index=mes_def - 1,
                    format_func=lambda x: MESES[x - 1],
                    key="mor_mes"
                )
            with col_cfg2:
                anios_disp = list(range(2024, hoy.year + 1))
                idx_anio_def = anios_disp.index(anio_def) if anio_def in anios_disp else len(anios_disp) - 1
                anio_morosos = st.selectbox("Año", anios_disp, index=idx_anio_def, key="mor_anio")
            with col_cfg3:
                # Ya no se teclea el monto: cada cargo lleva congelado el
                # precio que regia en su periodo. Se muestra solo informativo.
                st.markdown("**Mensualidad del periodo**")
                st.caption("Tomada del cargo emitido, no del precio de hoy.")

        # ── Carga de datos ──────────────────────────────────────────
        estado_lista = obtener_estado_pagos_mes(mes_morosos, anio_morosos)
        mes_nombre = MESES[mes_morosos - 1]

        # Sin cargos emitidos no hay morosos: nadie debe un mes que nunca se
        # cobro. Se ofrece emitirlos en vez de mostrar a todos como deudores.
        if not estado_lista:
            st.info(
                f"Todavía no se han emitido los cargos de {mes_nombre} {anio_morosos}, "
                f"así que no hay nada que cobrar por ese mes.",
                icon=":material/info:",
            )
            precio_hoy = monto_por_defecto(CONCEPTO_MENSUALIDAD)
            if st.button(
                f"Emitir mensualidad de {mes_nombre} {anio_morosos} a ${clp(precio_hoy)}",
                type="primary", key="btn_generar_cargos_mes",
            ):
                creados = generar_cargos_mes(anio_morosos, mes_morosos)
                st.success(f"{creados} cargos emitidos.", icon=":material/check_circle:")
                st.rerun()
            st.stop()

        # Clasificacion: el estado lo calcula la vista, igual para admin y portal
        sin_pago      = [j for j in estado_lista if j["estado"] == "pendiente"]
        pago_parcial  = [j for j in estado_lista if j["estado"] == "parcial"]
        al_dia        = [j for j in estado_lista if j["estado"] == "pagado"]
        total_activos = len(estado_lista)
        # Monto del periodo (los cargos de un mismo mes comparten precio salvo becas)
        monto_mensualidad = estado_lista[0]["monto"]

        # ── Metricas resumen ──────────────────────────────────────────
        col_m1, col_m2, col_m3, col_m4 = st.columns(4)
        col_m1.metric("Jugadores activos", total_activos)
        col_m2.metric(
            "Al dia", len(al_dia),
            delta=f"+{len(al_dia)}" if al_dia else None,
            delta_color="normal"
        )
        col_m3.metric(
            "Sin pago", len(sin_pago),
            delta=f"-{len(sin_pago)}" if sin_pago else None,
            delta_color="inverse"
        )
        col_m4.metric(
            "Abono parcial", len(pago_parcial),
            delta=f"-{len(pago_parcial)}" if pago_parcial else None,
            delta_color="inverse"
        )

        if not sin_pago and not pago_parcial:
            st.success(
                f"Todos los apoderados han completado su pago en "
                f"{mes_nombre} {anio_morosos}.",
                icon=":material/check_circle:"
            )
        else:
            # Helpers de telefono y WhatsApp
            def _normalizar_tel(tel: str) -> str:
                digits = re.sub(r"\D", "", str(tel or ""))
                if not digits:
                    return ""
                if digits.startswith("56"):
                    return digits
                if digits.startswith("9") and len(digits) == 9:
                    return "56" + digits
                if digits.startswith("0"):
                    return "56" + digits[1:]
                return "56" + digits

            def _wa_url(row: dict, plantilla: str) -> str:
                tel = _normalizar_tel(row.get("apoderado_telefono", ""))
                if not tel:
                    return ""
                # Saldo y monto del propio cargo: si ese jugador tiene beca o
                # un precio distinto, el mensaje no le reclama de mas.
                falta = row.get("saldo", 0)
                try:
                    msg = plantilla.format(
                        apoderado=row.get("apoderado_nombre", ""),
                        jugador=row.get("jugador_nombre", ""),
                        mes=mes_nombre,
                        anio=str(anio_morosos),
                        categoria=row.get("categoria", ""),
                        total_pagado=f"${clp(row['total_pagado'])}",
                        falta=f"${clp(falta)}",
                        mensualidad=f"${clp(row.get('monto', 0))}"
                    )
                except Exception:
                    msg = plantilla
                return f"https://wa.me/{tel}?text={urllib.parse.quote(msg)}"

            def _render_tabla(datos: list, plantilla: str, cols_extra: list, nombre_hoja: str, key_suffix: str):
                """Renderiza una tabla de morosos/abonadores con link WhatsApp y boton de exportar."""
                df = pd.DataFrame(datos)
                df["Contactar"] = df.apply(lambda r: _wa_url(r, plantilla), axis=1)
                cols_mostrar  = ["jugador_nombre", "jugador_rut", "categoria",
                                 "apoderado_nombre", "apoderado_telefono"] + cols_extra + ["Contactar"]
                col_cfg = {
                    "jugador_nombre":     st.column_config.TextColumn("Jugador"),
                    "jugador_rut":        st.column_config.TextColumn("RUT"),
                    "categoria":          st.column_config.TextColumn("Categoria"),
                    "apoderado_nombre":   st.column_config.TextColumn("Apoderado"),
                    "apoderado_telefono": st.column_config.TextColumn("Telefono"),
                    "Contactar":          st.column_config.LinkColumn(
                                              "Contactar por WhatsApp",
                                              display_text="Enviar mensaje"
                                          ),
                }
                if "total_pagado" in cols_extra:
                    df["total_pagado"] = df["total_pagado"].apply(lambda x: f"${clp(x)}")
                    col_cfg["total_pagado"] = st.column_config.TextColumn("Abonado ($)")
                if "saldo_pendiente" in cols_extra:
                    # v_estado_cargos ya lo calcula por cargo; no se recalcula aqui
                    df["saldo_pendiente"] = df["saldo"].apply(lambda x: f"${clp(x)}")
                    col_cfg["saldo_pendiente"] = st.column_config.TextColumn("Saldo pendiente ($)")

                st.dataframe(
                    df[cols_mostrar],
                    column_config=col_cfg,
                    hide_index=True,
                    use_container_width=True
                )

                # Exportar Excel
                buf = io.BytesIO()
                df_exp = df[[c for c in cols_mostrar if c != "Contactar"]].copy()
                with pd.ExcelWriter(buf, engine="openpyxl") as w:
                    df_exp.to_excel(w, index=False, sheet_name=nombre_hoja)
                st.download_button(
                    label=":material/download: Exportar a Excel",
                    data=buf.getvalue(),
                    file_name=f"{nombre_hoja}_{mes_nombre}_{anio_morosos}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="secondary",
                    key=f"dl_{key_suffix}"
                )

            # ── Mensaje personalizable (compartido) ──────────────────────
            _msg_sin_pago = (
                "Estimado/a {apoderado}, le informamos que el pago de mensualidad "
                "del mes de {mes} {anio} correspondiente a su hijo/a {jugador} "
                "({categoria}) en Academia La Serena se encuentra PENDIENTE.\n\n"
                "El monto a cancelar es de {mensualidad}.\n"
                "Le solicitamos regularizar su situacion a la brevedad posible.\n\n"
                "Academia La Serena"
            )
            _msg_abono = (
                "Estimado/a {apoderado}, le informamos que el pago de mensualidad "
                "del mes de {mes} {anio} de su hijo/a {jugador} ({categoria}) "
                "se encuentra INCOMPLETO.\n\n"
                "Abono registrado: {total_pagado}\n"
                "Saldo pendiente: {falta} (mensualidad: {mensualidad})\n\n"
                "Le solicitamos regularizar su situacion a la brevedad posible.\n\n"
                "Academia La Serena"
            )

            with st.expander(":material/edit: Personalizar mensajes de WhatsApp", expanded=False):
                st.caption("Variables disponibles: {apoderado}, {jugador}, {mes}, {anio}, {categoria}, {total_pagado}, {falta}, {mensualidad}")
                col_msg1, col_msg2 = st.columns(2)
                with col_msg1:
                    st.write("**Mensaje para sin pago:**")
                    plantilla_sin_pago = st.text_area(
                        "sin_pago", value=_msg_sin_pago, height=180,
                        key="mor_msg_sinpago", label_visibility="collapsed"
                    )
                with col_msg2:
                    st.write("**Mensaje para abono parcial:**")
                    plantilla_abono = st.text_area(
                        "abono", value=_msg_abono, height=180,
                        key="mor_msg_abono", label_visibility="collapsed"
                    )

            # ── Tabla 1: Sin pago ─────────────────────────────────────────
            if sin_pago:
                with st.container(border=True):
                    st.subheader(
                        f":material/money_off: Sin pago registrado "
                        f"({len(sin_pago)} de {total_activos}) — {mes_nombre} {anio_morosos}"
                    )
                    _render_tabla(
                        sin_pago, plantilla_sin_pago,
                        cols_extra=[],
                        nombre_hoja="Morosos",
                        key_suffix="sinpago"
                    )

            # ── Tabla 2: Abono parcial ───────────────────────────────────
            if pago_parcial:
                # Agregar columna saldo pendiente antes de renderizar
                for row in pago_parcial:
                    row["saldo_pendiente"] = row["saldo"]
                with st.container(border=True):
                    st.subheader(
                        f":material/payments: Con abono parcial "
                        f"({len(pago_parcial)} de {total_activos}) — {mes_nombre} {anio_morosos}"
                    )
                    _render_tabla(
                        pago_parcial, plantilla_abono,
                        cols_extra=["total_pagado", "saldo_pendiente"],
                        nombre_hoja="Abonadores",
                        key_suffix="abono"
                    )


    # ─────────────────────────────────────────────────────────────────
    # PESTAÑA: COMPROBANTES PENDIENTES
    # ─────────────────────────────────────────────────────────────────
    # =========================================================================
    # MATRICULAS Y UNIFORMES
    # =========================================================================
    with tab_matriculas:
        # ── Precios vigentes ──────────────────────────────────────────────
        with st.expander(":material/sell: Precios vigentes", expanded=False):
            st.caption(
                "Cambiar un precio aquí **no altera los cobros ya emitidos**: cada "
                "cargo guarda el monto que regía cuando se generó. El precio nuevo "
                "se aplica a los cargos que se emitan de aquí en adelante."
            )
            for c in obtener_conceptos():
                cp1, cp2 = st.columns([2, 1])
                with cp1:
                    nuevo_monto = st.number_input(
                        f"{c['nombre']} ($)",
                        min_value=0,
                        value=int(float(c["monto_actual"])),
                        step=1000,
                        key=f"precio_{c['id_concepto']}",
                    )
                with cp2:
                    st.write("")
                    if st.button("Guardar", key=f"btn_precio_{c['id_concepto']}",
                                 width="stretch"):
                        if actualizar_monto_concepto(c["id_concepto"], nuevo_monto):
                            st.success(f"{c['nombre']} actualizada a ${clp(nuevo_monto)}.",
                                       icon=":material/check_circle:")
                            st.rerun()

        # ── Estado de matriculas ──────────────────────────────────────────
        matriculas = obtener_estado_cobros(CONCEPTO_MATRICULA, PERIODO_NO_APLICA)
        if not matriculas:
            st.info(
                "No hay matrículas emitidas todavía. Se crean solas al registrar un "
                "jugador nuevo.",
                icon=":material/info:",
            )
        else:
            entregas = obtener_entregas_uniforme()
            pagadas = [m for m in matriculas if m["estado"] == "pagado"]
            pendientes = [m for m in matriculas if m["estado"] != "pagado"]
            # Derecho al uniforme = matricula saldada. No se guarda en ninguna
            # columna para que no haya dos fuentes de verdad.
            por_entregar = [m for m in pagadas if m["jugador_id"] not in entregas]

            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Matrículas emitidas", len(matriculas))
            k2.metric("Pagadas", len(pagadas))
            k3.metric("Pendientes de pago", len(pendientes))
            k4.metric("Uniformes por entregar", len(por_entregar))

            st.markdown("---")

            # ── Con derecho a uniforme y aun sin entregar ──────────────────
            with st.container(border=True):
                st.subheader(f":material/checkroom: Con derecho a uniforme ({len(por_entregar)})")
                st.caption("Tienen la matrícula pagada y todavía no han retirado el uniforme.")
                if not por_entregar:
                    st.success("No queda ningún uniforme por entregar.",
                               icon=":material/check_circle:")
                else:
                    # Buscador para encontrar rapido al alumno al entregar el
                    # uniforme (por nombre, RUT, categoria o apoderado).
                    q_unif = st.text_input(
                        "Buscar alumno",
                        placeholder="Buscar por nombre, RUT, categoría o apoderado...",
                        label_visibility="collapsed",
                        key="buscar_unif",
                    ).strip().lower()
                    lista_unif = por_entregar
                    if q_unif:
                        lista_unif = [
                            m for m in por_entregar
                            if q_unif in (
                                f"{m.get('jugador_nombre','')} {m.get('jugador_rut','')} "
                                f"{m.get('categoria','')} {m.get('apoderado_nombre','')}"
                            ).lower()
                        ]
                        st.caption(f"{len(lista_unif)} resultado(s) para «{q_unif}».")
                    if not lista_unif:
                        st.info("Ningún alumno coincide con la búsqueda.",
                                icon=":material/search_off:")
                    for m in lista_unif:
                        cu1, cu2 = st.columns([3, 1], vertical_alignment="center")
                        with cu1:
                            st.markdown(
                                f"**{m['jugador_nombre']}** — {m['categoria']}<br>"
                                f"<span style='color:#6B7280;font-size:13px;'>"
                                f"Apoderado: {m['apoderado_nombre']}</span>",
                                unsafe_allow_html=True,
                            )
                        with cu2:
                            if st.button("Entregar", key=f"btn_unif_{m['jugador_id']}",
                                         type="primary", width="stretch"):
                                if registrar_entrega_uniforme(m["jugador_id"]):
                                    st.success(f"Uniforme entregado a {m['jugador_nombre']}.",
                                               icon=":material/check_circle:")
                                    st.rerun()

            # ── Uniformes ya entregados ───────────────────────────────────
            entregados = [m for m in matriculas if m["jugador_id"] in entregas]
            if entregados:
                with st.container(border=True):
                    st.subheader(f":material/inventory: Uniformes entregados ({len(entregados)})")
                    df_ent = pd.DataFrame([{
                        "Jugador": m["jugador_nombre"],
                        "Categoría": m["categoria"],
                        "Entregado el": entregas.get(m["jugador_id"], ""),
                    } for m in entregados])
                    st.dataframe(df_ent, hide_index=True, width="stretch")
                    with st.expander("Corregir una entrega registrada por error"):
                        opciones_ent = {m["jugador_nombre"]: m["jugador_id"] for m in entregados}
                        nombre_anular = st.selectbox("Jugador", list(opciones_ent),
                                                     index=None, key="sel_anular_unif")
                        if nombre_anular and st.button("Anular entrega", key="btn_anular_unif"):
                            if anular_entrega_uniforme(opciones_ent[nombre_anular]):
                                st.success("Entrega anulada.", icon=":material/check_circle:")
                                st.rerun()

            # ── Matriculas pendientes de pago ─────────────────────────────
            if pendientes:
                with st.container(border=True):
                    st.subheader(f":material/pending_actions: Matrículas pendientes ({len(pendientes)})")
                    df_pend = pd.DataFrame([{
                        "Jugador": m["jugador_nombre"],
                        "Categoría": m["categoria"],
                        "Apoderado": m["apoderado_nombre"],
                        "Monto": f"${clp(m['monto'])}",
                        "Abonado": f"${clp(m['pagado'])}",
                        "Saldo": f"${clp(m['saldo'])}",
                    } for m in pendientes])
                    st.dataframe(df_pend, hide_index=True, width="stretch")

    with tab_comprobantes:
        st.subheader("Comprobantes Pendientes de Aprobación")
        st.write("Revisa los comprobantes de pago enviados por los apoderados.")
        
        pendientes = obtener_comprobantes_pendientes_admin()
        
        if not pendientes:
            st.info("No hay comprobantes pendientes de revisión.")
        else:
            # Orden y filtro por fecha de envio. Por defecto los mas antiguos
            # primero (los que llevan mas tiempo esperando), con opcion de
            # invertir el orden o de ver solo los de un dia concreto.
            oc1, oc2 = st.columns(2)
            with oc1:
                orden_comp = st.selectbox(
                    "Ordenar",
                    ["Más antiguos primero", "Más recientes primero"],
                    key="comp_orden",
                )
            with oc2:
                fechas_env = sorted(
                    {str(c.get("creado_en", ""))[:10] for c in pendientes if c.get("creado_en")}
                )
                fecha_filtro = st.selectbox(
                    "Filtrar por fecha de envío",
                    ["Todas"] + fechas_env,
                    key="comp_fecha_filtro",
                )

            vista_comp = sorted(pendientes, key=lambda c: str(c.get("creado_en", "")))
            if orden_comp == "Más recientes primero":
                vista_comp = list(reversed(vista_comp))
            if fecha_filtro != "Todas":
                vista_comp = [
                    c for c in vista_comp
                    if str(c.get("creado_en", ""))[:10] == fecha_filtro
                ]

            st.success(f"Tienes {len(vista_comp)} comprobante(s) pendiente(s) de revisión.")

            for comp in vista_comp:
                with st.container(border=True):
                    mes_nombre = MESES[comp['mes'] - 1]
                    
                    # Imagen a la izquierda: al apilarse en celular queda ARRIBA
                    # de los botones de aprobar/rechazar, para no decidir a ciegas.
                    c_img, c_info = st.columns([1, 2])
                    with c_info:
                        st.markdown(f"#### {comp['jugador_nombre']}")
                        st.write(f"**Apoderado:** {comp['apoderado_nombre']} ({comp['apoderado_telefono']})")
                        es_mat_comp = comp.get("concepto_id") == CONCEPTO_MATRICULA
                        if es_mat_comp:
                            st.write("**Concepto:** :red[**Matrícula**] (pago único)")
                        else:
                            st.write(f"**Concepto:** Mensualidad de {mes_nombre} {comp['anio']}")
                        
                        monto_sugerido = int(comp.get('monto_extraido') or 30000)
                        banco = comp.get('banco_extraido') or "Transferencia"
                        fecha_comp = comp.get('fecha_extraido') or date.today().strftime("%Y-%m-%d")
                        
                        st.write(f"**Datos extraídos del comprobante:**")
                        st.write(f"- Monto: ${comp.get('monto_extraido') or 'N/A'}")
                        st.write(f"- Banco: {comp.get('banco_extraido') or 'N/A'}")
                        st.write(f"- Fecha: {comp.get('fecha_extraido') or 'N/A'}")
                        st.write(f"- Operación: {comp.get('num_operacion') or 'N/A'}")
                        
                        with st.expander("Aprobar Pago"):
                            with st.form(f"form_aprobar_{comp['id']}"):
                                m1, m2 = st.columns(2)
                                with m1:
                                    monto_aprob = st.number_input("Monto Confirmado ($)", min_value=0, value=monto_sugerido, step=5000, key=f"ma_{comp['id']}")
                                    metodo_aprob = st.selectbox("Método de Pago", ["Transferencia", "Efectivo", "Otro"], key=f"me_{comp['id']}")
                                with m2:
                                    try:
                                        fecha_default = datetime.strptime(str(fecha_comp).split(" ")[0].split("T")[0], "%Y-%m-%d").date()
                                        if not (date(2023, 1, 1) <= fecha_default <= date(2035, 12, 31)):
                                            fecha_default = date.today()
                                    except Exception:
                                        fecha_default = date.today()
                                        
                                    fecha_aprob = st.date_input(
                                        "Fecha de Pago",
                                        value=fecha_default,
                                        min_value=date(2023, 1, 1),
                                        max_value=date(2035, 12, 31),
                                        key=f"f_{comp['id']}"
                                    )
                                
                                if st.form_submit_button("Confirmar y Aprobar Pago", type="primary"):
                                    datos_pago = {
                                        "jugador_id": comp["jugador_id"],
                                        "apoderado_id": comp["apoderado_id"],
                                        # El pago hereda el concepto del comprobante:
                                        # si el apoderado envio la matricula, no debe
                                        # terminar registrada como una mensualidad.
                                        "concepto_id": comp.get("concepto_id", CONCEPTO_MENSUALIDAD),
                                        "mes_correspondiente": mes_nombre,
                                        "anio_correspondiente": comp["anio"],
                                        "monto": int(monto_aprob),
                                        "metodo_pago": metodo_aprob,
                                        "fecha_pago": fecha_aprob.strftime("%Y-%m-%d")
                                    }
                                    if aprobar_comprobante(comp['id'], datos_pago):
                                        st.session_state.msg_pago_exito = f"Comprobante aprobado y pago registrado para {comp['jugador_nombre']}."
                                        st.rerun()
                                        
                        with st.expander("Rechazar Comprobante"):
                            with st.form(f"form_rechazar_{comp['id']}"):
                                motivo = st.text_input("Motivo del rechazo", placeholder="Ej: La imagen no es clara, monto incorrecto...")
                                if st.form_submit_button("Rechazar Comprobante", type="secondary"):
                                    if not motivo.strip():
                                        st.error("Debes ingresar un motivo para rechazar.")
                                    else:
                                        if rechazar_comprobante(comp['id'], motivo):
                                            st.session_state.msg_pago_exito = f"Comprobante rechazado. El apoderado podrá subir uno nuevo."
                                            st.rerun()

                    with c_img:
                        if comp.get('imagen_url'):
                            st.image(comp['imagen_url'], caption="Comprobante Subido", use_container_width=True)
                        else:
                            st.info("Sin imagen")


if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_pagos()
