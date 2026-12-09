"""
=============================================================================
 MODULO: REGISTRO DE JUGADOR
=============================================================================
Modulo: alta de un nuevo jugador y su apoderado (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""



from datetime import date

import streamlit as st

from backend.database import obtener_categorias, guardar_jugador


from backend.utils import validar_rut, verificar_permisos


def render_registro() -> None:
    """Modulo: alta de un nuevo jugador y su apoderado (solo Administrador)."""

    # Verificación de permisos
    if not verificar_permisos("Registrar Jugador"):
        return


    st.title(":material/person_add: Registrar Nuevo Jugador")

    categorias_disponibles = obtener_categorias()
    if not categorias_disponibles:
        st.warning("Todavia no hay categorias creadas. Ve al modulo Categorias y crea al menos una (por ejemplo, Sub-12) antes de registrar jugadores.")
        opciones_categoria = ["— Crea una categoria primero —"]
    else:
        opciones_categoria = categorias_disponibles

    if "form_key_registro" not in st.session_state:
        st.session_state["form_key_registro"] = 0
        
    if "msg_exito_registro" in st.session_state:
        st.success(st.session_state.msg_exito_registro)
        del st.session_state.msg_exito_registro

    # La categoria va fuera del form para que el profesor asignado se actualice al cambiarla
    with st.container(border=True):
        categoria_sel = st.selectbox(
            "Categoria *",
            opciones_categoria,
            format_func=lambda x: x["nombre"] if isinstance(x, dict) else x,
            disabled=not categorias_disponibles,
            key="registro_categoria_sel",
        )
        if categorias_disponibles and isinstance(categoria_sel, dict):
            st.info(f"El jugador será asignado al profesor: {categoria_sel.get('profesor_nombre', 'Sin asignar')}")

    k = st.session_state["form_key_registro"]
    k_rut_j, k_rut_a = f"reg_rut_j_{k}", f"reg_rut_a_{k}"

    # Marca en rojo el borde de un RUT mal escrito mientras se escribe
    def _css_rojo(key: str, valor: str) -> str:
        if valor.strip() and not validar_rut(valor):
            return f".st-key-{key} input {{ border: 1px solid #e53935 !important; box-shadow: 0 0 0 1px #e53935 !important; }}"
        return ""

    css = _css_rojo(k_rut_j, st.session_state.get(k_rut_j, "")) + _css_rojo(k_rut_a, st.session_state.get(k_rut_a, ""))
    if css:
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    def _aviso_rut(valor: str) -> None:
        if valor.strip() and not validar_rut(valor):
            st.caption(":red[RUT inválido. Formato: 8 dígitos + guion + dígito o K (ej: 21988505-9)]")

    # Seccion 1: Datos del Jugador
    with st.container(border=True):
        st.subheader(":material/sports_soccer: Datos del Jugador")
        c1, c2 = st.columns(2)
        with c1:
            rut_jugador = st.text_input("RUT del Jugador *", placeholder="21988505-9", key=k_rut_j)
            _aviso_rut(rut_jugador)
            nombre_jugador = st.text_input("Nombre Completo *", placeholder="Nombre y apellidos", key=f"reg_nom_j_{k}")
        with c2:
            anio_nacimiento = st.number_input(
                "Año de Nacimiento *",
                min_value=2005, max_value=date.today().year, value=2014, step=1,
                key=f"reg_anio_{k}",
            )

    # Seccion 2: Datos del Apoderado
    with st.container(border=True):
        st.subheader(":material/family_restroom: Datos del Apoderado")
        c3, c4 = st.columns(2)
        with c3:
            rut_apoderado = st.text_input("RUT del Apoderado *", placeholder="12345678-9", key=k_rut_a)
            _aviso_rut(rut_apoderado)
            nombre_apoderado = st.text_input("Nombre del Apoderado *", placeholder="Nombre y apellidos", key=f"reg_nom_a_{k}")
            correo_apoderado = st.text_input("Correo Electrónico", placeholder="Opcional", key=f"reg_correo_{k}")
        with c4:
            telefono_apoderado = st.text_input("Teléfono del Apoderado *", placeholder="+56 9 1234 5678", key=f"reg_tel_{k}")
            telefono_emergencia = st.text_input("Teléfono de Emergencia *", placeholder="+56 9 8765 4321", key=f"reg_tel_e_{k}")

    campos_obligatorios = [
        rut_jugador, nombre_jugador, rut_apoderado, nombre_apoderado,
        telefono_apoderado, telefono_emergencia,
    ]
    ruts_validos = validar_rut(rut_jugador) and validar_rut(rut_apoderado)
    completo = all(str(c).strip() for c in campos_obligatorios)

    if not ruts_validos and (rut_jugador.strip() or rut_apoderado.strip()):
        st.warning("No se puede guardar hasta que ambos RUT sean válidos.", icon=":material/warning:")

    enviado = st.button(
        "Guardar Registro Completo", type="primary", width="stretch",
        disabled=not categorias_disponibles or not ruts_validos,
    )

    if enviado:
        if not completo:
            st.error("Por favor completa todos los campos obligatorios (*).", icon=":material/error:")
        else:
            jugador = {
                "rut": rut_jugador.strip(),
                "nombre": nombre_jugador.strip(),
                "fecha_nacimiento": f"{int(anio_nacimiento)}-01-01",
                "categoria_id": categoria_sel["id"] if isinstance(categoria_sel, dict) else None,
                "estado": "Activo",
                "apoderado_rut": rut_apoderado.strip(),
                "apoderado_nombre": nombre_apoderado.strip(),
                "apoderado_telefono": telefono_apoderado.strip(),
                "apoderado_correo": correo_apoderado.strip(),
                "telefono_emergencia": telefono_emergencia.strip(),
            }
            if guardar_jugador(jugador):
                cat_nombre = categoria_sel["nombre"] if isinstance(categoria_sel, dict) else "Sin categoría"
                st.session_state.msg_exito_registro = f"Jugador {nombre_jugador} registrado correctamente en la categoría {cat_nombre}."
                from backend.notificaciones import notificar_jugador_registrado
                notificar_jugador_registrado(nombre_jugador, cat_nombre)
                st.session_state.form_key_registro += 1
                st.rerun()

if __name__ == '__main__':
    import streamlit as st
    if 'authenticated' not in st.session_state or not st.session_state.authenticated:
        st.switch_page('app.py')
    else:
        render_registro()
