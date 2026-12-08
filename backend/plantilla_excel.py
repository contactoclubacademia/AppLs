"""
=============================================================================
 GENERADOR DE PLANTILLAS EXCEL
=============================================================================
Genera plantillas .xlsx profesionales para la carga masiva de jugadores.

La plantilla se arma al vuelo (no es un archivo fijo) para que:
  - La columna "Categoria" muestre SIEMPRE las categorías reales de la base
    de datos como lista desplegable (validación de datos de Excel).
  - "Anio Nacimiento" valide que sea un número razonable.
  - Traiga una hoja de "Instrucciones" clara y con ejemplos.
  - El encabezado tenga el formato corporativo (rojo / negro).

Estas constantes son la ÚNICA fuente de verdad de los nombres de columna:
la importación (pages/plantillas.py) también las usa, para que plantilla e
importación nunca se desincronicen.
=============================================================================
"""

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

# -----------------------------------------------------------------------------
# DEFINICIÓN DE COLUMNAS (fuente de verdad compartida con la importación)
# -----------------------------------------------------------------------------
# Cada columna: (encabezado, obligatorio, ancho, ejemplo, ayuda)
# TODOS los campos son obligatorios: la app los pide todos.
COLUMNAS = [
    ("Nombre Completo",       True,  26, "Juan Pérez González",
     "Nombre y apellidos del jugador, sin abreviar."),
    ("RUT (Ej: 12345678-9)",  True,  20, "12345678-9",
     "RUT del jugador con guion y dígito verificador, SIN puntos. Ej: 12345678-9"),
    ("Categoria",             True,  18, "Sub-10",
     "Elige una categoría de la lista desplegable."),
    ("Anio Nacimiento",       True,  15, "2014",
     "Solo el año (4 dígitos). Ej: 2014."),
    ("Nombre Apoderado",      True,  24, "María González Soto",
     "Nombre del apoderado o tutor responsable."),
    ("RUT Apoderado",         True,  18, "9876543-3",
     "RUT del apoderado con guion y dígito verificador, sin puntos."),
    ("Telefono Apoderado",    True,  18, "+56912345678",
     "Teléfono de contacto del apoderado. Ej: +56912345678"),
    ("Telefono Emergencia",   True,  18, "+56987654321",
     "Teléfono alternativo para emergencias."),
    ("Correo Apoderado",      True,  26, "correo@ejemplo.cl",
     "Correo electrónico del apoderado. Debe tener @."),
]

# Nombres de columna que la importación necesita leer.
NOMBRES_COLUMNAS = [c[0] for c in COLUMNAS]
# Columnas sin las cuales NO se puede registrar un jugador.
COLUMNAS_OBLIGATORIAS = [c[0] for c in COLUMNAS if c[1]]

# Paleta corporativa
_ROJO = "C8102E"
_NEGRO = "1A1A1E"
_GRIS_CLARO = "F3F3F5"
_GRIS_BORDE = "D9D9DE"
_BLANCO = "FFFFFF"
_AMARILLO = "FFF4D6"

MAX_FILAS = 500  # tope de registros que admite la importación


def _borde(color=_GRIS_BORDE):
    lado = Side(style="thin", color=color)
    return Border(left=lado, right=lado, top=lado, bottom=lado)


def generar_plantilla_jugadores(categorias=None) -> bytes:
    """Genera la plantilla de carga masiva como bytes (.xlsx).

    Args:
        categorias: lista de dicts de categorías (con clave "nombre") o lista
                    de strings. Si viene vacía, la columna Categoria queda sin
                    lista desplegable (se puede escribir libremente).

    Returns:
        bytes del archivo .xlsx listo para descargar.
    """
    # Normalizar nombres de categorías
    nombres_cat = []
    for c in (categorias or []):
        if isinstance(c, dict):
            nombre = str(c.get("nombre", "")).strip()
        else:
            nombre = str(c).strip()
        if nombre:
            nombres_cat.append(nombre)

    anio_actual = datetime.now().year

    wb = Workbook()

    # =====================================================================
    # HOJA 1: Jugadores (datos)  ->  encabezados en la FILA 1 (clave para que
    # pandas los lea bien). El branding va en la hoja de Instrucciones.
    # =====================================================================
    ws = wb.active
    ws.title = "Jugadores"

    fill_oblig = PatternFill("solid", fgColor=_ROJO)
    fill_opc = PatternFill("solid", fgColor=_NEGRO)
    fuente_hdr = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    borde = _borde()

    for idx, (nombre, obligatorio, ancho, ejemplo, ayuda) in enumerate(COLUMNAS, start=1):
        celda = ws.cell(row=1, column=idx, value=nombre)
        celda.fill = fill_oblig if obligatorio else fill_opc
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(idx)].width = ancho

        # Nota con la ayuda y si es obligatorio
        etiqueta = "OBLIGATORIO. " if obligatorio else "Opcional. "
        comentario = Comment(f"{etiqueta}{ayuda}\n\nEjemplo: {ejemplo}", "Plantilla")
        comentario.width = 260
        comentario.height = 120
        celda.comment = comentario

    ws.row_dimensions[1].height = 34
    ws.freeze_panes = "A2"  # encabezado siempre visible

    # Formato suave para las filas de datos (hasta MAX_FILAS) para que se vea prolijo
    fill_par = PatternFill("solid", fgColor=_GRIS_CLARO)
    for fila in range(2, MAX_FILAS + 2):
        for col in range(1, len(COLUMNAS) + 1):
            celda = ws.cell(row=fila, column=col)
            celda.border = borde
            if fila % 2 == 0:
                celda.fill = fill_par

    # --- Validaciones de datos ---
    rango_filas = f"2:{MAX_FILAS + 1}"

    # Categoria -> lista desplegable con las categorías reales
    col_cat = NOMBRES_COLUMNAS.index("Categoria") + 1
    letra_cat = get_column_letter(col_cat)
    if nombres_cat:
        # Guardamos las opciones en una hoja aparte y referenciamos el rango
        # (evita el límite de 255 caracteres de las listas "en línea").
        ws_listas = wb.create_sheet("Listas")
        ws_listas.sheet_state = "hidden"
        for i, nombre in enumerate(nombres_cat, start=1):
            ws_listas.cell(row=i, column=1, value=nombre)
        ref = f"Listas!$A$1:$A${len(nombres_cat)}"
        dv_cat = DataValidation(type="list", formula1=ref, allow_blank=True,
                                showErrorMessage=True)
        dv_cat.error = "Elige una categoría de la lista desplegable."
        dv_cat.errorTitle = "Categoría no válida"
        dv_cat.prompt = "Selecciona una categoría de la lista."
        dv_cat.promptTitle = "Categoría"
        ws.add_data_validation(dv_cat)
        dv_cat.add(f"{letra_cat}2:{letra_cat}{MAX_FILAS + 1}")

    # Anio Nacimiento -> número entero entre 1990 y el año actual
    col_anio = NOMBRES_COLUMNAS.index("Anio Nacimiento") + 1
    letra_anio = get_column_letter(col_anio)
    dv_anio = DataValidation(type="whole", operator="between",
                             formula1="1990", formula2=str(anio_actual),
                             allow_blank=True, showErrorMessage=True)
    dv_anio.error = f"Escribe un año entre 1990 y {anio_actual} (solo el número)."
    dv_anio.errorTitle = "Año no válido"
    dv_anio.prompt = f"Solo el año, entre 1990 y {anio_actual}."
    dv_anio.promptTitle = "Año de nacimiento"
    ws.add_data_validation(dv_anio)
    dv_anio.add(f"{letra_anio}2:{letra_anio}{MAX_FILAS + 1}")

    # =====================================================================
    # HOJA 2: Instrucciones
    # =====================================================================
    ins = wb.create_sheet("Instrucciones")
    ins.sheet_view.showGridLines = False
    ins.column_dimensions["A"].width = 30
    ins.column_dimensions["B"].width = 60
    ins.column_dimensions["C"].width = 14
    ins.column_dimensions["D"].width = 26

    # Título corporativo
    ins.merge_cells("A1:D1")
    t = ins["A1"]
    t.value = "ACADEMIA DEPORTIVA LA SERENA"
    t.font = Font(name="Calibri", size=16, bold=True, color=_BLANCO)
    t.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    t.fill = PatternFill("solid", fgColor=_ROJO)
    ins.row_dimensions[1].height = 30

    ins.merge_cells("A2:D2")
    s = ins["A2"]
    s.value = "Plantilla de Carga Masiva de Jugadores  ·  Guía de uso"
    s.font = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    s.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    s.fill = PatternFill("solid", fgColor=_NEGRO)
    ins.row_dimensions[2].height = 22

    pasos = [
        "",
        "Cómo usar esta plantilla:",
        "1.  Ve a la hoja «Jugadores» (pestaña de abajo).",
        "2.  Completa una fila por cada jugador, empezando en la fila 2.",
        "3.  TODAS las columnas son obligatorias: complétalas todas.",
        "4.  En «Categoria» usa la lista desplegable (flecha de la celda).",
        f"5.  Puedes cargar hasta {MAX_FILAS} jugadores por archivo.",
        "6.  Guarda el archivo y súbelo en la app (Plantillas → Carga Masiva).",
        "",
        "Importante:",
        "•  No cambies ni borres los nombres de los encabezados (fila 1).",
        "•  El RUT va con guion y dígito verificador, SIN puntos. Ej: 12345678-9",
        "•  Si una fila tiene datos incompletos o el RUT es inválido, esa fila",
        "    se omitirá y la app te mostrará el detalle; el resto SÍ se cargará.",
        "",
    ]
    fila = 4
    for texto in pasos:
        c = ins.cell(row=fila, column=1, value=texto)
        if texto.endswith(":"):
            c.font = Font(bold=True, color=_ROJO, size=11)
        else:
            c.font = Font(color="333333", size=10)
        ins.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=4)
        fila += 1

    # Tabla de referencia de columnas
    fila += 1
    encabezados_tabla = ["Columna", "Cómo completarla", "¿Obligatorio?", "Ejemplo"]
    for j, h in enumerate(encabezados_tabla, start=1):
        c = ins.cell(row=fila, column=j, value=h)
        c.font = Font(bold=True, color=_BLANCO)
        c.fill = PatternFill("solid", fgColor=_NEGRO)
        c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        c.border = _borde()
    fila += 1

    for nombre, obligatorio, _ancho, ejemplo, ayuda in COLUMNAS:
        datos = [nombre, ayuda, "Sí" if obligatorio else "Opcional", ejemplo]
        for j, val in enumerate(datos, start=1):
            c = ins.cell(row=fila, column=j, value=val)
            c.alignment = Alignment(horizontal="left", vertical="center",
                                    wrap_text=(j == 2), indent=1)
            c.border = _borde()
            if j == 1:
                c.font = Font(bold=True)
            if j == 3:
                c.font = Font(bold=True, color=_ROJO if obligatorio else "777777")
                c.fill = PatternFill("solid", fgColor=_AMARILLO if obligatorio else _GRIS_CLARO)
        ins.row_dimensions[fila].height = 30
        fila += 1

    # Orden de hojas: Instrucciones primero, luego Jugadores, (Listas oculta al final).
    orden = ["Instrucciones", "Jugadores"]
    hojas = {ws.title: ws for ws in wb.worksheets}
    nuevas = [hojas[n] for n in orden if n in hojas]
    nuevas += [ws for ws in wb.worksheets if ws.title not in orden]
    wb._sheets = nuevas
    wb.active = 0  # abrir mostrando las Instrucciones

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
