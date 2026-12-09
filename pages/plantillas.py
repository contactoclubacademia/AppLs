"""
=============================================================================
 MODULO: PLANTILLAS Y REGISTROS
=============================================================================
Modulo: listado general de jugadores inscritos (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""


import io

import pandas as pd
import streamlit as st

from backend.database import (obtener_jugadores, obtener_categorias,
                      actualizar_jugador, eliminar_jugador, activar_jugador)
from backend.utils import format_cat, verificar_permisos
from backend.plantilla_excel import (generar_plantilla_jugadores,
                      NOMBRES_COLUMNAS, MAX_FILAS)


def _limpiar_valor(valor):
    """Normaliza un valor de celda a texto limpio para mostrar/editar.

    Convierte 2014.0 -> "2014", NaN/None -> "" y recorta espacios. No inventa
    datos: lo que está vacío queda vacío.
    """
    if valor is None:
        return ""
    if isinstance(valor, float):
        if pd.isna(valor):
            return ""
        return str(int(valor)) if valor.is_integer() else str(valor)
    texto = str(valor).strip()
    return "" if texto.lower() == "nan" else texto


def _celda(row, col, defecto=""):
    """Lee una celda del DataFrame tolerando NaN/None y la devuelve limpia."""
    return _limpiar_valor(row.get(col, defecto))


def _fila_vacia(row) -> bool:
    """True si la fila no tiene ningún dato en las columnas de la plantilla."""
    return all(not _celda(row, col) for col in NOMBRES_COLUMNAS)


def _validar_fila(row, cat_map, anio_actual):
    """Valida UNA fila. TODOS los campos son obligatorios (no se inventa nada).

    Devuelve (jugador_dict | None, motivos). Si motivos tiene algo, el jugador
    es None y no debe guardarse.
    """
    from backend.utils import validar_rut

    nombre_str = _celda(row, "Nombre Completo")
    rut_str = _celda(row, "RUT (Ej: 12345678-9)")
    cat_nombre = _celda(row, "Categoria")
    anio_raw = _celda(row, "Anio Nacimiento")
    apo_nombre = _celda(row, "Nombre Apoderado")
    apo_rut = _celda(row, "RUT Apoderado")
    apo_tel = _celda(row, "Telefono Apoderado")
    tel_emerg = _celda(row, "Telefono Emergencia")
    apo_correo = _celda(row, "Correo Apoderado")

    motivos = []
    if not nombre_str:
        motivos.append("falta el nombre")
    if not rut_str:
        motivos.append("falta el RUT del jugador")
    elif not validar_rut(rut_str):
        motivos.append("RUT del jugador inválido (usa 12345678-9, sin puntos)")

    cat_id = cat_map.get(cat_nombre.lower()) if cat_nombre else None
    if not cat_nombre:
        motivos.append("falta la categoría")
    elif cat_id is None:
        motivos.append(f"la categoría «{cat_nombre}» no existe")

    anio = None
    if not anio_raw:
        motivos.append("falta el año de nacimiento")
    else:
        try:
            anio = int(float(anio_raw))
            if anio < 1990 or anio > anio_actual:
                motivos.append(f"año fuera de rango (1990-{anio_actual})")
                anio = None
        except (ValueError, TypeError):
            motivos.append("año de nacimiento no es un número")

    if not apo_nombre:
        motivos.append("falta el nombre del apoderado")
    if not apo_rut:
        motivos.append("falta el RUT del apoderado")
    elif not validar_rut(apo_rut):
        motivos.append("RUT del apoderado inválido")
    if not apo_tel:
        motivos.append("falta el teléfono del apoderado")
    if not tel_emerg:
        motivos.append("falta el teléfono de emergencia")
    if not apo_correo:
        motivos.append("falta el correo del apoderado")
    elif "@" not in apo_correo or "." not in apo_correo:
        motivos.append("el correo del apoderado no es válido")

    if motivos:
        return None, motivos

    jugador = {
        "rut": rut_str,
        "nombre": nombre_str,
        "fecha_nacimiento": f"{anio}-01-01",
        "categoria_id": cat_id,
        "estado": "Activo",
        "apoderado_nombre": apo_nombre,
        "apoderado_rut": apo_rut,
        "apoderado_telefono": apo_tel,
        "telefono_emergencia": tel_emerg,
        "apoderado_correo": apo_correo,
    }
    return jugador, []


def _revisar_carga(df, categorias):
    """Revisa el DataFrame y devuelve (n_listas, df_problemas).

    df_problemas tiene columnas: Fila, Jugador, Campos con problema.
    Las filas totalmente vacías no cuentan ni como listas ni como problema.
    """
    from datetime import datetime

    cat_map = {c["nombre"].strip().lower(): c["id"] for c in categorias}
    anio_actual = datetime.now().year

    listas = 0
    problemas = []
    for index, row in df.iterrows():
        if _fila_vacia(row):
            continue
        jugador, motivos = _validar_fila(row, cat_map, anio_actual)
        if motivos:
            problemas.append({
                "Fila": int(index) + 1,  # posición en la lista (1 = primera)
                "Jugador": _celda(row, "Nombre Completo") or "(sin nombre)",
                "Campos con problema": "; ".join(motivos),
            })
        else:
            listas += 1
    return listas, pd.DataFrame(problemas)


def _procesar_carga_masiva(df_subido, categorias) -> None:
    """Guarda en la BD solo las filas válidas. No inventa ni completa campos."""
    from datetime import datetime

    from backend.database import guardar_jugador, obtener_jugadores

    cat_map = {c["nombre"].strip().lower(): c["id"] for c in categorias}
    anio_actual = datetime.now().year

    exitosos = 0
    omitidos = []

    with st.spinner("Guardando jugadores en la base de datos..."):
        for index, row in df_subido.iterrows():
            if _fila_vacia(row):
                continue
            fila_excel = int(index) + 1
            nombre_str = _celda(row, "Nombre Completo")
            jugador, motivos = _validar_fila(row, cat_map, anio_actual)

            if motivos:
                omitidos.append({
                    "Fila": fila_excel, "Jugador": nombre_str or "(sin nombre)",
                    "Campos con problema": "; ".join(motivos),
                })
                continue

            try:
                if guardar_jugador(jugador):
                    exitosos += 1
                else:
                    omitidos.append({
                        "Fila": fila_excel, "Jugador": nombre_str,
                        "Campos con problema": "no se pudo guardar (quizá el RUT ya existe)",
                    })
            except Exception as e:
                logger = __import__("logging").getLogger(__name__)
                logger.error(f"Error fila {fila_excel}: {e}")
                omitidos.append({
                    "Fila": fila_excel, "Jugador": nombre_str,
                    "Campos con problema": "error inesperado al guardar",
                })

    if exitosos > 0:
        obtener_jugadores.clear()
        st.success(f"Se guardaron {exitosos} jugador(es) correctamente.",
                   icon=":material/check_circle:")
    if omitidos:
        st.warning(f"{len(omitidos)} fila(s) no se guardaron:", icon=":material/warning:")
        st.dataframe(pd.DataFrame(omitidos), width="stretch", hide_index=True)
    if exitosos == 0 and not omitidos:
        st.warning("No había filas con datos para guardar.", icon=":material/warning:")


def _cargar_df(archivo):
    """Lee el Excel subido y valida su estructura.

    Devuelve (df, error, aviso). Si error != None el archivo no sirve y df es
    None. Pensada para resistir lo que sea: hoja borrada, columnas eliminadas,
    encabezados renombrados, archivo dañado, vacío, etc. Nunca lanza excepción.
    """
    # 1) Leer: preferir la hoja "Jugadores"; si no existe, la primera.
    df = None
    try:
        hojas = pd.read_excel(archivo, sheet_name=None)  # dict de todas las hojas
    except Exception as e:
        logger = __import__("logging").getLogger(__name__)
        logger.error(f"Error al leer excel: {e}")
        return None, ("No se pudo leer el archivo. Sube un Excel (.xlsx) generado "
                      "con la plantilla y que no esté dañado."), None

    if isinstance(hojas, dict):
        if not hojas:
            return None, "El archivo no tiene ninguna hoja con datos.", None
        # Elegir la hoja por su CONTENIDO (la que tenga las columnas de la
        # plantilla), sin depender del nombre ni del orden de las hojas.
        df = None
        for datos in hojas.values():
            cols = {str(c).strip() for c in datos.columns}
            if all(col in cols for col in NOMBRES_COLUMNAS):
                df = datos
                break
        if df is None:
            # si ninguna calza, probar por nombre "jugadores"; si no, la primera
            clave = next((k for k in hojas if str(k).strip().lower() == "jugadores"),
                         None)
            df = hojas[clave] if clave is not None else next(iter(hojas.values()))
    else:
        df = hojas

    if df is None:
        return None, "No se pudo leer el contenido del archivo.", None

    # 2) Normalizar encabezados: texto, sin espacios, y columnas duplicadas fuera
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, ~df.columns.duplicated()]

    # 3) ¿Están todas las columnas que la plantilla necesita?
    faltantes = [c for c in NOMBRES_COLUMNAS if c not in df.columns]
    if faltantes:
        return None, (
            "Al archivo le faltan columnas o cambiaron de nombre: "
            + ", ".join(f"«{c}»" for c in faltantes)
            + ". Vuelve a descargar la plantilla y NO borres ni renombres los "
              "encabezados de la fila 1 (hoja «Jugadores»)."), None

    # 4) Dejar solo las columnas de la plantilla, en su orden
    df = df[NOMBRES_COLUMNAS].copy()
    for c in df.columns:
        df[c] = df[c].map(_limpiar_valor)

    # 5) Quitar filas totalmente vacías
    df = df[~df.apply(_fila_vacia, axis=1)].reset_index(drop=True)

    if len(df) == 0:
        return None, None, ("El archivo no tiene filas con datos. Completa la "
                            "plantilla (hoja «Jugadores») y vuelve a subirlo.")
    if len(df) > MAX_FILAS:
        return None, f"El archivo no puede tener más de {MAX_FILAS} registros.", None

    return df, None, None


def render_plantillas() -> None:
    """Modulo: listado general de jugadores inscritos (solo Administrador)."""

    # Verificación de permisos
    if not verificar_permisos("Plantillas"):
        return


    st.title(":material/table: Plantillas y Registros")
    
    if "msg_jugador_exito" in st.session_state:
        st.success(st.session_state.msg_jugador_exito)
        del st.session_state.msg_jugador_exito

    jugadores_todos = obtener_jugadores()
    if not jugadores_todos:
        st.info("Aun no hay jugadores registrados. Ve a Registrar Jugador para comenzar.")
        return

    categorias = obtener_categorias()

    tab1, tab2, tab3 = st.tabs(["Listado General", "Modificar Jugadores", "Carga Masiva (Excel)"])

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
            profesor_cat = filtro_categoria.get("profesor", "Sin asignar")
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
                excel_buffer = io.BytesIO()
                with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                    df.to_excel(writer, index=False, sheet_name="Jugadores")
                
                st.download_button(
                    label=":material/download: Descargar Listado en Excel",
                    data=excel_buffer.getvalue(),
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
                        idx_cat = next((i for i, c in enumerate(categorias) if c["nombre"] == j_data.get("categoria")), 0)
                        nueva_categoria = st.selectbox("Categoría *", categorias, index=idx_cat, format_func=format_cat)
                    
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
                            "nombre": nuevo_nombre.strip(),
                            "fecha_nacimiento": f"{int(nuevo_anio)}-01-01",
                            "categoria_id": nueva_categoria["id"] if isinstance(nueva_categoria, dict) else None,
                            "apoderado_nombre": nuevo_apo_nombre.strip(),
                            "apoderado_telefono": nuevo_apo_tel.strip(),
                            "telefono_emergencia": nuevo_tel_emergencia.strip(),
                            "apoderado_rut": nuevo_apo_rut.strip(),
                            "apoderado_correo": nuevo_apo_correo.strip()
                        }
                        campos_obligatorios = [nuevo_nombre, nuevo_apo_nombre, nuevo_apo_tel, nuevo_tel_emergencia, nuevo_apo_rut]
                        if not all(str(c).strip() for c in campos_obligatorios):
                            st.error("Los campos marcados con * son obligatorios.", icon=":material/error:")
                        elif actualizar_jugador(j_data["id"], nuevos_datos):
                            st.session_state.msg_jugador_exito = f"Datos de {nuevo_nombre} actualizados correctamente."
                            obtener_jugadores.clear()
                            st.rerun()
                            
                    if btn_eliminar:
                        if eliminar_jugador(j_data["id"]):
                            st.session_state.msg_jugador_exito = f"Jugador {j_data['nombre']} ha sido dado de baja."
                            obtener_jugadores.clear()
                            st.rerun()
                            
                    if btn_activar:
                        if activar_jugador(j_data["id"], nueva_categoria["id"] if isinstance(nueva_categoria, dict) else None):
                            st.session_state.msg_jugador_exito = f"Jugador {j_data['nombre']} ha sido restaurado exitosamente."
                            obtener_jugadores.clear()
                            st.rerun()

    with tab3:
        with st.container(border=True):
            st.subheader(":material/upload_file: Carga Masiva de Jugadores")
            st.write("Sube un archivo Excel para agregar o registrar múltiples jugadores rápidamente.")
            
            st.markdown("##### 1. Descarga la plantilla")
            st.caption(
                "La plantilla trae las categorías actuales como lista desplegable, "
                "columna **resultado_validacion** en vivo (OK en verde o error en rojo) "
                "e instrucciones. Se genera actualizada cada vez que la descargas."
            )

            try:
                template_data = generar_plantilla_jugadores(categorias, jugadores_existentes=jugadores_todos)
                st.download_button(
                    label=":material/download: Descargar Plantilla Oficial",
                    data=template_data,
                    file_name="Plantilla_Jugadores.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="secondary",
                )
            except Exception as e:
                logger = __import__("logging").getLogger(__name__)
                logger.error(f"Error al generar plantilla: {e}")
                st.error("No se pudo generar la plantilla. Intenta recargar la página.",
                         icon=":material/error:")

            st.markdown("##### 2. Sube el Excel completado")
            archivo_subido = st.file_uploader("Selecciona el archivo", type=["xlsx", "xls"])

            if archivo_subido is not None:
                df_base, error, aviso = _cargar_df(archivo_subido)

                if error:
                    st.error(error, icon=":material/error:")
                elif aviso:
                    st.warning(aviso, icon=":material/warning:")

                if df_base is not None:
                        st.markdown("##### 3. Revisa, corrige y guarda")
                        st.caption(
                            "Esta es la lista que se va a subir. Puedes editar "
                            "cualquier celda aquí mismo. Todos los campos son obligatorios.")

                        # Categoría como lista desplegable dentro de la tabla
                        config_cols = {}
                        if "Categoria" in df_base.columns:
                            opciones = [c["nombre"] for c in categorias]
                            extras = [v for v in df_base["Categoria"].unique()
                                      if v and v not in opciones]
                            config_cols["Categoria"] = st.column_config.SelectboxColumn(
                                "Categoria", options=opciones + extras, width="medium")

                        df_editado = st.data_editor(
                            df_base, key="carga_editor", width="stretch",
                            num_rows="dynamic", hide_index=True,
                            column_config=config_cols)

                        n_listas, df_problemas = _revisar_carga(df_editado, categorias)

                        cA, cB = st.columns(2)
                        cA.metric("Listas para guardar", n_listas)
                        cB.metric("Con problemas", len(df_problemas))

                        if not df_problemas.empty:
                            st.warning(
                                "Estas filas tienen problemas. Corrígelas en la tabla "
                                "de arriba (indica el campo que falta o está mal):",
                                icon=":material/warning:")
                            st.dataframe(df_problemas, width="stretch", hide_index=True)

                        puede = n_listas > 0
                        if st.button(f"Guardar {n_listas} jugador(es)", type="primary",
                                     width="stretch", disabled=not puede,
                                     help=None if puede else "No hay filas válidas aún."):
                            _procesar_carga_masiva(df_editado, categorias)

if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_plantillas()
