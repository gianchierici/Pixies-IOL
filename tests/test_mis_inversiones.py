import json
import os

import pytest

from backend import mis_inversiones as M

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


def por_id(r):
    return {e["id"]: e for e in r["escenarios"]}


def test_solo_saldos():
    r = M.analizar([], 1_000_000, 500_000, SNAP)
    e = por_id(r)
    assert r["sin_inversiones"] and r["total"] == 1_500_000
    assert e["mep"]["monto"] == pytest.approx(50_000)           # 10% de los dólares
    assert e["inflacion"]["monto"] == pytest.approx(-10_000)    # 1% de los pesos quietos
    assert {t["ticker"] for t in r["tarjetas"]} == {"Pesos sin invertir", "Dólares sin invertir"}


def test_bono_en_dolares_riesgo_pais_mep_y_pago():
    b = next(x for x in SNAP["usd"] if x["ticker"] == "GD30D")
    r = M.analizar([{"ticker": "GD30", "valor": 1_000_000}], 0, 0, SNAP)
    e = por_id(r)
    assert e["riesgo_pais"]["monto"] == pytest.approx(-1_000_000 * b["dur"] * 0.01)
    assert e["mep"]["monto"] == pytest.approx(100_000)
    t = r["tarjetas"][0]
    assert t["viene"] and "09/01/2027" in t["viene"][0] and r["proximos"]


def test_accion_dia_y_peor_caida():
    a = next(x for x in SNAP["acciones"] if x["ticker"] == "GGAL")
    caida = -SNAP["historial"]["GGAL"]["peor_caida_periodo"]
    r = M.analizar([{"ticker": "GGAL", "valor": 200_000}, {"ticker": "IOLCAMA", "valor": 800_000}], 0, 0, SNAP)
    assert r["hoy"]["monto"] == pytest.approx(200_000 * a["var"])
    assert por_id(r)["acciones"]["monto"] == pytest.approx(-200_000 * caida)
    assert por_id(r)["inflacion"]["monto"] == pytest.approx(-8_000)
    assert r["tarjetas"][0]["ticker"] == "IOLCAMA" and r["tarjetas"][0]["peso"] == 80


def test_cer_y_cedear():
    r = M.analizar([{"ticker": "TZXD7", "valor": 500_000}, {"ticker": "SPY", "valor": 500_000}], 0, 0, SNAP)
    e = por_id(r)
    assert e["tasas_reales"]["monto"] < 0 and e["mep"]["monto"] == pytest.approx(50_000)
    assert "riesgo_pais" not in e
    assert all("No es recomendación" in r["aviso"] for _ in [0])
