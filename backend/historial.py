"""Historial de precios → riesgo real de cada instrumento (bloque `historial` del snapshot).

Misma cuenta que scripts/historial.py de B, pero con backend.mcp_client (sin depender de "Posta"):
peor día, peor caída desde un máximo (drawdown), volatilidad de las últimas 20 ruedas y rendimiento del período.
Cambia una vez por día: se recalcula con scripts/actualizar_fijo.py, no en cada request.
"""
from __future__ import annotations

import statistics as st


def resumir(barras: list[dict], hasta_excl: str | None = None) -> dict:
    """Barras diarias de get_price_history → resumen de riesgo. `hasta_excl`: descarta la rueda en curso."""
    b = [x for x in sorted(barras, key=lambda x: x["date"])
         if x.get("close", 0) > 0 and (hasta_excl is None or x["date"][:10] < hasta_excl)]
    if len(b) < 3:
        raise ValueError("faltan ruedas")
    ret = [(b[i]["date"][:10], b[i]["close"] / b[i - 1]["close"] - 1) for i in range(1, len(b))]
    peor = min(ret, key=lambda x: x[1])
    pico, dd = b[0]["close"], 0.0
    for x in b:
        pico = max(pico, x["close"])
        dd = min(dd, x["close"] / pico - 1)
    ult = [r for _, r in ret[-20:]]
    return {"peor_dia": round(peor[1], 5), "fecha_peor_dia": peor[0], "peor_caida_periodo": round(dd, 5),
            "sigma_1d": round(st.stdev(ult), 5) if len(ult) > 1 else 0.0, "ruedas": len(ret),
            "desde": b[0]["date"][:10], "hasta": b[-1]["date"][:10],
            "rend_periodo": round(b[-1]["close"] / b[0]["close"] - 1, 5), "ultimo": b[-1]["close"]}


def actualizar(tickers: list[str], desde: str, hasta: str, previo: dict | None = None) -> dict:
    """Un get_price_history por ticker (respeta el rate limit del cliente). Si uno falla, queda el previo."""
    from .mcp_client import llamar
    r = llamar([("get_price_history", {"symbol": t, "market": "BCBA", "from_date": desde, "to_date": hasta})
                for t in tickers])
    previo = previo or {}
    salida = {}
    for t, h in zip(tickers, r):
        try:
            salida[t] = resumir(h["bars"], hasta_excl=hasta)
        except (TypeError, KeyError, ValueError, ZeroDivisionError):
            if t in previo:
                salida[t] = previo[t]
    return salida
