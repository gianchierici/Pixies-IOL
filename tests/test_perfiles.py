import pytest

from backend.perfiles import (CARTERAS_EJEMPLO, OBJETIVOS, TIPOS, ManualProfileProvider, MCPProfileProvider,
                              alineacion, desvios, validar_perfil)


def test_objetivos_suman_100():
    for p, obj in OBJETIVOS.items():
        assert sum(obj.values()) == 100 and set(obj) == set(TIPOS), p


def test_carteras_ejemplo_suman_100():
    for c in CARTERAS_EJEMPLO.values():
        assert sum(c.composicion.values()) == 100


@pytest.mark.parametrize("perfil,esperado", [
    ("conservador", 80.0),   # |70-50| + |15-25| + |15-25| + 0 = 40 -> 100 - 20
    ("moderado", 75.0),      # 15 + 25 + 0 + 10 = 50 -> 100 - 25
    ("agresivo", 85.0),      # 5 + 10 + 5 + 10 = 30 -> 100 - 15
])
def test_alineacion_carteras_ejemplo(perfil, esperado):
    assert alineacion(CARTERAS_EJEMPLO[perfil].composicion, perfil) == esperado


def test_alineacion_extremos():
    assert alineacion(OBJETIVOS["moderado"], "moderado") == 100
    assert alineacion({"acciones": 100}, "conservador") == 0      # todo lo opuesto: 0, no negativo


def test_desvios():
    d = desvios(CARTERAS_EJEMPLO["conservador"].composicion, "conservador")
    assert d == {"pesos": 20, "cer": -10, "usd": -10, "acciones": 0}


def test_monto_por_tipo():
    assert CARTERAS_EJEMPLO["moderado"].monto("usd") == pytest.approx(2_450_000 * 0.35)


def test_perfil_invalido():
    with pytest.raises(ValueError):
        validar_perfil("kamikaze")
    assert validar_perfil(" Moderado ") == "moderado"


def test_providers():
    assert ManualProfileProvider("agresivo").perfil() == "agresivo"
    with pytest.raises(NotImplementedError):
        MCPProfileProvider(llamar=None).perfil()
