"""Caché en memoria con vencimiento (TTL = tiempo de vida de cada dato).

Mercado: 60 s. Macro (BCRA, INDEC) y FCI: 1 h. Así no le pegamos a las fuentes en cada request.

Con `de_fondo=True` (stale-while-revalidate): si el dato venció pero existe, se devuelve el viejo al instante
y se recalcula en un hilo aparte. Así la web solo espera la primera vez, no cada 60 s.
"""
from __future__ import annotations

import copy
import logging
import threading
import time
from typing import Any, Callable

MERCADO_TTL = 60
MACRO_TTL = 3600

log = logging.getLogger(__name__)
_datos: dict[str, tuple[float, Any]] = {}
_recalculando: set[str] = set()
_lock = threading.Lock()


def _recalcular(clave: str, calcular: Callable[[], Any]) -> None:
    try:
        valor = calcular()
        with _lock:
            _datos[clave] = (time.monotonic(), valor)
    except Exception as e:  # noqa: BLE001 — si falla, queda el valor viejo
        log.warning("No se pudo actualizar %s: %s", clave, e)
    finally:
        with _lock:
            _recalculando.discard(clave)


def obtener(clave: str, ttl: float, calcular: Callable[[], Any], de_fondo: bool = False) -> Any:
    """Devuelve una copia del valor guardado si no venció; si venció, lo recalcula y lo guarda."""
    with _lock:
        guardado = _datos.get(clave)
        vigente = guardado and time.monotonic() - guardado[0] < ttl
        if guardado and not vigente and de_fondo:
            if clave not in _recalculando:
                _recalculando.add(clave)
                threading.Thread(target=_recalcular, args=(clave, calcular), daemon=True).start()
            return copy.deepcopy(guardado[1])
        if vigente:
            return copy.deepcopy(guardado[1])
    valor = calcular()
    with _lock:
        _datos[clave] = (time.monotonic(), valor)
    return copy.deepcopy(valor)


def limpiar() -> None:
    with _lock:
        _datos.clear()
