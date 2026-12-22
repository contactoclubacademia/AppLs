"""
=============================================================================
 MODULO: REGISTRO DE PAGOS
=============================================================================
Modulo: registro y visualizacion de pagos de mensualidades (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""

import logging
import re
import urllib.parse
from datetime import date, datetime

import pandas as pd
import streamlit as st

from backend.utils import clp, fecha_hora_chile, format_cat, hoy_chile, MESES, verificar_permisos
from backend.database import (obtener_jugadores, obtener_categorias,
                      guardar_pago, obtener_pagos, actualizar_pago, eliminar_pago,
                      obtener_estado_pagos_mes, obtener_comprobantes_pendientes_admin,
                      obtener_pagos_fecha_futura,
                      aprobar_comprobante, rechazar_comprobante,
                      buscar_num_operacion_aprobado, mapa_num_operacion_aprobados)
from backend.cobros import (CONCEPTO_MATRICULA, CONCEPTO_MENSUALIDAD,
                            actualizar_descuento_jugador, actualizar_monto_concepto,
                            ajustar_monto_cargo, anular_cargo,
                            anular_cargo_matricula, anular_entrega_uniforme,
                            contar_activos_sin_cargo,
                            etiqueta_matricula, generar_cargos_mes, guardar_config_cobro, monto_por_defecto,
                            obtener_config_cobro,
                            obtener_cargos_anulados_jugador,
                            obtener_cargos_jugador, obtener_conceptos,
                            obtener_deuda_por_familia,
                            obtener_entregas_uniforme, obtener_estado_cobros,
                            obtener_matriculas_anuladas, periodo_de,
                            periodo_matricula, reactivar_cargo,
                            reactivar_cargo_matricula,
                            registrar_entrega_uniforme,
                            MOTIVO_PAGADO_ANTES, marcar_saldado_fuera_sistema,
                            registrar_entrega_uniforme_lote,
                            revertir_saldado_fuera_sistema, soporta_saldado_fuera)
from backend.carga_masiva import (COL_FILA, clave_rut, clave_texto, entero,
                                  fila_de, huella_archivo, leer_excel,
                                  limpiar_celda, monto_clp, parsear_fecha)
from backend.plantilla_excel import (
    CONCEPTOS_PAGO_VALIDOS,
    MAX_FILAS,
    METODOS_PAGO_VALIDOS,
    NOMBRES_COLUMNAS_PAGOS,
    exportar_excel_corporativo,
    generar_plantilla_pagos,
)


def _norm_rut_lookup(rut: str) -> str:
    return clave_rut(rut)


def _cargar_df_pagos(archivo):
    """Lee el Excel de pagos. Devuelve (df, error, aviso, info). Nunca lanza excepción."""
    return leer_excel(
        archivo, NOMBRES_COLUMNAS_PAGOS,
        requeridas=["fecha_pago", "rut_jugador", "concepto", "monto", "metodo_pago"],
        alias={"anio_correspondiente": ["año_correspondiente", "año"], "rut_jugador": ["rut"],
               "mes_correspondiente": ["mes"], "fecha_pago": ["fecha"], "metodo_pago": ["método_pago"]},
        nombre_hoja="Pagos", max_filas=MAX_FILAS,
    )


def _clave_pago(jugador_id, concepto_id, mes, anio) -> tuple:
    if concepto_id == CONCEPTO_MATRICULA:
        # La matrícula es un cobro único: una por jugador
        return (jugador_id, concepto_id)
    return (jugador_id, concepto_id, str(mes or "").lower(), int(anio or 0))


def _validar_fila_pago(row, jugadores_por_rut: dict) -> tuple[dict | None, str]:
    """Valida una fila del Excel de pagos. Retorna (pago_dict | None, 'OK' | motivo). Nunca lanza."""
    try:
        hoy = hoy_chile()
        dt_pago = parsear_fecha(row.get("fecha_pago", ""), maximo=min(date(2035, 12, 31), hoy))
        if not dt_pago:
            return None, "fecha_pago: Ingresa una fecha válida (DD/MM/AAAA, desde 2023 y no futura)"

        rut_raw = limpiar_celda(row.get("rut_jugador", ""))
        if not rut_raw:
            return None, "rut_jugador: Campo obligatorio"
        jug = jugadores_por_rut.get(_norm_rut_lookup(rut_raw))
        if not jug:
            return None, "rut_jugador: Jugador no encontrado en alumnos activos"

        con_low = clave_texto(row.get("concepto", ""))
        if con_low == "mensualidad":
            concepto_id = CONCEPTO_MENSUALIDAD
        elif con_low == "matricula":
            concepto_id = CONCEPTO_MATRICULA
        else:
            return None, "concepto: Debe ser Mensualidad o Matrícula"

        mes_norm = None
        anio_norm = None
        if concepto_id == CONCEPTO_MATRICULA:
            # La matrícula es un cobro único: no lleva mes ni año
            pass
        if concepto_id == CONCEPTO_MENSUALIDAD:
            mes_txt = clave_texto(row.get("mes_correspondiente", ""))
            mes_norm = next((m for m in MESES if clave_texto(m) == mes_txt), None)
            if not mes_norm:
                return None, "mes_correspondiente: Selecciona un mes válido (Enero a Diciembre)"
            anio_norm = entero(row.get("anio_correspondiente", ""), 2023, 2035)
            if anio_norm is None:
                return None, "anio_correspondiente: Ingresa un año válido (2023-2035)"

        monto = monto_clp(row.get("monto", ""))
        if monto is None:
            return None, "monto: Ingresa un monto entero en pesos mayor a 0 (ej: 29000)"

        met_txt = clave_texto(row.get("metodo_pago", ""))
        met_match = next((m for m in METODOS_PAGO_VALIDOS if clave_texto(m) == met_txt), None)
        if not met_match:
            return None, "metodo_pago: Debe ser Transferencia, Efectivo u Otro"

        return {
            "jugador_id": jug["id"],
            "concepto_id": concepto_id,
            "mes_correspondiente": mes_norm,
            "anio_correspondiente": anio_norm,
            "monto": monto,
            "metodo_pago": met_match,
            "fecha_pago": dt_pago.strftime("%Y-%m-%d"),
        }, "OK"
    except Exception as e:  # noqa: BLE001 - una fila rara nunca debe tumbar la pantalla
        logging.getLogger(__name__).exception(f"Error validando fila de pago: {e}")
        return None, "Dato no reconocido en la fila; revísala"


def _cb_guardar_pagos(pagos: list[dict], huella: str) -> None:
    """Callback del botón Guardar (no lo interrumpe un segundo clic). Idempotente."""
    ss = st.session_state
    if ss.get("carga_pagos_huella_guardada") == huella or ss.get("carga_pagos_guardando"):
        return
    ss["carga_pagos_guardando"] = True
    try:
        from backend.carga_lote import guardar_pagos_lote
        guardados, fallidos = guardar_pagos_lote(pagos)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).exception(f"Error inesperado en carga masiva de pagos: {e}")
        guardados, fallidos = 0, [("todas", "error inesperado al guardar; intenta de nuevo")]
    finally:
        ss["carga_pagos_guardando"] = False
    if guardados:
        ss["carga_pagos_huella_guardada"] = huella
        from backend.notificaciones import notificar_carga_masiva
        notificar_carga_masiva("pagos", guardados)
    ss["carga_pagos_resultado"] = {"guardados": guardados,
                                   "fallidos": [{"Fila Excel": f, "Motivo": m} for f, m in fallidos]}


def _render_carga_masiva_pagos(jugadores: list[dict], lista_categorias: list[dict]) -> None:
    """Pestaña de carga masiva de pagos desde Excel con plantilla con validación en vivo."""

    def _step(n: int, titulo: str, caption: str = "") -> None:
        st.markdown(
            f'<div class="step-header">'
            f'<span class="step-num">{n}</span>'
            f'<span class="step-title">{titulo}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if caption:
            st.markdown(f'<p class="step-caption">{caption}</p>', unsafe_allow_html=True)

    with st.container(border=True):
        st.subheader(":material/upload_file: Carga Masiva de Pagos")
        st.caption("Registra múltiples pagos de Mensualidad o Matrícula de una sola vez usando la plantilla oficial.")

        _step(1, "Descarga la plantilla",
              "Incluye el catálogo actualizado de alumnos activos, listas desplegables y la columna "
              "<b>resultado_validacion</b> en vivo (OK en verde o error en rojo con fila resaltada).")
        try:
            st.download_button(
                label=":material/download: Descargar Plantilla de Pagos",
                data=generar_plantilla_pagos(jugadores, lista_categorias, obtener_conceptos()),
                file_name="Plantilla_Pagos.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                key="dl_plantilla_pagos",
            )
        except Exception as e:  # noqa: BLE001
            logging.getLogger(__name__).error(f"Error al generar plantilla de pagos: {e}")
            st.error("No se pudo generar la plantilla de pagos. Intenta recargar la página.",
                     icon=":material/error:")

        res = st.session_state.pop("carga_pagos_resultado", None)
        if res:
            if res["guardados"]:
                st.success(f"Se registraron {res['guardados']} pago(s) correctamente.",
                           icon=":material/check_circle:")
            if res["fallidos"]:
                st.warning(f"{len(res['fallidos'])} pago(s) no se pudieron guardar:", icon=":material/warning:")
                st.dataframe(pd.DataFrame(res["fallidos"]), width="stretch", hide_index=True)

        _step(2, "Sube el Excel completado")
        archivo = st.file_uploader("Selecciona el archivo de pagos (.xlsx)", type=["xlsx"], key="up_pagos_excel")
        if archivo is None:
            return

        huella = huella_archivo(archivo)
        if huella and huella == st.session_state.get("carga_pagos_huella_guardada"):
            st.info("Este archivo ya se guardó. Para cargar otro, quítalo y sube uno nuevo.",
                    icon=":material/task_alt:")
            return

        df_base, error, aviso, info = _cargar_df_pagos(archivo)
        for m in info:
            st.info(m, icon=":material/info:")
        if error:
            st.error(error, icon=":material/error:")
            return
        if aviso:
            st.warning(aviso, icon=":material/warning:")
            return

        _step(3, "Revisa, corrige y guarda",
              "Puedes corregir cualquier celda directamente aquí antes de guardar. "
              "«Fila Excel» es la fila de tu archivo.")

        col_cfg = {
            "_index": st.column_config.Column(COL_FILA, disabled=True, width="small"),
            "concepto": st.column_config.SelectboxColumn("concepto", options=CONCEPTOS_PAGO_VALIDOS, width="small"),
            "mes_correspondiente": st.column_config.SelectboxColumn("mes_correspondiente", options=[""] + MESES, width="small"),
            "metodo_pago": st.column_config.SelectboxColumn("metodo_pago", options=METODOS_PAGO_VALIDOS, width="small"),
        }
        # Los selectbox solo aceptan valores de la lista: normalizar lo que venga escrito distinto
        for col, opciones in (("concepto", CONCEPTOS_PAGO_VALIDOS), ("mes_correspondiente", MESES),
                              ("metodo_pago", METODOS_PAGO_VALIDOS)):
            mapa = {clave_texto(o): o for o in opciones}
            df_base[col] = df_base[col].map(lambda v, m=mapa: m.get(clave_texto(v), v))

        df_editado = st.data_editor(
            df_base,
            key=f"carga_pagos_editor_{huella[:12]}",
            width="stretch",
            num_rows="dynamic",
            hide_index=False,
            column_config=col_cfg,
        )

        jugadores_por_rut = {
            _norm_rut_lookup(j.get("rut", "")): j
            for j in jugadores
            if j.get("estado", "Activo") != "Inactivo" and j.get("rut")
        }

        # Pagos ya registrados (para detectar un archivo subido dos veces)
        try:
            ya_en_bd = {
                _clave_pago(p.get("jugador_id"), int(p.get("concepto_id") or 1),
                            p.get("mes_correspondiente"), p.get("anio_correspondiente") or 0)
                for p in obtener_pagos()
            }
        except Exception:  # noqa: BLE001
            ya_en_bd = set()

        validos: list[tuple[str, str, dict]] = []
        posibles_dup: list[tuple[str, str, dict]] = []
        problemas: list[dict] = []
        vistos: dict[tuple, str] = {}
        for pos, (idx, row) in enumerate(df_editado.iterrows(), start=1):
            if all(not limpiar_celda(row.get(c, "")) for c in NOMBRES_COLUMNAS_PAGOS):
                continue
            fila = fila_de(idx, pos)
            rut_str = limpiar_celda(row.get("rut_jugador", ""))
            jug_ref = jugadores_por_rut.get(_norm_rut_lookup(rut_str))
            jug_nom = jug_ref["nombre"] if jug_ref else "(no encontrado)"
            pago_dict, res_val = _validar_fila_pago(row, jugadores_por_rut)
            if pago_dict is None:
                problemas.append({"Fila Excel": fila, "RUT": rut_str or "(vacío)",
                                  "Jugador": jug_nom, "resultado_validacion": res_val})
                continue
            clave = _clave_pago(pago_dict["jugador_id"], pago_dict["concepto_id"],
                                pago_dict["mes_correspondiente"], pago_dict["anio_correspondiente"])
            if clave in vistos:
                problemas.append({"Fila Excel": fila, "RUT": rut_str, "Jugador": jug_nom,
                                  "resultado_validacion": f"Pago repetido: igual a la fila {vistos[clave]} del archivo"})
                continue
            vistos[clave] = fila
            pago_dict["_fila"] = fila
            (posibles_dup if clave in ya_en_bd else validos).append((fila, jug_nom, pago_dict))

        cA, cB, cC = st.columns(3)
        cA.metric("Listos para guardar (OK)", len(validos))
        cB.metric("Ya registrados antes", len(posibles_dup))
        cC.metric("Con problemas", len(problemas))

        if problemas:
            st.warning("Estas filas tienen observaciones y NO se guardarán. Corrígelas en la tabla de arriba:",
                       icon=":material/warning:")
            st.dataframe(pd.DataFrame(problemas), width="stretch", hide_index=True)

        incluir_dup = False
        if posibles_dup:
            st.info("Estos pagos ya tienen un pago registrado para el mismo jugador, concepto y periodo. "
                    "Por defecto NO se guardan (evita duplicar si subes el mismo archivo dos veces).",
                    icon=":material/content_copy:")
            st.dataframe(pd.DataFrame([{"Fila Excel": f, "Jugador": n, "Monto": p["monto"],
                                        "Periodo": p["mes_correspondiente"] or "Matrícula"}
                                       for f, n, p in posibles_dup]), width="stretch", hide_index=True)
            incluir_dup = st.checkbox("Guardarlos igual (son abonos o pagos parciales reales)",
                                      key=f"incluir_dup_pagos_{huella[:12]}")

        a_guardar = validos + (posibles_dup if incluir_dup else [])
        st.button(
            f"Guardar {len(a_guardar)} pago(s)",
            type="primary",
            width="stretch",
            disabled=len(a_guardar) == 0,
            key="btn_guardar_pagos_masivo",
            on_click=_cb_guardar_pagos,
            args=([p for _, _, p in a_guardar], huella),
        )


def _ir_pag_pagos(state_key: str, nueva_pag: int) -> None:
    st.session_state[state_key] = nueva_pag


def _render_paginacion_pagos(
    items: list,
    por_pagina: int,
    key_prefix: str,
    contexto: str,
) -> tuple[list, int, int, int, int]:
    """Recorta una lista a la página activa y retorna (slice, pag, total_pags, ini, fin)."""
    ctx_key = f"{key_prefix}_ctx"
    pag_key = f"{key_prefix}_pag"
    if st.session_state.get(ctx_key) != contexto:
        st.session_state[ctx_key] = contexto
        st.session_state[pag_key] = 1

    total = len(items)
    total_pags = max(1, (total + por_pagina - 1) // por_pagina)
    pag = max(1, min(int(st.session_state.get(pag_key, 1)), total_pags))
    st.session_state[pag_key] = pag

    ini = (pag - 1) * por_pagina
    fin = min(ini + por_pagina, total)
    return items[ini:fin], pag, total_pags, ini, fin


def _render_barra_paginacion(
    key_prefix: str,
    pag: int,
    total_pags: int,
    ini: int,
    fin: int,
    total: int,
) -> None:
    """Dibuja barra compacta Anterior / Página X de Y / Siguiente."""
    if total <= 0:
        return
    pag_key = f"{key_prefix}_pag"
    # El texto va en su propia fila: en celular, "Mostrando X–Y de N" quedaba
    # tapado por el botón "Siguiente" al compartir columnas.
    st.markdown(
        f"<div style='text-align:center;line-height:1.25;margin-bottom:4px;'>"
        f"<strong style='font-size:13px;color:#111827;'>Página {pag} de {total_pags}</strong>"
        f"<span style='font-size:11.5px;color:#6B7280;'> · Mostrando {ini + 1}–{fin} de {total}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )
    c1, c3 = st.columns(2, vertical_alignment="center")
    with c1:
        st.button(
            "Anterior",
            icon=":material/chevron_left:",
            type="secondary",
            width="stretch",
            disabled=pag <= 1,
            key=f"{key_prefix}_prev",
            on_click=_ir_pag_pagos,
            args=(pag_key, pag - 1),
        )
    with c3:
        st.button(
            "Siguiente",
            icon=":material/chevron_right:",
            icon_position="right",
            type="secondary",
            width="stretch",
            disabled=pag >= total_pags,
            key=f"{key_prefix}_next",
            on_click=_ir_pag_pagos,
            args=(pag_key, pag + 1),
        )

def _telefono_wa(tel: str) -> str:
    """Teléfono chileno -> dígitos con prefijo 56 para wa.me ('' si no hay)."""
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


def _md_seguro(texto) -> str:
    """Escapa los caracteres de Markdown en datos escritos por terceros."""
    import re as _re_md
    return _re_md.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$])", r"\\\1", str(texto or ""))


def _render_matriculas_pagadas_antes(matriculas: list, entregas: dict) -> None:
    """Marca en lote la matrícula de alumnos antiguos como pagada ANTES de usar
    el sistema. No crea pagos (la recaudación no se infla) ni la anula (no es
    una beca): queda como saldada fuera del sistema, auditada y reversible.
    Respeta los filtros de arriba (solo activos / categoría)."""
    if not soporta_saldado_fuera():
        st.warning(
            "Para usar esta opción falta aplicar la migración "
            "`20261222_02_saldado_fuera_sistema.sql` en Supabase.",
            icon=":material/construction:",
        )
        return

    st.caption(
        "Úsalo una sola vez al empezar a usar la app, para los alumnos que pagaron su "
        "matrícula antes. **No registra un ingreso** (los reportes de recaudación quedan "
        "reales): la matrícula queda como *pagada antes del sistema* y deja de figurar "
        "como deuda. Se puede deshacer más abajo. Respeta los filtros de arriba."
    )

    candidatas = [m for m in matriculas if m["estado"] == "pendiente"]
    if not candidatas:
        st.success("No hay matrículas pendientes sin abonos con los filtros elegidos.",
                   icon=":material/check_circle:")
    else:
        ver = st.session_state.get("mat_antes_ver", 0)
        todos = st.toggle(f"Seleccionar todos ({len(candidatas)})", key=f"mat_antes_todos_{ver}")
        df = pd.DataFrame([{
            "Marcar": todos,
            "Jugador": m["jugador_nombre"],
            "Categoría": m["categoria"],
            "RUT": m.get("jugador_rut", ""),
            "Apoderado": m["apoderado_nombre"],
            "_cargo": m["cargo_id"],
            "_jugador": m["jugador_id"],
        } for m in candidatas])
        editado = st.data_editor(
            df,
            hide_index=True,
            width="stretch",
            height=min(36 * (len(df) + 1) + 4, 420),
            column_order=["Marcar", "Jugador", "Categoría", "RUT", "Apoderado"],
            disabled=["Jugador", "Categoría", "RUT", "Apoderado"],
            column_config={"Marcar": st.column_config.CheckboxColumn(width="small")},
            key=f"mat_antes_editor_{ver}_{int(todos)}",
        )
        elegidas = editado[editado["Marcar"]]
        n = len(elegidas)

        c1, c2 = st.columns([2, 1])
        with c1:
            motivo = st.text_input("Motivo (queda registrado)", value=MOTIVO_PAGADO_ANTES,
                                   key=f"mat_antes_motivo_{ver}")
        with c2:
            con_uniforme = st.checkbox(
                "Ya tienen el uniforme", value=True, key=f"mat_antes_unif_{ver}",
                help="Registra el uniforme como entregado, para que no aparezcan en "
                     "'Con derecho a uniforme'.",
            )
        confirmo = st.checkbox(
            f"Confirmo que estos {n} alumnos pagaron su matrícula antes de usar el sistema",
            key=f"mat_antes_ok_{ver}", disabled=n == 0,
        )
        if st.button(f"Marcar {n} matrícula(s) como pagadas", type="primary",
                     disabled=n == 0 or not confirmo, key=f"btn_mat_antes_{ver}",
                     icon=":material/task_alt:"):
            marcadas = marcar_saldado_fuera_sistema(elegidas["_cargo"].tolist(), motivo)
            unif = registrar_entrega_uniforme_lote(elegidas["_jugador"].tolist()) if con_uniforme and marcadas else 0
            if marcadas:
                txt = f"{marcadas} matrícula(s) marcadas como pagadas antes del sistema."
                if unif:
                    txt += f" Se registró el uniforme de {unif} alumno(s)."
                if marcadas < n:
                    txt += f" {n - marcadas} no se marcaron (ya tenían abonos o cambiaron mientras tanto)."
                st.session_state.msg_pago_exito = txt
                st.session_state["mat_antes_ver"] = ver + 1
                st.rerun()
            else:
                st.warning("No se marcó ninguna matrícula.", icon=":material/info:")

    # Deshacer
    marcadas_antes = [m for m in matriculas if m.get("saldado_fuera")]
    if marcadas_antes:
        st.markdown(f"###### Marcadas como pagadas antes del sistema ({len(marcadas_antes)})")
        por_cargo = {m["cargo_id"]: m for m in marcadas_antes}
        deshacer = st.multiselect(
            "Deshacer la marca de",
            list(por_cargo),
            format_func=lambda c: f"{por_cargo[c]['jugador_nombre']} — {por_cargo[c]['categoria']}",
            placeholder="Elige alumnos para volver a dejar su matrícula pendiente",
            key="mat_antes_deshacer",
        )
        if st.button("Deshacer marca", disabled=not deshacer, key="btn_mat_antes_deshacer",
                     icon=":material/undo:"):
            n_rev = revertir_saldado_fuera_sistema(deshacer)
            if n_rev:
                st.session_state.msg_pago_exito = (
                    f"{n_rev} matrícula(s) volvieron a quedar pendientes. "
                    "Si se registró su uniforme, se puede anular en la lista de entregados."
                )
                st.session_state.pop("mat_antes_deshacer", None)
                st.rerun()


def _render_deuda_por_familia() -> None:
    """Deuda acumulada por apoderado: suma de saldos de TODOS los periodos vencidos
    (mensualidades y matrículas), con el detalle de lo adeudado y link de WhatsApp."""
    familias = obtener_deuda_por_familia()
    if not familias:
        st.success("No hay deudas pendientes en periodos vencidos.", icon=":material/check_circle:")
        return

    total_deuda = sum(f["deuda_total"] for f in familias)
    k1, k2, k3 = st.columns(3)
    k1.metric("Familias con deuda", len(familias))
    k2.metric("Deuda total acumulada", f"${clp(total_deuda)}")
    k3.metric("Cobros adeudados", sum(f["n_cargos"] for f in familias))

    q = st.text_input(
        "Buscar familia", placeholder="Buscar por apoderado, jugador o RUT...",
        label_visibility="collapsed", key="deuda_fam_buscar",
    ).strip().lower()
    lista = familias
    if q:
        lista = [
            f for f in familias
            if q in f"{f['apoderado_nombre']} {f['apoderado_rut']} {' '.join(f['jugadores'])}".lower()
        ]
        st.caption(f"{len(lista)} resultado(s) para «{q}».")
    if not lista:
        st.info("Ninguna familia coincide con la búsqueda.", icon=":material/search_off:")
        return

    pag_lista, p, tp, ini, fin = _render_paginacion_pagos(lista, 15, "deuda_fam", contexto=q)

    def _wa(f: dict) -> str:
        tel = _telefono_wa(f.get("apoderado_telefono"))
        if not tel:
            return ""
        msg = (
            f"Estimado/a {f['apoderado_nombre']}, le recordamos que mantiene una deuda acumulada de "
            f"${clp(f['deuda_total'])} en Academia La Serena.\n\n"
            f"Detalle: {f['detalle']}.\n\n"
            "Le solicitamos regularizar su situación a la brevedad posible.\n\n"
            "Academia La Serena"
        )
        return f"https://wa.me/{tel}?text={urllib.parse.quote(msg)}"

    # La tabla solo lleva columnas cortas: st.dataframe no ajusta texto y el
    # detalle de periodos quedaba cortado. El detalle completo va debajo.
    df = pd.DataFrame([{
        "Apoderado": f["apoderado_nombre"],
        "Teléfono": f["apoderado_telefono"],
        "Jugadores": len(f["jugadores"]),
        "Cobros": f["n_cargos"],
        "Deuda total": f"${clp(f['deuda_total'])}",
        "Contactar": _wa(f),
    } for f in pag_lista])
    st.dataframe(
        df, hide_index=True, width="stretch",
        height=min(36 * (len(df) + 1) + 4, 600),
        column_config={
            "Apoderado": st.column_config.TextColumn(width="large"),
            "Teléfono": st.column_config.TextColumn(width="medium"),
            "Jugadores": st.column_config.NumberColumn(width="small"),
            "Cobros": st.column_config.NumberColumn("Cobros", width="small", help="Cobros adeudados"),
            "Deuda total": st.column_config.TextColumn(width="small"),
            "Contactar": st.column_config.LinkColumn(
                "WhatsApp", display_text="Enviar", width="small"),
        },
    )
    with st.expander(":material/list: Ver detalle de lo adeudado (esta página)"):
        for f in pag_lista:
            st.markdown(
                f"**{_md_seguro(f['apoderado_nombre'] or 'Sin nombre')}** · \\${clp(f['deuda_total'])}  \n"
                f"Jugador(es): {_md_seguro(', '.join(f['jugadores']))}  \n"
                f"{_md_seguro(f['detalle'])}"
            )
            st.divider()
    _render_barra_paginacion("deuda_fam", p, tp, ini, fin, len(lista))

    # Exportación completa (todas las familias, no solo la página): resumen + detalle
    df_resumen = pd.DataFrame([{
        "Apoderado": f["apoderado_nombre"],
        "RUT": f["apoderado_rut"],
        "Teléfono": f["apoderado_telefono"],
        "Jugador(es)": ", ".join(f["jugadores"]),
        "Deuda total ($)": f["deuda_total"],
        "Detalle": f["detalle"],
    } for f in lista])
    df_detalle = pd.DataFrame([
        {k: v for k, v in fila.items()} for f in lista for fila in f["filas"]
    ])
    st.download_button(
        label=":material/download: Exportar deuda por familia a Excel",
        data=exportar_excel_corporativo(
            {"Deuda por familia": df_resumen, "Detalle": df_detalle},
            titulo="Deuda Total por Familia",
        ),
        file_name="Deuda_por_Familia.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="secondary",
        key="dl_deuda_familia",
    )


def _etiqueta_cargo(concepto_id: int, periodo: int) -> str:
    """'Matrícula 2026' o 'Octubre 2026' a partir de la clave de dim_tiempo."""
    s = str(int(periodo))
    anio, mes = int(s[:4]), int(s[4:6])
    if int(concepto_id) == CONCEPTO_MATRICULA:
        return etiqueta_matricula(periodo)
    return f"{MESES[max(1, min(12, mes)) - 1]} {anio}"


def _render_becas_descuentos(jugadores: list[dict]) -> None:
    """Becas y descuentos: % permanente por jugador (para las mensualidades que
    se emitan) y ajuste / exoneración de un cobro puntual ya emitido."""
    with st.container(border=True):
        st.subheader(":material/volunteer_activism: Becas y descuentos")
        st.caption(
            "El **% de descuento** de un jugador se aplica a las mensualidades que se emitan "
            "de ahora en adelante. Los cobros ya emitidos no cambian solos: ajústalos o "
            "exonéralos uno a uno más abajo (queda el motivo registrado)."
        )
        activos = [j for j in jugadores if j.get("estado", "Activo") == "Activo"]
        if not activos:
            st.info("No hay jugadores activos.")
            return

        j_sel = st.selectbox(
            "Jugador",
            options=activos,
            index=None,
            placeholder="Escribe nombre o RUT...",
            format_func=lambda j: f"{j.get('nombre', 'Sin Nombre')} ({j.get('rut', '')}) — {j.get('categoria', 'Sin Categoría')}",
            key="beca_jugador",
        )
        if not j_sel:
            con_beca = [j for j in activos if float(j.get("descuento_pct") or 0) > 0]
            if con_beca:
                st.markdown(f"**Jugadores con descuento ({len(con_beca)})**")
                st.dataframe(pd.DataFrame([{
                    "Jugador": j["nombre"], "RUT": j.get("rut", ""),
                    "Categoría": j.get("categoria", ""),
                    "Descuento": f"{float(j['descuento_pct']):g} %",
                } for j in con_beca]), hide_index=True, width="stretch")
            return

        jid = j_sel["id"]

        # 1) % permanente
        st.markdown("##### Descuento permanente")
        cb1, cb2 = st.columns([2, 1], vertical_alignment="bottom")
        with cb1:
            pct = st.number_input(
                "Descuento sobre la mensualidad (%, de 0 a 100)",
                step=5.0,
                value=float(j_sel.get("descuento_pct") or 0),
                key=f"beca_pct_{jid}",
            )
        with cb2:
            if st.button("Guardar descuento", type="primary", width="stretch", key=f"btn_beca_pct_{jid}"):
                if not 0 <= pct <= 100:
                    st.error("El descuento debe estar entre 0 y 100 %.", icon=":material/error:")
                elif actualizar_descuento_jugador(jid, pct):
                    st.session_state.msg_pago_exito = (
                        f"Descuento de {pct:g} % guardado para {j_sel['nombre']}. "
                        "Rige desde las próximas mensualidades que se emitan."
                    )
                    st.rerun()

        # 2) Cobro puntual
        st.markdown("##### Ajustar o exonerar un cobro puntual")
        cargos = sorted(obtener_cargos_jugador(jid), key=lambda c: c["fk_tiempo_periodo"], reverse=True)
        if not cargos:
            st.caption("Este jugador no tiene cobros emitidos.")
        else:
            por_id = {c["cargo_id"]: c for c in cargos}
            cid = st.selectbox(
                "Cobro",
                options=list(por_id.keys()),
                index=None,
                placeholder="Elige el mes o la matrícula...",
                format_func=lambda x: (
                    f"{_etiqueta_cargo(por_id[x]['concepto_id'], por_id[x]['fk_tiempo_periodo'])} — "
                    f"${clp(por_id[x]['monto'])} ({por_id[x]['estado']})"
                ),
                key=f"beca_cargo_{jid}",
            )
            if cid:
                c_sel = por_id[cid]
                ca1, ca2 = st.columns(2)
                with ca1:
                    st.markdown("**Cambiar el monto**")
                    nuevo_monto = st.number_input(
                        "Nuevo monto ($)", min_value=0, step=1000,
                        value=int(float(c_sel["monto"])), key=f"beca_monto_{cid}",
                    )
                    motivo_aj = st.text_input(
                        "Motivo del ajuste *", placeholder="Ej: Beca deportiva, hermano, convenio...",
                        key=f"beca_motivo_aj_{cid}",
                    )
                    if st.button("Aplicar nuevo monto", type="primary", key=f"btn_beca_aj_{cid}"):
                        if ajustar_monto_cargo(cid, nuevo_monto, motivo_aj):
                            st.session_state.msg_pago_exito = "Monto del cobro actualizado."
                            st.rerun()
                with ca2:
                    st.markdown("**Exonerar / anular el cobro**")
                    st.caption("El cobro deja de contarse como deuda. No borra pagos ya registrados.")
                    motivo_an = st.text_input(
                        "Motivo de la exoneración *", placeholder="Ej: Beca total, jugador retirado...",
                        key=f"beca_motivo_an_{cid}",
                    )
                    if st.button("Exonerar cobro", type="secondary", key=f"btn_beca_an_{cid}"):
                        if anular_cargo(cid, motivo_an):
                            st.session_state.msg_pago_exito = "Cobro exonerado."
                            st.rerun()

        # 3) Reactivar un cobro exonerado por error
        anulados = obtener_cargos_anulados_jugador(jid)
        if anulados:
            with st.expander(f"Cobros exonerados de este jugador ({len(anulados)})"):
                an_por_id = {a["id"]: a for a in anulados}
                aid = st.selectbox(
                    "Reactivar un cobro exonerado",
                    options=list(an_por_id.keys()),
                    index=None,
                    format_func=lambda x: (
                        f"{_etiqueta_cargo(an_por_id[x]['concepto_id'], an_por_id[x]['fk_tiempo_periodo'])} — "
                        f"{an_por_id[x].get('motivo_anulacion') or 'sin motivo'}"
                    ),
                    key=f"beca_reac_{jid}",
                )
                if aid and st.button("Reactivar cobro", key=f"btn_beca_reac_{jid}"):
                    if reactivar_cargo(aid):
                        st.session_state.msg_pago_exito = "Cobro reactivado."
                        st.rerun()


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

    # Contenedor SIEMPRE presente: si el mensaje se dibujara solo a veces, las
    # pestañas de abajo cambiarían de posición entre recargas y, como tienen key,
    # el navegador dejaba copias viejas apiladas (pestañas duplicadas).
    with st.container():
        if "msg_pago_exito" in st.session_state:
            st.success(st.session_state.msg_pago_exito, icon=":material/check_circle:")
            del st.session_state.msg_pago_exito

    # Cargar datos una sola vez para todas las tabs
    lista_categorias = obtener_categorias()

    # Pagos con fecha de pago en el futuro (error de digitación): no se corrigen
    # solos, se listan para que el administrador los edite a mano.
    pagos_futuros = obtener_pagos_fecha_futura()
    with st.container():  # fijo, por la misma razón que el mensaje de arriba
        if pagos_futuros:
            with st.expander(
                f":material/event_busy: Hay {len(pagos_futuros)} pagos con fecha futura — revísalos",
                expanded=False,
            ):
                st.warning(
                    f"Hay {len(pagos_futuros)} pagos con fecha futura. Probablemente es un error de digitación "
                    "(año o mes mal escrito) y distorsiona los reportes. Para corregirlos: pestaña "
                    "**Modificar / Eliminar**, elige el mes y año del *Periodo* indicado abajo, busca el pago y "
                    "cambia su fecha. No se modifican automáticamente.",
                    icon=":material/warning:",
                )
                df_fut = pd.DataFrame([{
                    "Jugador": p["jugador_nombre"],
                    "RUT": p["jugador_rut"],
                    "Concepto": p["concepto_nombre"],
                    "Periodo": p["periodo"],
                    "Monto": f"${clp(p['monto'])}",
                    "Método": p["metodo_pago"],
                    "Fecha registrada": p["fecha_pago"],
                } for p in pagos_futuros])
                st.dataframe(df_fut, hide_index=True, width="stretch")


    (tab_registro, tab_historial, tab_modificar, tab_morosos,
     tab_matriculas, tab_comprobantes, tab_carga_masiva) = st.tabs([
        "Registrar Pago", "Historial de Pagos", "Modificar / Eliminar", "Morosos",
        "Matrículas y Uniformes", "Comprobantes Pendientes", "Carga Masiva (Excel)"
    ], key="tabs_pagos", on_change="rerun")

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
                            # La matricula es un cobro unico: no pertenece a ningun mes
                            mes_sel, anio_sel = None, None
                            periodo_sel = periodo_matricula()
                        else:
                            mes_actual_idx = hoy_chile().month - 1
                            mes_sel = st.selectbox("Mes Correspondiente *", MESES, index=mes_actual_idx, key=f"pago_mes_{fk}")
                            anio_sel = st.selectbox("Año Correspondiente *", [hoy_chile().year - 1, hoy_chile().year, hoy_chile().year + 1], index=1, key=f"pago_anio_{fk}")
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
                            ya_pagado = int(float(cargo["pagado"]))
                            saldo_previo = max(0, monto_a_pagar - ya_pagado)
                            if cargo["estado"] == "pagado":
                                st.success(f"Este cobro ya está saldado (${clp(ya_pagado)} de ${clp(monto_a_pagar)}).", icon=":material/check_circle:")
                            elif ya_pagado > 0:
                                st.info(
                                    f"Abonado hasta ahora: **${clp(ya_pagado)}** de **${clp(monto_a_pagar)}** · Saldo pendiente: **${clp(saldo_previo)}**",
                                    icon=":material/info:",
                                )
                            else:
                                st.markdown(f"**Monto del cargo:** ${clp(monto_a_pagar)}")
                        else:
                            monto_a_pagar = int(monto_por_defecto(concepto_sel))
                            ya_pagado = 0
                            saldo_previo = monto_a_pagar
                            st.warning(
                                f"No hay cargo emitido para este concepto y periodo. "
                                f"Se usará el precio vigente (${clp(monto_a_pagar)}).",
                                icon=":material/warning:",
                            )
                        ya_saldado = bool(cargo and cargo["estado"] == "pagado")
                        monto = st.number_input(
                            "Monto pagado ($) *",
                            min_value=0,
                            value=0 if ya_saldado else saldo_previo,
                            step=1000,
                            key=f"pago_pagado_{fk}_{jugador_sel['id']}_{concepto_sel}_{periodo_sel}",
                        )
                    with col_m2:
                        # Sin max_value: con él, una fecha futura escrita a mano se descartaba en
                        # silencio y el pago quedaba con OTRA fecha. Se valida abajo.
                        fecha_pago = st.date_input("Fecha de pago *", value=hoy_chile(), format="DD/MM/YYYY", key=f"pago_fecha_{fk}")
                        fecha_futura = bool(fecha_pago) and fecha_pago > hoy_chile()
                        if fecha_futura:
                            st.error("La fecha de pago no puede ser futura.", icon=":material/event_busy:")
                        metodos_pago = ["Efectivo", "Transferencia", "Otro"]
                        metodo_pago = st.selectbox("Método de pago *", metodos_pago, key=f"pago_metodo_{fk}")

                    saldo = saldo_previo - int(monto)
                    if ya_saldado:
                        st.info("Este cobro ya figura pagado completo.", icon=":material/verified:")
                        confirmar_extra = st.checkbox(
                            "Confirmar registro de un pago adicional sobre este cobro ya saldado",
                            key=f"pago_extra_ok_{fk}_{jugador_sel['id']}_{concepto_sel}_{periodo_sel}",
                        )
                    else:
                        confirmar_extra = True
                        if monto == 0:
                            st.warning(f"Aún no se ingresa el monto pagado. Saldo pendiente: ${clp(saldo_previo)}", icon=":material/info:")
                        elif saldo > 0:
                            st.warning(f"Quedará un saldo pendiente de **${clp(saldo)}** (abono parcial).", icon=":material/payments:")
                        elif saldo == 0:
                            st.success("Con este pago el cobro queda 100% saldado.", icon=":material/check_circle:")
                        else:
                            st.info(f"Supera el saldo pendiente en ${clp(-saldo)}.", icon=":material/info:")

                    guardar_btn = st.button(
                        "REGISTRAR PAGO",
                        width="stretch",
                        type="primary",
                        disabled=(monto <= 0) or (ya_saldado and not confirmar_extra) or fecha_futura,
                        key=f"pago_btn_{fk}",
                    )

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
                            estado = "completo" if saldo <= 0 else f"abono parcial (resta ${clp(saldo)})"
                            concepto_txt = "la matrícula" if es_matricula else f"la mensualidad de {mes_sel}"
                            st.session_state.msg_pago_exito = f"Pago de ${clp(monto)} por {concepto_txt} del jugador {jugador_sel['nombre']} registrado correctamente ({estado})."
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
            st.subheader(":material/filter_list: Filtros de Fecha y Concepto")
            col_f1, col_f2, col_f3 = st.columns(3)
            with col_f1:
                mes_actual_idx = hoy_chile().month - 1
                mes_hist = st.selectbox("Mes a visualizar", ["Todos"] + MESES, index=mes_actual_idx + 1, key="mes_hist")
            with col_f2:
                anio_actual = hoy_chile().year
                anios = [str(a) for a in range(2024, anio_actual + 2)]
                anio_hist = st.selectbox("Año a visualizar", ["Todos"] + anios, index=anios.index(str(anio_actual)) + 1, key="anio_hist")
            with col_f3:
                concepto_hist_lbl = st.selectbox("Concepto", ["Todos", "Mensualidad", "Matrícula"], index=0, key="concepto_hist")

            mes_q_hist = None if mes_hist == "Todos" else mes_hist
            anio_q_hist = None if anio_hist == "Todos" else anio_hist
            concepto_q_hist = (
                CONCEPTO_MENSUALIDAD if concepto_hist_lbl == "Mensualidad"
                else (CONCEPTO_MATRICULA if concepto_hist_lbl == "Matrícula" else None)
            )

        pagos_lista = obtener_pagos(mes=mes_q_hist, anio=anio_q_hist, concepto_id=concepto_q_hist)
        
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
                            ["jugador_nombre", "jugador_rut", "categoria", "concepto_nombre", "mes_correspondiente", "monto", "metodo_pago", "fecha_pago"]
                        ]
                        df_pagos.columns = [
                            "Jugador", "RUT", "Categoría", "Concepto", "Periodo", "Monto ($)", "Método", "Fecha Pago"
                        ]

                        df_pagos["Monto ($)"] = df_pagos["Monto ($)"].apply(lambda x: f"${clp(x)}")

                        st.dataframe(df_pagos, width="stretch", hide_index=True)
                        
                        st.write("")
                        st.download_button(
                            label=":material/download: Descargar Pagos en Excel",
                            data=exportar_excel_corporativo(
                                {"Pagos": df_pagos},
                                titulo="Historial de Pagos",
                            ),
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
                mes_actual_idx = hoy_chile().month - 1
                mes_mod = st.selectbox("Mes", ["Todos"] + MESES, index=mes_actual_idx + 1, key="mes_mod")
            with col_fm2:
                anio_actual = hoy_chile().year
                anios = [str(a) for a in range(2024, anio_actual + 2)]
                anio_mod = st.selectbox("Año", ["Todos"] + anios, index=anios.index(str(anio_actual)) + 1, key="anio_mod")

            # We can re-use the exact same list to avoid double querying the DB if filters match
            if mes_hist == mes_mod and anio_hist == anio_mod and concepto_q_hist is None:
                pagos_lista_mod = pagos_lista
            else:
                mes_q_mod = None if mes_mod == "Todos" else mes_mod
                anio_q_mod = None if anio_mod == "Todos" else anio_mod
                pagos_lista_mod = obtener_pagos(mes=mes_q_mod, anio=anio_q_mod)

        if not pagos_lista_mod:
            st.info("Aun no hay pagos registrados para modificar en este periodo.")
        else:
            opciones_pagos = {
                f"{p['jugador_nombre']} - {p.get('concepto_nombre', 'Pago')} ({p['mes_correspondiente']}) · {str(p['fecha_pago']).split('T')[0]} - ${clp(p['monto'])}": p
                for p in pagos_lista_mod
            }
            pago_sel_str = st.selectbox(
                "Buscar Pago a Modificar", 
                options=list(opciones_pagos.keys()), 
                index=None, 
                placeholder="Escribe el nombre del jugador, matrícula o mes..."
            )
            
            if pago_sel_str:
                p_data = opciones_pagos[pago_sel_str]
                es_mat_edit = int(p_data.get("concepto_id") or 1) == CONCEPTO_MATRICULA
                
                with st.container(border=True):
                    st.write(f"**Modificando pago de:** {p_data['jugador_nombre']} ({p_data['jugador_rut']})")
                    
                    with st.form(f"form_editar_pago_{p_data['id']}"):
                        col_m1, col_m2 = st.columns(2)
                        with col_m1:
                            if es_mat_edit:
                                st.info("**Concepto:** Matrícula (pago único — no depende de mes/año).", icon=":material/school:")
                                nuevo_mes, nuevo_anio = None, None
                            else:
                                idx_mes = MESES.index(p_data["mes_correspondiente"]) if p_data["mes_correspondiente"] in MESES else 0
                                nuevo_mes = st.selectbox("Mes Correspondiente *", MESES, index=idx_mes)
                                
                                anio_db = p_data.get("anio_correspondiente")
                                if not anio_db or int(anio_db) < 2000:
                                    anio_db = int(str(p_data.get("fecha_pago", hoy_chile().strftime("%Y-%m-%d"))).split("-")[0])
                                
                                anios = [anio_db - 1, anio_db, anio_db + 1]
                                nuevo_anio = st.selectbox("Año Correspondiente *", anios, index=1)
                            
                            nuevo_monto = st.number_input("Monto pagado ($) *", min_value=0, value=int(p_data["monto"]), step=1000)
                        
                        with col_m2:
                            try:
                                default_date = datetime.strptime(str(p_data["fecha_pago"]).split(" ")[0].split("T")[0], "%Y-%m-%d").date()
                            except (ValueError, TypeError):
                                default_date = hoy_chile()
                            # Un pago con fecha futura (error de digitación) debe poder abrirse
                            # para corregirlo: el valor inicial se acota a hoy y el usuario elige la correcta.
                            if default_date > hoy_chile():
                                default_date = hoy_chile()
                                st.warning("Este pago tiene una fecha futura. Elige la fecha real de pago.",
                                           icon=":material/event_busy:")
                            nueva_fecha = st.date_input("Fecha de pago *", value=default_date, format="DD/MM/YYYY")
                            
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
                                    "concepto_id": p_data.get("concepto_id", CONCEPTO_MENSUALIDAD),
                                    "monto": int(nuevo_monto),
                                    "metodo_pago": nuevo_metodo,
                                    "fecha_pago": nueva_fecha.strftime("%Y-%m-%d"),
                                }
                                # Matrícula: sin mes ni año; mensualidad: mes y año
                                if not es_mat_edit:
                                    nuevos_datos["mes_correspondiente"] = nuevo_mes
                                    nuevos_datos["anio_correspondiente"] = nuevo_anio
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

        sub_mes, sub_fam = st.tabs([
            ":material/calendar_month: Por mes",
            ":material/family_restroom: Deuda total por familia",
        ], key="tabs_morosos", on_change="rerun")
        with sub_fam:
            _render_deuda_por_familia()
        with sub_mes:
            # ── Configuracion de periodo y mensualidad ─────────────────────────
            with st.container(border=True):
                st.subheader(":material/settings: Configuracion del periodo")
                hoy = hoy_chile()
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
            else:

                # Clasificacion: el estado lo calcula la vista, igual para admin y portal
                sin_pago      = [j for j in estado_lista if j["estado"] == "pendiente"]
                pago_parcial  = [j for j in estado_lista if j["estado"] == "parcial"]
                al_dia        = [j for j in estado_lista if j["estado"] == "pagado"]
                total_activos = len(estado_lista)
                # Monto del periodo (los cargos de un mismo mes comparten precio salvo becas)
                monto_mensualidad = estado_lista[0]["monto"]

                # ── Jugadores activos sin cargo en el mes revisado ────────────
                # Quien se inscribió o se reactivó después de la emisión no
                # aparece aquí (no tiene cargo) y nadie le cobraría ese mes.
                n_faltantes = contar_activos_sin_cargo(
                    CONCEPTO_MENSUALIDAD, periodo_de(anio_morosos, mes_morosos)
                )
                if n_faltantes:
                    st.warning(
                        f"Hay **{n_faltantes}** jugador(es) activo(s) sin cargo de "
                        f"{mes_nombre} {anio_morosos}: no aparecen en estas listas ni se les cobra ese mes.",
                        icon=":material/person_alert:",
                    )
                    if st.button(
                        f"Emitir a los {n_faltantes} faltantes",
                        type="primary", key="btn_emitir_faltantes",
                    ):
                        creados = generar_cargos_mes(anio_morosos, mes_morosos)
                        st.session_state.msg_pago_exito = (
                            f"{creados} cargo(s) de {mes_nombre} {anio_morosos} emitidos."
                        )
                        st.rerun()

                # ── Metricas resumen ──────────────────────────────────────────
                col_m1, col_m2, col_m3, col_m4 = st.columns(4)
                col_m1.metric("Cargos emitidos", total_activos)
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
                            width="stretch"
                        )

                        # Exportar Excel
                        df_exp = df[[c for c in cols_mostrar if c != "Contactar"]].copy()
                        st.download_button(
                            label=":material/download: Exportar a Excel",
                            data=exportar_excel_corporativo(
                                {nombre_hoja: df_exp},
                                titulo=f"{nombre_hoja} — {mes_nombre} {anio_morosos}",
                            ),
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

            st.markdown("---")
            cfg_cobro = obtener_config_cobro()
            dia_fijo_nuevo = st.toggle(
                "Cobrar a todos un día específico del mes",
                value=cfg_cobro["dia_fijo"],
                help="Apagado: la mensualidad rige desde el día 1, como hasta ahora. "
                     "Encendido: se cobra a todos desde el día que elijas.",
                key="dia_fijo_toggle",
            )
            dc1, dc2 = st.columns([2, 1])
            with dc1:
                # Sin min/max en el widget: con ellos, un 40 escrito a mano se
                # descartaba y se guardaba el valor anterior sin avisar.
                dia_cobro_nuevo = st.number_input(
                    "Día del mes en que se cobra la mensualidad (1 a 28)",
                    step=1,
                    value=cfg_cobro["dia"],
                    disabled=not dia_fijo_nuevo,
                    help="Hasta 28 para que exista en todos los meses. Antes de ese día, "
                         "la mensualidad del mes no se emite sola ni aparece como deuda.",
                    key="dia_cobro_input",
                )
            with dc2:
                st.write("")
                dia_fuera = dia_fijo_nuevo and not (1 <= int(dia_cobro_nuevo) <= 28)
                if st.button("Guardar", key="btn_dia_cobro", width="stretch"):
                    if dia_fuera:
                        st.error("El día debe estar entre 1 y 28.", icon=":material/error:")
                    elif guardar_config_cobro(dia_fijo_nuevo, int(dia_cobro_nuevo)):
                        st.success(
                            f"Desde ahora la mensualidad se cobra el día {int(dia_cobro_nuevo)} para todos."
                            if dia_fijo_nuevo else
                            "Cobro sin día fijo: la mensualidad rige desde el día 1 del mes.",
                            icon=":material/check_circle:",
                        )
                        st.rerun()
            st.caption("Cambiar esto solo afecta a los meses que se emitan de aquí en adelante.")

        # ── Temporada (la matrícula es anual: una por jugador y año) ───────
        # ── Estado de matriculas ──────────────────────────────────────────
        matriculas_todas = obtener_estado_cobros(CONCEPTO_MATRICULA, periodo_matricula())
        if not matriculas_todas:
            st.info(
                "No hay matrículas emitidas todavía. Se crean solas al registrar un "
                "jugador nuevo.",
                icon=":material/info:",
            )
        else:
            # Filtros para no mezclar inactivos/retirados en los indicadores de operación diaria
            fm1, fm2 = st.columns([1.2, 1.8])
            with fm1:
                filtro_est_jug = st.selectbox(
                    "Jugadores a incluir",
                    ["Solo activos", "Todos (incluye inactivos)"],
                    index=0,
                    key="mat_filtro_estado_jug",
                )
            with fm2:
                cats_mat = sorted({m.get("categoria", "Sin Categoría") for m in matriculas_todas})
                filtro_cat_mat = st.selectbox(
                    "Filtrar por categoría",
                    ["Todas"] + cats_mat,
                    index=0,
                    key="mat_filtro_cat",
                )

            matriculas = matriculas_todas
            if filtro_est_jug == "Solo activos":
                matriculas = [m for m in matriculas if m.get("jugador_estado", "Activo") == "Activo"]
            if filtro_cat_mat != "Todas":
                matriculas = [m for m in matriculas if m.get("categoria") == filtro_cat_mat]

            entregas = obtener_entregas_uniforme()
            pagadas = [m for m in matriculas if m["estado"] == "pagado"]
            pendientes = [m for m in matriculas if m["estado"] != "pagado"]
            # Derecho al uniforme = matricula saldada. No se guarda en ninguna
            # columna para que no haya dos fuentes de verdad.
            por_entregar = [m for m in pagadas if m["jugador_id"] not in entregas]

            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Matrículas emitidas", len(matriculas))
            n_antes = sum(1 for m in pagadas if m.get("saldado_fuera"))
            k2.metric("Pagadas", len(pagadas),
                      help=f"Incluye {n_antes} pagada(s) antes de usar el sistema." if n_antes else None)
            k3.metric("Pendientes de pago", len(pendientes))
            k4.metric("Uniformes por entregar", len(por_entregar))

            with st.expander(":material/history: Alumnos antiguos: marcar matrícula como pagada antes del sistema"):
                _render_matriculas_pagadas_antes(matriculas, entregas)

            st.markdown("---")

            # ── Con derecho a uniforme y aun sin entregar (paginado) ───────
            with st.container(border=True):
                st.subheader(f":material/checkroom: Con derecho a uniforme ({len(por_entregar)})")
                st.caption("Tienen la matrícula pagada y todavía no han retirado el uniforme.")
                if not por_entregar:
                    st.success("No queda ningún uniforme por entregar.",
                               icon=":material/check_circle:")
                else:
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
                    else:
                        unif_pag, p_u, tp_u, ini_u, fin_u = _render_paginacion_pagos(
                            lista_unif,
                            por_pagina=8,
                            key_prefix="mat_unif_pend",
                            contexto=f"{filtro_est_jug}:{filtro_cat_mat}:{q_unif}",
                        )
                        for m in unif_pag:
                            cu1, cu2 = st.columns([3, 1], vertical_alignment="center")
                            with cu1:
                                st.markdown(
                                    f"**{m['jugador_nombre']}** — {m['categoria']}<br>"
                                    f"<span style='color:#6B7280;font-size:13px;'>"
                                    f"RUT: {m.get('jugador_rut', '')} · Apoderado: {m['apoderado_nombre']}</span>",
                                    unsafe_allow_html=True,
                                )
                            with cu2:
                                if st.button("Entregar", key=f"btn_unif_{m['jugador_id']}",
                                             type="primary", width="stretch"):
                                    if registrar_entrega_uniforme(m["jugador_id"]):
                                        st.success(f"Uniforme entregado a {m['jugador_nombre']}.",
                                                   icon=":material/check_circle:")
                                        st.rerun()
                        _render_barra_paginacion("mat_unif_pend", p_u, tp_u, ini_u, fin_u, len(lista_unif))

            # ── Uniformes ya entregados (paginado) ────────────────────────
            entregados = [m for m in matriculas if m["jugador_id"] in entregas]
            if entregados:
                with st.container(border=True):
                    st.subheader(f":material/inventory: Uniformes entregados ({len(entregados)})")
                    ent_pag, p_e, tp_e, ini_e, fin_e = _render_paginacion_pagos(
                        entregados,
                        por_pagina=10,
                        key_prefix="mat_unif_ent",
                        contexto=f"{filtro_est_jug}:{filtro_cat_mat}",
                    )
                    df_ent = pd.DataFrame([{
                        "Jugador": m["jugador_nombre"],
                        "RUT": m.get("jugador_rut", ""),
                        "Categoría": m["categoria"],
                        "Entregado el": entregas.get(m["jugador_id"], ""),
                    } for m in ent_pag])
                    st.dataframe(df_ent, hide_index=True, width="stretch")
                    _render_barra_paginacion("mat_unif_ent", p_e, tp_e, ini_e, fin_e, len(entregados))

                    with st.expander("Corregir una entrega registrada por error"):
                        ent_por_id = {m["jugador_id"]: m for m in entregados}
                        jid_anular = st.selectbox(
                            "Jugador",
                            options=list(ent_por_id.keys()),
                            format_func=lambda jid: f"{ent_por_id[jid]['jugador_nombre']} ({ent_por_id[jid].get('jugador_rut', '')} — {ent_por_id[jid]['categoria']})",
                            index=None,
                            key="sel_anular_unif",
                        )
                        if jid_anular and st.button("Anular entrega", key="btn_anular_unif"):
                            if anular_entrega_uniforme(jid_anular):
                                st.success("Entrega anulada.", icon=":material/check_circle:")
                                st.rerun()

            # ── Matriculas pendientes de pago (paginado + exoneración) ────
            if pendientes:
                with st.container(border=True):
                    st.subheader(f":material/pending_actions: Matrículas pendientes ({len(pendientes)})")
                    q_pend_m = st.text_input(
                        "Buscar matrícula pendiente",
                        placeholder="Buscar por nombre, RUT, categoría o apoderado...",
                        label_visibility="collapsed",
                        key="buscar_mat_pend",
                    ).strip().lower()
                    lista_pend = pendientes
                    if q_pend_m:
                        lista_pend = [
                            m for m in pendientes
                            if q_pend_m in (
                                f"{m.get('jugador_nombre','')} {m.get('jugador_rut','')} "
                                f"{m.get('categoria','')} {m.get('apoderado_nombre','')}"
                            ).lower()
                        ]
                    if not lista_pend:
                        st.info("Ninguna matrícula pendiente coincide con la búsqueda.")
                    else:
                        pend_pag, p_p, tp_p, ini_p, fin_p = _render_paginacion_pagos(
                            lista_pend,
                            por_pagina=10,
                            key_prefix="mat_pend",
                            contexto=f"{filtro_est_jug}:{filtro_cat_mat}:{q_pend_m}",
                        )
                        df_pend = pd.DataFrame([{
                            "Jugador": m["jugador_nombre"],
                            "RUT": m.get("jugador_rut", ""),
                            "Categoría": m["categoria"],
                            "Apoderado": m["apoderado_nombre"],
                            "Monto": f"${clp(m['monto'])}",
                            "Abonado": f"${clp(m['pagado'])}",
                            "Saldo": f"${clp(m['saldo'])}",
                        } for m in pend_pag])
                        st.dataframe(df_pend, hide_index=True, width="stretch")
                        _render_barra_paginacion("mat_pend", p_p, tp_p, ini_p, fin_p, len(lista_pend))

                    with st.expander("Exonerar / Anular matrícula (beca o retiro)"):
                        st.caption(
                            "Anula el cargo de matrícula dejando el motivo registrado (no borra pagos previos). "
                            "Puedes reactivarlo luego si fue un error."
                        )
                        pend_sin_abono = {m["cargo_id"]: m for m in pendientes}
                        cid_ex = st.selectbox(
                            "Seleccionar matrícula pendiente",
                            options=list(pend_sin_abono.keys()),
                            format_func=lambda cid: f"{pend_sin_abono[cid]['jugador_nombre']} ({pend_sin_abono[cid].get('jugador_rut', '')} — {pend_sin_abono[cid]['categoria']})",
                            index=None,
                            key="sel_exonerar_mat",
                        )
                        mot_ex = st.text_input(
                            "Motivo de exoneración / anulación *",
                            placeholder="Ej: Beca deportiva, Hermano exonerado, Jugador retirado...",
                            key="txt_motivo_exonerar_mat",
                        )
                        if cid_ex and st.button("Anular / Exonerar matrícula", type="secondary", key="btn_exonerar_mat"):
                            if anular_cargo_matricula(cid_ex, mot_ex):
                                st.success("Matrícula exonerada/anulada correctamente.", icon=":material/check_circle:")
                                st.rerun()

            # ── Matrículas anuladas / exoneradas (para auditoría y reactivación) ──
            anuladas = obtener_matriculas_anuladas()
            if anuladas:
                with st.expander(f":material/history_toggle_off: Matrículas exoneradas / anuladas ({len(anuladas)})", expanded=False):
                    df_an = pd.DataFrame([{
                        "Jugador": a["jugador_nombre"],
                        "RUT": a["jugador_rut"],
                        "Categoría": a["categoria"],
                        "Monto original": f"${clp(a['monto'])}",
                        "Motivo": a["motivo"],
                    } for a in anuladas])
                    st.dataframe(df_an, hide_index=True, width="stretch")
                    an_por_cid = {a["cargo_id"]: a for a in anuladas}
                    cid_re = st.selectbox(
                        "Reactivar matrícula anulada por error",
                        options=list(an_por_cid.keys()),
                        format_func=lambda cid: f"{an_por_cid[cid]['jugador_nombre']} ({an_por_cid[cid]['motivo']})",
                        index=None,
                        key="sel_reactivar_mat",
                    )
                    if cid_re and st.button("Reactivar cargo de matrícula", key="btn_reactivar_mat"):
                        if reactivar_cargo_matricula(cid_re):
                            st.success("Matrícula reactivada.", icon=":material/check_circle:")
                            st.rerun()

        # ── Becas y descuentos (mensualidades y matrículas) ──────────────
        _render_becas_descuentos(jugadores)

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
                    {fecha_hora_chile(c.get("creado_en"), con_hora=False) for c in pendientes if c.get("creado_en")},
                    key=lambda f: f[6:] + f[3:5] + f[:2],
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
                    if fecha_hora_chile(c.get("creado_en"), con_hora=False) == fecha_filtro
                ]

            st.success(f"Tienes {len(vista_comp)} comprobante(s) pendiente(s) de revisión.")

            # Una sola consulta para detectar transferencias ya aprobadas
            num_op_aprobados = mapa_num_operacion_aprobados()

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
                            st.write(f"**Concepto:** :red[**Matrícula**] (pago único)")
                        else:
                            st.write(f"**Concepto:** Mensualidad de {mes_nombre} {comp['anio']}")

                        if comp.get("monto_extraido"):
                            monto_sugerido = int(float(comp["monto_extraido"]))
                        elif es_mat_comp:
                            # La matrícula es de la temporada (año) que indica el comprobante
                            cargo_mat_c = next(
                                (c for c in obtener_cargos_jugador(comp["jugador_id"])
                                 if c["concepto_id"] == CONCEPTO_MATRICULA
                                 and c["fk_tiempo_periodo"] == periodo_matricula()),
                                None,
                            )
                            if cargo_mat_c and float(cargo_mat_c.get("saldo") or 0) > 0:
                                monto_sugerido = int(float(cargo_mat_c["saldo"]))
                            else:
                                monto_sugerido = int(monto_por_defecto(CONCEPTO_MATRICULA) or 32000)
                        else:
                            monto_sugerido = int(monto_por_defecto(CONCEPTO_MENSUALIDAD) or 29000)
                        banco = comp.get('banco_extraido') or "Transferencia"
                        fecha_comp = comp.get('fecha_extraido') or hoy_chile().strftime("%Y-%m-%d")

                        st.write(f"**Datos extraídos del comprobante:**")
                        monto_extraido_txt = f"${clp(comp['monto_extraido'])}" if comp.get('monto_extraido') else "N/A"
                        st.write(f"- Monto: {monto_extraido_txt}")
                        st.write(f"- Banco: {comp.get('banco_extraido') or 'N/A'}")
                        st.write(f"- Fecha: {comp.get('fecha_extraido') or 'N/A'}")
                        st.write(f"- Operación: {comp.get('num_operacion') or 'N/A'}")

                        dup_op = buscar_num_operacion_aprobado(
                            comp.get("num_operacion"), excluir_id=comp["id"], mapa=num_op_aprobados
                        )
                        if dup_op:
                            st.error(
                                f"**Número de operación ya usado.** Esta transferencia ya se aprobó para "
                                f"{dup_op.get('jugador_nombre') or 'otro jugador'} "
                                f"({dup_op.get('mes')}/{dup_op.get('anio')}). "
                                "No se podrá aprobar: revisa con el apoderado o recházalo.",
                                icon=":material/content_copy:",
                            )

                        with st.expander("Aprobar Pago"):
                            # Sin imagen no hay nada que contrastar: aprobar a ciegas
                            # exige confirmar a conciencia. El checkbox va FUERA del
                            # form para que pueda habilitar/deshabilitar el botón.
                            sin_imagen = not comp.get("imagen_url")
                            verifico_otro_medio = True
                            if sin_imagen:
                                st.warning(
                                    "Este comprobante no tiene imagen adjunta. Solo apruébalo si ya "
                                    "verificaste el pago por otro medio (cartola, efectivo, etc.).",
                                    icon=":material/image_not_supported:",
                                )
                                verifico_otro_medio = st.checkbox(
                                    "Verifiqué el pago por otro medio",
                                    key=f"chk_sin_img_{comp['id']}",
                                )
                            with st.form(f"form_aprobar_{comp['id']}"):
                                m1, m2 = st.columns(2)
                                with m1:
                                    monto_aprob = st.number_input("Monto Confirmado ($)", min_value=0, value=monto_sugerido, step=5000, key=f"ma_{comp['id']}")
                                    metodo_aprob = st.selectbox("Método de Pago", ["Transferencia", "Efectivo", "Otro"], key=f"me_{comp['id']}")
                                with m2:
                                    try:
                                        fecha_default = datetime.strptime(str(fecha_comp).split(" ")[0].split("T")[0], "%Y-%m-%d").date()
                                        if not (date(2023, 1, 1) <= fecha_default <= hoy_chile()):
                                            fecha_default = hoy_chile()
                                    except Exception:
                                        fecha_default = hoy_chile()

                                    fecha_aprob = st.date_input(
                                        "Fecha de Pago",
                                        value=fecha_default,
                                        format="DD/MM/YYYY",
                                        key=f"f_{comp['id']}"
                                    )

                                if st.form_submit_button(
                                    "Confirmar y Aprobar Pago", type="primary",
                                    disabled=sin_imagen and not verifico_otro_medio,
                                ):
                                    if fecha_aprob > hoy_chile():
                                        st.error("La fecha de pago no puede ser futura.", icon=":material/event_busy:")
                                    else:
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
                            st.image(comp['imagen_url'], caption="Comprobante Subido", width="stretch")
                        else:
                            st.info("Sin imagen")

    with tab_carga_masiva:
        _render_carga_masiva_pagos(jugadores, lista_categorias)


if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_pagos()
