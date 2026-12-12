import pytest

from backend.historial import resumir


def _b(*cierres):
    return [{"date": f"2026-12-{d:02d}", "close": c} for d, c in enumerate(cierres, start=1)]


def test_peor_dia_y_caida_desde_maximo():
    r = resumir(_b(100, 110, 99, 104.5))
    assert r["peor_dia"] == -0.1 and r["fecha_peor_dia"] == "2026-12-03"
    assert r["peor_caida_periodo"] == -0.1          # 110 → 99
    assert r["rend_periodo"] == 0.045 and r["ruedas"] == 3


def test_descarta_rueda_en_curso_y_ceros():
    r = resumir(_b(100, 0, 101, 102, 50), hasta_excl="2026-12-05")
    assert r["hasta"] == "2026-12-04" and r["peor_dia"] > 0


def test_pocas_ruedas():
    with pytest.raises(ValueError):
        resumir(_b(100, 101))
