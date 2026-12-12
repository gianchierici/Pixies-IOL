import json
import os

import pytest

from backend import primer_paso as P
from backend import swipe as S
from backend.impacto import inicio
from backend.opciones import explorar
from backend.perfiles import TIPOS, Cartera, PerfilGranular, alineacion

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))
CARTAS = S.tarjetas(SNAP)
TODO_SI = {c["id"]: "si" for c in CARTAS}
TODO_NO = {c["id"]: "no" for c in CARTAS}
# conservadora en pesos y CER, arriesgada en acciones, no entiende los bonos en dólares
MIXTA = {"PRCPPEB": "si", "TZXD7": "si", "TZX28": "no", "GD30D": "no_entiendo", "GD35D": "no_entiendo",
         "GGAL": "si", "YPFD": "no"}


# ---- tarjetas ----

def test_tarjetas_con_datos_reales():
    assert {c["tipo"] for c in CARTAS} == set(TIPOS)
    for c in CARTAS:
        assert c["titulo"] and c["rinde"] and c["peor_caida"] and c["explicacion"] and c["fuente"]
        assert 0 <= c["caida"] < 1


def test_mas_movida_cae_mas():
    caida = {c["id"]: c["caida"] for c in CARTAS}
    assert caida["PRCPPEB"] == 0 < caida["TZXD7"] < caida["GD30D"] < caida["GGAL"]
    assert caida["GD30D"] < caida["GD35D"]


def test_tarjeta_sin_historial_se_saltea():
    snap = {**SNAP, "historial": {k: v for k, v in SNAP["historial"].items() if k != "GGAL"}}
    assert "GGAL" not in {c["id"] for c in S.tarjetas(snap)}


def test_ejemplo_en_pesos():
    gd30 = next(c for c in CARTAS if c["id"] == "GD30D")
    assert "$84.362" in gd30["ejemplo"]               # 100.000 × (1 − 15,6%)


# ---- perfil granular ----

def test_perfil_mixto_es_granular():
    p = S.perfil_desde_respuestas(MIXTA, CARTAS)
    assert p.no_entiende == ["usd"] and p.objetivo["usd"] == 0
    assert p.objetivo["acciones"] > 0                  # arriesgada en acciones...
    assert p.caida_max["cer"] < 0.02                   # ...pero en CER solo acepta poca caída
    assert sum(p.objetivo.values()) == pytest.approx(100)
    assert p.aceptados == ["PRCPPEB", "TZXD7", "GGAL"]


def test_todo_no_queda_en_pesos():
    p = S.perfil_desde_respuestas(TODO_NO, CARTAS)
    assert p.objetivo == {"pesos": 100.0, "cer": 0.0, "usd": 0.0, "acciones": 0.0} and p.cercano == "conservador"


def test_todo_si_reparte_parejo():
    # aceptar todas las tarjetas no es lo mismo que querer 40% en acciones: queda 25% en cada tipo
    p = S.perfil_desde_respuestas(TODO_SI, CARTAS)
    assert set(p.objetivo.values()) == {25.0} and p.cercano == "moderado"


def test_respuesta_invalida():
    with pytest.raises(ValueError):
        S.perfil_desde_respuestas({"GGAL": "tal vez"}, CARTAS)


def test_resumen_explica_lo_que_no_entiende():
    r = S.resumen(S.perfil_desde_respuestas(MIXTA, CARTAS))
    assert any("no lo entendés" in l for l in r["lineas"]) and "No reemplaza el test" in r["aclaracion"]


def test_el_perfil_granular_funciona_en_toda_la_app():
    p = S.perfil_desde_respuestas(MIXTA, CARTAS)
    assert alineacion(p.objetivo, p) == 100.0
    r = inicio(SNAP, p, Cartera(500_000, {"pesos": 100}))
    assert r["perfil"] == "a medida"
    assert not [o for o in explorar(p, SNAP)["opciones"] if o["tipo"] == "usd"]     # no entiende dólares


# ---- primer depósito ----

def test_detecta_cliente_sin_deposito():
    assert P.sin_deposito({"saldo_ars": 0, "saldo_usd": 0, "posiciones": 0})
    assert not P.sin_deposito({"saldo_ars": 10_000_000, "saldo_usd": 10_000, "posiciones": 0})
    assert not P.sin_deposito({"saldo_ars": 0, "saldo_usd": 0, "posiciones": 2})


def test_costo_de_esperar():
    c = P.costo_de_esperar(500_000, SNAP)
    assert c["perdida_mensual"] == pytest.approx(500_000 * SNAP["ipc"]["var"]) and "$10.850" in c["texto"]


def test_primer_paso_usa_lo_que_eligio():
    pp = P.primer_paso(S.perfil_desde_respuestas(MIXTA, CARTAS), SNAP)
    assert pp["paso"]["ticker"] == "TZXD7"              # el CER que eligió, no uno que rechazó
    assert pp["paso"]["le_gana_a_la_inflacion"] and "$10.000" in pp["paso"]["texto"]
    assert pp["cta"]["texto"] == "Depositar en IOL"


def test_primer_paso_fondo_de_dinero_si_solo_quiere_pesos():
    pp = P.primer_paso(S.perfil_desde_respuestas({"PRCPPEB": "si"}, CARTAS), SNAP)
    assert pp["paso"]["ticker"] == "PRCPPEB" and not pp["paso"]["le_gana_a_la_inflacion"]
    assert "pierde menos" in pp["paso"]["texto"]       # honesto: el fondo hoy no le gana a la inflación


def test_primer_paso_si_no_acepto_nada():
    pp = P.primer_paso(S.perfil_desde_respuestas(TODO_NO, CARTAS), SNAP)
    assert pp["paso"]["tipo"] == "pesos"


def test_caucion_solo_si_alcanza_el_minimo():
    p = S.perfil_desde_respuestas(MIXTA, CARTAS)
    assert "si_depositas_todo" in P.primer_paso(p, SNAP, ahorro=500_000)
    assert "si_depositas_todo" not in P.primer_paso(p, SNAP, ahorro=50_000)    # mínimo real $100.000
