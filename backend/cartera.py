"""Cartera real del usuario desde el MCP (get_portfolio, solo lectura), en el formato que usa la lógica.

    from backend.cartera import obtener
    c = obtener(snap, perfil="moderado")
    impacto.inicio(snap, perfil, c["cartera"])               # perfiles.Cartera
    primer_paso.sin_deposito(c["cuenta"])                     # {saldo_ars, saldo_usd, posiciones}

- Plata sin invertir: los pesos cuentan como "pesos" y los dólares como "usd" (a dólar de la cuenta).
- Si no hay login o el MCP falla → la cartera de ejemplo del perfil (`fuente: "ejemplo"`), así la web nunca se rompe.
- No guarda nada: los montos son datos personales y solo viven en la respuesta.
"""
from __future__ import annotations

import logging

from .catalogo import clasificar
from .comportamiento import posiciones
from .perfiles import CARTERAS_EJEMPLO, TIPOS, Cartera

log = logging.getLogger(__name__)
FUENTE = "IOL MCP get_portfolio (tu cuenta, solo lectura)"


def _saldo(portfolio: dict, cuenta: str) -> float:
    b = (portfolio.get("balances") or {}).get(cuenta) or {}
    return float(sum((b.get("totals") or {}).values()))


def desde_portfolio(portfolio: dict, snap: dict) -> dict:
    """Respuesta de get_portfolio → {cartera, cuenta, detalle}. Función pura."""
    tc = float(portfolio.get("exchange_rate") or snap.get("mep") or 0)
    saldo_ars, saldo_usd = _saldo(portfolio, "arg_ars"), _saldo(portfolio, "arg_usd") + _saldo(portfolio, "eeuu_usd")
    pos = posiciones(portfolio)
    montos = {t: 0.0 for t in TIPOS}
    detalle = []
    for p in pos:
        c = clasificar(p["ticker"], snap, p["tipo_iol"])
        montos[c["tipo"]] += p["valor"]
        detalle.append({"ticker": p["ticker"], "valor": round(p["valor"], 2), "tipo": c["tipo"], "rubro": c["nombre_rubro"]})
    montos["pesos"] += saldo_ars
    montos["usd"] += saldo_usd * tc
    total = sum(montos.values())
    composicion = {t: round(100 * v / total, 1) if total else 0.0 for t, v in montos.items()}
    return {
        "cartera": Cartera(round(total, 2), composicion),
        "cuenta": {"saldo_ars": saldo_ars, "saldo_usd": saldo_usd, "posiciones": pos},
        "sin_invertir": {"ars": saldo_ars, "usd": saldo_usd,
                         "pct": round(100 * (saldo_ars + saldo_usd * tc) / total, 1) if total else 0.0},
        "detalle": detalle, "tipo_de_cambio": tc, "fuente": FUENTE,
    }


def ejemplo(perfil: str) -> dict:
    c = CARTERAS_EJEMPLO.get(perfil, CARTERAS_EJEMPLO["moderado"])
    return {"cartera": c, "cuenta": None, "sin_invertir": None, "detalle": [], "tipo_de_cambio": None,
            "fuente": "ejemplo"}


def obtener(snap: dict, perfil: str = "moderado", real: bool = True) -> dict:
    """real=False o sin login → cartera de ejemplo del perfil."""
    if real:
        try:
            from .mcp_client import llamar
            p = llamar([("get_portfolio", {})])[0]
            if isinstance(p, Exception):
                raise p
            return desde_portfolio(p, snap)
        except Exception as e:  # noqa: BLE001 — sin login / sin red → ejemplo
            log.warning("Sin cartera real, uso la de ejemplo: %s", e)
    return ejemplo(perfil)
