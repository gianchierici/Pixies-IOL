"""Snapshot de mercado: lo único que la lógica (impacto, opciones, verificador, swipe) necesita leer.

get_snapshot() devuelve el dict con el contrato de docs/logica.md ("Campos del snapshot").

Fuente según la variable de entorno MERCADO_FUENTE:
  - "fijo" (por defecto): backend/datos/snapshot_ejemplo.json (datos reales del 12/12 14:37). Plan B offline.
  - "vivo": curvas USD/CER y caución del MCP de IOL + IPC (INDEC) y dólar/BADLAR/reservas (BCRA), encima del
    snapshot fijo (historial, FCI y acciones siguen del fijo). Si el MCP falla, devuelve el fijo y lo avisa en
    `fuente_datos`; si falla el BCRA o el INDEC, ese bloque queda del fijo.
Caché: 60 s mercado (como mucho 4 llamadas al MCP por minuto) y 1 h macro.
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


def _macro_bcra() -> dict:
    from .fuentes import bcra
    return bcra.obtener()


def _macro_indec() -> dict:
    from .fuentes import indec
    return indec.obtener()


def agregar_macro(snap: dict) -> dict:
    """Pisa `bcra` e `ipc` con las APIs oficiales (caché 1 h). Cada fuente cae al fijo por separado."""
    fuentes = snap.setdefault("fuentes", {})
    try:
        b = cache.obtener("macro:bcra", cache.MACRO_TTL, _macro_bcra)
        snap["bcra"] = {**snap.get("bcra", {}), **{k: v for k, v in b.items() if v is not None}}
        fechas = ", ".join(f"{k} {f}" for k, f in b["fechas"].items())
        fuentes["bcra"] = f"API BCRA Estadísticas v4 ({fechas})"
    except Exception as e:  # noqa: BLE001
        log.warning("BCRA no disponible, uso el fijo: %s", e)
    try:
        snap["ipc"] = cache.obtener("macro:indec", cache.MACRO_TTL, _macro_indec)
        fuentes["ipc"] = f"INDEC, IPC nacional vía datos.gob.ar (serie 148.3_INIVELNAL_DICI_M_26, {snap['ipc']['mes']})"
    except Exception as e:  # noqa: BLE001
        log.warning("INDEC no disponible, uso el fijo: %s", e)
    return snap


def _snapshot_vivo() -> dict:
    from .mcp_client import llamar  # import tardío: el modo fijo no necesita el SDK de MCP
    base = agregar_macro(snapshot_fijo())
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
