"""
=============================================================================
 GENERADOR DE PLANTILLAS EXCEL CON VALIDACIÓN EN VIVO
=============================================================================
Genera plantillas .xlsx corporativas para la carga masiva de:
  1. Jugadores  (Plantilla_Jugadores.xlsx)
  2. Pagos      (Plantilla_Pagos.xlsx)
  3. Asistencia (Plantilla_Asistencia.xlsx)

Todas las plantillas se arman al vuelo con los catálogos reales de la BD e
incluyen:
  - Listas desplegables nativas de Excel (categorías, estados, meses, etc.).
  - Columnas autocompletadas por fórmula (INDEX/MATCH) con el nombre del
    jugador, categoría o profesor al ingresar el RUT o categoría.
  - Columna «resultado_validacion» con fórmula en vivo que muestra «OK» en
    verde cuando la fila está lista, o el motivo exacto del error en rojo
    resaltando la fila completa en rosado (formato condicional).
  - Hoja «Instrucciones» y hoja «Catalogos» con los datos vigentes del sistema.
=============================================================================
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from backend.utils import hoy_chile

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet.datavalidation import DataValidation

_EXCEL_FECHA_MIN = str(int(to_excel(date(2023, 1, 1))))
_EXCEL_FECHA_MAX = str(int(to_excel(date(2035, 12, 31))))

from backend.utils import MESES

# -----------------------------------------------------------------------------
# DEFINICIÓN DE COLUMNAS — JUGADORES (fuente de verdad compartida)
# -----------------------------------------------------------------------------
COLUMNAS = [
    ("Nombre Completo",       True,  28, "Juan Pérez González",
     "Nombre y apellidos del jugador, sin abreviar."),
    ("RUT Jugador",           True,  22, "12345678-5",
     "RUT del jugador con dígito verificador. Ej: 12345678-5 (se aceptan puntos y guion)."),
    ("Categoria",             True,  20, "Sub-10",
     "Elige una categoría de la lista desplegable."),
    ("Anio Nacimiento",       True,  19, "2014",
     "Solo el año (4 dígitos). Ej: 2014."),
    ("Nombre Apoderado",      True,  26, "María González Soto",
     "Nombre del apoderado o tutor responsable."),
    ("RUT Apoderado",         True,  20, "9876543-3",
     "RUT del apoderado con dígito verificador. Ej: 9876543-3 (se aceptan puntos y guion)."),
    ("Telefono Apoderado",    True,  22, "+56912345678",
     "Teléfono de contacto del apoderado. Ej: +56912345678"),
    ("Telefono Emergencia",   True,  23, "+56987654321",
     "Teléfono alternativo para emergencias."),
    ("Correo Apoderado",      True,  28, "correo@ejemplo.cl",
     "Correo electrónico del apoderado. Debe tener @."),
    # Opcionales, para alumnos antiguos que ya pagaron antes de usar la app.
    # Van al final: la fórmula de validación usa posiciones fijas (A..I).
    ("Matricula Pagada",      False, 18, "Sí",
     "Sí si el alumno YA pagó su matrícula antes de usar el sistema (no se registra "
     "como ingreso). Vacío o No = la matrícula queda pendiente de pago."),
    ("Uniforme Entregado",    False, 19, "Sí",
     "Sí si el alumno ya tiene su uniforme. Vacío o No = queda por entregar."),
]
NOMBRES_COLUMNAS = [c[0] for c in COLUMNAS]
COLUMNAS_SI_NO = ["Matricula Pagada", "Uniforme Entregado"]
COLUMNAS_OBLIGATORIAS = [c[0] for c in COLUMNAS if c[1]]

# -----------------------------------------------------------------------------
# DEFINICIÓN DE COLUMNAS — ASISTENCIA
# -----------------------------------------------------------------------------
COLUMNAS_ASISTENCIA = [
    ("fecha_sesion", True,  18, "20/10/2026",
     "Fecha de la sesión de entrenamiento (DD/MM/AAAA)."),
    ("rut_jugador",  True,  19, "21988505-9",
     "RUT del jugador (con o sin guion). Debe existir en la hoja Catalogos."),
    ("categoria",    True,  20, "Sub-12",
     "Categoría del jugador. Debe coincidir con la categoría asignada al alumno."),
    ("estado",       True,  16, "Presente",
     "Elige de la lista desplegable: Presente, Ausente o Justificado."),
    ("observacion",  False, 26, "Llegó 10 min tarde",
     "Opcional. Nota o motivo (ej. licencia médica si está Justificado)."),
]
NOMBRES_COLUMNAS_ASISTENCIA = [c[0] for c in COLUMNAS_ASISTENCIA]
ESTADOS_ASISTENCIA_VALIDOS = ["Presente", "Ausente", "Justificado"]

# -----------------------------------------------------------------------------
# DEFINICIÓN DE COLUMNAS — PAGOS
# -----------------------------------------------------------------------------
COLUMNAS_PAGOS = [
    ("fecha_pago",           True,  17, "08/12/2026",
     "Fecha real en que se recibió el pago (DD/MM/AAAA)."),
    ("rut_jugador",          True,  19, "21988505-9",
     "RUT del jugador (con o sin guion). Debe existir en la hoja Catalogos."),
    ("concepto",             True,  18, "Mensualidad",
     "Elige de la lista desplegable: Mensualidad o Matrícula."),
    ("mes_correspondiente",  False, 24, "Diciembre",
     "Obligatorio si concepto = Mensualidad (Enero a Diciembre). Vacío si es Matrícula."),
    ("anio_correspondiente", False, 24, "2026",
     "Obligatorio si concepto = Mensualidad (ej. 2026). Vacío si es Matrícula."),
    ("monto",                True,  16, "29000",
     "Monto pagado en pesos chilenos (solo números mayores a 0)."),
    ("metodo_pago",          True,  18, "Transferencia",
     "Elige de la lista desplegable: Transferencia, Efectivo u Otro."),
]
NOMBRES_COLUMNAS_PAGOS = [c[0] for c in COLUMNAS_PAGOS]
CONCEPTOS_PAGO_VALIDOS = ["Mensualidad", "Matrícula"]
METODOS_PAGO_VALIDOS = ["Transferencia", "Efectivo", "Otro"]

# Paleta visual (coherente con identidad de Academia + semáforo de validación)
_ROJO = "C8102E"
_NEGRO = "1A1A1E"
_VERDE_HDR = "1B5E38"
_AZUL_HDR = "2B547E"
_ORO_HDR = "C68A00"
_GRIS_CLARO = "F5F6F8"
_AZUL_SUAVE = "EEF4F9"
_CREMA_VAL = "FFF9E6"
_GRIS_BORDE = "D9D9DE"
_BLANCO = "FFFFFF"
_AMARILLO = "FFF4D6"
_VERDE_OK = "166534"
_ROJO_ERR = "B91C1C"
_ROSA_ERR = "FEE2E2"

MAX_FILAS = 500  # tope de registros que admite cada plantilla


def _borde(color: str = _GRIS_BORDE) -> Border:
    lado = Side(style="thin", color=color)
    return Border(left=lado, right=lado, top=lado, bottom=lado)


def _norm_rut_clave(rut: str) -> str:
    """RUT normalizado sin puntos ni guion en mayúscula para cruces exactos en Excel."""
    return re.sub(r"[\.\-\s]+", "", str(rut or "")).upper()


def _excel_rut_valido(ref: str) -> str:
    """Expresión Excel (VERDADERO/FALSO) que valida un RUT chileno con su dígito verificador.

    Acepta puntos, guion y espacios. Funciona en Excel y LibreOffice (ES/EN).
    """
    n = f'UPPER(SUBSTITUTE(SUBSTITUTE(SUBSTITUTE(TRIM({ref}),".",""),"-","")," ",""))'
    cuerpo = f'LEFT({n},LEN({n})-1)'
    suma = (f'SUMPRODUCT(--MID(RIGHT("00000000"&{cuerpo},8),{{1,2,3,4,5,6,7,8}},1),'
            f'{{3,2,7,6,5,4,3,2}})')
    dv_calc = f'IF(11-MOD({suma},11)=11,"0",IF(11-MOD({suma},11)=10,"K",TEXT(11-MOD({suma},11),"0")))'
    return (f'IFERROR(AND(LEN({n})>=8,LEN({n})<=9,ISNUMBER(--{cuerpo}),'
            f'RIGHT({n},1)={dv_calc}),FALSE)')


_UNLOCKED = Protection(locked=False)
_LOCKED = Protection(locked=True)


def _agregar_tooltip_celda(
    ws,
    col_idx: int,
    titulo: str,
    ayuda: str,
    ejemplo: str = "",
    obligatorio: bool = True,
    r_fin: int = MAX_FILAS + 1,
) -> None:
    """Agrega un aviso interactivo (Input Message) al seleccionar cualquier celda de la columna."""
    letra = get_column_letter(col_idx)
    pref = "Obligatorio. " if obligatorio else "Opcional. "
    cuerpo = f"{pref}{ayuda}"
    if ejemplo:
        cuerpo += f"\nEjemplo: {ejemplo}"
    dv = DataValidation(
        type="custom",
        formula1="TRUE",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=False,
    )
    dv.promptTitle = titulo[:32]
    dv.prompt = cuerpo[:255]
    ws.add_data_validation(dv)
    dv.add(f"{letra}2:{letra}{r_fin}")


def _agregar_comentario_auto(celda, texto: str) -> None:
    """Agrega comentario de ayuda sobre encabezados de columnas automáticas protegidas."""
    com = Comment(f"COLUMNA AUTOMÁTICA (solo lectura).\n{texto}", "Plantilla")
    com.width = 250
    com.height = 95
    celda.comment = com


def _proteger_hoja_datos(ws, n_in: int, r_fin: int = MAX_FILAS + 1) -> None:
    """Desbloquea solo las columnas de entrada (A..n_in, filas 2..r_fin) y protege el resto.

    Impide modificar encabezados, fórmulas autocompletadas y la columna resultado_validacion,
    manteniendo activos los filtros, el ajuste de columnas y la selección libre de celdas.
    Nota OOXML: en SheetProtection, False ('0') significa acción PERMITIDA y True ('1') BLOQUEADA.
    """
    for r in range(2, r_fin + 1):
        for col in range(1, n_in + 1):
            ws.cell(row=r, column=col).protection = _UNLOCKED
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.sort = False
    ws.protection.formatColumns = False
    ws.protection.formatRows = False
    ws.protection.selectLockedCells = False
    ws.protection.selectUnlockedCells = False
    if ws.sheet_view.selection:
        ws.sheet_view.selection[0].activeCell = "A2"
        ws.sheet_view.selection[0].sqref = "A2"


def _proteger_hoja_solo_lectura(ws) -> None:
    """Protege hojas informativas (Instrucciones / Catalogos) contra ediciones accidentales,
    permitiendo seleccionar y copiar contenido (por ejemplo RUTs desde Catalogos)."""
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.formatColumns = False
    ws.protection.formatRows = False
    ws.protection.selectLockedCells = False
    ws.protection.selectUnlockedCells = False


def _aplicar_formato_condicional_validacion(
    ws,
    col_val_idx: int,
    ultima_col_entrada_idx: int,
    fila_inicio: int = 2,
    fila_fin: int = MAX_FILAS + 1,
) -> None:
    """Pinta 'OK' en verde, errores en rojo negrita y la fila de entrada en rosado suave."""
    letra_val = get_column_letter(col_val_idx)
    letra_fin_in = get_column_letter(ultima_col_entrada_idx)
    rango_val = f"{letra_val}{fila_inicio}:{letra_val}{fila_fin}"
    rango_in = f"A{fila_inicio}:{letra_fin_in}{fila_fin}"

    # 1. OK en verde negrita
    ws.conditional_formatting.add(
        rango_val,
        FormulaRule(
            formula=[f'${letra_val}{fila_inicio}="OK"'],
            font=Font(name="Calibri", size=11, bold=True, color=_VERDE_OK),
        ),
    )
    # 2. Cualquier mensaje distinto de vacío y distinto de OK -> rojo negrita
    ws.conditional_formatting.add(
        rango_val,
        FormulaRule(
            formula=[f'AND(${letra_val}{fila_inicio}<>"",${letra_val}{fila_inicio}<>"OK")'],
            font=Font(name="Calibri", size=11, bold=True, color=_ROJO_ERR),
        ),
    )
    # 3. Resaltar en rosado las columnas de entrada cuando la fila tiene error
    ws.conditional_formatting.add(
        rango_in,
        FormulaRule(
            formula=[f'AND(${letra_val}{fila_inicio}<>"",${letra_val}{fila_inicio}<>"OK")'],
            fill=PatternFill("solid", fgColor=_ROSA_ERR),
        ),
    )


def _estilizar_hoja_instrucciones(
    wb: Workbook,
    subtitulo: str,
    pasos: list[str],
    columnas_tabla: list[tuple[str, str, str, str]],
) -> None:
    """Crea una hoja 'Instrucciones' corporativa con pasos claros y tabla de referencia."""
    ins = wb.create_sheet("Instrucciones")
    ins.sheet_view.showGridLines = False
    ins.column_dimensions["A"].width = 28
    ins.column_dimensions["B"].width = 62
    ins.column_dimensions["C"].width = 16
    ins.column_dimensions["D"].width = 26

    ins.merge_cells("A1:D1")
    t = ins["A1"]
    t.value = "ACADEMIA DEPORTIVA LA SERENA"
    t.font = Font(name="Calibri", size=16, bold=True, color=_BLANCO)
    t.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    t.fill = PatternFill("solid", fgColor=_ROJO)
    ins.row_dimensions[1].height = 30

    ins.merge_cells("A2:D2")
    s = ins["A2"]
    s.value = subtitulo
    s.font = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    s.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    s.fill = PatternFill("solid", fgColor=_NEGRO)
    ins.row_dimensions[2].height = 22

    fila = 4
    for texto in pasos:
        c = ins.cell(row=fila, column=1, value=texto)
        if texto.endswith(":"):
            c.font = Font(bold=True, color=_ROJO, size=11)
        else:
            c.font = Font(color="333333", size=10)
        ins.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=4)
        fila += 1

    fila += 1
    encabezados_tabla = ["Columna", "Cómo completarla", "Tipo / Uso", "Ejemplo"]
    for j, h in enumerate(encabezados_tabla, start=1):
        c = ins.cell(row=fila, column=j, value=h)
        c.font = Font(bold=True, color=_BLANCO)
        c.fill = PatternFill("solid", fgColor=_NEGRO)
        c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        c.border = _borde()
    fila += 1

    for col_nom, ayuda, tipo_uso, ejemplo in columnas_tabla:
        for j, val in enumerate([col_nom, ayuda, tipo_uso, ejemplo], start=1):
            c = ins.cell(row=fila, column=j, value=val)
            c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=(j == 2), indent=1)
            c.border = _borde()
            if j == 1:
                c.font = Font(bold=True)
            if j == 3:
                es_obl = tipo_uso == "Obligatorio"
                es_auto = tipo_uso == "Automático"
                color_txt = _ROJO if es_obl else (_AZUL_HDR if es_auto else "666666")
                color_bg = _AMARILLO if es_obl else (_AZUL_SUAVE if es_auto else _GRIS_CLARO)
                c.font = Font(bold=True, color=color_txt)
                c.fill = PatternFill("solid", fgColor=color_bg)
        ins.row_dimensions[fila].height = 30
        fila += 1
    _proteger_hoja_solo_lectura(ins)


def _crear_hoja_catalogos(
    wb: Workbook,
    jugadores: list[dict] | None = None,
    categorias: list[dict] | None = None,
    incluir_listas_pagos: bool = False,
    incluir_estados_asist: bool = False,
) -> dict:
    """Crea la hoja 'Catalogos' con jugadores activos, categorías y listas desplegables.

    Columnas de Catalogos:
      A: rut_clave (sin puntos ni guion, mayúscula — usada por fórmulas)
      B: rut_oficial
      C: jugador_nombre
      D: categoria_jugador
      E: apoderado_nombre
      G: categoria_nombre
      H: profesor_nombre
      J: estados_asistencia (si aplica)
      L: conceptos_pago (si aplica)
      M: meses (si aplica)
      N: metodos_pago (si aplica)
    """
    ws_cat = wb.create_sheet("Catalogos")
    borde = _borde()
    hdr_fill = PatternFill("solid", fgColor=_NEGRO)
    hdr_font = Font(name="Calibri", size=10, bold=True, color=_BLANCO)
    centro = Alignment(horizontal="center", vertical="center")

    headers_cat = [
        (1, "rut_clave", 16),
        (2, "rut_jugador", 16),
        (3, "jugador", 28),
        (4, "categoria_jugador", 18),
        (5, "apoderado", 26),
        (7, "categoria", 18),
        (8, "profesor", 24),
    ]
    if incluir_estados_asist:
        headers_cat.append((10, "estado_asistencia", 16))
    if incluir_listas_pagos:
        headers_cat.extend([
            (12, "concepto_pago", 16),
            (13, "mes", 15),
            (14, "metodo_pago", 16),
        ])

    for col_i, title, width in headers_cat:
        c = ws_cat.cell(row=1, column=col_i, value=title)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = centro
        c.border = borde
        ws_cat.column_dimensions[get_column_letter(col_i)].width = width
    ws_cat.row_dimensions[1].height = 24
    ws_cat.freeze_panes = "A2"

    # Jugadores activos (ordenados por categoría y nombre)
    jugs_activos = [
        j for j in (jugadores or [])
        if str(j.get("estado", "Activo")).strip() != "Inactivo" and j.get("rut")
    ]
    jugs_activos.sort(key=lambda j: (str(j.get("categoria", "")).lower(), str(j.get("nombre", "")).lower()))
    for r_idx, j in enumerate(jugs_activos, start=2):
        rut_raw = str(j.get("rut", "")).strip()
        ws_cat.cell(row=r_idx, column=1, value=_norm_rut_clave(rut_raw))
        ws_cat.cell(row=r_idx, column=2, value=rut_raw)
        ws_cat.cell(row=r_idx, column=3, value=str(j.get("nombre", "")).strip())
        ws_cat.cell(row=r_idx, column=4, value=str(j.get("categoria", "")).strip())
        ws_cat.cell(row=r_idx, column=5, value=str(j.get("apoderado_nombre", "")).strip())

    # Categorías
    cats_limpias = []
    for c in (categorias or []):
        if isinstance(c, dict):
            nom = str(c.get("nombre", "")).strip()
            prof = str(c.get("profesor_nombre") or c.get("profesor") or "Sin asignar").strip()
        else:
            nom = str(c).strip()
            prof = "Sin asignar"
        if nom:
            cats_limpias.append((nom, prof))
    cats_limpias.sort(key=lambda x: x[0].lower())
    for r_idx, (nom, prof) in enumerate(cats_limpias, start=2):
        ws_cat.cell(row=r_idx, column=7, value=nom)
        ws_cat.cell(row=r_idx, column=8, value=prof)

    if incluir_estados_asist:
        for r_idx, est in enumerate(ESTADOS_ASISTENCIA_VALIDOS, start=2):
            ws_cat.cell(row=r_idx, column=10, value=est)

    if incluir_listas_pagos:
        for r_idx, con in enumerate(CONCEPTOS_PAGO_VALIDOS, start=2):
            ws_cat.cell(row=r_idx, column=12, value=con)
        for r_idx, m in enumerate(MESES, start=2):
            ws_cat.cell(row=r_idx, column=13, value=m)
        for r_idx, met in enumerate(METODOS_PAGO_VALIDOS, start=2):
            ws_cat.cell(row=r_idx, column=14, value=met)

    _proteger_hoja_solo_lectura(ws_cat)

    return {
        "n_jugadores": len(jugs_activos),
        "n_categorias": len(cats_limpias),
        "jug_end_row": max(2, len(jugs_activos) + 1),
        "cat_end_row": max(2, len(cats_limpias) + 1),
    }


def _reordenar_hojas(wb: Workbook, orden_preferido: list[str], activa: int = 0) -> None:
    hojas = {ws.title: ws for ws in wb.worksheets}
    nuevas = [hojas[n] for n in orden_preferido if n in hojas]
    nuevas += [ws for ws in wb.worksheets if ws.title not in orden_preferido]
    wb._sheets = nuevas
    wb.active = min(activa, len(wb._sheets) - 1)


# =============================================================================
# 1. PLANTILLA DE JUGADORES (CON COLUMNA resultado_validacion EN VIVO)
# =============================================================================

def generar_plantilla_jugadores(categorias=None, jugadores_existentes=None) -> bytes:
    """Genera la plantilla .xlsx de carga masiva de jugadores con validación en vivo."""
    anio_actual = hoy_chile().year
    wb = Workbook()
    ws = wb.active
    ws.title = "Jugadores"

    meta_cat = _crear_hoja_catalogos(
        wb,
        jugadores=jugadores_existentes or [],
        categorias=categorias or [],
    )
    cat_end = meta_cat["cat_end_row"]
    jug_end = meta_cat["jug_end_row"]
    tiene_cats = meta_cat["n_categorias"] > 0
    tiene_jugs = meta_cat["n_jugadores"] > 0

    fill_in = PatternFill("solid", fgColor=_VERDE_HDR)
    fill_val_hdr = PatternFill("solid", fgColor=_ORO_HDR)
    fill_par = PatternFill("solid", fgColor=_GRIS_CLARO)
    fill_crema = PatternFill("solid", fgColor=_CREMA_VAL)
    fuente_hdr = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    izq = Alignment(horizontal="left", vertical="center")
    borde = _borde()

    n_in = len(COLUMNAS)
    col_val = n_in + 1  # Columna J = resultado_validacion

    for idx, (nombre, obligatorio, ancho, ejemplo, ayuda) in enumerate(COLUMNAS, start=1):
        celda = ws.cell(row=1, column=idx, value=nombre)
        celda.fill = fill_in
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(idx)].width = ancho

        etiqueta = "OBLIGATORIO. " if obligatorio else "Opcional. "
        comentario = Comment(f"{etiqueta}{ayuda}\n\nEjemplo: {ejemplo}", "Plantilla")
        comentario.width = 260
        comentario.height = 115
        celda.comment = comentario

    c_val_hdr = ws.cell(row=1, column=col_val, value="resultado_validacion")
    c_val_hdr.fill = fill_val_hdr
    c_val_hdr.font = fuente_hdr
    c_val_hdr.alignment = centro
    c_val_hdr.border = borde
    ws.column_dimensions[get_column_letter(col_val)].width = 46
    _agregar_comentario_auto(c_val_hdr, "Se calcula sola: muestra OK en verde o el detalle del error. No escribas aquí.")

    ws.row_dimensions[1].height = 34
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(col_val)}{MAX_FILAS + 1}"

    r_fin = MAX_FILAS + 1
    for r in range(2, r_fin + 1):
        for col in range(1, n_in + 1):
            celda = ws.cell(row=r, column=col)
            celda.border = borde
            if r % 2 == 0:
                celda.fill = fill_par

        # Fórmula de validación en vivo (inglés para traducción automática en Excel ES)
        rut_j_norm = f'UPPER(SUBSTITUTE(SUBSTITUTE(TRIM(B{r}),".",""),"-",""))'
        rut_a_norm = f'UPPER(SUBSTITUTE(SUBSTITUTE(TRIM(F{r}),".",""),"-",""))'
        check_cat = (
            f'ISERROR(MATCH(TRIM(C{r}),Catalogos!$G$2:$G${cat_end},0))'
            if tiene_cats
            else f'TRIM(C{r})=""'
        )
        check_ya_existe = (
            f'ISNUMBER(MATCH({rut_j_norm},Catalogos!$A$2:$A${jug_end},0)),'
            '"RUT: El jugador ya está registrado en el sistema",'
            if tiene_jugs
            else ""
        )
        formula_val = (
            f'=IF(COUNTA(A{r}:I{r})=0,"",'
            f'IF(TRIM(A{r})="","Nombre Completo: Campo obligatorio",'
            f'IF(TRIM(B{r})="","RUT: Campo obligatorio",'
            f'IF(NOT({_excel_rut_valido(f"B{r}")}),'
            f'"RUT: RUT inválido, revisa el dígito verificador (ej: 12345678-5)",'
            f'IF(COUNTIF($B$2:$B${r_fin},B{r})>1,"RUT: RUT duplicado en esta planilla",'
            f'IF({check_ya_existe}'
            f'TRIM(C{r})="","Categoria: Campo obligatorio",'
            f'IF({check_cat},"Categoria: Elige una categoría válida de la lista",'
            f'IF(OR(NOT(ISNUMBER(D{r})),IFERROR(D{r}<>INT(D{r}),TRUE),IFERROR(D{r}*1,0)<1990,IFERROR(D{r}*1,9999)>{anio_actual}),'
            f'"Anio Nacimiento: Debe ser un año entre 1990 y {anio_actual}",'
            f'IF(TRIM(E{r})="","Nombre Apoderado: Campo obligatorio",'
            f'IF(OR(TRIM(F{r})="",NOT({_excel_rut_valido(f"F{r}")})),'
            f'"RUT Apoderado: RUT inválido, revisa el dígito verificador",'
            f'IF({rut_j_norm}={rut_a_norm},"RUT Apoderado: No puede ser igual al RUT del jugador",'
            f'IF(LEN(TRIM(G{r}))<8,"Telefono Apoderado: Ingresa un teléfono válido",'
            f'IF(LEN(TRIM(H{r}))<8,"Telefono Emergencia: Ingresa un teléfono válido",'
            f'IF(OR(TRIM(I{r})="",ISERROR(FIND("@",I{r})),ISERROR(FIND(".",MID(I{r},FIND("@",I{r}&"@")+2,99))),NOT(ISERROR(FIND(" ",TRIM(I{r})))),LEN(I{r})-LEN(SUBSTITUTE(I{r},"@",""))<>1),'
            f'"Correo Apoderado: Ingresa un correo electrónico válido",'
            f'"OK"))))))))))))))'
        )
        # Corregir paréntesis cuando check_ya_existe está presente (+1 IF)
        if tiene_jugs:
            formula_val = formula_val.replace(
                f'IF({check_ya_existe}TRIM(C{r})=""',
                f'IF({check_ya_existe}IF(TRIM(C{r})=""',
            ) + ")"

        cv = ws.cell(row=r, column=col_val, value=formula_val)
        cv.fill = fill_crema
        cv.alignment = izq
        cv.border = borde

    _aplicar_formato_condicional_validacion(ws, col_val_idx=col_val, ultima_col_entrada_idx=n_in)

    # Validaciones de lista desplegable / rango + recomendaciones al seleccionar cada celda
    cols_con_dv: set[int] = set()
    if tiene_cats:
        col_cat = NOMBRES_COLUMNAS.index("Categoria") + 1
        cols_con_dv.add(col_cat)
        letra_cat = get_column_letter(col_cat)
        dv_cat = DataValidation(
            type="list",
            formula1=f"Catalogos!$G$2:$G${cat_end}",
            allow_blank=True,
            showInputMessage=True,
            showErrorMessage=True,
        )
        dv_cat.promptTitle = "Categoría"
        dv_cat.prompt = "Obligatorio. Elige una categoría válida desde la lista desplegable."
        dv_cat.error = "Elige una categoría de la lista desplegable."
        dv_cat.errorTitle = "Categoría no válida"
        ws.add_data_validation(dv_cat)
        dv_cat.add(f"{letra_cat}2:{letra_cat}{r_fin}")

    col_anio = NOMBRES_COLUMNAS.index("Anio Nacimiento") + 1
    cols_con_dv.add(col_anio)
    letra_anio = get_column_letter(col_anio)
    dv_anio = DataValidation(
        type="whole",
        operator="between",
        formula1="1990",
        formula2=str(anio_actual),
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_anio.promptTitle = "Año de nacimiento"
    dv_anio.prompt = f"Obligatorio. Escribe solo el año (4 dígitos) entre 1990 y {anio_actual}.\nEjemplo: 2014"
    dv_anio.error = f"Escribe un año entre 1990 y {anio_actual}."
    dv_anio.errorTitle = "Año no válido"
    ws.add_data_validation(dv_anio)
    dv_anio.add(f"{letra_anio}2:{letra_anio}{r_fin}")

    for nom_sn in COLUMNAS_SI_NO:
        col_sn = NOMBRES_COLUMNAS.index(nom_sn) + 1
        cols_con_dv.add(col_sn)
        letra_sn = get_column_letter(col_sn)
        dv_sn = DataValidation(type="list", formula1='"Sí,No"', allow_blank=True,
                               showInputMessage=True, showErrorMessage=True)
        dv_sn.promptTitle = nom_sn
        dv_sn.prompt = "Opcional. Elige Sí o No (vacío = No)."
        dv_sn.error = "Elige Sí o No de la lista."
        dv_sn.errorTitle = "Valor no válido"
        ws.add_data_validation(dv_sn)
        dv_sn.add(f"{letra_sn}2:{letra_sn}{r_fin}")

    for idx_c, (nom_c, obl_c, _w, ej_c, ay_c) in enumerate(COLUMNAS, start=1):
        if idx_c not in cols_con_dv:
            _agregar_tooltip_celda(ws, idx_c, nom_c, ay_c, ejemplo=ej_c, obligatorio=obl_c, r_fin=r_fin)

    _proteger_hoja_datos(ws, n_in=n_in, r_fin=r_fin)

    pasos = [
        "",
        "Cómo usar esta plantilla:",
        "1.  Ve a la hoja «Jugadores» (pestaña de abajo).",
        "2.  Completa solo las columnas verdes (una fila por jugador, desde la fila 2).",
        "3.  Al seleccionar cada celda verás recomendaciones y reglas de llenado.",
        "4.  Revisa la columna dorada «resultado_validacion»: debe marcar OK en verde.",
        "5.  Si una fila aparece en rosado, corrige el campo que indica «resultado_validacion».",
        f"6.  Puedes cargar hasta {MAX_FILAS} jugadores por archivo.",
        "7.  Guarda el archivo y súbelo en Plantillas → Carga Masiva (Excel).",
        "",
        "Importante:",
        "•  Los encabezados, «resultado_validacion» y «Catalogos» están protegidos para evitar borrar fórmulas.",
        "•  El RUT se valida con su dígito verificador. Ej: 12345678-5 (puntos y guion son opcionales).",
        "•  «Matricula Pagada» y «Uniforme Entregado» son opcionales: úsalas para alumnos antiguos",
        "   que ya pagaron su matrícula o ya tienen uniforme. No se registran como ingresos.",
        "",
    ]
    tabla_ref = [
        (nom, ayuda, "Obligatorio" if obl else "Opcional", ej)
        for nom, obl, _w, ej, ayuda in COLUMNAS
    ] + [
        ("resultado_validacion", "Se calcula automáticamente (protegida): muestra OK o el error exacto.", "Automático", "OK"),
    ]
    _estilizar_hoja_instrucciones(
        wb,
        subtitulo="Plantilla de Carga Masiva de Jugadores  ·  Con validación en vivo",
        pasos=pasos,
        columnas_tabla=tabla_ref,
    )
    _reordenar_hojas(wb, ["Instrucciones", "Jugadores", "Catalogos"], activa=0)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# =============================================================================
# 2. PLANTILLA DE ASISTENCIA (ESTILO FOTO: FECHA, RUT, CATEGORIA, ESTADO + VALIDACIÓN)
# =============================================================================

def generar_plantilla_asistencia(jugadores: list[dict], categorias: list[dict]) -> bytes:
    """Genera la plantilla .xlsx de carga masiva de asistencia con lookups y validación en vivo."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Asistencia"

    meta = _crear_hoja_catalogos(
        wb,
        jugadores=jugadores,
        categorias=categorias,
        incluir_estados_asist=True,
    )
    jug_end = meta["jug_end_row"]
    cat_end = meta["cat_end_row"]
    tiene_cats = meta["n_categorias"] > 0

    fill_in = PatternFill("solid", fgColor=_VERDE_HDR)
    fill_auto_hdr = PatternFill("solid", fgColor=_AZUL_HDR)
    fill_val_hdr = PatternFill("solid", fgColor=_ORO_HDR)
    fill_par = PatternFill("solid", fgColor=_GRIS_CLARO)
    fill_auto = PatternFill("solid", fgColor=_AZUL_SUAVE)
    fill_crema = PatternFill("solid", fgColor=_CREMA_VAL)
    fuente_hdr = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    izq = Alignment(horizontal="left", vertical="center")
    borde = _borde()

    n_in = len(COLUMNAS_ASISTENCIA)  # A..E (1..5)
    col_prof = n_in + 1              # F (6)
    col_jug = n_in + 2               # G (7)
    col_val = n_in + 3               # H (8)

    for idx, (nombre, obligatorio, ancho, ejemplo, ayuda) in enumerate(COLUMNAS_ASISTENCIA, start=1):
        celda = ws.cell(row=1, column=idx, value=nombre)
        celda.fill = fill_in
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(idx)].width = ancho
        etiqueta = "OBLIGATORIO. " if obligatorio else "Opcional. "
        com = Comment(f"{etiqueta}{ayuda}\n\nEjemplo: {ejemplo}", "Plantilla")
        com.width = 250
        com.height = 110
        celda.comment = com

    for c_idx, nom_auto, ancho_auto, fill_h, nota_auto in [
        (col_prof, "profesor", 24, fill_auto_hdr, "Se autocompleta según la categoría ingresada."),
        (col_jug,  "jugador",  26, fill_auto_hdr, "Se autocompleta buscando el rut_jugador en Catalogos."),
        (col_val,  "resultado_validacion", 48, fill_val_hdr, "Muestra OK en verde o el error exacto de la fila."),
    ]:
        celda = ws.cell(row=1, column=c_idx, value=nom_auto)
        celda.fill = fill_h
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(c_idx)].width = ancho_auto
        _agregar_comentario_auto(celda, nota_auto)

    ws.row_dimensions[1].height = 34
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(col_val)}{MAX_FILAS + 1}"

    r_fin = MAX_FILAS + 1
    for r in range(2, r_fin + 1):
        for col in range(1, n_in + 1):
            c = ws.cell(row=r, column=col)
            c.border = borde
            if col == 1:
                c.number_format = "DD/MM/YYYY"
                c.alignment = centro
            elif col == 2:
                c.number_format = "@"
            if r % 2 == 0:
                c.fill = fill_par

        rut_norm = f'UPPER(SUBSTITUTE(SUBSTITUTE(TRIM(B{r}),".",""),"-",""))'
        # F: profesor autocompletado desde categoria (C)
        f_prof = (
            f'=IF(TRIM(C{r})="","",IFERROR(INDEX(Catalogos!$H$2:$H${cat_end},'
            f'MATCH(TRIM(C{r}),Catalogos!$G$2:$G${cat_end},0)),""))'
        )
        cp = ws.cell(row=r, column=col_prof, value=f_prof)
        cp.fill = fill_auto
        cp.alignment = izq
        cp.border = borde

        # G: nombre jugador autocompletado desde rut_jugador (B) normalizado
        f_jug = (
            f'=IF(TRIM(B{r})="","",IFERROR(INDEX(Catalogos!$C$2:$C${jug_end},'
            f'MATCH({rut_norm},Catalogos!$A$2:$A${jug_end},0)),""))'
        )
        cj = ws.cell(row=r, column=col_jug, value=f_jug)
        cj.fill = fill_auto
        cj.alignment = izq
        cj.border = borde

        # Cat real del jugador en Catalogos para validar coincidencia exacta (igual que la foto)
        cat_real_expr = (
            f'IFERROR(INDEX(Catalogos!$D$2:$D${jug_end},'
            f'MATCH({rut_norm},Catalogos!$A$2:$A${jug_end},0)),"")'
        )
        # H: resultado_validacion en vivo
        f_val = (
            f'=IF(COUNTA(A{r}:D{r})=0,"",'
            f'IF(OR(A{r}="",NOT(ISNUMBER(A{r})),IFERROR(YEAR(A{r}),0)<2023,IFERROR(A{r}>TODAY(),TRUE)),'
            f'"fecha_sesion: Ingresa una fecha válida (DD/MM/AAAA, no futura)",'
            f'IF(TRIM(B{r})="","rut_jugador: Campo obligatorio",'
            f'IF(G{r}="","rut_jugador: Jugador no encontrado en alumnos activos",'
            f'IF(TRIM(C{r})="","categoria: Campo obligatorio",'
            f'IF(UPPER(TRIM(C{r}))<>UPPER(TRIM({cat_real_expr})),'
            f'"categoria: La categoría no coincide con la del jugador",'
            f'IF(ISERROR(MATCH(TRIM(D{r}),Catalogos!$J$2:$J$4,0)),'
            f'"estado: Debe ser Presente, Ausente o Justificado",'
            f'IF(COUNTIFS($A$2:$A${r_fin},A{r},$B$2:$B${r_fin},B{r})>1,'
            f'"rut_jugador: Registro duplicado para esta fecha",'
            f'"OK"))))))))'
        )
        cv = ws.cell(row=r, column=col_val, value=f_val)
        cv.fill = fill_crema
        cv.alignment = izq
        cv.border = borde

    _aplicar_formato_condicional_validacion(ws, col_val_idx=col_val, ultima_col_entrada_idx=n_in)

    # Listas desplegables + recomendaciones interactivas en todas las celdas de entrada
    dv_fecha = DataValidation(
        type="date",
        operator="between",
        formula1=_EXCEL_FECHA_MIN,
        formula2=_EXCEL_FECHA_MAX,
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_fecha.promptTitle = "Fecha de sesión"
    dv_fecha.prompt = "Obligatorio. Ingresa la fecha en formato DD/MM/AAAA.\nEjemplo: 20/10/2026"
    dv_fecha.errorTitle = "Fecha no válida"
    dv_fecha.error = "Ingresa una fecha válida entre 2023 y 2035 (DD/MM/AAAA)."
    ws.add_data_validation(dv_fecha)
    dv_fecha.add(f"A2:A{r_fin}")

    _agregar_tooltip_celda(
        ws, 2, "RUT del jugador",
        "Escribe el RUT de un alumno activo (con o sin guion). Puedes copiarlo desde la hoja Catalogos.",
        ejemplo="21988505-9", obligatorio=True, r_fin=r_fin,
    )

    if tiene_cats:
        dv_cat = DataValidation(
            type="list",
            formula1=f"Catalogos!$G$2:$G${cat_end}",
            allow_blank=True,
            showInputMessage=True,
            showErrorMessage=True,
        )
        dv_cat.promptTitle = "Categoría"
        dv_cat.prompt = "Obligatorio. Elige la categoría desde la lista. Debe coincidir con la categoría asignada al jugador."
        dv_cat.error = "Elige una categoría válida de la lista."
        dv_cat.errorTitle = "Categoría no válida"
        ws.add_data_validation(dv_cat)
        dv_cat.add(f"C2:C{r_fin}")
    else:
        _agregar_tooltip_celda(ws, 3, "Categoría", "Categoría asignada al jugador.", ejemplo="Sub-12", obligatorio=True, r_fin=r_fin)

    dv_est = DataValidation(
        type="list",
        formula1="Catalogos!$J$2:$J$4",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_est.promptTitle = "Estado de asistencia"
    dv_est.prompt = "Obligatorio. Elige Presente, Ausente o Justificado desde la lista desplegable."
    dv_est.error = "Elige Presente, Ausente o Justificado."
    dv_est.errorTitle = "Estado no válido"
    ws.add_data_validation(dv_est)
    dv_est.add(f"D2:D{r_fin}")

    _agregar_tooltip_celda(
        ws, 5, "Observación",
        "Nota opcional (por ejemplo, motivo de justificación o atraso).",
        ejemplo="Licencia médica", obligatorio=False, r_fin=r_fin,
    )

    _proteger_hoja_datos(ws, n_in=n_in, r_fin=r_fin)

    pasos = [
        "",
        "Cómo usar esta plantilla:",
        "1.  Ve a la hoja «Asistencia» (pestaña de abajo) y completa solo las columnas verdes.",
        "2.  Al seleccionar cada celda verás recomendaciones, formato esperado y listas desplegables.",
        "3.  Las columnas azules (profesor y jugador) y dorada (resultado_validacion) están protegidas y se completan solas.",
        "4.  Revisa que «resultado_validacion» diga OK en verde (si aparece en rosado, corrige el error indicado).",
        "5.  En la hoja «Catalogos» (solo lectura) puedes consultar RUTs, nombres y categorías de alumnos activos.",
        "6.  Guarda el archivo y súbelo en Control de Asistencia → Carga Masiva (Excel).",
        "",
    ]
    tabla_ref = [
        (nom, ayuda, "Obligatorio" if obl else "Opcional", ej)
        for nom, obl, _w, ej, ayuda in COLUMNAS_ASISTENCIA
    ] + [
        ("profesor", "Se completa automáticamente (protegida) según la categoría elegida.", "Automático", "Carlos Soto Vera"),
        ("jugador", "Se completa automáticamente (protegida) buscando el RUT en Catalogos.", "Automático", "Elías Castillo"),
        ("resultado_validacion", "Valida fecha, RUT, coincidencia de categoría, estado y duplicados (protegida).", "Automático", "OK"),
    ]
    _estilizar_hoja_instrucciones(
        wb,
        subtitulo="Plantilla de Carga Masiva de Asistencia  ·  Con validación en vivo",
        pasos=pasos,
        columnas_tabla=tabla_ref,
    )
    _reordenar_hojas(wb, ["Instrucciones", "Asistencia", "Catalogos"], activa=0)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# =============================================================================
# 3. PLANTILLA DE PAGOS (MENSUALIDAD Y MATRÍCULA CON VALIDACIÓN EN VIVO)
# =============================================================================

def generar_plantilla_pagos(jugadores: list[dict], categorias: list[dict], conceptos: list[dict] | None = None) -> bytes:
    """Genera la plantilla .xlsx de carga masiva de pagos con lookups y validación en vivo."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Pagos"

    meta = _crear_hoja_catalogos(
        wb,
        jugadores=jugadores,
        categorias=categorias,
        incluir_listas_pagos=True,
    )
    jug_end = meta["jug_end_row"]

    fill_in = PatternFill("solid", fgColor=_VERDE_HDR)
    fill_auto_hdr = PatternFill("solid", fgColor=_AZUL_HDR)
    fill_val_hdr = PatternFill("solid", fgColor=_ORO_HDR)
    fill_par = PatternFill("solid", fgColor=_GRIS_CLARO)
    fill_auto = PatternFill("solid", fgColor=_AZUL_SUAVE)
    fill_crema = PatternFill("solid", fgColor=_CREMA_VAL)
    fuente_hdr = Font(name="Calibri", size=11, bold=True, color=_BLANCO)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    izq = Alignment(horizontal="left", vertical="center")
    borde = _borde()

    n_in = len(COLUMNAS_PAGOS)  # A..G (1..7)
    col_jug = n_in + 1          # H (8)
    col_cat = n_in + 2          # I (9)
    col_val = n_in + 3          # J (10)

    for idx, (nombre, obligatorio, ancho, ejemplo, ayuda) in enumerate(COLUMNAS_PAGOS, start=1):
        celda = ws.cell(row=1, column=idx, value=nombre)
        celda.fill = fill_in
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(idx)].width = ancho
        etiqueta = "OBLIGATORIO. " if obligatorio else "Condicional. "
        com = Comment(f"{etiqueta}{ayuda}\n\nEjemplo: {ejemplo}", "Plantilla")
        com.width = 260
        com.height = 115
        celda.comment = com

    for c_idx, nom_auto, ancho_auto, fill_h, nota_auto in [
        (col_jug, "jugador", 26, fill_auto_hdr, "Se autocompleta buscando el rut_jugador en Catalogos."),
        (col_cat, "categoria", 20, fill_auto_hdr, "Se autocompleta con la categoría actual del alumno."),
        (col_val, "resultado_validacion", 48, fill_val_hdr, "Muestra OK en verde o el error exacto de la fila."),
    ]:
        celda = ws.cell(row=1, column=c_idx, value=nom_auto)
        celda.fill = fill_h
        celda.font = fuente_hdr
        celda.alignment = centro
        celda.border = borde
        ws.column_dimensions[get_column_letter(c_idx)].width = ancho_auto
        _agregar_comentario_auto(celda, nota_auto)

    ws.row_dimensions[1].height = 34
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(col_val)}{MAX_FILAS + 1}"

    r_fin = MAX_FILAS + 1
    for r in range(2, r_fin + 1):
        for col in range(1, n_in + 1):
            c = ws.cell(row=r, column=col)
            c.border = borde
            if col == 1:
                c.number_format = "DD/MM/YYYY"
                c.alignment = centro
            elif col == 2:
                c.number_format = "@"
            elif col == 6:
                c.number_format = "#,##0"
            if r % 2 == 0:
                c.fill = fill_par

        rut_norm = f'UPPER(SUBSTITUTE(SUBSTITUTE(TRIM(B{r}),".",""),"-",""))'
        # H: jugador autocompletado
        f_jug = (
            f'=IF(TRIM(B{r})="","",IFERROR(INDEX(Catalogos!$C$2:$C${jug_end},'
            f'MATCH({rut_norm},Catalogos!$A$2:$A${jug_end},0)),""))'
        )
        cj = ws.cell(row=r, column=col_jug, value=f_jug)
        cj.fill = fill_auto
        cj.alignment = izq
        cj.border = borde

        # I: categoría autocompletada del jugador
        f_cat = (
            f'=IF(TRIM(B{r})="","",IFERROR(INDEX(Catalogos!$D$2:$D${jug_end},'
            f'MATCH({rut_norm},Catalogos!$A$2:$A${jug_end},0)),""))'
        )
        cc = ws.cell(row=r, column=col_cat, value=f_cat)
        cc.fill = fill_auto
        cc.alignment = izq
        cc.border = borde

        # J: resultado_validacion en vivo
        f_val = (
            f'=IF(COUNTA(A{r}:G{r})=0,"",'
            f'IF(OR(A{r}="",NOT(ISNUMBER(A{r})),IFERROR(YEAR(A{r}),0)<2023,IFERROR(A{r}>TODAY(),TRUE)),'
            f'"fecha_pago: Ingresa una fecha válida (DD/MM/AAAA, no futura)",'
            f'IF(TRIM(B{r})="","rut_jugador: Campo obligatorio",'
            f'IF(H{r}="","rut_jugador: Jugador no encontrado en alumnos activos",'
            f'IF(ISERROR(MATCH(TRIM(C{r}),Catalogos!$L$2:$L$3,0)),'
            f'"concepto: Debe ser Mensualidad o Matrícula",'
            f'IF(AND(TRIM(C{r})="Mensualidad",ISERROR(MATCH(TRIM(D{r}),Catalogos!$M$2:$M$13,0))),'
            f'"mes_correspondiente: Selecciona un mes válido para Mensualidad",'
            f'IF(AND(TRIM(C{r})="Mensualidad",OR(NOT(ISNUMBER(E{r})),IFERROR(E{r}*1,0)<2023,IFERROR(E{r}*1,9999)>2035)),'
            f'"anio_correspondiente: Ingresa un año válido (2023-2035)",'
            f'IF(OR(NOT(ISNUMBER(F{r})),IFERROR(F{r}*1,0)<=0,IFERROR(F{r}<>INT(F{r}),TRUE)),'
            f'"monto: Ingresa un monto entero en pesos mayor a 0",'
            f'IF(ISERROR(MATCH(TRIM(G{r}),Catalogos!$N$2:$N$4,0)),'
            f'"metodo_pago: Debe ser Transferencia, Efectivo u Otro",'
            f'IF(COUNTIFS($B$2:$B${r_fin},B{r},$C$2:$C${r_fin},C{r},$D$2:$D${r_fin},D{r}&"",$E$2:$E${r_fin},E{r}&"")>1,'
            f'"Pago repetido en esta planilla (mismo jugador, concepto y periodo)",'
            f'"OK"))))))))))'
        )
        cv = ws.cell(row=r, column=col_val, value=f_val)
        cv.fill = fill_crema
        cv.alignment = izq
        cv.border = borde

    _aplicar_formato_condicional_validacion(ws, col_val_idx=col_val, ultima_col_entrada_idx=n_in)

    # Desplegables, rangos y recomendaciones al seleccionar cada celda de entrada
    dv_fpago = DataValidation(
        type="date",
        operator="between",
        formula1=_EXCEL_FECHA_MIN,
        formula2=_EXCEL_FECHA_MAX,
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_fpago.promptTitle = "Fecha del pago"
    dv_fpago.prompt = "Obligatorio. Fecha en que se recibió el pago (DD/MM/AAAA).\nEjemplo: 08/12/2026"
    dv_fpago.errorTitle = "Fecha no válida"
    dv_fpago.error = "Ingresa una fecha válida entre 2023 y 2035 (DD/MM/AAAA)."
    ws.add_data_validation(dv_fpago)
    dv_fpago.add(f"A2:A{r_fin}")

    _agregar_tooltip_celda(
        ws, 2, "RUT del jugador",
        "Escribe el RUT de un alumno activo (con o sin guion). Puedes consultarlo en la hoja Catalogos.",
        ejemplo="21988505-9", obligatorio=True, r_fin=r_fin,
    )

    dv_con = DataValidation(
        type="list",
        formula1="Catalogos!$L$2:$L$3",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_con.promptTitle = "Concepto del pago"
    dv_con.prompt = "Obligatorio. Elige Mensualidad o Matrícula (pago único) desde la lista."
    dv_con.error = "Elige Mensualidad o Matrícula."
    dv_con.errorTitle = "Concepto no válido"
    ws.add_data_validation(dv_con)
    dv_con.add(f"C2:C{r_fin}")

    dv_mes = DataValidation(
        type="list",
        formula1="Catalogos!$M$2:$M$13",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_mes.promptTitle = "Mes correspondiente"
    dv_mes.prompt = "Obligatorio si concepto = Mensualidad (Enero a Diciembre).\nDéjalo vacío si es Matrícula."
    dv_mes.error = "Elige un mes de Enero a Diciembre."
    dv_mes.errorTitle = "Mes no válido"
    ws.add_data_validation(dv_mes)
    dv_mes.add(f"D2:D{r_fin}")

    dv_anio_p = DataValidation(
        type="whole",
        operator="between",
        formula1="2023",
        formula2="2035",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_anio_p.promptTitle = "Año correspondiente"
    dv_anio_p.prompt = "Obligatorio si concepto = Mensualidad (4 dígitos, ej: 2026).\nDéjalo vacío si es Matrícula."
    dv_anio_p.errorTitle = "Año no válido"
    dv_anio_p.error = "Ingresa un año entre 2023 y 2035."
    ws.add_data_validation(dv_anio_p)
    dv_anio_p.add(f"E2:E{r_fin}")

    dv_monto = DataValidation(
        type="whole",
        operator="greaterThan",
        formula1="0",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_monto.promptTitle = "Monto pagado ($)"
    dv_monto.prompt = "Obligatorio. Solo números enteros mayores a 0, sin signo $ ni puntos.\nEjemplo: 29000"
    dv_monto.errorTitle = "Monto no válido"
    dv_monto.error = "Ingresa un monto numérico entero mayor a 0."
    ws.add_data_validation(dv_monto)
    dv_monto.add(f"F2:F{r_fin}")

    dv_met = DataValidation(
        type="list",
        formula1="Catalogos!$N$2:$N$4",
        allow_blank=True,
        showInputMessage=True,
        showErrorMessage=True,
    )
    dv_met.promptTitle = "Método de pago"
    dv_met.prompt = "Obligatorio. Elige Transferencia, Efectivo u Otro desde la lista desplegable."
    dv_met.error = "Elige Transferencia, Efectivo u Otro."
    dv_met.errorTitle = "Método no válido"
    ws.add_data_validation(dv_met)
    dv_met.add(f"G2:G{r_fin}")

    _proteger_hoja_datos(ws, n_in=n_in, r_fin=r_fin)

    precios_info = ""
    if conceptos:
        pares = [f"{c.get('nombre')}: ${int(float(c.get('monto_actual', 0))):,}".replace(",", ".") for c in conceptos]
        precios_info = "•  Precios vigentes de referencia: " + " · ".join(pares)

    pasos = [
        "",
        "Cómo usar esta plantilla:",
        "1.  Ve a la hoja «Pagos» (pestaña de abajo) y completa solo las columnas verdes.",
        "2.  Al seleccionar cada celda verás recomendaciones, reglas y listas desplegables.",
        "3.  Si concepto = Matrícula, deja vacíos mes_correspondiente y anio_correspondiente.",
        "4.  Las columnas azules (jugador, categoria) y dorada (resultado_validacion) están protegidas y se calculan solas.",
        "5.  Revisa que «resultado_validacion» marque OK en verde (si la fila sale rosada, corrige el error indicado).",
        "6.  Guarda el archivo y súbelo en Registro de Pagos → Carga Masiva (Excel).",
        "",
        "Referencia:",
        precios_info or "•  Puedes consultar los RUTs y categorías vigentes en la hoja «Catalogos».",
        "•  Las hojas «Instrucciones» y «Catalogos» están protegidas en modo solo lectura.",
        "",
    ]
    tabla_ref = [
        (nom, ayuda, "Obligatorio" if obl else "Si Mensualidad", ej)
        for nom, obl, _w, ej, ayuda in COLUMNAS_PAGOS
    ] + [
        ("jugador", "Se completa automáticamente (protegida) buscando el RUT en Catalogos.", "Automático", "Elías Castillo"),
        ("categoria", "Se completa automáticamente (protegida) según el alumno.", "Automático", "Sub-12"),
        ("resultado_validacion", "Valida fecha, RUT existente, concepto, periodo, monto y método (protegida).", "Automático", "OK"),
    ]
    _estilizar_hoja_instrucciones(
        wb,
        subtitulo="Plantilla de Carga Masiva de Pagos  ·  Con validación en vivo",
        pasos=pasos,
        columnas_tabla=tabla_ref,
    )
    _reordenar_hojas(wb, ["Instrucciones", "Pagos", "Catalogos"], activa=0)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# =============================================================================
# 4. EXPORTACIÓN CORPORATIVA DE LISTADOS / REPORTES
# =============================================================================

def exportar_excel_corporativo(
    hojas: dict[str, "pd.DataFrame"],
    titulo: str = "Reporte",
) -> bytes:
    """Genera un .xlsx con estilo corporativo a partir de uno o más DataFrames.

    Parameters
    ----------
    hojas : dict[str, DataFrame]
        Nombre de hoja → DataFrame a exportar.
    titulo : str
        Texto que aparece en la barra de título de cada hoja.

    Returns
    -------
    bytes
        Contenido del archivo .xlsx listo para ``st.download_button``.
    """
    import pandas as pd

    wb = Workbook()
    wb.remove(wb.active)

    hdr_fill = PatternFill("solid", fgColor=_ROJO)
    sub_fill = PatternFill("solid", fgColor=_NEGRO)
    sub_font = Font(name="Calibri", size=10, bold=True, color=_BLANCO)
    col_hdr_fill = PatternFill("solid", fgColor=_AZUL_HDR)
    col_hdr_font = Font(name="Calibri", size=10, bold=True, color=_BLANCO)
    fill_par = PatternFill("solid", fgColor=_GRIS_CLARO)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    izq_wrap = Alignment(horizontal="left", vertical="center", wrap_text=True)
    borde = _borde()
    fecha_gen = datetime.now().strftime("%d/%m/%Y %H:%M")

    for nombre_hoja, df in hojas.items():
        ws = wb.create_sheet(nombre_hoja[:31])
        n_cols = max(len(df.columns), 1)

        # --- Fila 1: título corporativo ---
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
        t = ws.cell(row=1, column=1, value="ACADEMIA DEPORTIVA LA SERENA")
        t.fill = hdr_fill
        t.font = Font(name="Calibri", size=14, bold=True, color=_BLANCO)
        t.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[1].height = 32

        # --- Fila 2: subtítulo + fecha ---
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n_cols)
        s = ws.cell(row=2, column=1, value=f"{titulo}  ·  Generado el {fecha_gen}")
        s.fill = sub_fill
        s.font = sub_font
        s.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 22

        # --- Fila 3: vacía (separador) ---
        ws.row_dimensions[3].height = 6

        # --- Fila 4: encabezados de columnas ---
        fila_hdr = 4
        for col_i, col_name in enumerate(df.columns, start=1):
            c = ws.cell(row=fila_hdr, column=col_i, value=col_name)
            c.fill = col_hdr_fill
            c.font = col_hdr_font
            c.alignment = centro
            c.border = borde
        ws.row_dimensions[fila_hdr].height = 28

        # --- Datos ---
        for r_idx, (_, row) in enumerate(df.iterrows(), start=fila_hdr + 1):
            for col_i, val in enumerate(row, start=1):
                c = ws.cell(row=r_idx, column=col_i, value=val)
                c.border = borde
                c.alignment = izq_wrap
                if (r_idx - fila_hdr) % 2 == 0:
                    c.fill = fill_par

        # --- Fila de totales: conteo ---
        fila_total = fila_hdr + len(df) + 1
        ws.cell(row=fila_total, column=1, value=f"Total: {len(df)} registros").font = Font(
            name="Calibri", size=9, bold=True, color="666666", italic=True,
        )

        # --- Auto-ancho de columnas ---
        for col_i, col_name in enumerate(df.columns, start=1):
            max_len = len(str(col_name))
            for r_idx in range(fila_hdr + 1, fila_hdr + min(len(df), 100) + 1):
                val = ws.cell(row=r_idx, column=col_i).value
                if val is not None:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[get_column_letter(col_i)].width = min(max_len + 4, 45)

        # --- Filtro y congelar encabezados ---
        ultima_letra = get_column_letter(n_cols)
        ws.auto_filter.ref = f"A{fila_hdr}:{ultima_letra}{fila_hdr + len(df)}"
        ws.freeze_panes = f"A{fila_hdr + 1}"
        ws.sheet_view.showGridLines = False

    if wb.sheetnames:
        wb.active = 0

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
