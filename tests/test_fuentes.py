import pytest

from backend import cache, mercado
from backend.fuentes import bcra, indec

# Respuestas reales (12/12/2026) recortadas
IPC = {"data": [["2026-08-01", 12276.766], ["2026-09-01", 12514.1508], ["2026-10-01", 12785.9321]]}
BADLAR = {"status": 200, "results": [{"idVariable": 7, "detalle": [{"fecha": "2026-12-10", "valor": 23.5}]}]}


def setup_function():
    cache.limpiar()


def test_ipc_variacion_mensual():
    assert indec.parsear(IPC) == {"mes": "2026-10", "var": 0.0217, "prev": 0.0193}


def test_ipc_ordena_y_saltea_vacios():
    r = indec.parsear({"data": [["2026-10-01", 12785.9321], ["2026-11-01", None], ["2026-09-01", 12514.1508]]})
    assert r == {"mes": "2026-10", "var": 0.0217, "prev": None}


def test_ipc_con_un_solo_mes_falla():
    with pytest.raises(ValueError):
        indec.parsear({"data": [["2026-10-01", 1.0]]})


def test_badlar_pasa_a_decimal():
    assert bcra.parsear(7, BADLAR) == ("badlar", 0.235, "2026-12-10")


def test_macro_pisa_el_fijo_y_cae_por_separado(monkeypatch):
    monkeypatch.setattr(mercado, "_macro_bcra", lambda: {"mayorista": 1700.0, "minorista": None,
                                                         "badlar": 0.25, "reservas": 50000.0,
                                                         "fechas": {"mayorista": "2026-12-11"}})

    def sin_red():
        raise ConnectionError("INDEC caído")
    monkeypatch.setattr(mercado, "_macro_indec", sin_red)
    fijo = mercado.snapshot_fijo()
    s = mercado.agregar_macro(mercado.snapshot_fijo())
    assert s["bcra"]["mayorista"] == 1700.0 and s["bcra"]["badlar"] == 0.25
    assert s["bcra"]["minorista"] == fijo["bcra"]["minorista"]  # None del BCRA no pisa
    assert "API BCRA" in s["fuentes"]["bcra"]
    assert s["ipc"] == fijo["ipc"]  # INDEC caído → queda el fijo
