# -*- coding: utf-8 -*-
"""Branding masivo de cuentas de X para el ejecutable MWX BRANDING.

Interfaz congelada (la consume ``mwx_branding`` y su runner):

    TIPOS_BRANDING = {
        "justicia": "Justicia",
        "libertad": "Libertad",
        "movimiento": "Movimiento",
        "institucional": "Institucional",
    }
    REGISTROS_BRANDING = {
        "politica": "Política",
        "activista": "Activista",
        "ciudadana": "Ciudadana",
    }
    normalizar_tipo_branding(valor) -> str
    normalizar_registro_branding(valor) -> str
    tipo_branding_desde_cuenta(cuenta) -> str
    generar_branding_por_cuenta(cuentas, tipo_por_usuario=None,
                                contexto="", usar_ia=True,
                                registro_por_usuario=None) -> dict

Reglas:
* El tipo se deduce de la seccion (JUS->justicia, LIB->libertad,
  CI->movimiento, IP->institucional); ``tipo_por_usuario`` MANDA sobre ella.
* ``registro_por_usuario`` (opcional) define el estilo de identidad de cada
  cuenta: ``politica`` (formal/publica), ``activista`` (causa/combativa) o
  ``ciudadana`` (persona comun mexicana). El plan solo incluye ``registro``
  cuando se pidio; sin el kwarg el contrato historico no cambia.
* Limites reales de X: nombre <= 50, handle 4-15 ``[A-Za-z0-9_]``, bio <= 160.
  La ubicacion se fija en "México" (el runner la aplica tal cual).
* Nombres y handles UNICOS en el lote y sin choques con ``usuario``,
  ``handle_actual`` ni ``nombre_mostrado`` de las cuentas recibidas.
* Sin siglas ni nombres de partidos: se reutilizan las validaciones de
  ``cuentas.generador_identidades`` (``_validar_nombre``/``_nombre_prohibido``/
  ``_handle_prohibido``).
* La IA es OPCIONAL. Se usa ``settings.openai_api_key`` y
  ``settings.openai_api_base`` (proxy compatible con OpenAI del API MWX); si
  falta la key o algo falla, el fallback local produce el plan completo.
  Compatible con openai 0.28 y >= 1.0.
* El ``contexto`` solo se usa como referencia de tono/tema en el prompt; el
  fallback local NUNCA lo copia en nombres ni bios.
* Ninguna funcion lanza: los errores se devuelven en ``error`` y el plan se
  completa localmente.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import unicodedata

from loguru import logger

# --------------------------------------------------------------------------- #
# Helpers de generador_identidades (se reutilizan; hay respaldo local por si
# el modulo no esta disponible en un empaquetado recortado).
# --------------------------------------------------------------------------- #
try:  # pragma: no cover - el import normal siempre funciona
    from cuentas import generador_identidades as _gi

    _GI_OK = True
except Exception:  # pragma: no cover - respaldo defensivo
    _gi = None
    _GI_OK = False

try:
    from core.secciones import normalizar_seccion as _normalizar_seccion
except Exception:  # pragma: no cover - respaldo defensivo
    _normalizar_seccion = None

try:
    from core.config import settings as _settings
except Exception:  # pragma: no cover - respaldo defensivo
    _settings = None


# --------------------------------------------------------------------------- #
# Contrato publico y limites de X
# --------------------------------------------------------------------------- #
TIPOS_BRANDING = {
    "justicia": "Justicia",
    "libertad": "Libertad",
    "movimiento": "Movimiento",
    "institucional": "Institucional",
}

REGISTROS_BRANDING = {
    "politica": "Política",
    "activista": "Activista",
    "ciudadana": "Ciudadana",
}

LARGO_MAX_NOMBRE = 50
LARGO_MAX_BIO = 160
UBICACION_DEFAULT = "México"
HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{4,15}$")
_LOTE_IA_MAX = 15
_MODELO_OPENAI = "gpt-4o-mini"

# Respaldo de la lista de partidos (la fuente principal es generador_identidades).
_TOKENS_PARTIDO = {"mc", "morena", "pan", "pri", "prd", "pvem", "pt", "pes", "pmc"}
if _GI_OK:
    try:
        _TOKENS_PARTIDO = set(_gi._TOKENS_PARTIDO) or _TOKENS_PARTIDO
    except Exception:
        pass

__all__ = [
    "TIPOS_BRANDING",
    "REGISTROS_BRANDING",
    "normalizar_tipo_branding",
    "normalizar_registro_branding",
    "tipo_branding_desde_cuenta",
    "generar_branding_por_cuenta",
    "reparar_handles",
]


# --------------------------------------------------------------------------- #
# Normalizacion basica
# --------------------------------------------------------------------------- #
def _quitar_acentos(texto: str) -> str:
    desc = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in desc if not unicodedata.combining(c))


def _normalizar_texto(valor) -> str:
    """Minusculas, sin acentos y con espacios colapsados (None -> "")."""
    if _GI_OK:
        try:
            return _gi._normalizar_texto(valor)
        except Exception:
            pass
    if valor is None:
        return ""
    texto = _quitar_acentos(str(valor).strip().lower())
    return re.sub(r"\s+", " ", texto)


def _normalizar_handle_texto(valor) -> str:
    """Forma canonica de un handle: minusculas, sin @ ni separadores raros."""
    if _GI_OK:
        try:
            return _gi._normalizar_handle_texto(valor)
        except Exception:
            pass
    texto = _normalizar_texto(valor).replace(" ", "_")
    texto = re.sub(r"[^a-z0-9_]", "", texto)
    texto = re.sub(r"_+", "_", texto).strip("_")
    return texto


def _clave_handle(valor) -> str:
    if _GI_OK:
        try:
            return _gi._clave_handle(str(valor or "").lstrip("@"))
        except Exception:
            pass
    return _normalizar_handle_texto(str(valor or "").lstrip("@"))


def _clave_usuario(valor) -> str:
    """Clave de comparacion de usuarios: sin @, minusculas, sin espacios."""
    return str(valor or "").strip().lstrip("@").strip().lower()


def _nombre_prohibido(nombre: str) -> bool:
    if _GI_OK:
        try:
            return _gi._nombre_prohibido(nombre)
        except Exception:
            pass
    plano = _normalizar_texto(nombre)
    if not plano:
        return True
    compacto = plano.replace(" ", "")
    if "movimientociudadan" in compacto or "ciudadanomovimiento" in compacto:
        return True
    tokens = [t for t in re.split(r"[^a-z0-9]+", plano) if t]
    if any(t in _TOKENS_PARTIDO for t in tokens):
        return True
    if tokens and tokens[0] in ("movimiento", "movimientos"):
        for token in tokens[1:4]:
            if token.startswith("ciudadan"):
                return True
    return False


def _handle_prohibido(handle: str) -> bool:
    if _GI_OK:
        try:
            return _gi._handle_prohibido(handle)
        except Exception:
            pass
    h = _normalizar_handle_texto(handle)
    if not h or "movimientociudadan" in h:
        return True
    if any(token in _TOKENS_PARTIDO for token in h.split("_")):
        return True
    return "morena" in h


def _validar_nombre(nombre) -> str:
    """Nombre valido para X (2-4 palabras, <=50, sin siglas de partidos)."""
    if _GI_OK:
        try:
            return _gi._validar_nombre(nombre)
        except Exception:
            pass
    limpio = re.sub(r"\s+", " ", str(nombre or "").strip())
    if not limpio or len(limpio) > LARGO_MAX_NOMBRE:
        return None
    if any(c in limpio for c in "#@/:\\|"):
        return None
    if not re.match(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .'-]+$", limpio):
        return None
    palabras = [p for p in limpio.split(" ") if p]
    if not (2 <= len(palabras) <= 4):
        return None
    if _nombre_prohibido(limpio):
        return None
    return limpio


# Conectores que NO deben quedar al final de un handle (X los rechaza o el
# resultado se ve incompleto: "unidos_por", "instituto_de", ...).
_STOPWORDS_HANDLE = frozenset(
    {
        "a",
        "al",
        "con",
        "de",
        "del",
        "e",
        "el",
        "en",
        "es",
        "la",
        "las",
        "los",
        "o",
        "para",
        "por",
        "que",
        "sin",
        "son",
        "su",
        "sus",
        "u",
        "un",
        "una",
        "uno",
        "unos",
        "unas",
        "y",
    }
)

# Una sola palabra de esta lista es demasiado generica para usarse sola.
_HANDLES_GENERICOS = frozenset(
    {
        "accion",
        "alianza",
        "analisis",
        "cambio",
        "camino",
        "causa",
        "centro",
        "ciudadania",
        "ciudadano",
        "ciudadana",
        "colectivo",
        "comunidad",
        "democracia",
        "derechos",
        "dignidad",
        "fuerza",
        "futuro",
        "gente",
        "gobierno",
        "instituto",
        "institucional",
        "justicia",
        "libertad",
        "mexico",
        "movimiento",
        "nacion",
        "nacional",
        "noticias",
        "observatorio",
        "oficial",
        "patria",
        "paz",
        "politica",
        "pueblo",
        "social",
        "unidad",
        "unido",
        "unida",
        "unidos",
        "unidas",
        "verdad",
        "voz",
        "voces",
    }
)

# Sufijos/segundas palabras para nombres de una sola palabra generica.
_SUFIJOS_COMPLETOS = ("Mexico", "Ciudadana", "Nacional", "MX", "CDMX", "2026")


def _segmentos_handle(handle) -> list:
    """Parte un handle por separadores y fronteras camelCase/letra-digito."""
    segmentos = []
    for bruto in re.split(r"[^A-Za-z0-9]+", str(handle or "")):
        if not bruto:
            continue
        inicio = 0
        for indice in range(1, len(bruto)):
            anterior, actual = bruto[indice - 1], bruto[indice]
            corte = (
                (anterior.islower() and actual.isupper())
                or (anterior.isdigit() != actual.isdigit())
            )
            if corte:
                segmentos.append(bruto[inicio:indice])
                inicio = indice
        segmentos.append(bruto[inicio:])
    return [segmento for segmento in segmentos if segmento]


def _handle_completo(handle) -> bool:
    """True si el handle es legible y no es un fragmento generico/colgante.

    Reglas: no terminar en conector; al menos 2 segmentos significativos o
    una sola palabra no generica de >=10 caracteres. "unidos_por",
    "instituto_de" y "unidad" se rechazan; "UnidosPorGente", "JusticiaYaMX" y
    "MariaLopez" se aceptan.
    """
    texto = str(handle or "").strip().lstrip("@")
    if not HANDLE_RE.match(texto) or texto[0].isdigit():
        return False
    segmentos = _segmentos_handle(texto)
    if not segmentos:
        return False
    if segmentos[-1].lower() in _STOPWORDS_HANDLE:
        return False
    # Casos concatenados TODO en minusculas: ...por / ...de / ...para al final.
    # En CamelCase no se aplica (evita falsos positivos como "ComunidadActiva"
    # que termina en "a", o "MovimientoVerde" que termina en "de").
    bajo = texto.lower()
    if texto.islower():
        for conector in _STOPWORDS_HANDLE:
            if (
                len(conector) >= 2
                and bajo.endswith(conector)
                and len(bajo) > len(conector) + 3
            ):
                return False
    significativos = [
        segmento for segmento in segmentos
        if segmento.lower() not in _STOPWORDS_HANDLE
    ]
    if not significativos:
        return False
    if len(significativos) >= 2:
        return True
    unico = significativos[0].lower()
    return len(texto) >= 10 and unico not in _HANDLES_GENERICOS


def _palabras_handle(nombre: str) -> list:
    """Palabras significativas del nombre (sin conectores ni acentos)."""
    palabras = []
    for bruto in re.split(r"\s+", _quitar_acentos(str(nombre or "")).strip()):
        palabra = re.sub(r"[^a-z0-9]", "", bruto.lower())
        if not palabra or palabra in _STOPWORDS_HANDLE:
            continue
        palabras.append(palabra)
    return palabras or ["voz", "ciudadana"]


def _candidatos_handle(palabras) -> list:
    """Candidatos COMPLETOS (sin cortar palabras) ordenados por preferencia."""
    candidatos = []

    def _agregar(valor):
        valor = str(valor or "").strip("_")
        if valor and valor[0].isdigit() and len(valor) < 15:
            valor = "v" + valor
        if 4 <= len(valor) <= 15 and valor not in candidatos:
            candidatos.append(valor)

    for cantidad in (3, 2):
        if len(palabras) >= cantidad:
            grupo = palabras[:cantidad]
            _agregar("".join(p.capitalize() for p in grupo))
            _agregar("_".join(grupo))
    if len(palabras) >= 3:
        _agregar(palabras[0].capitalize() + palabras[-1].capitalize())
        _agregar(palabras[0] + "_" + palabras[-1])
    # Nombres de una sola palabra generica: segunda palabra completa.
    for sufijo in _SUFIJOS_COMPLETOS:
        _agregar(palabras[0].capitalize() + sufijo)
        _agregar(palabras[0] + sufijo)
    # Primera palabra sola (el validador rechaza las genericas).
    _agregar(palabras[0].capitalize())
    _agregar(palabras[0])
    return candidatos


def _handle_valido(handle: str, usados) -> bool:
    return bool(
        HANDLE_RE.match(handle or "")
        and not str(handle or "")[:1].isdigit()
        and not _handle_prohibido(handle)
        and _clave_handle(handle) not in usados
        and _handle_completo(handle)
    )


def _handle_desde_nombre(nombre: str, evitar, rng) -> str:
    """Handle completo (2-3 palabras) y unico derivado del nombre.

    A diferencia del generador de identidades, NO usa fragmentos como
    "unidos_por" ni deja conectores al final: prefiere palabras COMPLETAS
    (CamelCase o con _) y, si el nombre es corto/generico, agrega MX/CDMX,
    "Mexico"/"Ciudadana"/"Nacional" o un numero corto.
    """
    usados = {_clave_handle(x) for x in (evitar or ()) if _clave_handle(x)}
    palabras = _palabras_handle(nombre)
    candidatos = _candidatos_handle(palabras)
    for candidato in candidatos:
        if _handle_valido(candidato, usados):
            return candidato

    # Todos ocupados: agrega un sufijo numerico SIN cortar la base completa.
    for base in candidatos:
        for digitos in (2, 3, 4):
            if len(base) + digitos > 15:
                continue
            for _ in range(12):
                sufijo = str(
                    rng.randint(10 ** (digitos - 1), (10 ** digitos) - 1)
                )
                candidato = base + sufijo
                if _handle_valido(candidato, usados):
                    return candidato

    # Ultimo recurso: primera palabra completa + numero (nunca un fragmento).
    for palabra in palabras[:2]:
        base = palabra.capitalize()
        for digitos in (3, 4):
            if len(base) + digitos > 15:
                continue
            for _ in range(30):
                sufijo = str(
                    rng.randint(10 ** (digitos - 1), (10 ** digitos) - 1)
                )
                candidato = base + sufijo
                if _handle_valido(candidato, usados):
                    return candidato
    return _handle_emergencia(usados, rng)





def reparar_handles(plan, cuentas_extra=None) -> dict:
    """Regenera handles genericos/colgantes de un plan ya generado.

    Se usa al ejecutar un ``plan.json`` viejo: si una entrada trae un handle
    como ``unidos_por``/``unidad``/``instituto_de``, lo reemplaza por uno
    COMPLETO derivado del nombre (y evita los handles ya usados por las demas
    cuentas). No inventa handle si la entrada no traia ninguno.

    Devuelve ``{"plan", "reparados", "usuarios"}``; nunca lanza.
    """
    try:
        if not isinstance(plan, dict):
            return {"plan": {}, "reparados": 0, "usuarios": []}
        nuevos = {}
        for usuario, entrada in plan.items():
            if isinstance(entrada, dict):
                nuevos[str(usuario)] = dict(entrada)
        usados = set()
        for valor in cuentas_extra or ():
            clave = _clave_handle(valor)
            if clave:
                usados.add(clave)
        # Reserva primero los handles YA validos del plan (no los pisamos).
        for entrada in nuevos.values():
            handle = str(entrada.get("handle") or "").strip().lstrip("@")
            if handle and _handle_completo(handle):
                usados.add(_clave_handle(handle))
        reparados = []
        for usuario, entrada in nuevos.items():
            handle = str(entrada.get("handle") or "").strip().lstrip("@")
            if not handle or _handle_completo(handle):
                continue
            nombre = str(entrada.get("nombre") or "").strip() or usuario
            rng = _rng_usuario(usuario, "handle", "")
            nuevo = _handle_desde_nombre(nombre, usados, rng)
            entrada["handle"] = nuevo
            usados.add(_clave_handle(nuevo))
            reparados.append(usuario)
        return {
            "plan": nuevos,
            "reparados": len(reparados),
            "usuarios": reparados,
        }
    except Exception as e:
        logger.debug(f"branding: no se pudieron reparar handles: {e}")
        return {
            "plan": plan if isinstance(plan, dict) else {},
            "reparados": 0,
            "usuarios": [],
        }


def _handle_emergencia(usados, rng) -> str:
    """Handle valido garantizado (ultimo recurso)."""
    for _ in range(1000):
        candidato = ("voz" + str(rng.randint(100000000, 999999999)))[:15]
        if (
            HANDLE_RE.match(candidato)
            and not _handle_prohibido(candidato)
            and _clave_handle(candidato) not in usados
        ):
            return candidato
    return "voz00000000001"


# --------------------------------------------------------------------------- #
# Tipos de branding
# --------------------------------------------------------------------------- #
def normalizar_tipo_branding(valor) -> str:
    """Normaliza un tipo de branding; desconocido/vacio -> "movimiento".

    Acepta acentos, mayusculas y sinonimos: justicia/justice/jus,
    libertad/lib/free, movimiento/mov/ci/ciudadania, e
    institucional/ip/privada/empresa/corporativo.
    """
    texto = _normalizar_texto(valor)
    if not texto:
        return "movimiento"

    compacto = texto.replace(" ", "").replace("-", "").replace("_", "")
    if compacto in ("jus", "justice", "justicia", "justiciero"):
        return "justicia"
    if compacto in ("lib", "libertad", "libre", "free"):
        return "libertad"
    if compacto in (
        "mov",
        "movimiento",
        "ci",
        "ciudadania",
        "ciudadano",
        "ciudadana",
        "comunidad",
    ):
        return "movimiento"
    if compacto in (
        "ip",
        "institucional",
        "institucion",
        "institucionprivada",
        "privada",
        "privado",
        "privados",
        "empresa",
        "empresarial",
        "corporativo",
        "corporativa",
    ):
        return "institucional"

    # Tolerancia a etiquetas compuestas ("tipo justicia", "institucion privada").
    if "justicia" in compacto or compacto.startswith("jus"):
        return "justicia"
    if "libertad" in compacto or compacto.startswith("lib"):
        return "libertad"
    if "institucion" in compacto or "privada" in compacto or "corporativ" in compacto:
        return "institucional"
    if "movimiento" in compacto or "ciudadan" in compacto or compacto.startswith("mov"):
        return "movimiento"
    return "movimiento"


def normalizar_registro_branding(valor) -> str:
    """Normaliza el registro de identidad; desconocido/vacio -> "".

    Acepta acentos, mayusculas y sinonimos: politica/politico,
    activista/activismo/militante y ciudadana/ciudadano/ciudadania/persona.
    """
    texto = _normalizar_texto(valor)
    if not texto:
        return ""
    compacto = texto.replace(" ", "").replace("-", "").replace("_", "")
    if compacto in ("politica", "politico", "publica", "publico"):
        return "politica"
    if compacto in ("activista", "activismo", "militante"):
        return "activista"
    if compacto in ("ciudadana", "ciudadano", "ciudadania", "persona", "comun"):
        return "ciudadana"
    return ""


def _campo_cuenta(cuenta, nombre: str, defecto=""):
    """Lee un campo de un dict o de un objeto tipo ``Cuenta`` sin lanzar."""
    try:
        if isinstance(cuenta, dict):
            valor = cuenta.get(nombre, defecto)
        else:
            valor = getattr(cuenta, nombre, defecto)
    except Exception:
        valor = defecto
    return defecto if valor is None else valor


def _codigo_seccion(valor) -> str:
    """Devuelve el codigo canonico de seccion (JUS/LIB/CI/IP) o ""."""
    if _normalizar_seccion is not None:
        try:
            return _normalizar_seccion(valor)
        except Exception:
            pass
    texto = _normalizar_texto(valor)
    compacto = texto.replace(" ", "").replace("-", "").replace("_", "")
    if not compacto:
        return ""
    if compacto.startswith("jus") or "justicia" in compacto:
        return "JUS"
    if compacto.startswith("lib") or "libertad" in compacto:
        return "LIB"
    if compacto.startswith("ip") or "institucion" in compacto or "privada" in compacto:
        return "IP"
    if compacto in ("ci", "ciudadania", "ciudadano", "ciudadana"):
        return "CI"
    return ""


def tipo_branding_desde_cuenta(cuenta) -> str:
    """Tipo de branding segun la seccion de la cuenta (dict o ``Cuenta``).

    JUS->justicia, LIB->libertad, CI->movimiento, IP->institucional; cualquier
    seccion vacia/desconocida -> movimiento.
    """
    try:
        codigo = _codigo_seccion(_campo_cuenta(cuenta, "seccion", ""))
    except Exception:
        codigo = ""
    return {
        "JUS": "justicia",
        "LIB": "libertad",
        "CI": "movimiento",
        "IP": "institucional",
    }.get(codigo, "movimiento")


# --------------------------------------------------------------------------- #
# Vocabulario local (fallback sin IA)
# --------------------------------------------------------------------------- #
_NOMBRES_LOCALES = {
    "justicia": [
        "Justicia Ya",
        "Voz de Justicia",
        "Justicia y Verdad",
        "Fuerza Justicia",
        "Justicia para México",
        "Verdad y Justicia",
        "Derechos en Marcha",
        "Justicia con Dignidad",
        "Alto a la Impunidad",
        "Justicia para las Víctimas",
        "Estado de Derecho Ya",
        "Por la Verdad y la Justicia",
        "Justicia sin Miedo",
        "Voces por la Justicia",
        "Justicia y Dignidad",
        "Derechos y Verdad",
        "Justicia Presente",
        "Justicia para Todas",
        "Justicia para Todos",
        "Memoria y Justicia",
        "Causa Justa",
        "Justicia Viva",
        "Justicia Firme",
        "Verdad Presente",
        "Derechos Vivos",
        "Dignidad Ya",
        "Justicia Ciudadana",
        "Justicia Social",
        "Justicia que Suma",
        "Justicia en Marcha",
        "Voces de la Verdad",
        "Fuerza de la Verdad",
        "Memoria Viva",
        "Derechos para Todos",
        "Justicia y Memoria",
        "Justicia y Derechos",
        "Verdad sin Miedo",
        "Justicia sin Impunidad",
        "Justicia Real",
        "Justicia para el Pueblo",
        "Justicia para la Gente",
        "Justicia que Avanza",
        "Justicia con Verdad",
        "Derecho a la Verdad",
        "Verdad para las Víctimas",
        "Justicia para las Familias",
        "Justicia para las Mujeres",
        "Justicia para los Jóvenes",
        "Justicia para el Campo",
        "Justicia para la Colonia",
        "Justicia para el Barrio",
        "Justicia para México Ya",
        "Justicia con Valor",
        "Justicia que No Olvida",
        "Justicia y Reparación",
        "Reparación y Justicia",
        "No a la Impunidad",
        "Justicia por la Paz",
        "Justicia y Libertad",
        "Justicia y Democracia",
    ],
    "libertad": [
        "Libertad Ya",
        "Voz de Libertad",
        "Fuerza Libertad",
        "Libertad México",
        "Libres por Siempre",
        "Libertad con Derechos",
        "Por la Libre Expresión",
        "Democracia y Libertad",
        "Libertad y Democracia",
        "Libre Expresión Ya",
        "Voces Libres",
        "Libertad Ciudadana",
        "Derechos y Libertad",
        "Libertad sin Miedo",
        "México Libre",
        "Libertad para Pensar",
        "Alianza por la Libertad",
        "Libertad Presente",
        "Libertad Viva",
        "Libertad Firme",
        "Libertad y Derechos",
        "Libertad para Todos",
        "Libertad para Todas",
        "Libre Expresión",
        "Libre Expresión Presente",
        "Libre Expresión México",
        "Voces de Libertad",
        "Fuerza de Libertad",
        "Democracia Ya",
        "Democracia Viva",
        "Derechos en Libertad",
        "Libertad de Expresión",
        "Libertad de Pensar",
        "Libertad de Ser",
        "Libertad de Elegir",
        "Libertad con Valor",
        "Libertad que Suma",
        "Libertad en Marcha",
        "Libertad para la Gente",
        "Libertad para el Pueblo",
        "Libres e Iguales",
        "Libres y Fuertes",
        "Por la Libertad",
        "Libertad sin Cadenas",
        "Libertad y Justicia",
        "Libertad y Verdad",
        "Alto a la Censura",
        "No a la Censura",
        "Voces sin Censura",
        "Libre Expresión Viva",
        "Derecho a Expresarse",
        "Libertad Digital",
        "Libertad de Prensa",
    ],
    "movimiento": [
        "Movimiento Vecinal",
        "Movimiento Barrial",
        "Movimiento Comunitario",
        "Movimiento Territorial",
        "Movimiento Popular",
        "Movimiento Social",
        "Movimiento de Barrio",
        "Movimiento de la Colonia",
        "Movimiento por México",
        "Movimiento que Suma",
        "Movimiento en Marcha",
        "Movimiento de Familias",
        "Movimiento de Vecinos",
        "Movimiento de Jóvenes",
        "Movimiento de Mujeres",
        "Movimiento del Pueblo",
        "Ciudadanía Activa",
        "Ciudadanía Unida",
        "Ciudadanía Organizada",
        "Ciudadanía Presente",
        "Ciudadanía en Marcha",
        "Ciudadanía por México",
        "Ciudadanía que Cuenta",
        "Ciudadanía de Barrio",
        "Ciudadanía Viva",
        "Ciudadanía Firme",
        "Ciudadanía que Suma",
        "Ciudadanía con Voz",
        "Ciudadanía y Comunidad",
        "Unidos por México",
        "Unidos por la Colonia",
        "Unidos por el Barrio",
        "Unidos por la Comunidad",
        "Unidos por Nuestra Gente",
        "Unidos por el Pueblo",
        "Unidos por las Familias",
        "Unidos y Organizados",
        "Voces del Pueblo",
        "Voces de la Colonia",
        "Voces del Barrio",
        "Voces Ciudadanas",
        "Voces que Unen",
        "Voces por México",
        "Voces en Marcha",
        "Voces de la Comunidad",
        "Voces del Territorio",
        "Fuerza Ciudadana",
        "Fuerza Vecinal",
        "Fuerza Comunitaria",
        "Fuerza de Barrio",
        "Fuerza del Pueblo",
        "Fuerza de la Gente",
        "Comunidad Activa",
        "Comunidad Unida",
        "Comunidad Organizada",
        "Comunidad Presente",
        "Barrio Unido",
        "Barrio Activo",
        "Barrio que Late",
        "Pueblo Organizado",
        "Pueblo que Avanza",
        "Gente que Suma",
        "Gente Organizada",
        "Red Ciudadana",
        "Red de Vecinos",
        "Alianza Vecinal",
        "Causa Común",
        "La Gente Manda",
        "Nuestra Ciudad Cuenta",
        "Corazón de Barrio",
    ],
    "institucional": [
        "Observatorio de Políticas",
        "Observatorio Ciudadano",
        "Observatorio de Derechos",
        "Observatorio Social",
        "Observatorio Legislativo",
        "Observatorio de Datos",
        "Observatorio México",
        "Observatorio de Gobierno",
        "Observatorio Político",
        "Observatorio Público",
        "Observatorio de Análisis",
        "Centro de Análisis México",
        "Centro de Análisis Político",
        "Centro de Estudios Públicos",
        "Centro de Estudios México",
        "Centro de Estudios Sociales",
        "Centro de Investigación",
        "Centro de Investigación Social",
        "Centro de Datos",
        "Centro de Opinión",
        "Centro de Políticas",
        "Centro de Análisis",
        "Instituto de Análisis",
        "Instituto de Estudios",
        "Instituto de Políticas",
        "Instituto de Opinión",
        "Instituto de Datos",
        "Instituto de Gobierno",
        "Instituto de Investigación",
        "Instituto México",
        "Instituto Ciudadano",
        "Instituto de Estudios Públicos",
        "Instituto de Análisis Social",
        "Laboratorio de Datos",
        "Laboratorio Social",
        "Laboratorio de Políticas",
        "Consejo de Análisis",
        "Consejo Ciudadano",
        "Consejo de Estudios",
        "Foro de Análisis",
        "Foro Ciudadano",
        "Mesa de Análisis",
        "Unidad de Análisis",
        "Unidad de Estudios",
        "Unidad de Datos",
        "Grupo de Análisis",
        "Grupo de Estudios",
        "Análisis y Políticas",
        "Datos y Políticas",
        "Estudios y Análisis",
        "Políticas Públicas",
        "Análisis Público",
        "Estudios Públicos",
        "Investigación Social",
        "Datos Ciudadanos",
        "Análisis Ciudadano",
        "Criterio Público",
        "Visión Pública",
        "Faro Público",
        "Pulso Social",
    ],
}

# Pools de persona para el registro "ciudadana" (y politica formal).
# 48 nombres de pila x 48 apellidos = 2304 combinaciones para lotes grandes.
_NOMBRES_PILA = [
    "Ana",
    "María",
    "José",
    "Luis",
    "Laura",
    "Carlos",
    "Fernanda",
    "Diego",
    "Sofía",
    "Jorge",
    "Paola",
    "Miguel",
    "Daniela",
    "Ricardo",
    "Valeria",
    "Andrés",
    "Gabriela",
    "Emilio",
    "Regina",
    "Arturo",
    "Ximena",
    "Raúl",
    "Camila",
    "Héctor",
    "Renata",
    "Iván",
    "Lucía",
    "Alberto",
    "Natalia",
    "Rodrigo",
    "Abril",
    "Sergio",
    "Elena",
    "Armando",
    "Mariana",
    "Javier",
    "Alejandra",
    "Óscar",
    "Verónica",
    "Manuel",
    "Itzel",
    "Rubén",
    "Diana",
    "Felipe",
    "Guadalupe",
    "Tomás",
    "Adriana",
    "Eduardo",
]

_APELLIDOS = [
    "Hernández",
    "García",
    "Martínez",
    "López",
    "González",
    "Pérez",
    "Rodríguez",
    "Sánchez",
    "Ramírez",
    "Cruz",
    "Flores",
    "Gómez",
    "Morales",
    "Vázquez",
    "Reyes",
    "Jiménez",
    "Torres",
    "Díaz",
    "Gutiérrez",
    "Mendoza",
    "Aguilar",
    "Ortiz",
    "Castillo",
    "Romero",
    "Salazar",
    "Chávez",
    "Rivera",
    "Domínguez",
    "Álvarez",
    "Ramos",
    "Núñez",
    "Medina",
    "Castro",
    "Vargas",
    "Rojas",
    "Silva",
    "del Valle",
    "de la Cruz",
    "de la Fuente",
    "del Río",
    "Márquez",
    "Peña",
    "Cortés",
    "Ibarra",
    "Navarro",
    "Campos",
    "Solís",
    "Fuentes",
]

# Bios por registro (base + cierre rotativo). El registro "activista" reutiliza
# las bios de causa del tipo para conservar el vocabulario combativo.
_BIOS_REGISTRO = {
    "ciudadana": {
        "base": [
            "Vecina de la colonia y mamá de dos.",
            "Me gusta el café y platicar con la gente.",
            "Trabajo, familia y una que otra carnita asada.",
            "Amo los tacos y salir a caminar los domingos.",
            "Aquí comparto lo que me pasa en el día.",
            "Soy gente común y corriente, como tú.",
            "Le entro a la música y a las tardes de terraza.",
            "Mi familia es lo más importante para mí.",
            "Me gusta aprender cosas nuevas en mis ratos libres.",
            "Disfruto las tardes con mis vecinos.",
            "Vivo al día y agradezco lo bueno.",
            "Soy de las que saludan a todos en la calle.",
        ],
        "cierre": [
            "Un día a la vez.",
            "Aquí andamos, con ganas.",
            "Todo con calma y buena onda.",
            "Saludos a mi gente.",
            "La vida sigue y hay que disfrutarla.",
            "Con ganas de que salga bien.",
            "Paso a paso se llega lejos.",
            "Disfrutando el momento.",
        ],
    },
    "politica": {
        "base": [
            "Compromiso con el servicio público.",
            "Trabajo por una comunidad mejor informada.",
            "Experiencia en gestión y diálogo ciudadano.",
            "Análisis y propuestas para el bien común.",
            "Servir con responsabilidad y cercanía.",
            "Diálogo abierto con la ciudadanía.",
            "Gestión pública con resultados.",
            "Visión de futuro para nuestra comunidad.",
            "Trabajo institucional y transparencia.",
            "Construir acuerdos que beneficien a todos.",
            "Liderazgo con responsabilidad pública.",
            "Propuestas serias para los retos actuales.",
        ],
        "cierre": [
            "Seguimos trabajando con compromiso.",
            "Por el bienestar de nuestras familias.",
            "Escuchamos y actuamos.",
            "Construyamos juntos el futuro.",
            "Cuenta conmigo.",
            "Trabajo, diálogo y resultados.",
            "Por una gestión cercana y transparente.",
            "Unidos por nuestra comunidad.",
        ],
    },
}

_BIOS_BASE = {
    "justicia": [
        "Justicia, verdad y derechos.",
        "Causa de justicia y dignidad.",
        "Memoria, verdad y reparación.",
        "Por el estado de derecho.",
    ],
    "libertad": [
        "Libertad, derechos y democracia.",
        "Defensa de la libre expresión.",
        "Voces libres e independientes.",
        "Por una democracia con derechos.",
    ],
    "movimiento": [
        "Ciudadanía organizada por la comunidad.",
        "Unidad y trabajo por el territorio.",
        "Voces del barrio y la colonia.",
        "Construimos comunidad todos los días.",
    ],
    "institucional": [
        "Análisis y datos sobre lo público.",
        "Centro de estudios y análisis.",
        "Investigación y observación ciudadana.",
        "Conocimiento para mejores decisiones.",
    ],
}

_BIOS_CIERRE = {
    "justicia": [
        "Exigimos justicia sin impunidad.",
        "Acompañamos a las víctimas y sus familias.",
        "Defendemos los derechos humanos.",
        "No olvidamos a las víctimas de la violencia.",
        "Justicia firme y civil para todas las personas.",
        "Trabajamos por una justicia real.",
        "Verdad y dignidad para las víctimas.",
        "Por una justicia que no falla.",
        "Derechos y estado de derecho siempre.",
        "Justicia para México y sus familias.",
    ],
    "libertad": [
        "Defendemos la libertad y la libre expresión.",
        "Derechos, pluralidad y democracia.",
        "Ninguna voz debe callarse.",
        "Por un México libre y democrático.",
        "Libertad con responsabilidad y derechos.",
        "Promovemos el debate abierto y plural.",
        "Contra la censura y el silencio.",
        "Libres para pensar, expresar y participar.",
        "Democracia viva y derechos plenos.",
        "Libertad para todas las personas.",
    ],
    "movimiento": [
        "Trabajamos por nuestras colonias y familias.",
        "Unidos por un mejor territorio.",
        "Participación ciudadana y trabajo en equipo.",
        "Organización, diálogo y acción comunitaria.",
        "Por un barrio digno y seguro.",
        "Cercanos a la gente y a sus problemas.",
        "Construimos desde lo local.",
        "Con la comunidad y para la comunidad.",
        "Ciudadanía activa y presente.",
        "Sumamos esfuerzos por México.",
    ],
    "institucional": [
        "Publicamos análisis y datos abiertos.",
        "Estudios independientes sobre políticas públicas.",
        "Investigación rigurosa y plural.",
        "Observamos, analizamos y proponemos.",
        "Información clara para el debate público.",
        "Evidencia para políticas públicas.",
        "Análisis serio, apartidista y ciudadano.",
        "Promovemos el diálogo informado.",
        "Datos e investigación al servicio de México.",
        "Centro independiente de análisis y estudios.",
    ],
}


# --------------------------------------------------------------------------- #
# Generacion local
# --------------------------------------------------------------------------- #
def _rng_usuario(usuario, tipo: str, registro: str = "") -> random.Random:
    """Random estable por usuario+tipo(+registro); mismo plan entre ejecuciones.

    Sin registro conserva la semilla historica (mismo plan que antes).
    """
    registro = normalizar_registro_branding(registro) if registro else ""
    base = _normalizar_texto(usuario) or "cuenta"
    if registro:
        semilla = f"branding|{tipo}|{registro}|{base}"
    else:
        semilla = f"branding|{tipo}|{base}"
    digest = hashlib.sha256(semilla.encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _nombre_persona_local(rng: random.Random, usados) -> str:
    """Nombre + apellido mexicano valido y unico (registro ciudadana)."""
    total = len(_NOMBRES_PILA) * len(_APELLIDOS)
    inicio = rng.randrange(total)
    for offset in range(total):
        indice = (inicio + offset) % total
        nombre = (
            f"{_NOMBRES_PILA[indice % len(_NOMBRES_PILA)]} "
            f"{_APELLIDOS[indice // len(_NOMBRES_PILA)]}"
        )
        limpio = _validar_nombre(nombre)
        if limpio and _normalizar_texto(limpio) not in usados:
            return limpio
    # Ultimo recurso (pools agotados): agrega un sufijo corto.
    for intento in range(2, 500):
        nombre = (
            f"{_NOMBRES_PILA[inicio % len(_NOMBRES_PILA)]} "
            f"{_APELLIDOS[(inicio // len(_NOMBRES_PILA) + intento) % len(_APELLIDOS)]} "
            f"{intento}"
        )
        limpio = _validar_nombre(nombre)
        if limpio and _normalizar_texto(limpio) not in usados:
            return limpio
    return _nombre_local("movimiento", rng, usados)


def _nombre_politica_local(rng: random.Random, usados) -> str:
    """Nombre formal: persona publica o colectivo institucional."""
    if rng.random() < 0.6:
        return _nombre_persona_local(rng, usados)
    return _nombre_local("institucional", rng, usados)


def _nombre_local(
    tipo: str,
    rng: random.Random,
    usados,
    registro: str = "",
) -> str:
    """Elige un nombre valido y unico segun el registro (o el tipo)."""
    registro = normalizar_registro_branding(registro) if registro else ""
    if registro == "ciudadana":
        return _nombre_persona_local(rng, usados)
    if registro == "politica":
        return _nombre_politica_local(rng, usados)
    # "activista" (y sin registro) conserva el vocabulario de causa del tipo.
    # Si la seccion es IP (institucional), el registro activista MANDA: se usa
    # el vocabulario de causa/movimiento, no nombres de instituto.
    if registro == "activista" and tipo == "institucional":
        tipo = "movimiento"
    pool = _NOMBRES_LOCALES.get(tipo) or _NOMBRES_LOCALES["movimiento"]
    inicio = rng.randrange(len(pool))
    for offset in range(len(pool)):
        candidato = pool[(inicio + offset) % len(pool)]
        limpio = _validar_nombre(candidato)
        if limpio and _normalizar_texto(limpio) not in usados:
            return limpio

    # Respaldo: combina el inicio del pool con un sufijo corto (2-4 palabras).
    base = pool[inicio]
    palabras = base.split()
    for intento in range(2, 500):
        if len(palabras) >= 4:
            candidato = " ".join(palabras[:3]) + f" {intento}"
        else:
            candidato = base + f" {intento}"
        limpio = _validar_nombre(candidato)
        if limpio and _normalizar_texto(limpio) not in usados:
            return limpio
    for relleno in ("Voces Ciudadanas", "Voces Ciudadanas 2", "Voces del Pueblo 2"):
        if _normalizar_texto(relleno) not in usados and _validar_nombre(relleno):
            return relleno
    return "Voces Ciudadanas"


def _humanizar_bio_ciudadana(texto, rng) -> str:
    """Introduce 1-2 fallas leves de ortografia/puntuacion (registro ciudadana).

    Busca que la bio se vea de una persona real sin estudios, no de una IA:
    minuscula inicial, alguna tilde omitida/abreviatura ("que"->"q") y un
    signo de puntuacion imperfecto. Nunca la deja vacia ni corta palabras.
    """
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    if not texto:
        return texto
    cambios = 0
    if texto[0].isupper() and rng.random() < 0.6:
        texto = texto[0].lower() + texto[1:]
        cambios += 1
    reemplazos = (
        ("más", "mas"),
        ("también", "tambien"),
        ("está", "esta"),
        ("día", "dia"),
        ("muy", "mui"),
        ("porque", "xq"),
        ("años", "anos"),
        ("aquí", "aqui"),
        ("así", "asi"),
        ("que", "q"),
    )
    for viejo, nuevo in reemplazos:
        if cambios >= 2:
            break
        patron = re.compile(re.escape(viejo), re.IGNORECASE)
        if patron.search(texto):
            texto = patron.sub(nuevo, texto, count=1)
            cambios += 1
    if cambios < 2 and rng.random() < 0.6:
        if texto.endswith("."):
            texto = texto[:-1]
            cambios += 1
        elif "," in texto:
            texto = texto.replace(",", "", 1)
            cambios += 1
    return re.sub(r"\s+", " ", texto).strip()[:LARGO_MAX_BIO]


def _bio_local(
    tipo: str,
    rng: random.Random,
    usadas,
    registro: str = "",
) -> str:
    """Bio del registro/tipo (base + cierre rotativo) sin repetir si se puede."""
    registro = normalizar_registro_branding(registro) if registro else ""
    # El registro activista manda sobre una seccion IP: bio de causa, no de
    # instituto/observatorio.
    if registro == "activista" and tipo == "institucional":
        tipo = "movimiento"
    fuentes = _BIOS_REGISTRO.get(registro)
    if fuentes:
        bases = fuentes["base"]
        cierres = fuentes["cierre"]
    else:
        # "activista" y sin registro: bios de causa del tipo.
        bases = _BIOS_BASE.get(tipo) or _BIOS_BASE["movimiento"]
        cierres = _BIOS_CIERRE.get(tipo) or _BIOS_CIERRE["movimiento"]
    inicio = rng.randrange(len(bases) * len(cierres))
    total = len(bases) * len(cierres)
    for offset in range(total):
        indice = (inicio + offset) % total
        texto = f"{bases[indice % len(bases)]} {cierres[indice // len(bases)]}"
        texto = re.sub(r"\s+", " ", texto).strip()
        if len(texto) > LARGO_MAX_BIO:
            texto = texto[:LARGO_MAX_BIO].rsplit(" ", 1)[0].rstrip(" ,;.")
        if registro == "ciudadana":
            texto = _humanizar_bio_ciudadana(texto, rng)
        clave = _normalizar_texto(texto)
        if texto and clave not in usadas:
            return texto
    texto = f"{bases[inicio % len(bases)]} {cierres[0]}"
    texto = texto[:LARGO_MAX_BIO].rsplit(" ", 1)[0].rstrip(" ,;.")
    if registro == "ciudadana":
        texto = _humanizar_bio_ciudadana(texto, rng)
    return texto


def _plan_local(cuentas_info, usados_handles, usados_nombres, usados_bios) -> dict:
    """Plan completo 100% local (nunca lanza)."""
    plan = {}
    for info in cuentas_info:
        usuario = info["usuario"]
        tipo = info.get("tipo") or "movimiento"
        registro = info.get("registro") or ""
        try:
            rng = _rng_usuario(usuario, tipo, registro)
            nombre = _nombre_local(tipo, rng, usados_nombres, registro)
            handle = _handle_desde_nombre(nombre, usados_handles, rng)
            if not HANDLE_RE.match(handle or "") or _handle_prohibido(handle):
                handle = _handle_emergencia(usados_handles, rng)
            bio = _bio_local(tipo, rng, usados_bios, registro)
        except Exception as e:  # pragma: no cover - ultimo recurso
            logger.debug(f"branding local: fallo con {usuario!r}: {e}")
            rng = _rng_usuario(usuario, tipo, registro)
            nombre = _NOMBRES_LOCALES.get(tipo, _NOMBRES_LOCALES["movimiento"])[0]
            handle = _handle_emergencia(usados_handles, rng)
            bio = _BIOS_BASE["movimiento"][0]
        usados_nombres.add(_normalizar_texto(nombre))
        usados_handles.add(_clave_handle(handle))
        usados_bios.add(_normalizar_texto(bio))
        entrada = {
            "tipo": tipo,
            "nombre": nombre,
            "handle": handle,
            "bio": bio,
            "ubicacion": UBICACION_DEFAULT,
            "origen_ia": False,
        }
        if registro:
            entrada["registro"] = registro
        plan[usuario] = entrada
    return plan


# --------------------------------------------------------------------------- #
# IA (opcional)
# --------------------------------------------------------------------------- #
def _config_openai() -> tuple:
    """Devuelve ``(api_key, api_base)`` sin registrar la clave."""
    api_key = ""
    api_base = ""
    try:
        api_key = getattr(_settings, "openai_api_key", "") or ""
    except Exception:
        api_key = ""
    if not api_key:
        api_key = os.environ.get("OPENAI_API_KEY", "") or ""
    try:
        api_base = getattr(_settings, "openai_api_base", "") or ""
    except Exception:
        api_base = ""
    if not api_base:
        api_base = (
            os.environ.get("OPENAI_API_BASE", "")
            or os.environ.get("OPENAI_BASE_URL", "")
            or ""
        )
    return str(api_key).strip(), str(api_base).strip().rstrip("/")


def _openai_disponible() -> bool:
    """True solo con una key con pinta de real (nunca imprime la clave)."""
    api_key, _ = _config_openai()
    if not api_key:
        return False
    bajo = api_key.lower()
    if bajo.startswith(("test", "placeholder", "tu_", "your_")) or "placeholder" in bajo:
        return False
    return True


def _descripcion_tipo(tipo: str) -> str:
    return {
        "justicia": (
            "Justicia: causa de justicia, verdad, derechos humanos, victimas y "
            "estado de derecho. Nombres como 'Justicia Ya', 'Voz de Justicia', "
            "'Justicia y Verdad', 'Fuerza Justicia', 'Justicia para Mexico'. "
            "Bio firme, civil, de 1-2 frases."
        ),
        "libertad": (
            "Libertad: libertad, derechos, democracia y libre expresion. Nombres "
            "como 'Libertad Ya', 'Voz de Libertad', 'Fuerza Libertad', "
            "'Libertad Mexico'. Bio firme y civil."
        ),
        "movimiento": (
            "Movimiento: ciudadania organizada, comunidad, unidad y territorio. "
            "Nombres como 'Movimiento Vecinal', 'Ciudadania Activa', "
            "'Unidos por Mexico', 'Voces del Pueblo'. PROHIBIDO 'Movimiento "
            "Ciudadano' y cualquier sigla de partido."
        ),
        "institucional": (
            "Institucional: formal, analisis, observatorio, centro de estudios. "
            "Nombres como 'Observatorio de Politicas', 'Centro de Analisis "
            "Mexico', 'Instituto de Estudios'. Bio seria y apartidista."
        ),
    }.get(tipo, "")


def _descripcion_registro(registro: str) -> str:
    return {
        "politica": (
            "politica: tono formal y publico; nombre sobrio de persona publica "
            "o colectivo institucional; bio propositiva, sin coloquialismos."
        ),
        "activista": (
            "activista: colectivo o causa combativa; nombres tipo 'Voz de...', "
            "'Justicia Ya'; bio firme de derechos y justicia."
        ),
        "ciudadana": (
            "ciudadana: persona comun mexicana (nombre y apellido), vida "
            "cotidiana; bio coloquial sencilla, con 1 o 2 faltas LEVES de "
            "ortografia y puntuacion imperfecta (sin abusar), sin consignas "
            "ni tecnicismos."
        ),
    }.get(registro, "")


def _construir_prompt_branding(lote, contexto, evitar_handles, evitar_nombres) -> str:
    """Prompt de un lote (<=15) con nombre/handle/bio por usuario."""
    lineas = [
        "Genera branding para cuentas de X (Twitter) en Mexico.",
        "Devuelve SOLO un JSON array, sin markdown ni explicaciones, con un "
        'objeto por cuenta: [{"usuario": "...", "nombre": "...", '
        '"handle": "...", "bio": "..."}].',
        "Reglas de nombre: 2 a 4 palabras, espanol, maximo 50 caracteres, sin "
        "hashtags, sin emojis, sin @, sin siglas ni nombres de partidos (MC, "
        "Morena, PAN, PRI, PRD, PVEM, PT, PES) ni 'Movimiento Ciudadano'.",
        "Reglas de handle: solo letras, numeros y guion bajo; 4 a 15 "
        "caracteres; sin @; no iniciar con numero; unico en el lote. Debe ser "
        "COMPLETO: 2 o 3 palabras COMPLETAS del nombre en CamelCase (o con _), "
        "sin cortar palabras ni terminar en conector (de/del/la/el/los/las/"
        "por/para/con/y/en/al). Evita una sola palabra generica (Unidos, Voz, "
        "Justicia, Libertad, Unidad, Instituto, Observatorio, Comunidad, "
        "Mexico). Si el nombre es corto, agrega MX, CDMX, Mexico, Ciudadana, "
        "Nacional o 2-4 digitos. Ejemplos: 'Unidos por Nuestra Gente' -> "
        "'UnidosPorGente'; 'Justicia Ya' -> 'JusticiaYaMX'; 'Voz de Libertad' "
        "-> 'VozLibertad'; 'Instituto de Estudios' -> 'InstitutoMX'.",
        "Reglas de bio: maximo 160 caracteres, 1 o 2 frases, con el tono del "
        "tipo, sin copiar el contexto literal.",
        "Cada cuenta debe tener su propio estilo segun su tipo:",
    ]
    for tipo in TIPOS_BRANDING:
        lineas.append(f"- {_descripcion_tipo(tipo)}")
    registros_lote = [
        info.get("registro") for info in lote if info.get("registro")
    ]
    if registros_lote:
        lineas.append(
            "Reglas de registro/identidad (cada cuenta trae el suyo; "
            "respetalo por encima del tipo):"
        )
        for registro in ("politica", "activista", "ciudadana"):
            lineas.append(f"- {_descripcion_registro(registro)}")
        lineas.append(
            "PROHIBIDO copiar el contexto literal en nombres o bios."
        )
    lineas.append("Cuentas a generar:")
    for info in lote:
        datos = {
            "usuario": info["usuario"],
            "tipo": info.get("tipo", "movimiento"),
        }
        if info.get("registro"):
            datos["registro"] = info["registro"]
        lineas.append(json.dumps(datos, ensure_ascii=False))
    if evitar_nombres:
        muestra = ", ".join(sorted(evitar_nombres)[:60])
        lineas.append(f"NO repitas estos nombres ya usados: {muestra}.")
    if evitar_handles:
        muestra = ", ".join(sorted(evitar_handles)[:60])
        lineas.append(f"NO uses estos handles ya ocupados: {muestra}.")
    if contexto:
        lineas.append(
            "Contexto (SOLO referencia de tono/tema; PROHIBIDO copiarlo "
            f"literal en nombres o bios): {str(contexto)[:500]}"
        )
    lineas.append("Responde ahora con el JSON array.")
    return "\n".join(lineas)


def _parsear_respuesta_branding(content) -> list:
    """Extrae items (dict) de la respuesta de la IA de forma tolerante."""
    texto = str(content or "").strip()
    if not texto:
        return []
    texto = re.sub(r"^```(?:json)?|```$", "", texto, flags=re.MULTILINE).strip()

    datos = None
    try:
        datos = json.loads(texto)
    except Exception:
        match = re.search(r"\[[\s\S]*\]", texto) or re.search(r"\{[\s\S]*\}", texto)
        if match:
            try:
                datos = json.loads(match.group(0))
            except Exception:
                datos = None

    if isinstance(datos, dict):
        for clave in ("plan", "items", "cuentas", "resultados", "branding"):
            if isinstance(datos.get(clave), list):
                datos = datos[clave]
                break
        else:
            if datos and all(isinstance(v, dict) for v in datos.values()):
                datos = [dict(valor, usuario=clave) for clave, valor in datos.items()]
            else:
                return []

    if not isinstance(datos, list):
        return []

    items = []
    for item in datos:
        if isinstance(item, dict):
            items.append(item)
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            items.append(
                {
                    "usuario": item[0],
                    "nombre": item[1],
                    "handle": item[2],
                    "bio": item[3] if len(item) > 3 else "",
                }
            )
    return items


def _pedir_lote_ia(lote, contexto, evitar_handles, evitar_nombres) -> list:
    """Pide un lote a la IA. Devuelve [] si no hay key; puede lanzar si falla.

    Las excepciones de red/SDK se propagan a
    ``generar_branding_por_cuenta``, que las reporta en ``error`` y completa
    el plan con el generador local (la funcion publica nunca lanza). Aqui
    nunca se registra la clave. La validacion de cada item ocurre despues, en
    ``_validar_item_ia``.
    """
    if not _openai_disponible():
        return []

    import openai  # import perezoso: sin IA no se carga el SDK

    prompt = _construir_prompt_branding(
        lote, contexto, evitar_handles, evitar_nombres
    )
    api_key, api_base = _config_openai()
    if hasattr(openai, "OpenAI"):  # openai >= 1.0
        kwargs = {"api_key": api_key}
        if api_base:
            kwargs["base_url"] = api_base
        client = openai.OpenAI(**kwargs)
        response = client.chat.completions.create(
            model=_MODELO_OPENAI,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.8,
        )
        contenido = response.choices[0].message.content or ""
    else:  # openai 0.28.x
        openai.api_key = api_key
        if api_base:
            openai.api_base = api_base
        response = openai.ChatCompletion.create(
            model=_MODELO_OPENAI,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.8,
        )
        contenido = response.choices[0].message.content or ""
    return _parsear_respuesta_branding(contenido)


def _limpiar_bio(valor) -> str:
    """Bio en una linea y <=160 (corta en frontera de palabra)."""
    texto = re.sub(r"[\r\n\t]+", " ", str(valor or ""))
    texto = re.sub(r"\s+", " ", texto).strip().strip("\"'")
    if not texto:
        return ""
    if len(texto) > LARGO_MAX_BIO:
        texto = texto[:LARGO_MAX_BIO].rsplit(" ", 1)[0].rstrip(" ,;.")
    return texto


def _contexto_copiado(texto: str, contexto: str) -> bool:
    """True si el nombre/bio copia LITERALMENTE el contexto (defensa extra)."""
    if not texto or not contexto:
        return False
    normal_contexto = _normalizar_texto(contexto)
    if len(normal_contexto) < 12:
        return False
    return normal_contexto in _normalizar_texto(texto)


def _validar_item_ia(item, info, usados_handles, usados_nombres, contexto) -> dict:
    """Valida un item de IA; devuelve el branding listo o None si no sirve."""
    if not isinstance(item, dict):
        return None

    nombre = _validar_nombre(
        item.get("nombre") or item.get("name") or item.get("display_name")
    )
    if not nombre:
        return None
    clave_nombre = _normalizar_texto(nombre)
    if clave_nombre in usados_nombres:
        return None

    bio = _limpiar_bio(
        item.get("bio") or item.get("descripcion") or item.get("description")
    )
    if not bio or _contexto_copiado(bio, contexto) or _contexto_copiado(nombre, contexto):
        return None

    rng = _rng_usuario(
        info["usuario"],
        info.get("tipo") or "movimiento",
        info.get("registro") or "",
    )
    if info.get("registro") == "ciudadana":
        bio = _humanizar_bio_ciudadana(bio, rng)
        if not bio:
            return None

    handle = _normalizar_handle_texto(
        item.get("handle") or item.get("username") or item.get("usuario_handle")
    )
    if (
        not HANDLE_RE.match(handle or "")
        or _handle_prohibido(handle)
        or _clave_handle(handle) in usados_handles
        or not _handle_completo(handle)
    ):
        handle = _handle_desde_nombre(nombre, usados_handles, rng)
    if not HANDLE_RE.match(handle or "") or _handle_prohibido(handle):
        return None
    if _clave_handle(handle) in usados_handles:
        return None

    return {"nombre": nombre, "handle": handle, "bio": bio}


def _normalizar_cuentas(cuentas) -> list:
    """Convierte dicts/Cuentas en dicts con los campos del contrato."""
    if isinstance(cuentas, dict):
        cuentas = [cuentas]
    try:
        iterable = list(cuentas or [])
    except Exception:
        iterable = []

    infos = []
    vistos = set()
    for cuenta in iterable:
        usuario = str(_campo_cuenta(cuenta, "usuario", "") or "").strip().lstrip("@")
        if not usuario:
            continue
        clave = _clave_usuario(usuario)
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        infos.append(
            {
                "usuario": usuario,
                "seccion": _campo_cuenta(cuenta, "seccion", ""),
                "tipo_cuenta": _campo_cuenta(cuenta, "tipo_cuenta", ""),
                "personalidad": _campo_cuenta(cuenta, "personalidad", ""),
                "nombre_mostrado": _campo_cuenta(cuenta, "nombre_mostrado", ""),
                "perfil_personalidad": _campo_cuenta(
                    cuenta, "perfil_personalidad", ""
                ),
                "handle_actual": _campo_cuenta(cuenta, "handle_actual", ""),
            }
        )
    return infos


def _mapa_tipos(tipo_por_usuario) -> dict:
    mapa = {}
    if not isinstance(tipo_por_usuario, dict):
        return mapa
    for usuario, tipo in tipo_por_usuario.items():
        clave = _clave_usuario(usuario)
        if clave:
            mapa[clave] = normalizar_tipo_branding(tipo)
    return mapa


def _asignar_tipos(cuentas_info, tipo_por_usuario) -> list:
    mapa = _mapa_tipos(tipo_por_usuario)
    for info in cuentas_info:
        clave = _clave_usuario(info["usuario"])
        if clave in mapa:
            info["tipo"] = mapa[clave]
        else:
            info["tipo"] = tipo_branding_desde_cuenta(info)
    return cuentas_info


def _mapa_registros(registro_por_usuario) -> dict:
    mapa = {}
    if not isinstance(registro_por_usuario, dict):
        return mapa
    for usuario, registro in registro_por_usuario.items():
        clave = _clave_usuario(usuario)
        valor = normalizar_registro_branding(registro)
        if clave and valor:
            mapa[clave] = valor
    return mapa


def _asignar_registros(cuentas_info, registro_por_usuario) -> list:
    """Asigna ``info["registro"]`` ("" si no se pidio) desde el mapa tolerante."""
    mapa = _mapa_registros(registro_por_usuario)
    for info in cuentas_info:
        info["registro"] = mapa.get(_clave_usuario(info["usuario"]), "")
    return cuentas_info


def _sets_ocupados(cuentas_info) -> tuple:
    handles = set()
    nombres = set()
    for info in cuentas_info:
        for valor in (info.get("usuario"), info.get("handle_actual")):
            clave = _clave_handle(valor)
            if clave:
                handles.add(clave)
        nombre = _normalizar_texto(info.get("nombre_mostrado"))
        if nombre:
            nombres.add(nombre)
    return handles, nombres


def _lotes(lista, tamano):
    for inicio in range(0, len(lista), tamano):
        yield lista[inicio : inicio + tamano]


def _por_usuario(items, lote) -> dict:
    """Indexa los items de IA por usuario (tolera un lote de una sola cuenta)."""
    indice = {}
    claves_lote = {_clave_usuario(info["usuario"]) for info in lote}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        clave = _clave_usuario(
            item.get("usuario")
            or item.get("user")
            or item.get("username")
            or item.get("cuenta")
        )
        if not clave and len(lote) == 1:
            clave = next(iter(claves_lote))
        if clave and clave in claves_lote and clave not in indice:
            indice[clave] = item
    return indice


# --------------------------------------------------------------------------- #
# Contrato publico
# --------------------------------------------------------------------------- #
def generar_branding_por_cuenta(
    cuentas,
    tipo_por_usuario=None,
    contexto="",
    usar_ia=True,
    registro_por_usuario=None,
) -> dict:
    """Genera nombre/handle/bio/ubicacion por cuenta (nunca lanza).

    ``cuentas`` acepta dicts o ``Cuenta``. ``tipo_por_usuario`` manda sobre la
    seccion. ``registro_por_usuario`` (opcional) define la identidad
    (politica/activista/ciudadana); el plan solo incluye ``registro`` cuando se
    pidio. Devuelve ``{"ok", "plan", "error", "origen"}`` con el contrato
    congelado; si la IA falla, completa el plan con el generador local.
    """
    errores = []
    cuentas_info = []
    try:
        cuentas_info = _asignar_registros(
            _asignar_tipos(_normalizar_cuentas(cuentas), tipo_por_usuario),
            registro_por_usuario,
        )
    except Exception as e:
        errores.append(f"No se pudieron preparar las cuentas: {type(e).__name__}")

    usados_handles, usados_nombres = _sets_ocupados(cuentas_info)
    usados_bios = set()
    plan = {}
    ia_total = 0

    # 1) IA por lotes (<=15). Cada item se valida individualmente.
    if usar_ia and cuentas_info:
        try:
            ia_disponible = _openai_disponible()
        except Exception:
            ia_disponible = False
        if ia_disponible:
            for lote in _lotes(cuentas_info, _LOTE_IA_MAX):
                try:
                    items = _pedir_lote_ia(
                        lote,
                        str(contexto or ""),
                        set(usados_handles),
                        set(usados_nombres),
                    )
                except Exception as e:
                    errores.append(f"IA: {type(e).__name__}")
                    items = []
                indice = _por_usuario(items, lote)
                for info in lote:
                    item = indice.get(_clave_usuario(info["usuario"]))
                    if item is None:
                        continue
                    try:
                        validado = _validar_item_ia(
                            item,
                            info,
                            usados_handles,
                            usados_nombres,
                            str(contexto or ""),
                        )
                    except Exception:
                        validado = None
                    if not validado:
                        continue
                    entrada = {
                        "tipo": info["tipo"],
                        "nombre": validado["nombre"],
                        "handle": validado["handle"],
                        "bio": validado["bio"],
                        "ubicacion": UBICACION_DEFAULT,
                        "origen_ia": True,
                    }
                    if info.get("registro"):
                        entrada["registro"] = info["registro"]
                    plan[info["usuario"]] = entrada
                    usados_nombres.add(_normalizar_texto(validado["nombre"]))
                    usados_handles.add(_clave_handle(validado["handle"]))
                    usados_bios.add(_normalizar_texto(validado["bio"]))
                    ia_total += 1

    # 2) Fallback local para todo lo que la IA no cubra (o si esta apagada).
    pendientes = [info for info in cuentas_info if info["usuario"] not in plan]
    if pendientes:
        try:
            locales = _plan_local(
                pendientes, usados_handles, usados_nombres, usados_bios
            )
            for usuario, data in locales.items():
                if usuario not in plan:
                    plan[usuario] = data
        except Exception as e:  # pragma: no cover - ultimo recurso
            errores.append(f"Local: {type(e).__name__}")
            for info in pendientes:
                if info["usuario"] in plan:
                    continue
                tipo = info.get("tipo") or "movimiento"
                registro = info.get("registro") or ""
                rng = _rng_usuario(info["usuario"], tipo, registro)
                nombre = _NOMBRES_LOCALES.get(tipo, _NOMBRES_LOCALES["movimiento"])[0]
                handle = _handle_emergencia(usados_handles, rng)
                entrada = {
                    "tipo": tipo,
                    "nombre": nombre,
                    "handle": handle,
                    "bio": _BIOS_BASE["movimiento"][0],
                    "ubicacion": UBICACION_DEFAULT,
                    "origen_ia": False,
                }
                if registro:
                    entrada["registro"] = registro
                plan[info["usuario"]] = entrada

    plan = {info["usuario"]: plan[info["usuario"]] for info in cuentas_info if info["usuario"] in plan}
    total = len(plan)
    if total and ia_total >= total:
        origen = "ia"
    elif ia_total > 0:
        origen = "mixto"
    else:
        origen = "local"
    ok = len(plan) == len(cuentas_info)
    return {
        "ok": ok,
        "plan": plan,
        "error": " | ".join(errores)[:300],
        "origen": origen,
    }
