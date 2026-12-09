"""
=============================================================================
 UTILIDADES COMPARTIDAS PARA LAS CARGAS MASIVAS (Jugadores, Pagos, Asistencia)
=============================================================================
Todo lo que las tres cargas tienen en común vive aquí, para que se comporten
igual y ninguna se caiga por un archivo raro:

  - leer_excel(): lectura segura (tamaño, tipo real del archivo, contraseña,
    .xls antiguo), encabezados tolerantes (mayúsculas, tildes, espacios,
    título sobre la tabla), número de fila REAL de Excel y límite de filas.
  - Normalizadores/validadores: RUT (con DV), teléfono, correo, enteros,
    montos CLP y textos (largo máximo y bloqueo de inyección de fórmulas).
  - huella_archivo(): hash del archivo para evitar guardarlo dos veces.

Ninguna función de este módulo lanza excepciones hacia la interfaz.
=============================================================================
"""

from __future__ import annotations

import hashlib
import io
import logging
import math
import re
import unicodedata
from datetime import date, datetime

import pandas as pd

logger = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024  # 5 MB: una plantilla de 500 filas pesa ~100 KB
FILAS_BUSQUEDA_ENCABEZADO = 10  # el encabezado puede estar en las primeras 10 filas
COL_FILA = "Fila Excel"

_FIRMA_XLSX = b"PK\x03\x04"
_FIRMA_OLE = b"\xd0\xcf\x11\xe0"  # .xls antiguo o .xlsx protegido con contraseña

_GUIONES = "‐‑‒–—―−﹘﹣－"
_INVISIBLES = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_INICIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")
# Textos que en realidad significan "sin dato"
_MARCADORES_VACIO = {"nan", "n/a", "na", "null", "none", "-", "--", "s/i", "si/no", "sin dato",
                     "sin datos", "#n/a", "no tiene", "no aplica", "x", "?", "."}


# =============================================================================
# TEXTO
# =============================================================================

def clave_texto(valor) -> str:
    """Clave de comparación: sin tildes, minúsculas, espacios simples.

    'Categoría ' -> 'categoria', 'Año Nacimiento' -> 'anio nacimiento'.
    """
    s = unicodedata.normalize("NFKD", str(valor or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[_\s]+", " ", s.translate(_INVISIBLES)).strip().lower()
    return re.sub(r"\bano\b", "anio", s)


def limpiar_celda(valor) -> str:
    """Convierte cualquier celda a texto limpio. Nunca lanza excepción."""
    try:
        if valor is None:
            return ""
        if isinstance(valor, bool):
            return "VERDADERO" if valor else "FALSO"
        if isinstance(valor, (datetime, pd.Timestamp)):
            return "" if pd.isna(valor) else valor.strftime("%d/%m/%Y")
        if isinstance(valor, date):
            return valor.strftime("%d/%m/%Y")
        if isinstance(valor, float):
            if math.isnan(valor):
                return ""
            if math.isinf(valor):
                return str(valor)
            return str(int(valor)) if valor.is_integer() else repr(valor)
        texto = str(valor).translate(_INVISIBLES).replace(" ", " ")
        texto = re.sub(r"[ \t\r\n]+", " ", texto).strip()
        return texto
    except Exception:  # noqa: BLE001 - una celda rara no debe tumbar la carga
        return ""


def texto_valido(valor: str, campo: str, max_len: int = 120) -> str | None:
    """Devuelve el motivo del error o None si el texto sirve."""
    if not valor or clave_texto(valor) in _MARCADORES_VACIO:
        return f"falta {campo}"
    if len(valor) > max_len:
        return f"{campo} es demasiado largo (máx. {max_len} caracteres)"
    if valor.startswith(_INICIO_FORMULA):
        return f"{campo} no puede empezar con = + - @"
    return None


# =============================================================================
# RUT
# =============================================================================

def _dv_rut(cuerpo: str) -> str:
    suma, mult = 0, 2
    for c in reversed(cuerpo):
        suma += int(c) * mult
        mult = 2 if mult == 7 else mult + 1
    r = 11 - (suma % 11)
    return "0" if r == 11 else "K" if r == 10 else str(r)


def normalizar_rut(valor) -> str | None:
    """Devuelve el RUT como '12345678-5' (sin puntos, K mayúscula) o None si es inválido.

    Acepta puntos, espacios, guiones tipográficos y RUT sin guion.
    """
    s = limpiar_celda(valor).upper()
    if not s:
        return None
    for g in _GUIONES:
        s = s.replace(g, "-")
    s = re.sub(r"[.\s]", "", s)
    if "-" not in s and re.fullmatch(r"\d{7,8}[\dK]", s):
        s = f"{s[:-1]}-{s[-1]}"
    m = re.fullmatch(r"(\d{7,8})-([\dK])", s)
    if not m:
        return None
    cuerpo, dv = m.groups()
    cuerpo = cuerpo.lstrip("0") or "0"
    if len(cuerpo) < 7 or _dv_rut(cuerpo) != dv:
        return None
    return f"{cuerpo}-{dv}"


def clave_rut(valor) -> str:
    """Clave de cruce: solo dígitos y K. Sirve aunque el RUT guardado tenga puntos."""
    s = str(valor or "").upper()
    for g in _GUIONES:
        s = s.replace(g, "-")
    return re.sub(r"[^0-9K]", "", s).lstrip("0")


# =============================================================================
# TELÉFONO / CORREO
# =============================================================================

_RE_CORREO = re.compile(r"^[A-Za-z0-9._%+'\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,}$")


def normalizar_telefono(valor) -> str | None:
    """Teléfono chileno a formato +569XXXXXXXX / +56XXXXXXXXX. None si no sirve."""
    s = limpiar_celda(valor)
    if not s or re.search(r"[A-Za-z]", s):
        return None
    d = re.sub(r"\D", "", s)
    if not s.startswith("+"):
        d = d.lstrip("0")  # 09 1234 5678 -> 912345678
    if d.startswith("56") and len(d) == 11:
        return f"+{d}"
    if len(d) == 9:
        return f"+56{d}"
    if len(d) == 8:  # celular escrito sin el 9 inicial
        return f"+569{d}"
    if s.startswith("+") and 10 <= len(d) <= 15:  # número extranjero
        return f"+{d}"
    return None


def normalizar_correo(valor) -> str | None:
    s = limpiar_celda(valor).replace(" ", "").lower()
    if not s or len(s) > 254 or ".." in s or not _RE_CORREO.match(s):
        return None
    return s


# =============================================================================
# NÚMEROS
# =============================================================================

def entero(valor, minimo: int, maximo: int) -> int | None:
    """Entero dentro de [minimo, maximo]. Rechaza decimales, inf, textos."""
    s = limpiar_celda(valor).replace(" ", "")
    if not s:
        return None
    try:
        f = float(s)
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(f) or not f.is_integer():
        return None
    n = int(f)
    return n if minimo <= n <= maximo else None


def monto_clp(valor, maximo: int = 10_000_000) -> int | None:
    """Monto en pesos: acepta 29000, '29.000', '$29.000', '29000,00'. None si no sirve."""
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        try:
            if not math.isfinite(valor) or float(valor) != int(valor):
                return None
            n = int(valor)
        except (ValueError, OverflowError):
            return None
        return n if 0 < n <= maximo else None
    s = limpiar_celda(valor).replace("$", "").replace(" ", "")
    if re.fullmatch(r"\d+,0+", s):
        s = s.split(",")[0]
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # separador de miles chileno
        s = s.replace(".", "")
    elif re.fullmatch(r"\d+\.0+", s):  # 29000.0 escrito como texto
        s = s.split(".")[0]
    if not re.fullmatch(r"\d+", s):
        return None
    n = int(s)
    return n if 0 < n <= maximo else None


def parsear_fecha(valor, minimo: date = date(2023, 1, 1), maximo: date = date(2035, 12, 31)) -> date | None:
    txt = limpiar_celda(valor).split(" ")[0].split("T")[0]
    if not txt:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%y", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
        return dt if minimo <= dt <= maximo else None
    return None


# =============================================================================
# ARCHIVO
# =============================================================================

def huella_archivo(archivo) -> str:
    try:
        return hashlib.sha256(archivo.getvalue()).hexdigest()
    except Exception:  # noqa: BLE001
        return ""


def fila_de(idx, posicion: int) -> str:
    """Número de fila de Excel para mostrar (las filas agregadas en la tabla dicen 'nueva')."""
    try:
        n = int(idx)
        return str(n) if n >= 2 else f"nueva {posicion}"
    except (TypeError, ValueError):
        return f"nueva {posicion}"


def _bytes_de(archivo) -> bytes:
    if hasattr(archivo, "getvalue"):
        return archivo.getvalue()
    datos = archivo.read()
    try:
        archivo.seek(0)
    except Exception:  # noqa: BLE001
        pass
    return datos


def leer_excel(
    archivo,
    columnas: list[str],
    requeridas: list[str] | None = None,
    alias: dict[str, list[str]] | None = None,
    nombre_hoja: str = "",
    max_filas: int = 500,
):
    """Lee la hoja de la plantilla y devuelve (df, error, aviso, info).

    - df: columnas = `columnas` (texto limpio), índice = número de fila REAL de Excel.
    - error: el archivo no sirve (df es None).
    - aviso: no hay nada que cargar (df es None).
    - info: lista de mensajes informativos (hoja usada, columnas ignoradas, etc.).
    Nunca lanza excepción.
    """
    requeridas = requeridas or columnas
    alias = alias or {}
    info: list[str] = []
    try:
        datos = _bytes_de(archivo)
    except Exception as e:  # noqa: BLE001
        logger.error(f"No se pudo leer el archivo subido: {e}")
        return None, "No se pudo leer el archivo subido. Intenta subirlo otra vez.", None, info

    if not datos:
        return None, "El archivo está vacío (0 bytes). Vuelve a guardarlo desde Excel y súbelo de nuevo.", None, info
    if len(datos) > MAX_BYTES:
        return None, (f"El archivo pesa {len(datos) / 1_048_576:.1f} MB y el máximo es "
                      f"{MAX_BYTES // 1_048_576} MB. Usa la plantilla oficial."), None, info
    if datos.startswith(_FIRMA_OLE):
        return None, ("El archivo está protegido con contraseña o es un Excel antiguo (.xls). "
                      "Ábrelo en Excel, quita la contraseña y usa «Guardar como» → Libro de Excel (.xlsx)."), None, info
    if not datos.startswith(_FIRMA_XLSX):
        return None, ("El archivo no es un Excel real (.xlsx): quizás es un CSV o texto con la extensión "
                      "cambiada. Descarga la plantilla oficial, complétala y súbela tal cual."), None, info

    try:
        hojas = pd.read_excel(io.BytesIO(datos), sheet_name=None, header=None, dtype=object,
                              engine="openpyxl", keep_default_na=False, na_values=[])
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Excel ilegible: {e}")
        return None, ("No se pudo leer el archivo: parece dañado o incompleto. "
                      "Ábrelo en Excel, guárdalo de nuevo como .xlsx y vuelve a subirlo."), None, info
    if not hojas:
        return None, "El archivo no tiene ninguna hoja.", None, info

    # Mapa clave_normalizada -> nombre oficial
    claves = {}
    for col in columnas:
        claves[clave_texto(col)] = col
        for a in alias.get(col, []):
            claves[clave_texto(a)] = col

    def _mapear(fila) -> dict[int, str]:
        m: dict[int, str] = {}
        for i, v in enumerate(fila):
            oficial = claves.get(clave_texto(v))
            if oficial and oficial not in m.values():  # si hay duplicada, manda la primera
                m[i] = oficial
        return m

    candidatas = []  # (nombre_hoja, df_crudo, fila_encabezado, mapa)
    mejor_faltantes = None
    for nom, crudo in hojas.items():
        for r in range(min(FILAS_BUSQUEDA_ENCABEZADO, len(crudo))):
            mapa = _mapear(crudo.iloc[r].tolist())
            falt = [c for c in requeridas if c not in mapa.values()]
            if not falt:
                candidatas.append((nom, crudo, r, mapa))
                break
            if mapa and (mejor_faltantes is None or len(falt) < len(mejor_faltantes)):
                mejor_faltantes = falt

    if not candidatas:
        falt = mejor_faltantes or requeridas
        return None, (
            "No se encontró la tabla de la plantilla. Faltan o cambiaron de nombre las columnas: "
            + ", ".join(f"«{c}»" for c in falt)
            + ". Vuelve a descargar la plantilla y no borres ni renombres los encabezados."
        ), None, info

    pref = [c for c in candidatas if clave_texto(c[0]) == clave_texto(nombre_hoja)]
    nom, crudo, r_hdr, mapa = (pref or candidatas)[0]
    if len(candidatas) > 1:
        otras = ", ".join(f"«{c[0]}»" for c in candidatas if c[0] != nom)
        info.append(f"Se usó la hoja «{nom}». Se ignoraron otras hojas con las mismas columnas: {otras}.")
    elif nombre_hoja and clave_texto(nom) != clave_texto(nombre_hoja):
        info.append(f"Se usó la hoja «{nom}».")
    if r_hdr > 0:
        info.append(f"Los encabezados se encontraron en la fila {r_hdr + 1}.")

    cuerpo = crudo.iloc[r_hdr + 1:, list(mapa.keys())].copy()
    cuerpo.columns = [mapa[i] for i in mapa]
    for col in columnas:
        if col not in cuerpo.columns:
            cuerpo[col] = ""
    cuerpo = cuerpo[columnas]
    cuerpo = cuerpo.apply(lambda s: s.map(limpiar_celda))
    cuerpo.index = [int(i) + 1 for i in cuerpo.index]  # fila real de Excel (1-based)
    cuerpo.index.name = COL_FILA
    cuerpo = cuerpo[(cuerpo != "").any(axis=1)]

    if cuerpo.empty:
        return None, None, "El archivo no tiene filas con datos. Completa la plantilla y vuelve a subirlo.", info
    if len(cuerpo) > max_filas:
        return None, (f"El archivo tiene {len(cuerpo)} filas con datos y el máximo es {max_filas}. "
                      "Divídelo en varios archivos."), None, info
    return cuerpo, None, None, info
