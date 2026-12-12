"""Snapshot de mercado: lo único que la lógica (impacto, opciones, verificador, swipe) necesita leer.

get_snapshot() devuelve el dict con el contrato de docs/logica.md ("Campos del snapshot").

Fuente según la variable de entorno MERCADO_FUENTE:
  - "fijo" (por defecto): backend/datos/snapshot_ejemplo.json (datos reales del 12/12 14:37). Plan B offline.
  - "vivo": curvas USD/CER y caución del MCP de IOL, encima del snapshot fijo (historial, FCI, acciones,
    IPC y BCRA siguen del fijo hasta que estén sus conectores). Si el MCP falla, devuelve el fijo
    y lo avisa en `fuente_datos`.
Caché de 60 s: muchas visitas a la web = como mucho 4 llamadas al MCP por minuto.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from . import cache

log = logging.getLogger(__name__)

RUTA_FIJO = Path(__file__).parent / "datos" / "snapshot_ejemplo.json"
CURVAS_USD = {"usd-ley-nueva-york": "NY", "usd-ley-argentina": "AR"}


def snapshot_fijo() -> dict:
    with open(RUTA_FIJO, encoding="utf-8") as f:
        snap = json.load(f)
    snap["fuente_datos"] = "fijo"
    return snap


def _bonos_usd(curva: dict, ley: str) -> list[dict]:
    return [{"ticker": p["ticker"], "ley": ley, "tir": round(p["tir"], 5), "dur": round(p["modified_duration"], 3),
             "precio": p.get("dirty_price"), "proximo_pago": (p.get("next_payment_date") or "")[:10] or None,
             "dias": p.get("days_to_next_payment"), "pago_proximo": p.get("next_payment"), "mep": p.get("mep")}
            for p in curva["points"] if p.get("state") == "fitted"]


def _bonos_cer(curva: dict) -> list[dict]:
    return [{"ticker": p["ticker"], "tir_real": round(p["tir"], 5), "vto": p.get("maturity_date"),
             "dur": round(p["modified_duration"], 3), "precio": p.get("dirty_price")}
            for p in curva["points"] if p.get("state") == "fitted"]


def armar_desde_mcp(ny: dict, arg: dict, cer: dict, caucion: dict, base: dict) -> dict:
    """Pisa en `base` las partes que vienen del MCP. Función pura: se testea sin red."""
    snap = dict(base)
    usd = _bonos_usd(ny, "NY") + _bonos_usd(arg, "AR")
    c1 = min(caucion["result"], key=lambda x: x["days"])
    snap.update({
        "asof": min(ny["as_of"], arg["as_of"], cer["as_of"]),
        "usd": usd,
        "cer": _bonos_cer(cer),
        # get_caucion_rates devuelve la tasa en % (20 = 20%): la lógica la usa en decimal.
        "caucion": {"tna": c1["rate"] / 100, "min": c1["min_amount"], "dias": c1["days"]},
    })
    al30 = next((b for b in usd if b["ticker"] == "AL30D" and b.get("mep")), None)
    if al30:
        snap["mep"] = round(al30["mep"], 2)
    snap["fuentes"] = {**base.get("fuentes", {}),
                       "caucion": "MCP get_caucion_rates", "cer": "MCP get_yield_curve (ars-cer-soberana)",
                       "usd": "MCP get_yield_curve (usd-ley-nueva-york, usd-ley-argentina)",
                       "mep": "MCP get_yield_curve (MEP implícito AL30D)"}
    snap["fuente_datos"] = "vivo"
    return snap


def _snapshot_vivo() -> dict:
    from .mcp_client import llamar  # import tardío: el modo fijo no necesita el SDK de MCP
    base = snapshot_fijo()
    try:
        r = llamar([("get_yield_curve", {"curve_id": c}) for c in CURVAS_USD]
                   + [("get_yield_curve", {"curve_id": "ars-cer-soberana"}), ("get_caucion_rates", {"currency": "ARS"})])
        errores = [x for x in r if isinstance(x, Exception)]
        if errores:
            raise errores[0]
        return armar_desde_mcp(*r, base=base)
    except Exception as e:  # noqa: BLE001 — cualquier falla del MCP cae al plan B
        log.warning("MCP no disponible, uso snapshot fijo: %s", e)
        base["fuente_datos"] = f"fijo (MCP no disponible: {type(e).__name__})"
        return base


def get_snapshot(fuente: str | None = None) -> dict:
    fuente = (fuente or os.environ.get("MERCADO_FUENTE", "fijo")).lower()
    if fuente == "vivo":
        return cache.obtener("snapshot:vivo", cache.MERCADO_TTL, _snapshot_vivo)
    return cache.obtener("snapshot:fijo", cache.MERCADO_TTL, snapshot_fijo)
