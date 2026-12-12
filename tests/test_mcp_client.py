import pytest

from backend import mcp_client as m


@pytest.mark.parametrize("nombre", ["get_portfolio", "get_yield_curve", "validate_order", "simulate_fixed_income_by_amount"])
def test_permite_consultas(nombre):
    assert m.permitida(nombre)


@pytest.mark.parametrize("nombre", ["place_order", "cancel_order", "subscribe_fci", "execute_order", "transfer"])
def test_bloquea_todo_lo_que_opera(nombre):
    assert not m.permitida(nombre)
    with pytest.raises(m.HerramientaNoPermitida):
        m.llamar([("get_balance", {}), (nombre, {})])  # falla antes de conectarse: no sale nada a la red
