from backend import cache, mercado
from backend.impacto import inicio
from backend.perfiles import CARTERAS_EJEMPLO


def setup_function():
    cache.limpiar()


def test_snapshot_fijo_tiene_el_contrato():
    s = mercado.get_snapshot("fijo")
    for campo in ("asof", "caucion", "ipc", "bcra", "mep", "usd", "cer", "acciones", "fuentes"):
        assert campo in s
    assert s["fuente_datos"] == "fijo"
    assert 0 < s["caucion"]["tna"] < 1  # en decimal


def test_cache_devuelve_copias():
    a = mercado.get_snapshot("fijo")
    a["mep"] = -1
    assert mercado.get_snapshot("fijo")["mep"] != -1


def test_la_logica_corre_con_el_snapshot():
    r = inicio(mercado.get_snapshot("fijo"), "moderado", CARTERAS_EJEMPLO["moderado"])
    assert r["secciones"]


def _curva(as_of, puntos):
    return {"as_of": as_of, "points": puntos}


def test_armar_desde_mcp_convierte_tasas_y_filtra():
    p = {"ticker": "AL30D", "tir": 0.123456, "modified_duration": 1.5, "dirty_price": 60, "state": "fitted",
         "next_payment_date": "2027-01-09T00:00:00", "days_to_next_payment": 28, "mep": 1650.123}
    descartado = {**p, "ticker": "XX", "state": "excluded"}
    cer = {"ticker": "TZX28", "tir": 0.08, "modified_duration": 1.2, "maturity_date": "2028-06-30", "state": "fitted"}
    cau = {"result": [{"days": 7, "rate": 21.0, "min_amount": 1000}, {"days": 1, "rate": 20.0, "min_amount": 500}]}
    s = mercado.armar_desde_mcp(_curva("2026-12-12T15:00", [p, descartado]), _curva("2026-12-12T14:59", []),
                                _curva("2026-12-12T15:01", [cer]), cau, base=mercado.snapshot_fijo())
    assert s["caucion"] == {"tna": 0.20, "min": 500, "dias": 1}
    assert [b["ticker"] for b in s["usd"]] == ["AL30D"]
    assert s["usd"][0]["proximo_pago"] == "2027-01-09"
    assert s["mep"] == 1650.12
    assert s["asof"] == "2026-12-12T14:59"
    assert s["fuente_datos"] == "vivo"
    assert "historial" in s  # lo que no viene del MCP se mantiene del fijo


def test_vivo_cae_al_fijo_si_el_mcp_falla(monkeypatch):
    import backend.mcp_client as m

    def falla(_):
        raise ConnectionError("sin red")
    monkeypatch.setattr(m, "llamar", falla)
    monkeypatch.setattr(mercado, "agregar_macro", lambda s: s)  # sin red en los tests
    s = mercado.get_snapshot("vivo")
    assert s["fuente_datos"].startswith("fijo (MCP no disponible")


def _cotizacion(precio, cierre, lote=1):
    return {"trade": {"lot_price": {"value": precio}, "previous_close_lot_price": {"value": cierre},
                      "units_per_lot": lote, "timestamp": "2026-12-12T16:01:26-03:00"}}


def test_acciones_variacion_desde_precios_y_caida_al_fijo():
    base = [{"ticker": "GGAL", "precio": 1, "var": 0}, {"ticker": "YPFD", "precio": 5835.12, "var": 0.01}]
    r = mercado.armar_acciones(["GGAL", "YPFD"], [_cotizacion(4997.71, 4932.5), RuntimeError("timeout")], base)
    assert r[0]["precio"] == 4997.71 and r[0]["var"] == 0.01322
    assert r[1] == base[1]


def test_acciones_por_lote():
    r = mercado.armar_acciones(["X"], [_cotizacion(1000, 800, lote=10)], [])
    assert r[0]["precio"] == 100 and r[0]["var"] == 0.25
