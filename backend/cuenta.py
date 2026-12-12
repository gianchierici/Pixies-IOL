"""La cuenta real de la persona, desde el MCP (solo lectura): saldo, posiciones, cartera por tipo y la lectura
para el seguimiento diario. Nada de esto se guarda salvo la Observacion (porcentajes) del seguimiento.
"""
from __future__ import annotations

from . import iol_mcp
from .catalogo import RUBROS, clasificar
from .comportamiento import posiciones
from .perfiles import TIPOS, Cartera


def leer(desde: str, hasta: str) -> tuple[dict, dict]:
    """Lector para seguimiento.revisar: 2 llamadas de lectura (con caché)."""
    c = iol_mcp.cliente()
    return (c.llamar("get_portfolio", {"currency": "ARS"}),
            c.llamar("get_activities", {"start_date": desde, "end_date": hasta}))


def _saldo(port: dict, cuenta_: str) -> float:
    """Saldo total (T0 a T3) de arg_ars / arg_usd en get_portfolio.balances."""
    t = ((port.get("balances") or {}).get(cuenta_) or {}).get("totals") or {}
    return float(sum(v or 0 for v in t.values()))


def resumen(snap: dict) -> dict:
    """Estado de la cuenta para la web: total, saldo, posiciones clasificadas y la Cartera por tipo."""
    c = iol_mcp.cliente()
    port = c.llamar("get_portfolio", {"currency": "ARS"})
    modo = c.llamar("get_access_mode")
    pos = posiciones(port)
    total = float(port.get("total_valuation") or 0)
    invertido = sum(p["valor"] for p in pos)
    saldo = max(0.0, total - invertido)
    filas = []
    por_tipo = {t: 0.0 for t in TIPOS}
    for p in pos:
        k = clasificar(p["ticker"], snap, p["tipo_iol"])
        por_tipo[k["tipo"]] += p["valor"]
        filas.append({"ticker": p["ticker"], "valor": round(p["valor"], 2), "tipo": k["tipo"],
                      "rubro": RUBROS[k["rubro"]][1], "nivel": k["nivel"], "nivel_nombre": k["nivel_nombre"]})
    # la plata sin invertir: los dólares cuentan como "usd" y los pesos como "pesos" (plata disponible)
    usd = _saldo(port, "arg_usd") * float(port.get("exchange_rate") or 0)
    saldo_usd = min(saldo, usd)
    por_tipo["usd"] += saldo_usd
    por_tipo["pesos"] += saldo - saldo_usd
    composicion = {t: round(100 * v / total, 1) for t, v in por_tipo.items()} if total else {}
    modo_txt = modo if isinstance(modo, str) else (modo.get("mode") or modo.get("access_mode") or str(modo))
    return {"conectada": True, "modo": modo_txt, "solo_lectura": "read" in str(modo_txt).lower(),
            "total": total, "saldo": round(saldo, 2), "invertido": round(invertido, 2),
            "saldo_ars": _saldo(port, "arg_ars"), "saldo_usd": _saldo(port, "arg_usd"),
            "sin_deposito": total <= 0, "sin_inversiones": invertido <= 0,
            "posiciones": sorted(filas, key=lambda f: -f["valor"]), "composicion": composicion,
            "cartera": Cartera(total, composicion) if total else None}
