import re
from datetime import date, datetime

import streamlit as st

# =============================================================================
# CONSTANTES COMPARTIDAS
# =============================================================================

MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
]


def hoy_chile() -> date:
    """Fecha de hoy en Chile. El servidor (Streamlit Cloud) corre en UTC y, de
    noche, UTC ya está en el día siguiente: sin esto se aceptarían fechas del
    "futuro" y se rechazaría la fecha de hoy."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Santiago")).date()
    except Exception:
        return date.today()


def a_hora_chile(ts) -> datetime | None:
    """Convierte un timestamp de la BD (ISO, en UTC) a la hora de Chile."""
    if not ts:
        return None
    try:
        dt = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            from datetime import timezone
            dt = dt.replace(tzinfo=timezone.utc)
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/Santiago"))
    except Exception:
        return None


def fecha_hora_chile(ts, con_hora: bool = True) -> str:
    """'2026-12-22T01:47:00+00:00' -> '21/12/2026 22:47' (hora de Chile).
    Sin esto, lo enviado de noche se mostraba con la fecha del día siguiente."""
    dt = a_hora_chile(ts)
    if not dt:
        return str(ts or "")[:16].replace("T", " ")
    return dt.strftime("%d/%m/%Y %H:%M" if con_hora else "%d/%m/%Y")


def format_cat(cat):
    """Formatea una categoría (dict o str) para selectboxes."""
    if isinstance(cat, dict):
        return cat["nombre"]
    return cat


def clp(valor) -> str:
    """Formatea un monto con punto como separador de miles (formato chileno).

    Ej: 29000 -> "29.000". Pensado para usarse con el signo $ aparte, p. ej.
    f"${clp(monto)}". Si el valor no es numérico, se devuelve tal cual.
    """
    try:
        return f"{float(valor):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return str(valor)


def validar_rut(rut: str) -> bool:
    """
    Valida un RUT chileno.
    Formato esperado: ^\\d{7,8}-[\\dkK]$ (ej: 12345678-9)
    """
    rut = rut.strip()
    if not re.match(r"^\d{7,8}-[\dkK]$", rut):
        return False
    
    # Validar digito verificador
    cuerpo, dv = rut.split('-')
    dv = dv.upper()
    
    suma = 0
    multiplo = 2
    for c in reversed(cuerpo):
        suma += int(c) * multiplo
        multiplo += 1
        if multiplo == 8:
            multiplo = 2
            
    esperado = 11 - (suma % 11)
    if esperado == 11:
        dv_esperado = '0'
    elif esperado == 10:
        dv_esperado = 'K'
    else:
        dv_esperado = str(esperado)
        
    return dv == dv_esperado


def normalizar_rut_simple(rut: str) -> str:
    """Deja el RUT como '12345678-K': sin puntos ni espacios, K mayúscula.

    No valida el dígito verificador (para eso está validar_rut). Si viene sin
    guion y tiene al menos 8 caracteres, lo inserta antes del último.
    """
    limpio = re.sub(r"[\.\s]+", "", str(rut or "")).upper()
    if "-" not in limpio and len(limpio) >= 8:
        limpio = f"{limpio[:-1]}-{limpio[-1]}"
    return limpio


# =============================================================================
# VALIDACIÓN DE NOMBRES, TELÉFONOS Y CORREOS (compartida por todos los formularios)
# =============================================================================

_LETRAS = "A-Za-zÁÉÍÓÚÜÑáéíóúüñ"
# Una palabra de nombre: solo letras; el apóstrofe y el guion van entre letras
# (O'Higgins, Pérez-Cotapos).
_PALABRA_NOMBRE_RE = re.compile(rf"^[{_LETRAS}]+(?:['’\-][{_LETRAS}]+)*$")
_VOCALES = set("aeiouáéíóúüy")
# Trozos típicos de "teclazo" que no aparecen en nombres reales.
_TECLAZOS = (
    "asd", "sdf", "dfg", "fgh", "ghj", "hjk", "jkl", "klñ", "zxc", "xcv",
    "cvb", "vbn", "bnm", "qwe", "qaz", "wsx", "rty", "tyu", "dsa", "fds",
)
_FILAS_TECLADO = ("qwertyuiop", "asdfghjklñ", "zxcvbnm")
_FILAS_TECLADO = _FILAS_TECLADO + tuple(f[::-1] for f in _FILAS_TECLADO)
_CORREO_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def _palabra_sospechosa(palabra: str) -> bool:
    """True si la palabra parece basura (repetida, sin vocales, teclazo)."""
    p = palabra.lower().replace("'", "").replace("’", "").replace("-", "")
    if len(p) < 2:
        return True
    if not any(c in _VOCALES for c in p):
        return True
    if re.search(r"(.)\1{2,}", p):             # 'aaa', 'jooon': tres letras iguales seguidas
        return True
    if len(p) >= 6 and re.fullmatch(r"(.{2,3})\1+", p):
        return True                            # 'asdasd', 'lalala': mismo trozo repetido
    if re.search(r"[^aeiouáéíóúüy]{5,}", p):   # 5 consonantes seguidas
        return True
    # Teclazos. Un trío suelto ('asd', 'rty') aparece en nombres reales
    # (Asdrúbal, Marty), así que solo cuenta si la palabra EMPIEZA con él y es
    # corta ('Asdad', 'Qwea') o si contiene dos tríos distintos. Una corrida de
    # 4+ teclas seguidas de una fila del teclado ('asdf', 'rtyu') siempre es basura.
    if any(fila[i:i + 4] in p for fila in _FILAS_TECLADO for i in range(len(fila) - 3)):
        return True
    trios = [t for t in _TECLAZOS if t in p]
    if len(trios) >= 2 or (trios and len(p) <= 6 and any(p.startswith(t) for t in trios)):
        return True
    return False


def validar_nombre_completo(nombre: str, etiqueta: str = "El nombre") -> str | None:
    """Valida un nombre de persona. Devuelve el mensaje de error o None si sirve.

    Exige al menos 2 palabras, solo letras (con tildes, ñ, apóstrofe y guion),
    cada una de 2 o más letras, y rechaza texto basura: teclazos ('asda asdad'),
    letras repetidas ('aaa'), palabras sin vocales o todas las palabras iguales.
    """
    limpio = " ".join(str(nombre or "").split())
    if not limpio:
        return f"{etiqueta} es obligatorio."
    if len(limpio) > 100:
        return f"{etiqueta} es demasiado largo (máximo 100 caracteres)."
    palabras = limpio.split(" ")
    if len(palabras) < 2:
        return f"{etiqueta} debe incluir nombre y apellido (al menos 2 palabras)."
    for p in palabras:
        if not _PALABRA_NOMBRE_RE.match(p):
            return f"{etiqueta} solo puede tener letras (sin números ni símbolos)."
        if len(re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ]", "", p)) < 2:
            return f"Cada palabra de {etiqueta.lower()} debe tener al menos 2 letras."
    if len({p.lower() for p in palabras}) == 1:
        return f"{etiqueta} no parece válido: repite la misma palabra."
    if any(_palabra_sospechosa(p) for p in palabras):
        return f"{etiqueta} no parece un nombre real. Escríbelo completo (nombre y apellido)."
    return None


def celular_chileno(telefono: str) -> str | None:
    """Devuelve los 9 dígitos del celular chileno (9XXXXXXXX) o None si no lo es.

    Acepta +56, 56, espacios, guiones y paréntesis. Un celular chileno tiene 9
    dígitos y empieza en 9.
    """
    digitos = re.sub(r"\D", "", str(telefono or ""))
    if digitos.startswith("56") and len(digitos) == 11:
        digitos = digitos[2:]
    if len(digitos) == 9 and digitos.startswith("9"):
        return digitos
    return None


def formatear_celular_chileno(telefono: str) -> str:
    """'912345678' / '+56 9 1234-5678' -> '+56 9 1234 5678'. Si no es válido, lo devuelve limpio."""
    num = celular_chileno(telefono)
    if not num:
        return " ".join(str(telefono or "").split())
    return f"+56 {num[0]} {num[1:5]} {num[5:]}"


def validar_celular_chileno(telefono: str, etiqueta: str = "El teléfono") -> str | None:
    """Mensaje de error si no es un celular chileno válido; None si está bien."""
    if not str(telefono or "").strip():
        return f"{etiqueta} es obligatorio."
    if not celular_chileno(telefono):
        return f"{etiqueta} debe ser un celular chileno de 9 dígitos que empiece con 9 (ej: +56 9 1234 5678)."
    return None


def correo_valido(correo: str) -> bool:
    """Formato razonable de correo electrónico (sin espacios, con dominio y TLD)."""
    c = str(correo or "").strip()
    return bool(c) and len(c) <= 254 and ".." not in c and bool(_CORREO_RE.match(c))


# Módulos que un Profesor puede usar de verdad. Son los únicos que la base de
# datos (RLS) le deja operar: leer sus jugadores y marcar asistencia de sus
# categorías. Registrar jugadores, plantillas, categorías y pagos exigen rol
# Administrador porque RLS le niega la escritura a un Profesor.
MODULOS_PROFESOR = ["Inicio", "Control de Asistencia", "Mi QR"]
# Los que el administrador puede activar o quitar en "Control de Accesos".
MODULOS_PROFESOR_CONFIGURABLES = ["Control de Asistencia"]
# Módulos que solo un Administrador puede usar (se muestran deshabilitados).
MODULOS_SOLO_ADMIN = ["Registrar Jugador", "Plantillas", "Categorias", "Pagos"]


def verificar_permisos(nombre_modulo: str) -> bool:
    """Verifica si el usuario actual tiene permisos para acceder al módulo.
    Retorna True si tiene acceso, False si no (y muestra error)."""
    permisos = st.session_state.user.get("permisos") or []
    rol = st.session_state.user.get("rol")
    if rol != "Administrador" and nombre_modulo not in permisos:
        st.error("No tienes permisos para acceder a este módulo.", icon=":material/error:")
        return False
    return True

