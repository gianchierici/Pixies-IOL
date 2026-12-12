import json
import os
from datetime import datetime, timedelta

import pytest

from backend import ejecucion as E
from backend import iol_mcp

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


class Falso:
    def __init__(self, respuesta):
        self.respuesta, self.llamadas = respuesta, []

    def validar(self, herramienta, args):
        assert herramienta in iol_mcp.VALIDACIONES and not herramienta.startswith("place")
        self.llamadas.append((herramienta, args))
        return self.respuesta


def test_tres_carteras_con_un_tercio_y_sin_cambiar_moneda():
    reg = E.armar(9_000_000, 9_000, SNAP)
    assert set(reg["carteras"]) == {"conservador", "moderado", "agresivo"}
    for p, c in reg["carteras"].items():
        ars = sum(o["monto"] for o in c["ordenes"] if o["moneda"] == "ARS")
        usd = sum(o["monto"] for o in c["ordenes"] if o["moneda"] == "USD")
        assert ars == pytest.approx(3_000_000) and usd == pytest.approx(3_000)
    assert not any(o["tipo"] == "acciones" for o in reg["carteras"]["conservador"]["ordenes"])
    caucion = next(o for o in reg["carteras"]["conservador"]["ordenes"] if o["tipo"] == "pesos")
    assert caucion["herramienta"] == "validate_caucion" and caucion["monto"] == pytest.approx(2_000_000)   # 50/75


def test_link_de_confirmacion_y_nunca_ejecuta():
    reg = E.armar(9_000_000, 9_000, SNAP)
    f = Falso({"confirmation_url": "https://iol/confirmar/1", "expires_at": "2099-01-01T00:00:00"})
    hechas = E.validar(reg, f, "moderado")
    assert hechas and all(h["estado"] == "a_confirmar" for h in hechas)
    assert {a.get("side") for _, a in f.llamadas if "side" in a} == {"buy"}
    assert E.validar(reg, f, "moderado") == []                          # no repite las que ya tienen link vigente


def test_modo_automatico_no_envia():
    reg = E.armar(9_000_000, 0, SNAP)
    E.validar(reg, Falso({"validation_id": "abc"}), "conservador")
    assert all(o["estado"] == "modo_automatico" for o in reg["carteras"]["conservador"]["ordenes"])


def test_rechazo_de_iol():
    assert E.interpretar({"valid": False, "messages": [{"message": "Mercado cerrado"}]}) == {
        "estado": "invalida", "mensaje": "Mercado cerrado"}
    assert E.interpretar({"error": True, "mensaje": "x"})["estado"] == "error"


def test_resultados_con_precios_nuevos():
    reg = E.armar(9_000_000, 9_000, SNAP)
    cons = reg["carteras"]["conservador"]["ordenes"]
    for o in cons:
        assert E.marcar_confirmada(reg, o["id"], SNAP)
    hace = (datetime.now() - timedelta(days=1)).isoformat()
    for o in cons:
        o["confirmada"] = hace
    snap2 = json.loads(json.dumps(SNAP))
    for b in snap2["usd"]:
        b["precio"] *= 1.02                                              # los bonos en dólares suben 2%
    r = E.resultados(reg, snap2)["carteras"]["conservador"]
    usd_ars = 3_000 * SNAP["mep"]
    caucion = next(o for o in cons if o["tipo"] == "pesos")
    esperado = usd_ars * 0.02 + caucion["monto"] * SNAP["caucion"]["tna"] / 365
    assert r["ganancia"] == pytest.approx(esperado, rel=0.01)
    assert r["ordenes_confirmadas"] == len(cons) and r["quieta_real"] < 0 and r["horas"] == pytest.approx(24, abs=0.1)
    assert E.resultados(reg, snap2)["carteras"]["agresivo"]["ganancia"] == 0
