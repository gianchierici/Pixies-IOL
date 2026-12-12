from backend import cartera, mercado
from backend.impacto import inicio
from backend.primer_paso import sin_deposito

SNAP = mercado.snapshot_fijo()


def _bal(ars=0.0, usd=0.0):
    return {"arg_ars": {"totals": {"t0": ars, "t1": 0}}, "arg_usd": {"totals": {"t0": usd}}, "eeuu_usd": None}


def test_cuenta_de_prueba_solo_saldo():
    # Forma real de get_portfolio en la cuenta de la hackatón (sin posiciones)
    p = {"exchange_rate": 1650.0, "total_valuation": 26_500_000, "balances": _bal(10_000_000, 10_000), "positions": []}
    r = cartera.desde_portfolio(p, SNAP)
    assert r["cartera"].total == 26_500_000
    assert r["cartera"].composicion == {"pesos": 37.7, "cer": 0.0, "usd": 62.3, "acciones": 0.0}
    assert r["sin_invertir"]["pct"] == 100.0
    assert not sin_deposito(r["cuenta"])
    assert inicio(SNAP, "conservador", r["cartera"])["secciones"]  # la lógica la acepta


def test_posiciones_se_clasifican_por_tipo():
    p = {"exchange_rate": 1000.0, "balances": _bal(0, 0),
         "positions": [{"asset": {"symbol": "GGAL"}, "valuation": 300.0},
                       {"asset": {"symbol": "AL30D"}, "valuation": 700.0}]}
    r = cartera.desde_portfolio(p, SNAP)
    assert r["cartera"].composicion["acciones"] == 30.0 and r["cartera"].composicion["usd"] == 70.0
    assert [d["ticker"] for d in r["detalle"]] == ["GGAL", "AL30D"]


def test_cuenta_vacia_es_sin_deposito():
    r = cartera.desde_portfolio({"balances": _bal(), "positions": []}, SNAP)
    assert sin_deposito(r["cuenta"]) and r["cartera"].total == 0


def test_sin_login_usa_ejemplo(monkeypatch):
    import backend.mcp_client as m
    monkeypatch.setattr(m, "llamar", lambda _: [PermissionError("sin login")])
    r = cartera.obtener(SNAP, "agresivo")
    assert r["fuente"] == "ejemplo" and r["cartera"].total == 4_000_000
