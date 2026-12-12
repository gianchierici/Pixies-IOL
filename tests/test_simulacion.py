from datetime import date, timedelta

import pytest

from backend import simulacion as S


def test_splits():
    s = [("2026-08-01", 83000.0), ("2026-08-02", 83500.0), ("2026-08-03", 8105.0), ("2026-08-04", 8200.0)]
    aj, fechas = S.ajustar_splits(s)
    assert fechas == ["2026-08-03"]
    assert aj[0][1] == pytest.approx(8300) and aj[3][1] == 8200
    sin, f2 = S.ajustar_splits([("a", 100.0), ("b", 87.0), ("c", 90.0)])     # caída por cupón: no es split
    assert f2 == [] and sin[1][1] == 87.0


def test_flujos_reconstruye_pagos_pasados_y_respeta_emision():
    cf = [{"date": "2027-01-09T00:00:00", "cash_flow": 8.24}, {"date": "2027-07-09T00:00:00", "cash_flow": 8.21}]
    assert S.flujos(cf, "2026-06-12") == [("2026-07-09", 8.24), ("2027-01-09", 8.24), ("2027-07-09", 8.21)]
    assert S.flujos(cf, "2026-06-12", emision="2026-08-01") == [("2027-01-09", 8.24), ("2027-07-09", 8.21)]
    mensual = [{"date": "2026-12-30T00:00:00", "cash_flow": 0.5}, {"date": "2027-01-29T00:00:00", "cash_flow": 0.48}]
    assert len([f for f in S.flujos(mensual, "2026-09-15") if f[0] < "2026-12-30"]) == 3      # oct, nov y dic


def test_tir_y_duracion():
    # bono a 1 año que paga 110 y cuesta 100 → TIR 10%
    r = S.tir(100, [("2027-12-12", 110.0)], "2026-12-12")
    assert r == pytest.approx(0.10, abs=1e-4)
    assert S.duracion_mod(r, [("2027-12-12", 110.0)], "2026-12-12") == pytest.approx(1 / 1.1, rel=1e-3)
    assert S.tir(100, [], "2026-12-12") is None


def test_inflacion_interpolada_y_extendida():
    ipc = [("2026-08-01", 100.0), ("2026-09-01", 102.0), ("2026-10-01", 104.04)]
    assert S.inflacion(ipc, "2026-08-01", "2026-10-01") == pytest.approx(0.0404, rel=1e-6)
    assert S.inflacion(ipc, "2026-10-01", "2026-11-01") == pytest.approx(0.02, rel=1e-6)   # extendida con 2%


def lineal(desde, dias, p0, p1):
    d0 = date.fromisoformat(desde)
    return [((d0 + timedelta(days=i)).isoformat(), p0 + (p1 - p0) * i / (dias - 1)) for i in range(dias)]


def datos_sinteticos():
    """6 meses: fondo +12%, CER +10%, bono NY corto que paga 10 en el medio, bono AR largo, acciones -20%,
    MEP sube 10%."""
    d, n = "2026-06-01", 183
    series = {
        "IOLCAMA": lineal(d, n, 100, 112), "AL30": lineal(d, n, 66000, 72600), "AL30D": lineal(d, n, 50, 50),
        "TZX27": lineal(d, n, 100, 110), "TZXM9": lineal(d, n, 100, 108),
        "GD29D": [(f, p if f < "2026-07-09" else p - 10) for f, p in lineal(d, n, 66, 67)],
        "AL41D": lineal(d, n, 70, 60), "GGAL": lineal(d, n, 100, 80), "YPFD": lineal(d, n, 100, 80),
    }
    usd = [{"ticker": "GD29D", "ley": "NY", "emision": "2020-09-04",
            "cashflow": [{"date": "2027-01-09T00:00:00", "cash_flow": 10.0}, {"date": "2027-07-09T00:00:00", "cash_flow": 10.0},
                         {"date": "2028-01-09T00:00:00", "cash_flow": 10.0}, {"date": "2028-07-09T00:00:00", "cash_flow": 10.0},
                         {"date": "2029-01-09T00:00:00", "cash_flow": 10.0}, {"date": "2029-07-09T00:00:00", "cash_flow": 30.0}]},
           {"ticker": "AL41D", "ley": "AR", "emision": "2020-09-04",
            "cashflow": [{"date": f"{y}-07-09T00:00:00", "cash_flow": 4.0} for y in range(2027, 2041)]
                        + [{"date": "2041-07-09T00:00:00", "cash_flow": 104.0}]}]
    cer = [{"ticker": "TZX27", "vto": "2027-06-30"}, {"ticker": "TZXM9", "vto": "2029-03-31"}, {"ticker": "TX31", "vto": "2031-11-30"}]
    ipc = [("2026-05-01", 100.0), ("2026-06-01", 102.0), ("2026-07-01", 104.0), ("2026-08-01", 106.0),
           ("2026-09-01", 108.0), ("2026-10-01", 110.0)]
    return {"usd": usd, "cer": cer, "series": series, "ipc": ipc}


def test_seleccion_aplica_las_reglas_del_perfil_en_la_fecha():
    datos = datos_sinteticos()
    c = S.seleccion("conservador", "2026-06-01", datos)
    assert [x["ticker"] for x in c["usd"]] == ["GD29D"]            # solo ley NY y duración ≤ 1,5... o nada
    assert c["acciones"] == [] and [x["ticker"] for x in c["cer"]] == ["TZX27"]   # TZXM9 vence en > 1,5 años
    a = S.seleccion("agresivo", "2026-06-01", datos)
    assert {x["ticker"] for x in a["usd"]} == {"GD29D", "AL41D"} and len(a["acciones"]) == 2
    assert all(x["ticker"] != "TX31" for x in a["cer"])             # solo cero cupón


def test_simulacion_cobra_cupones_y_evalua():
    datos = datos_sinteticos()
    r = S.correr("moderado", 6, 1_000_000, datos, date(2026, 12, 1))
    m = r["resultados"]["moderado"]
    gd = next((i for i in r["resultados"]["conservador"]["instrumentos"] if i["ticker"] == "GD29D"), None)
    if gd:
        assert gd["cobrado_usd_cada_100"] == 10.0 and gd["rend_usd"] == pytest.approx(1 / 66, abs=0.01)
    acc = [i for i in m["instrumentos"] if i["tipo"] == "acciones"]
    assert acc and all(i["rend_ars"] == pytest.approx(-0.2, abs=0.01) for i in acc)
    assert r["referencias"]["fondo"]["rend"] == pytest.approx(0.12, abs=0.005)
    assert r["referencias"]["mep"]["rend"] == pytest.approx(0.10, abs=0.005)
    ev = r["evaluacion"]["perfiles"]
    assert set(ev) == {"conservador", "moderado", "agresivo"} and all(e["puntaje"] is not None for e in ev.values())
    assert r["resultados"]["agresivo"]["caida_max"] <= r["resultados"]["conservador"]["caida_max"]
    assert len(r["fechas"]) == len(m["serie"]) and m["serie"][0] == pytest.approx(100, abs=0.5)
    assert "No es recomendación" in r["aviso"]
