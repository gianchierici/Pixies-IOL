import json
import os

import pytest

from backend import impacto as I
from backend import opciones as O
from backend.perfiles import CARTERAS_EJEMPLO, Cartera

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


def _snap(**cambios):
    base = {
        "asof": "2026-12-12T14:37:00-03:00", "caucion": {"tna": 0.20, "min": 100000, "dias": 1},
        "ipc": {"mes": "2026-10", "var": 0.0217}, "mep": 1645.0,
        "usd": [{"ticker": "GD30D", "ley": "NY", "tir": 0.144, "dur": 1.43, "proximo_pago": "2027-01-09", "dias": 26},
                {"ticker": "GD35D", "ley": "NY", "tir": 0.133, "dur": 4.45, "proximo_pago": "2027-01-09", "dias": 26},
                {"ticker": "AO28D", "ley": "AR", "tir": 0.186, "dur": 1.49, "proximo_pago": "2026-12-30", "dias": 16}],
        "cer": [{"ticker": "X29E7", "tir_real": -0.006, "vto": "2027-01-29", "dur": 0.13},
                {"ticker": "TZXD7", "tir_real": 0.104, "vto": "2027-12-15", "dur": 0.91},
                {"ticker": "TX31", "tir_real": 0.134, "vto": "2031-11-30", "dur": 2.12}],
        "acciones": [{"ticker": "GGAL", "precio": 4954.5, "var": 0.0045}, {"ticker": "PAMP", "precio": 4426.9, "var": -0.0052}],
        "fuentes": {},
    }
    base.update(cambios)
    return base


# ---- cálculos ----

def test_calculos():
    assert O.caucion_mensual(0.20) == pytest.approx(0.016667, abs=1e-6)           # "~1,67% por mes"
    assert O.ganancia_caucion(1_000_000, 0.20, 30) == pytest.approx(16438.36, abs=0.01)
    assert O.rendimiento_cer_anual(0.05, 0.02) == pytest.approx(1.02 ** 12 * 1.05 - 1)
    usd, gan = O.ganancia_usd_anual(1_645_000, 1645, 0.144)
    assert usd == pytest.approx(1000) and gan == pytest.approx(144)


def test_formato():
    assert O.pesos(1234567) == "$1.234.567" and O.pct(0.0217, 2) == "2,17%" and O.fecha("2027-01-09") == "09/01/2027"


# ---- reglas de impacto ----

def test_caucion_pierde_contra_inflacion_es_roja():
    s = I.seccion_pesos(_snap(), CARTERAS_EJEMPLO["conservador"], "conservador")
    assert s["estado"] == "bad" and "le pierde a la inflación" in s["impacto"]
    # 70% de $1,5M = $1.050.000; pierde (2,17% - 1,667%) por mes ≈ $5.285
    assert "$5.285" in s["impacto"]
    assert s["opciones"] and s["opciones"][0]["tipo"] == "cer"                    # la opción para no perder: CER


def test_caucion_que_gana_es_verde():
    s = I.seccion_pesos(_snap(ipc={"mes": "x", "var": 0.01}), CARTERAS_EJEMPLO["moderado"], "moderado")
    assert s["estado"] == "ok" and s["opciones"][0]["tipo"] == "pesos"


def test_cer_con_tasa_real_positiva():
    s = I.seccion_cer(_snap(), CARTERAS_EJEMPLO["moderado"], "moderado")
    assert s["estado"] == "ok" and "TX31" in s["novedades"][0]
    assert "X29E7" in s["novedades"][1]                                           # los cortos pierden


def test_bonos_usd_con_cobro_proximo():
    s = I.seccion_usd(_snap(), CARTERAS_EJEMPLO["moderado"], "moderado")
    assert s["estado"] == "ok" and "30/12/2026" in s["novedades"][0]
    sin = I.seccion_usd(_snap(), Cartera(1_000_000, {"pesos": 100}), "moderado")
    assert sin["estado"] == "info"                                                # no tiene bonos: no "cobra"


def test_acciones_nunca_para_conservador():
    s = I.seccion_acciones(_snap(), Cartera(1_000_000, {"pesos": 80, "acciones": 20}), "conservador")
    assert s["estado"] == "bad" and not s["opciones"]
    s = I.seccion_acciones(_snap(), CARTERAS_EJEMPLO["conservador"], "conservador")
    assert s["estado"] == "info" and not s["opciones"]


def test_acciones_dia_tranquilo_y_movido():
    tranquilo = I.seccion_acciones(_snap(), CARTERAS_EJEMPLO["agresivo"], "agresivo")
    assert tranquilo["estado"] == "warn" and "Día tranquilo" in tranquilo["novedades"][0]
    movido = I.seccion_acciones(_snap(acciones=[{"ticker": "GGAL", "precio": 1, "var": -0.051}]),
                                CARTERAS_EJEMPLO["agresivo"], "agresivo")
    assert "GGAL se movió -5,10%" in movido["novedades"][0]


def test_orden_por_impacto():
    sec = I.secciones(_snap(), CARTERAS_EJEMPLO["conservador"], "conservador")
    assert sec[0]["tipo"] == "pesos" and sec[0]["estado"] == "bad"
    estados = [I.SEVERIDAD[s["estado"]] for s in sec]
    assert estados == sorted(estados)


def test_maximo_tres_novedades():
    for p, c in CARTERAS_EJEMPLO.items():
        for s in I.secciones(SNAP, c, p):
            assert len(s["novedades"]) <= 3


# ---- opciones por perfil ----

def test_conservador_solo_ley_ny_y_cortos():
    for t in O.opciones_para("usd", "conservador", SNAP, 1_000_000, n=10):
        b = next(b for b in SNAP["usd"] if b["ticker"] == t["nombre"])
        assert b["ley"] == "NY" and b["dur"] <= O.DURACION_MAX["conservador"]


def test_explorar_riesgoso_trae_aviso_y_opciones_nuevas():
    e = O.explorar("conservador", SNAP, riesgoso=True)
    assert e["aviso"] and "moderado" in e["aviso"]
    assert {t["nombre"] for t in e["riesgosas"]}.isdisjoint({t["nombre"] for t in e["opciones"]})
    assert O.explorar("conservador", SNAP)["riesgosas"] == []


def test_tarjetas_tienen_formato_fijo():
    for p in ("conservador", "moderado", "agresivo"):
        for t in O.explorar(p, SNAP, riesgoso=True)["opciones"]:
            assert set(t) == {"nombre", "tipo", "que_es", "cuanto", "riesgo", "cuando", "fuente"}
            assert all(t[k] for k in t)


# ---- inicio (contrato) ----

def test_inicio_con_datos_reales():
    r = I.inicio(SNAP, "conservador", CARTERAS_EJEMPLO["conservador"])
    assert set(r) >= {"perfil", "total", "cartera", "alineacion", "frase", "conclusion", "secciones"}
    assert r["alineacion"] == 80.0
    assert r["frase"] == "Tus pesos en caución le pierden a la inflación."              # historia de la demo
    assert "No es recomendación" in r["aviso"]


def test_el_perfil_cambia_todo():
    a = I.inicio(SNAP, "conservador", CARTERAS_EJEMPLO["moderado"])
    b = I.inicio(SNAP, "agresivo", CARTERAS_EJEMPLO["moderado"])
    assert a["alineacion"] != b["alineacion"]
    acc = lambda r: next(s for s in r["secciones"] if s["tipo"] == "acciones")
    assert acc(a)["estado"] == "bad" and acc(b)["estado"] == "warn"


def test_cer_que_vence_antes_del_año_no_promete_un_año():
    t = O.tarjeta_cer({"ticker": "TZXM7", "tir_real": 0.045, "vto": "2027-03-31", "dur": 0.28}, _snap(), 1_000_000)
    assert "al vencimiento (en 109 días)" in t["cuanto"]
    esperado = 1_000_000 * (1 + O.rendimiento_cer(0.045, 0.0217, 109))
    assert O.pesos(esperado) in t["cuanto"]
    assert O.rendimiento_cer(0.05, 0.02, 365) == pytest.approx(O.rendimiento_cer_anual(0.05, 0.02), rel=1e-3)
