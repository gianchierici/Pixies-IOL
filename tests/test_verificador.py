import json
import os

import pytest

from backend import verificador as V

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))


# ---- los casos de la especificación (y la demo) ----

@pytest.mark.parametrize("texto,nivel,puntaje", [
    # 5% semanal = 1.164% anual vs 18,6% USD (+40), garantizado (+20), USDT (+15), solo hoy (+15)
    ("Ganá 5% semanal en USDT, garantizado. Solo hoy.", "rojo", 90),
    # 100% en 30 días = tasa (+40) y duplicar (+30)
    ("Duplicá tu plata en 30 días", "rojo", 70),
    # link a 1 letra del oficial (+45) y pide validar datos (+20)
    ("Soporte IOL: validá tus datos en invertir0nline.com", "rojo", 65),
    # 8% mensual USD (+40), garantizado (+20), alias (+15)
    ("8% mensual en dólares garantizado, transferí al alias capital.plus", "rojo", 75),
    # 3% mensual USD = 42,6% anual: 2,3 veces el máximo, no suma; garantizado (+20) y cupos limitados (+15)
    ("3% mensual en dólares garantizado, cupos limitados", "amarillo", 35),
    # LECAP 2,4% mensual = 32,9% anual: menos que CER + inflación
    ("LECAP al 2,4% mensual", "verde", 0),
    ("Plazo fijo al 25% anual", "verde", 0),
])
def test_casos(texto, nivel, puntaje):
    r = V.verificar(texto, SNAP)
    assert (r["nivel"], r["puntaje"]) == (nivel, puntaje), r["motivos"]


def test_nunca_dice_estafa():
    r = V.verificar("Ganá 5% semanal en USDT, garantizado. Solo hoy.", SNAP)
    texto = json.dumps(r, ensure_ascii=False).lower()
    assert "estafa" not in texto and "señales de alerta" in texto


def test_alternativa_real_en_la_moneda_del_mensaje():
    usd = V.verificar("8% mensual en dólares", SNAP)["alternativa"]["opciones"]
    assert usd and usd[0]["tipo"] == "usd"
    ars = V.verificar("10% mensual en pesos", SNAP)["alternativa"]["opciones"]
    assert [o["tipo"] for o in ars] == ["pesos", "cer"]


# ---- piezas ----

def test_anualizar():
    assert V.anualizar(0.05, 52) == pytest.approx(1.05 ** 52 - 1)
    assert V.tasas_prometidas("5% semanal")[0]["anual"] == pytest.approx(1.05 ** 52 - 1)


def test_numeros_argentinos():
    assert V.tasas_prometidas("8.000.000% mensual")[0]["valor"] == pytest.approx(80000)
    assert V.tasas_prometidas("2,4% mensual")[0]["valor"] == pytest.approx(0.024)


def test_levenshtein():
    assert V.levenshtein("invertir0nline.com", "invertironline.com") == 1
    assert V.levenshtein("abc", "abc") == 0 and V.levenshtein("", "abc") == 3


@pytest.mark.parametrize("link,imita", [
    ("invertir0nline.com", "invertironline.com"),
    ("https://www.iolinversion.com/login", "iolinversiones.com"),
    ("invertironline.com/productos", None),          # el oficial no alarma
    ("www.iolinversiones.com", None),
    ("google.com", None),                            # no se parece a ninguno
])
def test_imita_oficial(link, imita):
    assert V.imita_oficial(link) == imita


def test_link_defangueado():
    r = V.verificar("entrá a invertir0nline[.]com", SNAP)
    assert any("invertir0nline.com" in m for m in r["motivos"])


def test_maximo_real():
    usd, _ = V.maximo_real(SNAP, "USD")
    assert usd == max(b["tir"] for b in SNAP["usd"])
    ars, de_donde = V.maximo_real(SNAP, "ARS")
    c = max(b["tir_real"] for b in SNAP["cer"])
    assert ars == pytest.approx((1 + c) * (1 + SNAP["ipc"]["var"]) ** 12 - 1) and "CER" in de_donde


def test_cada_señal_suma_una_sola_vez():
    r = V.verificar("garantizado garantizado sin riesgo asegurado", SNAP)
    assert r["puntaje"] == 20


def test_puntaje_tope_100():
    r = V.verificar("Duplicá en 7 días 50% semanal en USDT garantizado solo hoy, validá tus datos en invertir0nline.com", SNAP)
    assert r["puntaje"] == 100 and r["nivel"] == "rojo"
