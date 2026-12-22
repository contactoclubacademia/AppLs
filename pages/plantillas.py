"""
=============================================================================
 MODULO: PLANTILLAS Y REGISTROS
=============================================================================
Modulo: listado general de jugadores inscritos (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""


import logging
from collections import Counter
from datetime import datetime
from backend.utils import hoy_chile

import pandas as pd
import streamlit as st

from backend.database import (obtener_jugadores, obtener_categorias,
                      actualizar_jugador, eliminar_jugador, activar_jugador)
from backend.utils import (correo_valido, format_cat, formatear_celular_chileno,
                           normalizar_rut_simple, validar_celular_chileno,
                           validar_nombre_completo, verificar_permisos)
from backend.plantilla_excel import (generar_plantilla_jugadores,
                      exportar_excel_corporativo,
                      NOMBRES_COLUMNAS, COLUMNAS_OBLIGATORIAS, MAX_FILAS)
from backend.carga_masiva import (COL_FILA, clave_rut, clave_texto, entero,
                      fila_de, huella_archivo, leer_excel, limpiar_celda,
                      normalizar_correo, normalizar_rut, normalizar_telefono,
                      texto_valido)

logger = logging.getLogger(__name__)

COL_RUT = "RUT Jugador"
# Encabezados alternativos que también se aceptan al leer (sin tildes/mayúsculas)
ALIAS_JUGADORES = {
    "Nombre Completo": ["Nombre", "Nombre Jugador", "Nombre del Jugador"],
    COL_RUT: ["RUT", "RUT del Jugador", "RUT (Ej: 12345678-9)", "RUT (Ej: 12345678-5)"],
    "Categoria": ["Categoría"],
    "Anio Nacimiento": ["Año Nacimiento", "Año de Nacimiento", "Anio de Nacimiento"],
}


def _celda(row, col) -> str:
    return limpiar_celda(row.get(col, ""))


def _fila_vacia(row) -> bool:
    return all(not _celda(row, col) for col in NOMBRES_COLUMNAS)


def _contexto(df, categorias, jugadores_existentes) -> dict:
    """Datos que necesita la validación: catálogos y cruces con el archivo y la BD."""
    ruts_archivo = Counter(
        normalizar_rut(_celda(r, COL_RUT)) for _, r in df.iterrows() if not _fila_vacia(r)
    )
    ruts_archivo.pop(None, None)
    # Mismo apoderado con datos distintos en el archivo -> aviso
    apo_datos: dict[str, set] = {}
    for _, r in df.iterrows():
        rut_a = normalizar_rut(_celda(r, "RUT Apoderado"))
        if rut_a:
            apo_datos.setdefault(rut_a, set()).add(
                (clave_texto(_celda(r, "Nombre Apoderado")),
                 normalizar_correo(_celda(r, "Correo Apoderado"))))
    return {
        "cat_map": {clave_texto(c["nombre"]): c["id"] for c in categorias},
        "anio_actual": hoy_chile().year,
        "ruts_bd": {clave_rut(j.get("rut")) for j in (jugadores_existentes or []) if j.get("rut")},
        "ruts_archivo": ruts_archivo,
        "apo_inconsistentes": {k for k, v in apo_datos.items() if len(v) > 1},
    }


_SI = {"si", "s", "x", "yes", "y", "1", "true", "verdadero"}
_NO = {"", "no", "n", "0", "false", "falso"}


def _si_no(valor: str) -> bool | None:
    """'Sí'/'No' (con o sin tilde, vacío = No). None si no se reconoce."""
    v = clave_texto(valor)
    return True if v in _SI else False if v in _NO else None


def _validar_fila(row, ctx) -> tuple[dict | None, list[str], list[str]]:
    """Valida UNA fila. Devuelve (jugador | None, motivos, avisos). Nunca lanza excepción."""
    try:
        motivos: list[str] = []
        avisos: list[str] = []

        nombre = _celda(row, "Nombre Completo")
        if (m := texto_valido(nombre, "el nombre", 120)):
            motivos.append(m)

        rut_txt = _celda(row, COL_RUT)
        rut = normalizar_rut(rut_txt)
        if not rut_txt:
            motivos.append("falta el RUT del jugador")
        elif not rut:
            motivos.append("RUT del jugador inválido (revisa el dígito verificador)")
        elif ctx["ruts_archivo"].get(rut, 0) > 1:
            motivos.append("RUT del jugador repetido en el archivo")
        elif clave_rut(rut) in ctx["ruts_bd"]:
            motivos.append("el jugador ya está registrado en el sistema")

        cat_nombre = _celda(row, "Categoria")
        cat_id = ctx["cat_map"].get(clave_texto(cat_nombre)) if cat_nombre else None
        if not cat_nombre:
            motivos.append("falta la categoría")
        elif cat_id is None:
            motivos.append(f"la categoría «{cat_nombre}» no existe")

        anio_txt = _celda(row, "Anio Nacimiento")
        anio = entero(anio_txt, 1990, ctx["anio_actual"])
        if not anio_txt:
            motivos.append("falta el año de nacimiento")
        elif anio is None:
            motivos.append(f"año de nacimiento inválido (año entero entre 1990 y {ctx['anio_actual']})")

        apo_nombre = _celda(row, "Nombre Apoderado")
        if (m := texto_valido(apo_nombre, "el nombre del apoderado", 120)):
            motivos.append(m)

        apo_txt = _celda(row, "RUT Apoderado")
        apo_rut = normalizar_rut(apo_txt)
        if not apo_txt:
            motivos.append("falta el RUT del apoderado")
        elif not apo_rut:
            motivos.append("RUT del apoderado inválido (revisa el dígito verificador)")
        elif rut and apo_rut == rut:
            motivos.append("el RUT del apoderado no puede ser igual al del jugador")
        elif apo_rut in ctx["apo_inconsistentes"]:
            avisos.append("el mismo apoderado aparece con nombre o correo distinto en otra fila; se guardará el último")

        tel = normalizar_telefono(_celda(row, "Telefono Apoderado"))
        if not _celda(row, "Telefono Apoderado"):
            motivos.append("falta el teléfono del apoderado")
        elif not tel:
            motivos.append("teléfono del apoderado inválido (ej: +56912345678)")

        tel_e = normalizar_telefono(_celda(row, "Telefono Emergencia"))
        if not _celda(row, "Telefono Emergencia"):
            motivos.append("falta el teléfono de emergencia")
        elif not tel_e:
            motivos.append("teléfono de emergencia inválido (ej: +56912345678)")

        correo = normalizar_correo(_celda(row, "Correo Apoderado"))
        if not _celda(row, "Correo Apoderado"):
            motivos.append("falta el correo del apoderado")
        elif not correo:
            motivos.append("el correo del apoderado no es válido")

        mat_pagada = _si_no(_celda(row, "Matricula Pagada"))
        if mat_pagada is None:
            motivos.append("«Matricula Pagada» debe ser Sí o No")
        unif_entregado = _si_no(_celda(row, "Uniforme Entregado"))
        if unif_entregado is None:
            motivos.append("«Uniforme Entregado» debe ser Sí o No")

        if motivos:
            return None, motivos, avisos
        return {
            "_matricula_pagada": bool(mat_pagada), "_uniforme_entregado": bool(unif_entregado),
            "rut": rut, "nombre": nombre, "fecha_nacimiento": f"{anio}-01-01",
            "categoria_id": cat_id, "estado": "Activo",
            "apoderado_nombre": apo_nombre, "apoderado_rut": apo_rut,
            "apoderado_telefono": tel, "telefono_emergencia": tel_e,
            "apoderado_correo": correo,
        }, [], avisos
    except Exception as e:  # noqa: BLE001 - una fila rara nunca debe tumbar la pantalla
        logger.exception(f"Error inesperado validando fila: {e}")
        return None, ["dato no reconocido en la fila; revísala"], []


def _revisar_carga(df, categorias, jugadores_existentes=None):
    """Devuelve (lista_validos, df_problemas, df_avisos)."""
    ctx = _contexto(df, categorias, jugadores_existentes)
    validos, problemas, avisos = [], [], []
    for pos, (idx, row) in enumerate(df.iterrows(), start=1):
        if _fila_vacia(row):
            continue
        fila = fila_de(idx, pos)
        jugador, motivos, avs = _validar_fila(row, ctx)
        nombre = _celda(row, "Nombre Completo") or "(sin nombre)"
        if motivos:
            problemas.append({"Fila Excel": fila, "Jugador": nombre,
                              "Campos con problema": "; ".join(motivos)})
        else:
            jugador["_fila"] = fila
            validos.append(jugador)
        if avs:
            avisos.append({"Fila Excel": fila, "Jugador": nombre, "Aviso": "; ".join(avs)})
    return validos, pd.DataFrame(problemas), pd.DataFrame(avisos)


def _cb_guardar_jugadores(validos: list[dict], huella: str) -> None:
    """Callback del botón Guardar. Idempotente frente a doble clic."""
    ss = st.session_state
    if ss.get("carga_jug_huella_guardada") == huella or ss.get("carga_jug_guardando"):
        return
    ss["carga_jug_guardando"] = True
    try:
        from backend.carga_lote import guardar_jugadores_lote
        guardados, fallidos = guardar_jugadores_lote(validos)
    except Exception as e:  # noqa: BLE001
        logger.exception(f"Error inesperado en carga masiva de jugadores: {e}")
        guardados, fallidos = 0, [("todas", "error inesperado al guardar; intenta de nuevo")]
    finally:
        ss["carga_jug_guardando"] = False
    if guardados:
        ss["carga_jug_huella_guardada"] = huella
        from backend.notificaciones import notificar_carga_masiva
        notificar_carga_masiva("jugadores", guardados)
    ss["carga_jug_resultado"] = {"guardados": guardados,
                                 "fallidos": [{"Fila Excel": f, "Motivo": m} for f, m in fallidos]}


def _cargar_df(archivo):
    """Lee el Excel subido. Devuelve (df, error, aviso, info). Nunca lanza excepción."""
    # Las columnas Sí/No del final son opcionales: un archivo sin ellas también sirve
    return leer_excel(archivo, NOMBRES_COLUMNAS, alias=ALIAS_JUGADORES,
                      nombre_hoja="Jugadores", max_filas=MAX_FILAS,
                      requeridas=COLUMNAS_OBLIGATORIAS)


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


def _render_carga_masiva_jugadores(categorias, jugadores_todos) -> None:
    with st.container(border=True):
        st.subheader(":material/upload_file: Carga Masiva de Jugadores")
        st.caption("Sube un archivo Excel para agregar o registrar múltiples jugadores rápidamente.")

        _step(1, "Descarga la plantilla",
              "Incluye categorías como lista desplegable, columna <b>resultado_validacion</b> en vivo "
              "(OK en verde o error en rojo) e instrucciones. Se genera actualizada cada vez.")
        try:
            st.download_button(
                label=":material/download: Descargar Plantilla Oficial",
                data=generar_plantilla_jugadores(categorias, jugadores_existentes=jugadores_todos),
                file_name="Plantilla_Jugadores.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
        except Exception as e:  # noqa: BLE001
            logger.error(f"Error al generar plantilla: {e}")
            st.error("No se pudo generar la plantilla. Intenta recargar la página.", icon=":material/error:")

        res = st.session_state.pop("carga_jug_resultado", None)
        if res:
            if res["guardados"]:
                st.success(f"Se guardaron {res['guardados']} jugador(es) correctamente.",
                           icon=":material/check_circle:")
            if res["fallidos"]:
                st.warning(f"{len(res['fallidos'])} fila(s) no se guardaron:", icon=":material/warning:")
                st.dataframe(pd.DataFrame(res["fallidos"]), width="stretch", hide_index=True)

        _step(2, "Sube el Excel completado")
        archivo = st.file_uploader("Selecciona el archivo (.xlsx)", type=["xlsx"], key="up_jug_excel")
        if archivo is None:
            return

        huella = huella_archivo(archivo)
        if huella and huella == st.session_state.get("carga_jug_huella_guardada"):
            st.info("Este archivo ya se guardó. Para cargar otro, quítalo y sube uno nuevo.",
                    icon=":material/task_alt:")
            return

        df_base, error, aviso, info = _cargar_df(archivo)
        for m in info:
            st.info(m, icon=":material/info:")
        if error:
            st.error(error, icon=":material/error:")
            return
        if aviso:
            st.warning(aviso, icon=":material/warning:")
            return

        _step(3, "Revisa, corrige y guarda",
              "Puedes editar cualquier celda aquí mismo. "
              "Todos los campos son obligatorios. «Fila Excel» es la fila de tu archivo.")

        opciones = [c["nombre"] for c in categorias]
        extras = [v for v in df_base["Categoria"].unique() if v and v not in opciones]
        df_editado = st.data_editor(
            df_base, key=f"carga_editor_{huella[:12]}", width="stretch",
            num_rows="dynamic", hide_index=False,
            column_config={
                "_index": st.column_config.Column(COL_FILA, disabled=True, width="small"),
                "Categoria": st.column_config.SelectboxColumn(
                    "Categoria", options=opciones + extras, width="medium"),
            })

        validos, df_problemas, df_avisos = _revisar_carga(df_editado, categorias, jugadores_todos)

        cA, cB = st.columns(2)
        cA.metric("Listas para guardar", len(validos))
        cB.metric("Con problemas", len(df_problemas))

        if not df_problemas.empty:
            st.warning("Estas filas tienen problemas y NO se guardarán. Corrígelas en la tabla de arriba:",
                       icon=":material/warning:")
            st.dataframe(df_problemas, width="stretch", hide_index=True)
        if not df_avisos.empty:
            st.info("Revisa estos avisos (no impiden guardar):", icon=":material/info:")
            st.dataframe(df_avisos, width="stretch", hide_index=True)

        # El guardado corre en un callback: Streamlit no lo interrumpe si llega
        # un segundo clic, y el candado evita que ese clic vuelva a insertar.
        st.button(f"Guardar {len(validos)} jugador(es)", type="primary", width="stretch",
                  disabled=not validos, key="btn_guardar_jug_masivo",
                  help=None if validos else "No hay filas válidas aún.",
                  on_click=_cb_guardar_jugadores, args=(validos, huella))


def render_plantillas() -> None:
    """Modulo: listado general de jugadores inscritos (solo Administrador)."""

    # Verificación de permisos
    if not verificar_permisos("Plantillas"):
        return


    st.title(":material/table: Plantillas y Registros")
    
    # Contenedor SIEMPRE presente: si el mensaje se dibujara solo a veces, las
    # pestañas de abajo cambiarían de posición entre recargas y, como tienen key,
    # el navegador dejaba copias viejas apiladas (pestañas duplicadas).
    with st.container():
        if "msg_jugador_exito" in st.session_state:
            st.success(st.session_state.msg_jugador_exito)
            del st.session_state.msg_jugador_exito

    jugadores_todos = obtener_jugadores()
    categorias = obtener_categorias()

    if not jugadores_todos:
        st.info("Aún no hay jugadores registrados. Regístralos uno a uno o usa la carga masiva.")
        _render_carga_masiva_jugadores(categorias, [])
        return

    tab1, tab2, tab3 = st.tabs(["Listado General", "Modificar Jugadores", "Carga Masiva (Excel)"],
                               key="tabs_plantillas", on_change="rerun")

    with tab1:
        with st.container(border=True):
            st.subheader(":material/analytics: Resumen")
            m1, m2, m3 = st.columns(3)
            m1.metric("Total Jugadores", len(jugadores_todos))
            m2.metric("Categorias activas", len(categorias))
            activos = len([j for j in jugadores_todos if j.get("estado") != "Inactivo"])
            inactivos = len(jugadores_todos) - activos
            # La 3a tarjeta se adapta al filtro de Estado elegido. Se lee el
            # valor guardado del selectbox (que abajo lleva key); en el primer
            # render aun no existe, asi que por defecto muestra los activos.
            estado_sel = st.session_state.get("pl_filtro_estado", "Activos")
            if estado_sel == "Inactivos":
                m3.metric("Jugadores Inactivos", inactivos)
            elif estado_sel == "Todos":
                m3.metric("Jugadores (Todos)", len(jugadores_todos))
            else:
                m3.metric("Jugadores Activos", activos)

            c_f1, c_f2 = st.columns(2)
            with c_f1:
                filtro_estado = st.selectbox("Estado", ["Activos", "Inactivos", "Todos"], key="pl_filtro_estado")
            with c_f2:
                filtro_categoria = st.selectbox("Filtrar por categoria", ["Todas"] + categorias, format_func=format_cat)

        jugadores_tabla = jugadores_todos
        if filtro_estado == "Activos":
            jugadores_tabla = [j for j in jugadores_tabla if j.get("estado") != "Inactivo"]
        elif filtro_estado == "Inactivos":
            jugadores_tabla = [j for j in jugadores_tabla if j.get("estado") == "Inactivo"]

        if filtro_categoria != "Todas":
            jugadores_tabla = [j for j in jugadores_tabla if j.get("categoria") == filtro_categoria["nombre"]]
            profesor_cat = filtro_categoria.get("profesor_nombre", "Sin asignar")
            st.caption(f"Profesor a cargo de {filtro_categoria['nombre']}: {profesor_cat or 'Sin asignar'}")

        if not jugadores_tabla:
            st.warning("No hay jugadores registrados con estos filtros todavia.")
        else:
            with st.container(border=True):
                st.subheader(":material/list: Listado de Jugadores")
                df = pd.DataFrame(jugadores_tabla)
                
                columnas_db = ["nombre", "rut", "categoria", "estado", "apoderado_nombre", "apoderado_telefono"]
                df = df[[col for col in columnas_db if col in df.columns]]
                
                if "estado" in df.columns:
                    df["estado"] = df["estado"].fillna("Activo")
                else:
                    df["estado"] = "Activo"
                
                df = df.rename(columns={
                    "nombre": "Nombre",
                    "rut": "RUT",
                    "categoria": "Categoria",
                    "estado": "Estado",
                    "apoderado_nombre": "Apoderado",
                    "apoderado_telefono": "Telefono Apoderado"
                })

                st.dataframe(df, width="stretch", hide_index=True)

                st.write("")
                st.download_button(
                    label=":material/download: Descargar Listado en Excel",
                    data=exportar_excel_corporativo(
                        {"Jugadores": df},
                        titulo="Listado de Jugadores",
                    ),
                    file_name="Listado_Jugadores.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary"
                )

    with tab2:
        with st.container(border=True):
            st.subheader(":material/manage_accounts: Modificar Jugador")
            st.write("Selecciona un jugador para actualizar su categoría, nombre, etc. o para eliminarlo.")
            
            opciones_jugadores = {f"{j.get('rut', 'Sin RUT')} - {j.get('nombre', 'Sin Nombre')}": j for j in jugadores_todos}
            jugador_sel_str = st.selectbox(
                "Buscar y Seleccionar Jugador", 
                options=list(opciones_jugadores.keys()), 
                index=None, 
                placeholder="Escribe el nombre o RUT..."
            )
            
            if jugador_sel_str:
                j_data = opciones_jugadores[jugador_sel_str]
                
                j_data_rut = j_data.get('rut', 'sin-rut')
                j_data_nombre = j_data.get('nombre', 'Sin Nombre')
                with st.form(f"form_editar_{j_data_rut}"):
                    st.markdown(f"**Editando a:** {j_data_nombre} (RUT: {j_data_rut})")
                    
                    st.markdown("---")
                    st.markdown("#### Datos del Jugador")
                    c1, c2 = st.columns(2)
                    with c1:
                        nuevo_nombre = st.text_input("Nombre Completo *", value=j_data_nombre)
                        fecha_nac = j_data.get("fecha_nacimiento")
                        try:
                            anio_actual = int(str(fecha_nac).split("-")[0]) if fecha_nac else 2014
                        except:
                            anio_actual = 2014
                        nuevo_anio = st.number_input("Año de Nacimiento *", value=int(anio_actual), step=1)
                    
                    with c2:
                        # Sin categoría -> selector vacío (antes mostraba la primera de la
                        # lista y al guardar el jugador se movía ahí sin querer).
                        idx_cat = next((i for i, c in enumerate(categorias) if c.get("id") == j_data.get("categoria_id")), None)
                        nueva_categoria = st.selectbox("Categoría *", categorias, index=idx_cat, format_func=format_cat,
                                                       placeholder="Sin categoría: elige una")
                    
                    st.markdown("#### Datos del Apoderado")
                    c3, c4 = st.columns(2)
                    with c3:
                        nuevo_apo_nombre = st.text_input("Nombre del Apoderado *", value=j_data.get("apoderado_nombre", ""))
                        nuevo_apo_tel = st.text_input("Teléfono Apoderado *", value=j_data.get("apoderado_telefono", ""))
                        nuevo_tel_emergencia = st.text_input("Teléfono de Emergencia *", value=j_data.get("telefono_emergencia", ""))
                    with c4:
                        nuevo_apo_rut = st.text_input("RUT Apoderado *", value=j_data.get("apoderado_rut", ""))
                        nuevo_apo_correo = st.text_input("Correo Apoderado (Opcional)", value=j_data.get("apoderado_correo", ""))

                    st.markdown("---")
                    c5, c6 = st.columns(2)
                    with c5:
                        btn_guardar = st.form_submit_button("Guardar Cambios", type="primary", width="stretch")
                    
                    es_inactivo = j_data.get("estado") == "Inactivo"
                    
                    with c6:
                        if es_inactivo:
                            btn_activar = st.form_submit_button("Restaurar (Activar)", type="primary", width="stretch")
                            btn_eliminar = False
                        else:
                            btn_eliminar = st.form_submit_button("Dar de Baja (Inactivar)", type="secondary", width="stretch")
                            btn_activar = False
                        
                    if btn_guardar:
                        nuevos_datos = {
                            "nombre": " ".join(nuevo_nombre.split()),
                            "fecha_nacimiento": f"{int(nuevo_anio)}-01-01",
                            "categoria_id": nueva_categoria["id"] if isinstance(nueva_categoria, dict) else None,
                            "apoderado_nombre": " ".join(nuevo_apo_nombre.split()),
                            "apoderado_telefono": nuevo_apo_tel.strip(),
                            "telefono_emergencia": nuevo_tel_emergencia.strip(),
                            "apoderado_rut": normalizar_rut_simple(nuevo_apo_rut),
                            "apoderado_correo": nuevo_apo_correo.strip().lower()
                        }
                        campos_obligatorios = [nuevo_nombre, nuevo_apo_nombre, nuevo_apo_tel, nuevo_tel_emergencia, nuevo_apo_rut]

                        # Calidad de datos: solo se exige a lo que el usuario CAMBIÓ,
                        # para no bloquear la edición de fichas antiguas con datos
                        # legados (nombres de una palabra, teléfonos fijos, etc.).
                        def _cambio(nuevo: str, previo) -> bool:
                            return " ".join(str(nuevo or "").split()) != " ".join(str(previo or "").split())

                        errores_form = []
                        if _cambio(nuevo_nombre, j_data_nombre):
                            e = validar_nombre_completo(nuevo_nombre, "El nombre del jugador")
                            if e:
                                errores_form.append(e)
                        if _cambio(nuevo_apo_nombre, j_data.get("apoderado_nombre")):
                            e = validar_nombre_completo(nuevo_apo_nombre, "El nombre del apoderado")
                            if e:
                                errores_form.append(e)
                        if _cambio(nuevo_apo_tel, j_data.get("apoderado_telefono")):
                            e = validar_celular_chileno(nuevo_apo_tel, "El teléfono del apoderado")
                            if e:
                                errores_form.append(e)
                            else:
                                nuevos_datos["apoderado_telefono"] = formatear_celular_chileno(nuevo_apo_tel)
                        if _cambio(nuevo_tel_emergencia, j_data.get("telefono_emergencia")):
                            e = validar_celular_chileno(nuevo_tel_emergencia, "El teléfono de emergencia")
                            if e:
                                errores_form.append(e)
                            else:
                                nuevos_datos["telefono_emergencia"] = formatear_celular_chileno(nuevo_tel_emergencia)
                        if nuevo_apo_correo.strip() and _cambio(nuevo_apo_correo, j_data.get("apoderado_correo")) \
                                and not correo_valido(nuevo_apo_correo):
                            errores_form.append("El correo del apoderado no es válido (ej: nombre@dominio.cl).")
                        # El RUT del apoderado se valida en actualizar_jugador solo si cambió

                        if not all(str(c).strip() for c in campos_obligatorios):
                            st.error("Los campos marcados con * son obligatorios.", icon=":material/error:")
                        elif errores_form:
                            for e in errores_form:
                                st.error(e, icon=":material/error:")
                        elif actualizar_jugador(j_data["id"], nuevos_datos):
                            st.session_state.msg_jugador_exito = f"Datos de {nuevo_nombre} actualizados correctamente."
                            obtener_jugadores.clear()
                            st.rerun()
                            
                    if btn_eliminar:
                        if eliminar_jugador(j_data["id"]):
                            st.session_state.msg_jugador_exito = f"Jugador {j_data['nombre']} ha sido dado de baja."
                            obtener_jugadores.clear()
                            st.rerun()
                            
                    if btn_activar and not isinstance(nueva_categoria, dict):
                        st.error("Elige la categoría a la que vuelve el jugador antes de restaurarlo.", icon=":material/error:")
                    elif btn_activar:
                        if activar_jugador(j_data["id"], nueva_categoria["id"] if isinstance(nueva_categoria, dict) else None):
                            st.session_state.msg_jugador_exito = f"Jugador {j_data['nombre']} ha sido restaurado exitosamente."
                            obtener_jugadores.clear()
                            st.rerun()

    with tab3:
        _render_carga_masiva_jugadores(categorias, jugadores_todos)

if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_plantillas()
