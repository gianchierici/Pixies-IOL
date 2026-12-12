import json
import os
from datetime import date

import pytest

from backend import noticias as N
from backend.perfiles import CARTERAS_EJEMPLO, Cartera

AQUI = os.path.dirname(__file__)
HTML = open(os.path.join(AQUI, "fixture_noticias_11-12-2026.html"), encoding="utf-8").read()
REP = N.parsear(HTML, "https://www.invertironline.com/posts/reportes/rdm-noticiasdemercado-11-12-2026")


def _n(texto):
    return next(n for n in REP["noticias"] if texto in n["texto"])


# ---- leer el reporte real de IOL ----

def test_parsea_el_reporte_real():
    assert REP["titulo"].startswith("Noticias de Mercado 11-12-2026")
    assert len(REP["noticias"]) == 13
    assert {n["seccion"] for n in REP["noticias"]} <= set(N.SECCIONES)
    assert "932" in REP["resumen"]


def test_no_cambia_los_numeros_de_iol():
    assert "1,6%" in _n("se desaceleró")["texto"] and "USD 49.596 millones" in _n("reservas")["texto"]


# ---- clasificar ----

@pytest.mark.parametrize("texto,tipos,direccion", [
    ("Nvidia (NVDA)", ["acciones"], "neutra"),
    ("rebote iniciado en Nueva York", ["usd"], "sube"),
    ("Ciudad de Buenos Aires se desaceler", ["cer"], "baja"),
    ("MSCI Merval", ["acciones"], "sube"),
    ("índice dólar (DXY)", [], "baja"),                       # contexto internacional: no toca la cartera
])
def test_clasificacion(texto, tipos, direccion):
    c = N.clasificar(_n(texto))
    assert c["tipos"] == tipos and c["direccion"] == direccion


def test_cer_es_palabra_completa():
    assert not N._tiene("el merval cerró en alza", ["cer"])
    assert N._tiene("los bonos cer subieron", ["cer"])


def test_detecta_tickers():
    assert "NVDA" in N.clasificar(_n("Nvidia (NVDA)"))["tickers"]
    assert {"GD29", "GD41"} <= set(N.clasificar(_n("rebote iniciado"))["tickers"])


# ---- cómo te afecta: cambia con la cartera y el perfil ----

def test_directo_si_tenes_el_activo():
    c = N.clasificar(_n("Nvidia (NVDA)"))
    i = N.impacto(c, CARTERAS_EJEMPLO["agresivo"], "agresivo", [{"ticker": "NVDA", "valor": 200_000, "tipo": "acciones"}])
    assert i["nivel"] == "directo" and "NVDA ($200.000)" in i["texto"]


def test_misma_noticia_distinto_perfil():
    c = N.clasificar(_n("Nvidia (NVDA)"))
    sin_acciones = Cartera(1_000_000, {"pesos": 100})
    assert N.impacto(c, sin_acciones, "conservador")["nivel"] == "no_aplica"
    assert N.impacto(c, sin_acciones, "agresivo")["nivel"] == "tu_perfil"
    assert "sugiere 40%" in N.impacto(c, sin_acciones, "agresivo")["texto"]


def test_tenes_acciones_y_tu_perfil_no_las_incluye():
    c = N.clasificar(_n("MSCI Merval"))
    i = N.impacto(c, Cartera(1_000_000, {"pesos": 80, "acciones": 20}), "conservador")
    assert i["nivel"] == "tu_cartera" and "no incluye acciones" in i["texto"]


def test_del_dia_ordena_por_perfil():
    agr = N.del_dia(REP, CARTERAS_EJEMPLO["agresivo"], "agresivo")
    con = N.del_dia(REP, CARTERAS_EJEMPLO["conservador"], "conservador")
    assert agr["noticias"][0]["impacto"]["tipo"] == "acciones"
    assert con["noticias"][0]["impacto"]["tipo"] == "pesos"
    for d in (agr, con):
        assert len(d["noticias"]) <= 6 and len(d["noticias"]) + len(d["otras"]) == 13
        tipos = [i["impacto"]["tipo"] for i in d["noticias"]]
        assert all(tipos.count(t) <= N.POR_TIPO for t in tipos)
        assert "IOL Research" in d["fuente"]


def test_sin_reporte():
    assert N.del_dia(None, CARTERAS_EJEMPLO["moderado"], "moderado")["disponible"] is False


def test_ultimo_usa_lo_guardado_sin_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(N, "CARPETA", str(tmp_path))
    N._memo.update(t=0.0, rep=None)
    json.dump({**REP, "fecha": "2026-12-11"}, open(tmp_path / "2026-12-11.json", "w", encoding="utf-8"))
    rep = N.ultimo(date(2026, 12, 13), get=lambda u: None, forzar=True)
    assert rep["fecha"] == "2026-12-11"


def test_ultimo_baja_y_guarda(tmp_path, monkeypatch):
    monkeypatch.setattr(N, "CARPETA", str(tmp_path))

    class R:
        status_code = 200
        content = HTML.encode("utf-8")
    pedidas = []
    rep = N.ultimo(date(2026, 12, 11), get=lambda u: pedidas.append(u) or R(), forzar=True)
    assert rep["fecha"] == "2026-12-11" and pedidas[0].endswith("rdm-noticiasdemercado-11-12-2026")
    assert os.path.exists(tmp_path / "2026-12-11.json")
