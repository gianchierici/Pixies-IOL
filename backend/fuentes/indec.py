"""IPC nacional del INDEC vía la API de Series de Tiempo de datos.gob.ar (oficial, sin autenticación).

Serie 148.3_INIVELNAL_DICI_M_26 = nivel general del IPC (base dic-2016).
Variación mensual = índice del mes / índice del mes anterior − 1.
Devuelve el bloque `ipc` del snapshot: {mes: "AAAA-MM", var, prev} con tasas en decimal (0.0217 = 2,17%).
"""
from __future__ import annotations

import httpx

URL = "https://apis.datos.gob.ar/series/api/series/"
SERIE_IPC = "148.3_INIVELNAL_DICI_M_26"


def parsear(cuerpo: dict) -> dict:
    datos = sorted((f, v) for f, v in cuerpo["data"] if v is not None)
    if len(datos) < 2:
        raise ValueError("faltan meses para calcular la variación")
    (_, a), (_, b) = datos[-2], datos[-1]
    prev = round(a / datos[-3][1] - 1, 4) if len(datos) >= 3 else None
    return {"mes": datos[-1][0][:7], "var": round(b / a - 1, 4), "prev": prev}


def obtener(timeout: float = 10) -> dict:
    with httpx.Client(timeout=timeout) as c:
        r = c.get(URL, params={"ids": SERIE_IPC, "last": 3, "format": "json"})
        r.raise_for_status()
        return parsear(r.json())
