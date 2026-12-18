"""
Áreas de atención configurables (IAJU - módulo predictivo).

Nutrición, Fisioterapia y Psicología son las áreas iniciales y no se pueden
quitar. El personal autorizado puede agregar áreas desde la interfaz; se guardan
localmente en configuracion/areas_<modo>.json, por separado para el modo
institucional y el de demostración. `aplicar()` las incorpora a `config.AREAS`
(la misma lista, modificada en su lugar), de modo que la validación, los
filtros, los análisis, las gráficas, los reportes, la plantilla y el
entrenamiento las usan automáticamente. Los turnos no se modifican.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
from src.validation import _normalizar_valor  # noqa: E402

PATRON_NOMBRE = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ .\-]*$")
LONGITUD_MIN, LONGITUD_MAX = 3, 40
RESERVADOS = {"todas las areas", "sin dato", "total"}


class ErrorAreas(Exception):
    """Error con mensaje listo para mostrar al usuario."""


def ruta_archivo(modo: str) -> Path:
    return Path(cfg.CONFIG_DIR) / f"areas_{modo}.json"


def leer_adicionales(modo: str) -> list[str]:
    """Áreas agregadas para el modo. Lanza ErrorAreas si el archivo está dañado."""
    ruta = ruta_archivo(modo)
    if not ruta.is_file():
        return []
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        areas = datos["areas_adicionales"]
        if not isinstance(areas, list) or not all(isinstance(a, str) for a in areas):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ErrorAreas(f"El archivo de áreas ({ruta.name}) está dañado; se usan solo las "
                         "áreas iniciales. Revíselo o elimínelo.") from e
    return areas


def aplicar(modo: str) -> str:
    """Actualiza config.AREAS para el modo. Devuelve '' o un mensaje de error."""
    try:
        adicionales = leer_adicionales(modo)
        error = ""
    except ErrorAreas as e:
        adicionales, error = [], str(e)
    vistos = {_normalizar_valor(a) for a in cfg.AREAS_BASE}
    finales = list(cfg.AREAS_BASE)
    for a in adicionales:
        if _normalizar_valor(a) not in vistos and validar_nombre(a, comprobar_duplicado=False) == a:
            vistos.add(_normalizar_valor(a))
            finales.append(a)
    cfg.AREAS[:] = finales
    return error


def validar_nombre(nombre: str, comprobar_duplicado: bool = True) -> str:
    """Devuelve el nombre limpio o lanza ErrorAreas con el motivo."""
    limpio = " ".join(str(nombre or "").split())
    if not limpio:
        raise ErrorAreas("Escriba el nombre del área.")
    if not (LONGITUD_MIN <= len(limpio) <= LONGITUD_MAX):
        raise ErrorAreas(f"El nombre debe tener entre {LONGITUD_MIN} y {LONGITUD_MAX} caracteres.")
    if not PATRON_NOMBRE.match(limpio):
        raise ErrorAreas("Use solo letras, espacios, puntos o guiones (sin números ni símbolos).")
    clave = _normalizar_valor(limpio)
    if clave in RESERVADOS:
        raise ErrorAreas("Ese nombre está reservado por el sistema.")
    if comprobar_duplicado and clave in {_normalizar_valor(a) for a in cfg.AREAS}:
        raise ErrorAreas(f"El área «{limpio}» ya existe (se comparan sin acentos ni mayúsculas).")
    return limpio


def agregar(nombre: str, modo: str) -> str:
    """Agrega un área para el modo, la guarda y la aplica. Devuelve el nombre guardado."""
    error = aplicar(modo)
    if error:
        raise ErrorAreas(error)
    limpio = validar_nombre(nombre)
    adicionales = [a for a in cfg.AREAS if a not in cfg.AREAS_BASE]
    if len(adicionales) >= cfg.MAX_AREAS_ADICIONALES:
        raise ErrorAreas(f"Se alcanzó el máximo de {cfg.MAX_AREAS_ADICIONALES} áreas adicionales.")
    ruta = ruta_archivo(modo)
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps({"areas_adicionales": adicionales + [limpio]},
                                       ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporal, ruta)          # escritura completa o nada
    except OSError as e:
        raise ErrorAreas(f"No se pudo guardar la configuración en {ruta.parent}. Verifique el "
                         "permiso de escritura (instale el sistema en Documentos).") from e
    aplicar(modo)
    return limpio
