"""Simulaciones con números de IOL, sin operar: "Cuánto ganás con $X" y "¿se puede comprar?".

- simular_bono(ticker, monto): simulate_fixed_income_by_amount → cuánto cobrás, cuándo y cuánto ganás.
  Es la fuente de los campos `cuanto` y `cuando` de la tarjeta en criollo para bonos.
- validate_order queda bloqueada a propósito en iol_mcp.PERMITIDAS (y no devuelve costos: solo valida).

Endpoint: GET /api/simular?ticker=TZX28&monto=100000&moneda=ARS
"""
from __future__ import annotations

from . import iol_mcp
from .opciones import dolares, fecha, pct, pesos

FUENTE_SIM = "IOL MCP simulate_fixed_income_by_amount"


def _llamar(nombre: str, args: dict):
    return iol_mcp.llamar(nombre, args)  # solo lectura, con caché y ritmo del cliente


def resumir_simulacion(sim: dict, moneda: str = "ARS", pedido: float | None = None) -> dict:
    """Respuesta del MCP → bloque en criollo. Función pura (se testea sin red).

    `pedido`: el monto que eligió la persona. Como se compran nominales enteros, IOL invierte un poco menos
    ($99.997 de $100.000): si la diferencia es < 1%, el texto muestra el monto pedido, que es el que reconoce."""
    fmt = pesos if sim.get("payment_currency", "ARS") == "ARS" else dolares
    pagos = [{"fecha": p["date"][:10], "monto": round(p["cash_flow"], 2)} for p in sim.get("cash_flows", [])]
    invertis, cobras = sim["amount_invested"], sim["total_to_collect"]
    ultimo = pagos[-1]["fecha"] if pagos else sim.get("maturity_date", "")[:10]
    if len(pagos) == 1:
        cuando = f"Cobrás todo junto el {fecha(ultimo)}."
    else:
        cuando = f"Cobrás en {len(pagos)} pagos: el primero el {fecha(pagos[0]['fecha'])} y el último el {fecha(ultimo)}."
    return {
        "ticker": sim["ticker"], "moneda": sim.get("payment_currency", moneda),
        "invertis": round(invertis, 2), "invertis_ars": round(sim.get("amount_invested_ars", invertis), 2),
        "nominales": sim.get("nominals"), "cobras_total": round(cobras, 2),
        "ganancia": round(sim.get("gain", cobras - invertis), 2), "ganancia_pct": round(sim.get("gain_pct", 0), 5),
        "tir": round(sim.get("tir", 0), 5), "vence": (sim.get("maturity_date") or "")[:10] or None,
        "liquida": (sim.get("settlement_date") or "")[:10] or None, "pagos": pagos,
        "cuanto": f"Con {fmt(pedido if pedido and abs(pedido - invertis) < 0.01 * pedido else invertis)} cobrás {fmt(cobras)} en total: ganás {fmt(cobras - invertis)} "
                  f"({pct(sim.get('gain_pct', 0))}) si lo tenés hasta el final.",
        "cuando": cuando,
        "fuente": FUENTE_SIM,
    }


def simular_bono(ticker: str, monto: float, moneda: str = "ARS") -> dict:
    """moneda: ARS, USD_MEP o USD_CCL (en qué está expresado `monto`). Caché de 60 s (iol_mcp.TTL)."""
    args = {"ticker": ticker, "amount": monto, "currency": moneda}
    return resumir_simulacion(_llamar("simulate_fixed_income_by_amount", args), moneda, monto)
