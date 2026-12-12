import json
import os

import pytest

from backend import plan as P
from backend.perfiles import OBJETIVOS

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


@pytest.mark.parametrize("perfil", ["conservador", "moderado", "agresivo"])
def test_plan_usa_todo_el_saldo_con_los_pesos_del_perfil(perfil):
    p = P.armar(perfil, 10_000_000, 10_000, SNAP)
    total = 10_000_000 + 10_000 * SNAP["mep"]
    assert p["total"] == pytest.approx(total)
    assert sum(l["monto"] for l in p["lineas"]) == pytest.approx(total)
    por_tipo = {}
    for l in p["lineas"]:
        por_tipo[l["tipo"]] = por_tipo.get(l["tipo"], 0) + l["monto"]
    for tipo, v in por_tipo.items():
        assert v / total * 100 == pytest.approx(p["objetivo"][tipo])
    if perfil == "conservador":
        assert "acciones" not in por_tipo
        assert all(next(b for b in SNAP["usd"] if b["ticker"] == l["ticker"])["ley"] == "NY"
                   for l in p["lineas"] if l["tipo"] == "usd")


def test_cambio_de_dolares():
    p = P.armar("conservador", 10_000_000, 10_000, SNAP)          # 25% en dólares < US$10.000: vende
    assert p["cambio"]["usd"] < 0 and "Vendés" in p["cambio"]["texto"]
    p = P.armar("agresivo", 10_000_000, 0, SNAP)                  # sin dólares: compra
    assert p["cambio"]["usd"] > 0 and "Comprás" in p["cambio"]["texto"]


def test_proyeccion_y_comparaciones():
    p = P.armar("moderado", 10_000_000, 10_000, SNAP)
    proy = P.proyectar(p, SNAP)
    h12 = next(h for h in proy["horizontes"] if h["meses"] == 12)
    caucion = next(l for l in p["lineas"] if l["tipo"] == "pesos")
    assert next(x for x in h12["por_linea"] if x["ticker"] == caucion["ticker"])["ganancia"] == pytest.approx(
        caucion["monto"] * SNAP["caucion"]["tna"] * 360 / 365)
    assert h12["si_sale_mal"]["ganancia"] < h12["base"]["ganancia"]
    assert h12["quieta"]["real"] < 0 and h12["vs_quieta"] > 0
    assert [h["meses"] for h in proy["horizontes"]] == [1, 3, 6, 12]
    w = P.para_web(p, proy)
    assert "No es recomendación" in w["aviso"] and w["resumen"].startswith("Con tus $10.000.000")
