"""Caché en memoria con vencimiento (TTL = tiempo de vida de cada dato).

Mercado: 60 s. Macro (BCRA, INDEC): 1 h. Así no le pegamos a las fuentes en cada request.
"""
from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable

MERCADO_TTL = 60
MACRO_TTL = 3600

_datos: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()


def obtener(clave: str, ttl: float, calcular: Callable[[], Any]) -> Any:
    """Devuelve una copia del valor guardado si no venció; si venció, lo recalcula y lo guarda."""
    ahora = time.monotonic()
    with _lock:
        guardado = _datos.get(clave)
        if guardado and ahora - guardado[0] < ttl:
            return copy.deepcopy(guardado[1])
    valor = calcular()
    with _lock:
        _datos[clave] = (time.monotonic(), valor)
    return copy.deepcopy(valor)


def limpiar() -> None:
    with _lock:
        _datos.clear()
