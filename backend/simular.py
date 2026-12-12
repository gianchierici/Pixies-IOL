"""Simulaciones con números de IOL, sin operar: "Cuánto ganás con $X" y "¿se puede comprar?".

- simular_bono(ticker, monto): simulate_fixed_income_by_amount → cuánto cobrás, cuándo y cuánto ganás.
  Es la fuente de los campos `cuanto` y `cuando` de la tarjeta en criollo para bonos.
- validar_compra(ticker, monto): validate_order (no envía nada) → si IOL la aceptaría y qué le falta.
  Ojo: validate_order NO devuelve costos/comisiones; solo valida.

Endpoints sugeridos para C:  GET /simular?ticker=TZX28&monto=100000  ·  GET /validar?ticker=GGAL&monto=100000
"""
from __future__ import annotations

from . import cache
from .opciones import dolares, fecha, pct, pesos

FUENTE_SIM = "IOL MCP simulate_fixed_income_by_amount"
FUENTE_VAL = "IOL MCP validate_order (solo valida, no envía la orden)"


def _llamar(nombre: str, args: dict):
    from .mcp_client import llamar
    r = llamar([(nombre, args)])[0]
    if isinstance(r, Exception):
        raise r
    return r


def resumir_simulacion(sim: dict, moneda: str = "ARS") -> dict:
    """Respuesta del MCP → bloque en criollo. Función pura (se testea sin red)."""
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
        "cuanto": f"Con {fmt(invertis)} cobrás {fmt(cobras)} en total: ganás {fmt(cobras - invertis)} "
                  f"({pct(sim.get('gain_pct', 0))}) si lo tenés hasta el final.",
        "cuando": cuando,
        "fuente": FUENTE_SIM,
    }


def simular_bono(ticker: str, monto: float, moneda: str = "ARS") -> dict:
    """moneda: ARS, USD_MEP o USD_CCL (en qué está expresado `monto`). Caché 60 s por (ticker, monto, moneda)."""
    args = {"ticker": ticker, "amount": monto, "currency": moneda}
    return cache.obtener(f"sim:{ticker}:{monto}:{moneda}", cache.MERCADO_TTL,
                         lambda: resumir_simulacion(_llamar("simulate_fixed_income_by_amount", args), moneda))


def resumir_validacion(res: dict) -> dict:
    r = res.get("result", res)
    estado = r.get("status", "desconocido")
    if estado == "validated":
        texto, ok = "IOL aceptaría esta compra. Para hacerla, confirmala vos en IOL: esta app no opera.", True
    elif estado == "requires_ddjj":
        texto, ok = ("Para esta compra IOL te pide primero una declaración jurada (DDJJ). "
                     "Se completa en IOL; esta app no la firma por vos."), False
    else:
        texto, ok = r.get("message") or "IOL no aceptaría esta compra tal como está.", False
    return {"valida": ok, "estado": estado, "texto": texto,
            "avisos": [w if isinstance(w, str) else w.get("message", str(w)) for w in r.get("warnings", [])],
            "fuente": FUENTE_VAL}


def validar_compra(ticker: str, monto: float, mercado: str = "BCBA", plazo: str = "t1") -> dict:
    """Compra a precio de mercado por `monto` (en la moneda del ticker). Nunca envía la orden."""
    args = {"asset": ticker, "market": mercado, "side": "buy", "type": "market",
            "settlement_term": plazo, "amount": monto}
    return resumir_validacion(_llamar("validate_order", args))
