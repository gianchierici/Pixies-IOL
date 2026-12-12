import json
import os

import pytest

from backend import primer_paso as P
from backend import recomendadas_iol as R
from backend import swipe as S
from backend.impacto import inicio
from backend.opciones import explorar
from backend.perfiles import TIPOS, Cartera, alineacion

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


def jugar(decidir):
    """Simula a una persona respondiendo el swipe hasta que termina."""
    r = {}
    while (c := S.siguiente(SNAP, r)):
        r[c["id"]] = decidir(c)
    return r


def mixta(c):
    """Conservadora en pesos y dólares, arriesgada en CEDEARs, no entiende ON ni CER."""
    if c["mercado"] in ("on", "cer"):
        return "no_entiendo"
    if c["mercado"] == "cedears":
        return "si"
    return "si" if c["caida"] < 0.04 else "no"


MIXTA = jugar(mixta)


# ---- tarjetas reales ----

def test_tarjetas_con_datos_reales_en_todos_los_mercados():
    cartas = S.tarjetas(SNAP)
    assert {c["mercado"] for c in cartas} == set(S.MERCADOS)
    assert {c["tipo"] for c in cartas} == set(TIPOS)
    for c in cartas:
        assert c["titulo"] and c["rinde"] and c["peor_caida"] and c["explicacion"] and c["fuente"]


@pytest.mark.parametrize("mercado", list(S.MERCADOS))
def test_cada_escalera_va_de_tranquilo_a_movido(mercado):
    caidas = [c["caida"] for c in S.escalera(mercado, SNAP)]
    assert caidas == sorted(caidas)


def test_tarjeta_sin_historial_se_saltea():
    snap = {**SNAP, "historial": {k: v for k, v in SNAP["historial"].items() if k != "NVDA"}}
    assert "NVDA" not in {c["id"] for c in S.tarjetas(snap)}


def test_ejemplo_en_pesos():
    gd30 = next(c for c in S.tarjetas(SNAP) if c["id"] == "GD30D")
    assert "$84.362" in gd30["ejemplo"]                      # 100.000 × (1 − 15,6%)


# ---- moverse por la escalera ----

def test_arranca_por_el_medio_y_sube_si_acepta():
    assert S.siguiente(SNAP, {})["id"] == "IOLCAMA"
    r = {"IOLCAMA": "si", "T30A7": "si", "TZXD7": "si", "TZX28": "si"}
    assert S.siguiente(SNAP, r)["id"] == "AO27D"           # dólares: escalera de 4, arranca en la 2.ª
    r["AO27D"] = "si"
    assert S.siguiente(SNAP, r)["id"] == "GD30D"           # aceptó → uno más movido


def test_baja_si_rechaza_y_no_repite():
    r = {"IOLCAMA": "si", "T30A7": "si", "TZXD7": "si", "TZX28": "si", "AO27D": "no"}
    assert S.siguiente(SNAP, r)["id"] == "IOLDOLD"         # rechazó → uno más tranquilo
    r["IOLDOLD"] = "si"
    assert S.siguiente(SNAP, r)["mercado"] == "on"         # no vuelve a mostrar AO27D


def test_no_entiendo_pasa_al_siguiente_mercado():
    assert S.siguiente(SNAP, {"IOLCAMA": "no_entiendo"})["mercado"] == "cer"


def test_el_swipe_termina_y_es_corto():
    for decidir in (lambda c: "si", lambda c: "no", lambda c: "no_entiendo", mixta):
        assert len(jugar(decidir)) <= len(S.tarjetas(SNAP))
    assert len(jugar(lambda c: "no_entiendo")) == len(S.MERCADOS)       # una por mercado


# ---- perfil granular ----

def test_perfil_mixto_es_granular():
    p = S.perfil_desde_respuestas(MIXTA, SNAP)
    pm = p.por_mercado
    assert pm["cedears"]["estado"] == "acepta" and pm["cedears"]["caida_max"] > 0.10
    assert pm["dolares"]["estado"] == "acepta" and pm["dolares"]["caida_max"] < 0.04
    assert pm["on"]["estado"] == "no_entiende" and pm["acciones_ar"]["estado"] == "rechaza"
    assert p.no_entiende == ["cer"] and sum(p.objetivo.values()) == pytest.approx(100)


def test_todo_no_queda_en_pesos():
    p = S.perfil_desde_respuestas(jugar(lambda c: "no"), SNAP)
    assert p.objetivo == {"pesos": 100.0, "cer": 0.0, "usd": 0.0, "acciones": 0.0} and p.cercano == "conservador"


def test_todo_si_reparte_parejo():
    p = S.perfil_desde_respuestas(jugar(lambda c: "si"), SNAP)
    assert set(p.objetivo.values()) == {25.0}


def test_respuesta_invalida():
    with pytest.raises(ValueError):
        S.perfil_desde_respuestas({"GGAL": "tal vez"}, SNAP)


def test_el_perfil_granular_funciona_en_toda_la_app():
    p = S.perfil_desde_respuestas(MIXTA, SNAP)
    assert alineacion(p.objetivo, p) == 100.0
    assert inicio(SNAP, p, Cartera(500_000, {"pesos": 100}))["perfil"] == "a medida"
    assert not [o for o in explorar(p, SNAP)["opciones"] if o["tipo"] == "cer"]       # no entiende CER


# ---- sugerencias oficiales de IOL ----

def test_no_entiende_un_mercado_muestra_lo_que_sugiere_iol_ahi():
    r = S.resumen(S.perfil_desde_respuestas(MIXTA, SNAP), SNAP)
    assert {i["ticker"] for i in r["sugeridas_iol"]["Bonos de empresas (ON)"]} == {"TTCAO", "VSCRO", "YMCXO"}
    assert "cartera_iol" not in r


def test_no_entiende_nada_muestra_la_cartera_oficial():
    r = S.resumen(S.perfil_desde_respuestas(jugar(lambda c: "no_entiendo"), SNAP), SNAP)
    c = r["cartera_iol"]
    assert sum(i["peso"] for i in c["items"]) == 100
    assert "IOL Research" in c["fuente"] and c["url"].startswith("https://www.invertironline.com/")
    assert all("peor_caida" in i for i in c["items"])                 # todos con datos reales del MCP


def test_cartera_oficial_reparte_el_monto():
    c = R.cartera_sugerida(SNAP, monto=100_000)
    assert sum(i["monto"] for i in c["items"]) == pytest.approx(100_000)


# ---- primer depósito ----

def test_detecta_cliente_sin_deposito():
    assert P.sin_deposito({"saldo_ars": 0, "saldo_usd": 0, "posiciones": 0})
    assert not P.sin_deposito({"saldo_ars": 10_000_000, "saldo_usd": 10_000, "posiciones": 0})
    assert not P.sin_deposito({"saldo_ars": 0, "saldo_usd": 0, "posiciones": 2})


def test_costo_de_esperar():
    c = P.costo_de_esperar(500_000, SNAP)
    assert c["perdida_mensual"] == pytest.approx(500_000 * SNAP["ipc"]["var"]) and "$10.850" in c["texto"]


def test_primer_paso_usa_lo_que_eligio():
    p = S.perfil_desde_respuestas({"IOLCAMA": "si", "TZXD7": "si", "TZX28": "no"}, SNAP)
    pp = P.primer_paso(p, SNAP)
    assert pp["paso"]["ticker"] == "TZXD7" and pp["paso"]["le_gana_a_la_inflacion"]
    assert "$10.000" in pp["paso"]["texto"] and pp["cta"]["texto"] == "Depositar en IOL"


def test_primer_paso_fondo_si_solo_quiere_pesos():
    pp = P.primer_paso(S.perfil_desde_respuestas({"IOLCAMA": "si"}, SNAP), SNAP)
    assert pp["paso"]["ticker"] == "IOLCAMA"
    assert pp["paso"]["le_gana_a_la_inflacion"] is False and "pierde menos" in pp["paso"]["texto"]


def test_caucion_solo_si_alcanza_el_minimo():
    p = S.perfil_desde_respuestas(MIXTA, SNAP)
    assert "si_depositas_todo" in P.primer_paso(p, SNAP, ahorro=500_000)
    assert "si_depositas_todo" not in P.primer_paso(p, SNAP, ahorro=50_000)     # mínimo real $100.000
