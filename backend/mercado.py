"""Snapshot de mercado EN VIVO, con el mismo formato que `backend/datos/snapshot_ejemplo.json`.

Todo lo de mercado sale del MCP de IOL (solo herramientas de lectura, ver iol_mcp.PERMITIDAS):
  curvas USD (ley NY y AR) y CER .... get_yield_curve           (TIR, duración, precio, próximo pago, MEP implícito)
  caución ........................... get_caucion_rates
  fondos (cuotaparte) e historial ... get_price_history         (peor caída, rendimiento, peor día)
  nombres y moneda .................. get_asset_info
  acciones .......................... get_asset_quote
Lo único que no tiene el MCP sale de las fuentes oficiales (con respaldo si no responden):
  inflación ......................... INDEC (apis.datos.gob.ar)
  BADLAR, reservas, dólar oficial ... BCRA (api.bcra.gob.ar v4)

Si el MCP no responde, se usa el último snapshot bueno (`.iol_mcp/snapshot.json`) y si no, el de ejemplo.
"""
from __future__ import annotations

import json
import os
import statistics
from datetime import date, datetime, timedelta

import httpx

from . import iol_mcp, recomendadas_iol, swipe

EJEMPLO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "snapshot_ejemplo.json")
CURVAS = {"NY": "usd-ley-nueva-york", "AR": "usd-ley-argentina"}
CURVA_CER = "ars-cer-soberana"
ACCIONES = ["GGAL", "YPFD", "PAMP", "BMA"]
FONDOS = ["IOLCAMA", "PRCPPEB", "IOLDOLD"]
DIAS_HISTORIAL = 100
MEP_DE = "AL30D"


def tickers_historial() -> list[str]:
    """Lo que necesitan el swipe, las carteras de IOL Research, los fondos y las acciones."""
    t = [x for m in swipe.MERCADOS.values() for x in m[2]]
    t += [x for c in recomendadas_iol.CARTERAS.values() for x, _, _ in c["composicion"]]
    t += FONDOS + ["TZXD7", "TZX28", "GD30D", "AL30D", "GD35D"] + ACCIONES
    return list(dict.fromkeys(t))


def _ejemplo() -> dict:
    with open(EJEMPLO, encoding="utf-8") as f:
        return json.load(f)


# ---------- MCP ----------

def _bonos_usd(curva: dict, ley: str) -> list[dict]:
    return [{"ticker": p["ticker"], "ley": ley, "tir": round(p["tir"], 5), "dur": round(p["modified_duration"], 3),
             "precio": p.get("dirty_price"), "proximo_pago": (p.get("next_payment_date") or "")[:10] or None,
             "dias": p.get("days_to_next_payment"), "pago_proximo": p.get("next_payment"), "mep": p.get("mep")}
            for p in curva.get("points", []) if p.get("state") == "fitted"]


def _bonos_cer(curva: dict) -> list[dict]:
    return [{"ticker": p["ticker"], "tir_real": round(p["tir"], 5), "vto": (p.get("maturity_date") or "")[:10] or None,
             "dur": round(p["modified_duration"], 3), "precio": p.get("dirty_price")}
            for p in curva.get("points", []) if p.get("state") == "fitted"]


def historial(barras: list[dict], hoy: str) -> dict | None:
    """Peor caída desde un máximo, peor día y rendimiento del período (solo cierres completos: antes de hoy)."""
    from .simulacion import ajustar_splits
    crudo = sorted((x["date"], x["close"]) for x in barras if x["date"] < hoy and x.get("close", 0) > 0)
    b = [{"date": f, "close": p} for f, p in ajustar_splits(crudo)[0]]
    if len(b) < 3:
        return None
    ret = [(b[i]["date"], b[i]["close"] / b[i - 1]["close"] - 1) for i in range(1, len(b))]
    peor = min(ret, key=lambda x: x[1])
    pico, dd = b[0]["close"], 0.0
    for x in b:
        pico = max(pico, x["close"])
        dd = min(dd, x["close"] / pico - 1)
    ult = [r for _, r in ret[-20:]]
    return {"peor_dia": round(peor[1], 5), "fecha_peor_dia": peor[0], "peor_caida_periodo": round(dd, 5),
            "sigma_1d": round(statistics.stdev(ult), 5) if len(ult) > 1 else 0.0, "ruedas": len(ret),
            "desde": b[0]["date"], "hasta": b[-1]["date"], "rend_periodo": round(b[-1]["close"] / b[0]["close"] - 1, 5),
            "ultimo": b[-1]["close"]}


def _del_mcp(c: iol_mcp.Cliente, ahora: datetime) -> dict:
    hoy = ahora.date().isoformat()
    desde = (ahora.date() - timedelta(days=DIAS_HISTORIAL)).isoformat()
    ny, ar, cer = (c.llamar("get_yield_curve", {"curve_id": CURVAS["NY"]}),
                   c.llamar("get_yield_curve", {"curve_id": CURVAS["AR"]}),
                   c.llamar("get_yield_curve", {"curve_id": CURVA_CER}))
    cau = c.llamar("get_caucion_rates", {"currency": "ARS"})
    usd = _bonos_usd(ny, "NY") + _bonos_usd(ar, "AR")
    c1 = min(cau["result"], key=lambda x: x["days"])

    tick = tickers_historial()
    hist_r = c.varias([("get_price_history", {"symbol": t, "market": "BCBA", "from_date": desde, "to_date": hoy})
                       for t in tick])
    info_r = c.varias([("get_asset_info", {"symbol": t, "market": "BCBA"}) for t in tick])
    hist, desc, moneda = {}, {}, {}
    for t, h, i in zip(tick, hist_r, info_r):
        if isinstance(h, dict) and h.get("bars"):
            x = historial(h["bars"], hoy)
            if x:
                hist[t] = x
        if isinstance(i, dict):
            desc[t] = i.get("description") or t
            moneda[t] = i.get("currency")

    fci = []
    for t in FONDOS:
        h = hist.get(t)
        if not h:
            continue
        dias = (date.fromisoformat(h["hasta"]) - date.fromisoformat(h["desde"])).days or 1
        fci.append({"ticker": t, "nombre": desc.get(t, t), "tipo": "fondo",
                    "moneda": "USD" if (moneda.get(t) or "").upper().startswith("US") else "ARS",
                    "rend_diario": round((1 + h["rend_periodo"]) ** (1 / dias) - 1, 7), "minimo": None})

    acciones = []
    for t, q in zip(ACCIONES, c.varias([("get_asset_quote", {"symbol": t, "market": "BCBA", "term": "t1"})
                                         for t in ACCIONES])):
        if isinstance(q, dict) and q.get("trade"):
            acciones.append({"ticker": t, "precio": q["trade"]["lot_price"]["value"],
                             "var": round((q["trade"].get("variation") or 0) / 100, 5)})

    mep = next((b["mep"] for b in usd if b["ticker"] == MEP_DE and b.get("mep")), None) \
        or statistics.median([b["mep"] for b in usd if b.get("mep")])
    return {
        "asof": min(x for x in (ny.get("as_of"), ar.get("as_of"), cer.get("as_of")) if x) if ny.get("as_of") else ahora.isoformat(),
        "caucion": {"tna": c1["rate"] / 100, "min": c1["min_amount"], "dias": c1["days"]},
        "mep": round(mep, 2), "usd": usd, "cer": _bonos_cer(cer), "acciones": acciones,
        "historial": hist, "fci": fci, "descripciones": desc,
        "fuentes": {"caucion": "MCP get_caucion_rates", "usd": "MCP get_yield_curve (ley NY y ley argentina)",
                    "cer": "MCP get_yield_curve (ars-cer-soberana)", "acciones": "MCP get_asset_quote",
                    "mep": f"MCP get_yield_curve (MEP implícito {MEP_DE})",
                    "historial": f"MCP get_price_history (cierres {desde} a {hoy})",
                    "fci": "MCP get_price_history (cuotaparte) + get_asset_info"},
    }


# ---------- fuentes oficiales (lo que el MCP no tiene) ----------

def _ipc(respaldo: dict) -> tuple[dict, str]:
    try:
        r = httpx.get("https://apis.datos.gob.ar/series/api/series/",
                      params={"ids": "148.3_INIVELNAL_DICI_M_26", "last": 3, "format": "json"}, timeout=15)
        d = r.json()["data"]
        (_, a), (_, b), (mes, c) = d[-3], d[-2], d[-1]
        return {"mes": mes[:7], "var": round(c / b - 1, 4), "prev": round(b / a - 1, 4)}, "INDEC (apis.datos.gob.ar)"
    except Exception:                                    # noqa: BLE001 — sin INDEC se usa el último dato conocido
        return respaldo["ipc"], "INDEC (último dato guardado: la API no respondió)"


def ipc_serie(meses: int = 18) -> list[tuple[str, float]]:
    """Índice mensual del IPC (INDEC) de los últimos `meses` meses: [(YYYY-MM-01, índice)]."""
    r = httpx.get("https://apis.datos.gob.ar/series/api/series/",
                  params={"ids": "148.3_INIVELNAL_DICI_M_26", "last": meses, "format": "json"}, timeout=15)
    r.raise_for_status()
    return [(f, v) for f, v in r.json()["data"] if v]


def _bcra(respaldo: dict) -> tuple[dict, str]:
    try:
        r = httpx.get("https://api.bcra.gob.ar/estadisticas/v4.0/monetarias", timeout=15)
        v = {x["idVariable"]: x.get("ultValorInformado") for x in r.json()["results"]}
        return {"reservas": v.get(1), "minorista": v.get(4), "mayorista": v.get(5),
                "badlar": (v[7] / 100) if v.get(7) is not None else respaldo["bcra"].get("badlar")}, "BCRA (API v4)"
    except Exception:                                    # noqa: BLE001
        return respaldo["bcra"], "BCRA (último dato guardado: la API no respondió)"


# ---------- snapshot ----------

def get_snapshot(ahora: datetime | None = None) -> dict:
    """Snapshot en vivo. Lanza iol_mcp.SinConexion si no hay cuenta conectada (la API usa el de ejemplo)."""
    ahora = ahora or datetime.now()
    c = iol_mcp.cliente()
    respaldo = iol_mcp._leer("snapshot.json") or _ejemplo()
    s = _del_mcp(c, ahora)
    s["ipc"], s["fuentes"]["ipc"] = _ipc(respaldo)
    s["bcra"], s["fuentes"]["bcra"] = _bcra(respaldo)
    iol_mcp._escribir("snapshot.json", s)
    return s


def ultimo_guardado() -> dict | None:
    return iol_mcp._leer("snapshot.json")
