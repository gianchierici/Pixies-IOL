"""API de Estadísticas del BCRA v4 (oficial, sin autenticación).

GET https://api.bcra.gob.ar/estadisticas/v4.0/monetarias/{id}?limit=1 → último valor de la serie.
Devuelve el bloque `bcra` del snapshot: {mayorista, minorista, badlar, reservas, fechas}.
"""
from __future__ import annotations

import httpx

URL = "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"

# id de serie del BCRA → (campo del snapshot, conversión)
SERIES = {
    5: ("mayorista", lambda v: v),        # Tipo de cambio mayorista de referencia ($ por USD)
    4: ("minorista", lambda v: v),        # Tipo de cambio minorista, promedio vendedor ($ por USD)
    7: ("badlar", lambda v: v / 100),     # BADLAR bancos privados, % nominal anual → decimal
    1: ("reservas", lambda v: v),         # Reservas internacionales, millones de USD
}


def parsear(id_serie: int, cuerpo: dict) -> tuple[str, float, str]:
    """Respuesta de /monetarias/{id} → (campo, valor convertido, fecha)."""
    campo, conv = SERIES[id_serie]
    ultimo = cuerpo["results"][0]["detalle"][0]
    return campo, conv(float(ultimo["valor"])), ultimo["fecha"]


def obtener(timeout: float = 10) -> dict:
    """4 GET (uno por serie). Si una serie falla queda en None y las demás siguen."""
    salida: dict = {campo: None for campo, _ in SERIES.values()}
    salida["fechas"] = {}
    with httpx.Client(timeout=timeout) as c:
        for id_serie in SERIES:
            try:
                r = c.get(f"{URL}/{id_serie}", params={"limit": 1})
                r.raise_for_status()
                campo, valor, fecha = parsear(id_serie, r.json())
                salida[campo] = valor
                salida["fechas"][campo] = fecha
            except (httpx.HTTPError, KeyError, IndexError, ValueError):
                continue
    if not salida["fechas"]:
        raise ConnectionError("BCRA no respondió ninguna serie")
    return salida
