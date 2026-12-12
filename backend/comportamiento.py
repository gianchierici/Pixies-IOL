"""Comportamiento real: una "foto" de lo que la persona TIENE y HACE, para compararla con su perfil declarado.

Entrada: respuestas crudas del MCP (solo lectura): `get_portfolio` (posiciones y saldo) y `get_activities`
(movimientos y operaciones del período). Salida: una `Observacion` con porcentajes y niveles, SIN montos,
nombres ni números de cuenta (es lo único que se guarda, ver seguimiento.py).

Señales que mira:
  - composición por tipo (pesos / cer / usd / acciones) de lo invertido → perfil oficial más parecido
  - peso por rubro y nivel de riesgo real de cada rubro (catalogo.py)
  - compras del período por rubro: lo que ELIGE hacer pesa más que lo que le quedó por precio
  - ventas por debajo del precio de compra (> 5%): señal de que el riesgo le incomoda más de lo que dice
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .catalogo import clasificar
from .perfiles import TIPOS, perfil_cercano

VENTA_EN_BAJA = 0.05


@dataclass
class Observacion:
    fecha: str                                   # YYYY-MM-DD
    invertido: bool                              # False: solo saldo, sin posiciones
    composicion: dict[str, float] = field(default_factory=dict)   # % de lo invertido por tipo
    rubros: dict[str, float] = field(default_factory=dict)        # % de lo invertido por rubro
    nivel_rubro: dict[str, float] = field(default_factory=dict)   # nivel promedio (1-5) dentro de cada rubro
    riesgo: float = 0.0                          # nivel promedio ponderado de toda la cartera (1-5)
    liquidez: float = 100.0                      # % del total sin invertir
    compras: dict[str, int] = field(default_factory=dict)         # rubro → cantidad de compras en el período
    ventas_en_baja: list[str] = field(default_factory=list)       # tickers vendidos perdiendo > 5%
    cercano: str | None = None                   # perfil oficial más parecido a lo invertido

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Observacion":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


# ---------- adaptadores (VERIFICAR nombres de campos con una cuenta que tenga posiciones y operaciones) ----------

def _primero(d: dict, *claves, default=None):
    for k in claves:
        if d.get(k) not in (None, ""):
            return d[k]
    return default


def posiciones(portfolio: dict) -> list[dict]:
    """get_portfolio.positions → [{ticker, valor, tipo_iol, ppc}]."""
    out = []
    for p in portfolio.get("positions") or []:
        activo = p.get("asset") if isinstance(p.get("asset"), dict) else p
        ticker = _primero(activo, "symbol", "ticker", "simbolo")
        valor = _primero(p, "valuation", "valorizado", "amount", default=0) or 0
        if ticker and valor > 0:
            out.append({"ticker": ticker, "valor": float(valor),
                        "tipo_iol": _primero(activo, "type", "asset_type", "tipo"),
                        "ppc": _primero(p, "average_entry_price", "ppc", "average_price")})
    return out


def operaciones(actividades: dict) -> list[dict]:
    """get_activities.operations → [{ticker, lado: compra|venta, precio, fecha}] (solo las terminadas)."""
    out = []
    for o in actividades.get("operations") or []:
        tipo = str(_primero(o, "operation_type", "type", "tipo", default="")).lower()
        lado = "compra" if ("compra" in tipo or "buy" in tipo) else "venta" if ("venta" in tipo or "sell" in tipo) else None
        estado = str(_primero(o, "status", "estado", default="terminada")).lower()
        ticker = _primero(o, "symbol", "ticker", "simbolo")
        if lado and ticker and ("termin" in estado or "complet" in estado or "filled" in estado):
            out.append({"ticker": ticker, "lado": lado, "precio": _primero(o, "price", "asset_price", "precio"),
                        "fecha": str(_primero(o, "trade_date", "date", "fecha", default=""))[:10]})
    return out


# ---------- foto ----------

def _ventas_en_baja(ops: list[dict], pos: list[dict]) -> list[str]:
    """Ventas a un precio > 5% por debajo de lo que pagó (promedio de compras del período o PPC de la cartera)."""
    out = []
    for v in (o for o in ops if o["lado"] == "venta" and o["precio"]):
        compras = [o["precio"] for o in ops if o["ticker"] == v["ticker"] and o["lado"] == "compra" and o["precio"]]
        ppc = (sum(compras) / len(compras)) if compras else next(
            (p["ppc"] for p in pos if p["ticker"] == v["ticker"] and p["ppc"]), None)
        if ppc and v["precio"] < ppc * (1 - VENTA_EN_BAJA) and v["ticker"] not in out:
            out.append(v["ticker"])
    return out


def observar(portfolio: dict, actividades: dict, snap: dict, fecha: str) -> Observacion:
    pos = posiciones(portfolio)
    ops = operaciones(actividades)
    invertido = sum(p["valor"] for p in pos)
    total = float(portfolio.get("total_valuation") or 0) or invertido
    compras: dict[str, int] = {}
    for o in ops:
        if o["lado"] == "compra":
            r = clasificar(o["ticker"], snap)["rubro"]
            compras[r] = compras.get(r, 0) + 1
    obs = Observacion(fecha=fecha, invertido=invertido > 0, compras=compras,
                      ventas_en_baja=_ventas_en_baja(ops, pos),
                      liquidez=round(100 * (1 - invertido / total), 1) if total else 100.0)
    if not invertido:
        return obs
    tipos = {t: 0.0 for t in TIPOS}
    rubros: dict[str, float] = {}
    nivel_x_valor: dict[str, float] = {}
    for p in pos:
        c = clasificar(p["ticker"], snap, p["tipo_iol"])
        tipos[c["tipo"]] += p["valor"]
        rubros[c["rubro"]] = rubros.get(c["rubro"], 0) + p["valor"]
        nivel_x_valor[c["rubro"]] = nivel_x_valor.get(c["rubro"], 0) + c["nivel"] * p["valor"]
    obs.composicion = {t: round(100 * v / invertido, 1) for t, v in tipos.items()}
    obs.rubros = {r: round(100 * v / invertido, 1) for r, v in sorted(rubros.items(), key=lambda x: -x[1])}
    obs.nivel_rubro = {r: round(nivel_x_valor[r] / rubros[r], 2) for r in rubros}
    obs.riesgo = round(sum(nivel_x_valor.values()) / invertido, 2)
    obs.cercano = perfil_cercano(obs.composicion)
    return obs
