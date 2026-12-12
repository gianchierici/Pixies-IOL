"""Snapshot de mercado: lo único que la lógica (impacto, opciones, verificador, swipe) necesita leer.

get_snapshot() devuelve el dict con el contrato de docs/logica.md ("Campos del snapshot").

Fuente según la variable de entorno MERCADO_FUENTE:
  - "fijo" (por defecto): backend/datos/snapshot_ejemplo.json (datos reales del 12/12 14:37). Plan B offline.
  - "vivo": curvas USD/CER y caución del MCP de IOL + IPC (INDEC) y dólar/BADLAR/reservas (BCRA), encima del
    snapshot fijo (historial y FCI siguen del fijo), y acciones con get_asset_quote. Si fallan las curvas o la
    caución, devuelve el fijo y lo avisa en `fuente_datos`; si falla una acción, el BCRA o el INDEC, solo esa parte
    queda del fijo.
Caché: 60 s mercado (como mucho 8 llamadas al MCP por minuto) y 1 h macro.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date, timedelta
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


def _accion(ticker: str, q: dict) -> dict:
    """get_asset_quote → {ticker, precio, var}. var = precio / cierre anterior − 1 (decimal)."""
    t = q["trade"]
    precio = t["lot_price"]["value"] / (t.get("units_per_lot") or 1)
    cierre = t["previous_close_lot_price"]["value"] / (t.get("units_per_lot") or 1)
    return {"ticker": ticker, "precio": round(precio, 2), "var": round(precio / cierre - 1, 5) if cierre else 0.0,
            "hora": t.get("timestamp")}


def armar_acciones(tickers: list[str], cotizaciones: list, base: list[dict]) -> list[dict]:
    """Una cotización por ticker; si alguna falló, queda la del snapshot fijo."""
    fijas = {a["ticker"]: a for a in base}
    salida = []
    for t, q in zip(tickers, cotizaciones):
        try:
            salida.append(_accion(t, q))
        except (KeyError, TypeError, ZeroDivisionError):
            if t in fijas:
                salida.append(fijas[t])
    return salida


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
        b = cache.obtener("macro:bcra", cache.MACRO_TTL, _macro_bcra, de_fondo=True)
        snap["bcra"] = {**snap.get("bcra", {}), **{k: v for k, v in b.items() if v is not None}}
        fechas = ", ".join(f"{k} {f}" for k, f in b["fechas"].items())
        fuentes["bcra"] = f"API BCRA Estadísticas v4 ({fechas})"
    except Exception as e:  # noqa: BLE001
        log.warning("BCRA no disponible, uso el fijo: %s", e)
    try:
        snap["ipc"] = cache.obtener("macro:indec", cache.MACRO_TTL, _macro_indec, de_fondo=True)
        fuentes["ipc"] = f"INDEC, IPC nacional vía datos.gob.ar (serie 148.3_INIVELNAL_DICI_M_26, {snap['ipc']['mes']})"
    except Exception as e:  # noqa: BLE001
        log.warning("INDEC no disponible, uso el fijo: %s", e)
    return snap


def rend_diario(barras: list[dict]) -> tuple[float, str, str]:
    """Cuotapartes diarias → rendimiento diario compuesto entre la primera y la última (días corridos)."""
    b = sorted((x for x in barras if x.get("close", 0) > 0), key=lambda x: x["date"])
    if len(b) < 2:
        raise ValueError("faltan cuotapartes")
    desde, hasta = b[0]["date"][:10], b[-1]["date"][:10]
    dias = (date.fromisoformat(hasta) - date.fromisoformat(desde)).days
    return round((b[-1]["close"] / b[0]["close"]) ** (1 / dias) - 1, 7), desde, hasta


def _fci_vivo(fondos: list[dict]) -> list[dict]:
    from .mcp_client import llamar
    hoy = date.today()
    r = llamar([("get_price_history", {"symbol": f["ticker"], "market": "BCBA", "from_date": str(hoy - timedelta(days=30)),
                                       "to_date": str(hoy)}) for f in fondos])
    salida = []
    for f, h in zip(fondos, r):
        try:
            rd, desde, hasta = rend_diario(h["bars"])
            salida.append({**f, "rend_diario": rd, "desde": desde, "hasta": hasta})
        except (TypeError, KeyError, ValueError, ZeroDivisionError):
            salida.append(f)  # ese fondo queda del fijo
    return salida


def agregar_fci(snap: dict) -> dict:
    """Rendimiento de los fondos del snapshot con su cuotaparte de los últimos 30 días (caché 1 h)."""
    fondos = list(snap.get("fci", []))  # copia: el recálculo de fondo no depende de este snap
    try:
        snap["fci"] = cache.obtener("fci", cache.MACRO_TTL, lambda: _fci_vivo(fondos), de_fondo=True)
        snap.setdefault("fuentes", {})["fci"] = ("MCP get_fci_funds + get_price_history (cuotaparte, últimos 30 días); "
                                                 "mínimo: VERIFICAR")
    except Exception as e:  # noqa: BLE001
        log.warning("FCI no disponible, uso el fijo: %s", e)
    return snap


def _snapshot_vivo() -> dict:
    from .mcp_client import llamar  # import tardío: el modo fijo no necesita el SDK de MCP
    base = agregar_macro(snapshot_fijo())
    tickers = [a["ticker"] for a in base.get("acciones", [])]
    try:
        r = llamar([("get_yield_curve", {"curve_id": c}) for c in CURVAS_USD]
                   + [("get_yield_curve", {"curve_id": "ars-cer-soberana"}), ("get_caucion_rates", {"currency": "ARS"})]
                   + [("get_asset_quote", {"symbol": t, "market": "BCBA", "term": "t1"}) for t in tickers])
        curvas, cotizaciones = r[:4], r[4:]
        errores = [x for x in curvas if isinstance(x, Exception)]
        if errores:
            raise errores[0]
        snap = armar_desde_mcp(*curvas, base=base)
        snap["acciones"] = armar_acciones(tickers, cotizaciones, base.get("acciones", []))
        snap["fuentes"]["acciones"] = "MCP get_asset_quote (BCBA, 24 h)"
        return agregar_fci(snap)
    except Exception as e:  # noqa: BLE001 — cualquier falla del MCP cae al plan B
        log.warning("MCP no disponible, uso snapshot fijo: %s", e)
        base["fuente_datos"] = f"fijo (MCP no disponible: {type(e).__name__})"
        return base


def get_snapshot(fuente: str | None = None) -> dict:
    fuente = (fuente or os.environ.get("MERCADO_FUENTE", "fijo")).lower()
    if fuente == "vivo":
        return cache.obtener("snapshot:vivo", cache.MERCADO_TTL, _snapshot_vivo, de_fondo=True)
    return cache.obtener("snapshot:fijo", cache.MERCADO_TTL, snapshot_fijo)
