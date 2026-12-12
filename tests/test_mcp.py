"""Cliente MCP, snapshot en vivo y cuenta, sin salir a la red (respuestas con el formato real del MCP de IOL)."""
from datetime import datetime

import pytest

from backend import cuenta, iol_mcp, mercado


@pytest.mark.parametrize("herramienta", ["place_order", "cancel_order", "update_access_mode",
                                         "validate_order", "subscribe_fci", "redeem_fci"])
def test_solo_lectura(herramienta):
    with pytest.raises(iol_mcp.HerramientaNoPermitida):
        iol_mcp.Cliente().llamar(herramienta, {})


def test_sin_token_pide_conectar(tmp_path, monkeypatch):
    monkeypatch.setattr(iol_mcp, "CARPETA", str(tmp_path))
    assert not iol_mcp.conectado()
    with pytest.raises(iol_mcp.SinConexion):
        iol_mcp.Cliente().llamar("get_balance")


def test_cache_no_repite_llamadas(monkeypatch):
    c = iol_mcp.Cliente()
    salidas = []
    monkeypatch.setattr(c, "_iniciar", lambda: setattr(c, "_sesion", "s"))
    monkeypatch.setattr(c, "_rpc", lambda m, p: salidas.append(p) or {"content": [{"type": "text", "text": '{"a": 1}'}]})
    assert c.llamar("get_caucion_rates", {"currency": "ARS"}) == {"a": 1}
    assert c.llamar("get_caucion_rates", {"currency": "ARS"}) == {"a": 1}
    assert len(salidas) == 1 and c.llamadas == 1


def barras(precios, desde=1):
    return {"bars": [{"date": f"2026-11-{d:02d}", "close": p} for d, p in enumerate(precios, start=desde)]}


class Falso:
    """Responde como el MCP de IOL (formatos copiados de respuestas reales del 12/12/2026)."""
    llamadas = 0

    def llamar(self, h, a=None):
        a = a or {}
        if h == "get_yield_curve":
            if a["curve_id"] == "ars-cer-soberana":
                return {"as_of": "2026-12-12T15:00:00-03:00", "points": [
                    {"ticker": "TZXD7", "tir": 0.103, "modified_duration": 0.9, "dirty_price": 120.0,
                     "maturity_date": "2027-12-15T00:00:00", "state": "fitted"}]}
            ley = "AL30D" if a["curve_id"] == "usd-ley-argentina" else "GD30D"
            return {"as_of": "2026-12-12T15:01:00-03:00", "points": [
                {"ticker": ley, "tir": 0.15, "modified_duration": 1.4, "dirty_price": 52.0, "state": "fitted",
                 "next_payment_date": "2027-01-09T00:00:00", "days_to_next_payment": 28, "next_payment": 8.2,
                 "mep": 1650.0},
                {"ticker": "XX", "tir": 9, "modified_duration": 1, "state": "excluded"}]}
        if h == "get_caucion_rates":
            return {"result": [{"days": 3, "rate": 20, "min_amount": 100000},
                               {"days": 1, "rate": 20.1, "min_amount": 100000}]}
        if h == "get_price_history":
            return barras([100, 90, 95, 99] if a["symbol"] != "IOLDOLD" else [1, 1.001, 1.002])
        if h == "get_asset_info":
            return {"description": f"Desc {a['symbol']}", "currency": "USD" if a["symbol"] == "IOLDOLD" else "ARS"}
        if h == "get_asset_quote":
            return {"trade": {"lot_price": {"currency": "ARS", "value": 4948.63}, "variation": 0.327}}
        if h == "get_portfolio":
            return {"total_valuation": 1_000_000, "exchange_rate": 1000,
                    "balances": {"arg_ars": {"totals": {"t0": 400_000}}, "arg_usd": {"totals": {"t0": 200}}},
                    "positions": [
                {"symbol": "GGAL", "valuation": 400_000, "type": "ACCIONES"}]}
        if h == "get_access_mode":
            return {"mode": "read_only"}
        raise AssertionError(h)

    def varias(self, pedidos):
        return [self.llamar(h, a) for h, a in pedidos]


def test_snapshot_en_vivo_con_formato_del_mcp():
    s = mercado._del_mcp(Falso(), datetime(2026, 12, 12, 15, 30))
    assert s["caucion"] == {"tna": 0.201, "min": 100000, "dias": 1}           # el plazo más corto, en decimal
    assert {b["ticker"] for b in s["usd"]} == {"GD30D", "AL30D"}               # sin los puntos excluidos
    assert s["mep"] == 1650.0 and s["cer"][0]["vto"] == "2027-12-15"
    assert s["acciones"][0] == {"ticker": "GGAL", "precio": 4948.63, "var": 0.00327}
    h = s["historial"]["GGAL"]
    assert h["peor_caida_periodo"] == -0.1 and h["peor_dia"] == -0.1 and h["rend_periodo"] == -0.01
    fondos = {f["ticker"]: f for f in s["fci"]}
    assert fondos["IOLDOLD"]["moneda"] == "USD" and fondos["IOLCAMA"]["moneda"] == "ARS"
    assert s["descripciones"]["NVDA"] == "Desc NVDA"
    assert all(v.startswith("MCP") for v in s["fuentes"].values())


def test_historial_ignora_el_dia_en_curso():
    h = mercado.historial([{"date": "2026-12-10", "close": 10}, {"date": "2026-12-11", "close": 11},
                           {"date": "2026-12-09", "close": 10}, {"date": "2026-12-12", "close": 1}], "2026-12-12")
    assert h["hasta"] == "2026-12-11" and h["peor_caida_periodo"] == 0


def test_cuenta_real(monkeypatch):
    monkeypatch.setattr(iol_mcp, "cliente", lambda: Falso())
    import json, os
    snap = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json")))
    r = cuenta.resumen(snap)
    assert r["solo_lectura"] and r["saldo"] == 600_000 and r["invertido"] == 400_000
    assert r["composicion"] == {"pesos": 40.0, "cer": 0.0, "usd": 20.0, "acciones": 40.0}   # US$200 × 1000
    assert r["saldo_usd"] == 200
    assert r["posiciones"][0]["rubro"] == "Bancos argentinos"
