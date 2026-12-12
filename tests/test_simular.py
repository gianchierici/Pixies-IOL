from backend import simular

# Respuesta real del MCP (12/12/2026 16:02), recortada
TZX28 = {"ticker": "TZX28", "payment_currency": "ARS", "settlement_date": "2026-12-14T00:00:00-03:00",
         "maturity_date": "2028-06-30T00:00:00", "amount_invested": 99999.658, "amount_invested_ars": 99999.658,
         "nominals": 27148.0, "tir": 0.1185759726312281, "total_to_collect": 118904.06188394516,
         "gain": 18904.403883945153, "gain_pct": 0.18904468537227548,
         "cash_flows": [{"date": "2028-06-30T00:00:00", "cash_flow": 118904.06188394516}]}


def test_simulacion_en_criollo():
    r = simular.resumir_simulacion(TZX28)
    assert r["cobras_total"] == 118904.06 and r["vence"] == "2028-06-30"
    assert r["cuanto"] == "Con $100.000 cobrás $118.904 en total: ganás $18.904 (18,9%) si lo tenés hasta el final."
    assert r["cuando"] == "Cobrás todo junto el 30/06/2028."


def test_simulacion_bono_usd_con_varios_pagos():
    sim = {**TZX28, "payment_currency": "USD", "cash_flows": [{"date": "2027-01-09", "cash_flow": 5},
                                                             {"date": "2030-07-09", "cash_flow": 105}]}
    r = simular.resumir_simulacion(sim)
    assert r["cuanto"].startswith("Con US$")
    assert r["cuando"] == "Cobrás en 2 pagos: el primero el 09/01/2027 y el último el 09/07/2030."



def test_texto_usa_el_monto_pedido_si_la_diferencia_es_chica():
    assert simular.resumir_simulacion(TZX28, pedido=100_000)["cuanto"].startswith("Con $100.000 cobrás $118.904")
    assert simular.resumir_simulacion(TZX28, pedido=150_000)["cuanto"].startswith("Con $100.000")  # no miente


def test_endpoint_simular(monkeypatch):
    from fastapi.testclient import TestClient
    from backend import api, iol_mcp
    respuestas = {"simulate_fixed_income_by_amount": TZX28}
    pedidos = []
    monkeypatch.setattr(iol_mcp, "llamar", lambda h, a=None: pedidos.append((h, a)) or respuestas[h])
    c = TestClient(api.app)
    r = c.get("/api/simular", params={"ticker": "tzx28", "monto": 100000}).json()
    assert r["cuanto"].startswith("Con $100.000 cobrás $118.904") and r["aviso"]
    assert pedidos[0] == ("simulate_fixed_income_by_amount", {"ticker": "TZX28", "amount": 100000.0, "currency": "ARS"})
    assert c.get("/api/simular", params={"ticker": "X", "monto": -1}).status_code == 422


def test_simular_permitida_y_las_de_operar_no():
    from backend import iol_mcp
    assert "simulate_fixed_income_by_amount" in iol_mcp.PERMITIDAS
    assert not {"place_order", "validate_order", "update_access_mode", "accept_ddjj"} & iol_mcp.PERMITIDAS
