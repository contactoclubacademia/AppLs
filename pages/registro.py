"""
=============================================================================
 MODULO: REGISTRO DE JUGADOR
=============================================================================
Modulo: alta de un nuevo jugador y su apoderado (solo Administrador).
Diseno corporativo: contenedores con borde, botones primary, iconos Material.
=============================================================================
"""



import re
from datetime import date
from backend.utils import hoy_chile

import streamlit as st

from backend.database import obtener_categorias, guardar_jugador


from backend.utils import (
    correo_valido,
    formatear_celular_chileno,
    normalizar_rut_simple,
    validar_celular_chileno,
    validar_nombre_completo,
    validar_rut,
    verificar_permisos,
)


def _rango_anio_categoria(nombre_categoria: str, anio_actual: int):
    """Años de nacimiento esperados para una categoría "Sub-N" / "Sub N" / "SubN".

    Sub-N son los menores de N años en el año en curso: nacidos desde
    (año - N + 1). En la práctica una categoría agrupa dos generaciones, así que
    el rango esperado es (año - N + 1) .. (año - N + 2). Devuelve (desde, hasta, N)
    o None si el nombre no sigue ese patrón ("Juvenil", etc.: sin sugerencia).
    """
    m = re.search(r"sub[\s\-]*(\d{1,2})(?!\d)", str(nombre_categoria or ""), re.IGNORECASE)
    if not m:
        return None
    n = int(m.group(1))
    return anio_actual - n + 1, anio_actual - n + 2, n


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
        if valor.strip() and not validar_rut(normalizar_rut_simple(valor)):
            return f".st-key-{key} input {{ border: 1px solid #e53935 !important; box-shadow: 0 0 0 1px #e53935 !important; }}"
        return ""

    css = _css_rojo(k_rut_j, st.session_state.get(k_rut_j, "")) + _css_rojo(k_rut_a, st.session_state.get(k_rut_a, ""))
    if css:
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    def _aviso_rut(valor: str) -> None:
        if valor.strip() and not validar_rut(normalizar_rut_simple(valor)):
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
            # Sugerencia según la categoría ("Sub-12" -> nacidos 2015-2016). La key
            # incluye el id de la categoría: al cambiarla, el widget es "nuevo" y
            # toma el valor sugerido como default (si no, Streamlit conservaría el
            # valor que quedó del widget anterior).
            anio_hoy = hoy_chile().year
            cat_id = categoria_sel.get("id", "x") if isinstance(categoria_sel, dict) else "x"
            cat_nombre = categoria_sel.get("nombre", "") if isinstance(categoria_sel, dict) else ""
            rango = _rango_anio_categoria(cat_nombre, anio_hoy)
            anio_defecto = 2014
            if rango:
                anio_defecto = max(2005, min(anio_hoy, rango[0]))
            anio_nacimiento = st.number_input(
                "Año de Nacimiento *",
                min_value=2005, max_value=anio_hoy, value=anio_defecto, step=1,
                key=f"reg_anio_{k}_{cat_id}",
            )
            if rango:
                st.caption(
                    f"Categoría Sub-{rango[2]}: lo esperado es haber nacido en {rango[0]} o {rango[1]}."
                )
                if not (rango[0] <= int(anio_nacimiento) <= rango[1]):
                    st.warning(
                        f"El año {int(anio_nacimiento)} no calza con la categoría {cat_nombre} "
                        f"({rango[0]}–{rango[1]}). Puedes guardarlo igual si es correcto.",
                        icon=":material/warning:",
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
    # Se acepta con puntos o sin guion (12.345.678-5 / 123456785): se guarda normalizado
    ruts_validos = validar_rut(normalizar_rut_simple(rut_jugador)) and validar_rut(normalizar_rut_simple(rut_apoderado))
    completo = all(str(c).strip() for c in campos_obligatorios)

    if not ruts_validos and (rut_jugador.strip() or rut_apoderado.strip()):
        st.warning("No se puede guardar hasta que ambos RUT sean válidos.", icon=":material/warning:")

    enviado = st.button(
        "Guardar Registro Completo", type="primary", width="stretch",
        disabled=not categorias_disponibles or not ruts_validos,
    )

    if enviado:
        # Validaciones de calidad de datos (mismas reglas que el formulario público)
        errores = [e for e in (
            validar_nombre_completo(nombre_jugador, "El nombre del jugador"),
            validar_nombre_completo(nombre_apoderado, "El nombre del apoderado"),
            validar_celular_chileno(telefono_apoderado, "El teléfono del apoderado"),
            validar_celular_chileno(telefono_emergencia, "El teléfono de emergencia"),
        ) if e]
        if correo_apoderado.strip() and not correo_valido(correo_apoderado):
            errores.append("El correo del apoderado no es válido (ej: nombre@dominio.cl).")

        if not completo:
            st.error("Por favor completa todos los campos obligatorios (*).", icon=":material/error:")
        elif errores:
            for e in errores:
                st.error(e, icon=":material/error:")
        else:
            jugador = {
                "rut": normalizar_rut_simple(rut_jugador),
                "nombre": " ".join(nombre_jugador.split()),
                "fecha_nacimiento": f"{int(anio_nacimiento)}-01-01",
                "categoria_id": categoria_sel["id"] if isinstance(categoria_sel, dict) else None,
                "estado": "Activo",
                "apoderado_rut": normalizar_rut_simple(rut_apoderado),
                "apoderado_nombre": " ".join(nombre_apoderado.split()),
                "apoderado_telefono": formatear_celular_chileno(telefono_apoderado),
                "apoderado_correo": correo_apoderado.strip().lower(),
                "telefono_emergencia": formatear_celular_chileno(telefono_emergencia),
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
