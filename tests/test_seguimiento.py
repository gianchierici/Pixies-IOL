import json
import os
from datetime import date, datetime, timedelta

import pytest

from backend import catalogo as K
from backend import categorias as C
from backend import incentivos as I
from backend import seguimiento as G
from backend import swipe as S
from backend.comportamiento import Observacion, observar, operaciones, posiciones

SNAP = json.load(open(os.path.join(os.path.dirname(__file__), "..", "backend", "datos", "snapshot_ejemplo.json"),
                      encoding="utf-8"))
HOY = datetime(2026, 12, 12, 10, 0)


def portfolio(**valores):
    """Respuesta tipo get_portfolio con posiciones {ticker: valor}."""
    pos = [{"symbol": t, "valuation": v, "average_entry_price": 100} for t, v in valores.items()]
    return {"total_valuation": sum(valores.values()) + 100_000, "positions": pos}


def actividades(*ops):
    return {"movements": [], "operations": [{"symbol": t, "operation_type": lado, "price": p, "status": "Terminada",
                                             "trade_date": "2026-12-01T10:00:00"} for t, lado, p in ops]}


# ---------- catálogo ----------

def test_niveles_salen_de_la_caida_real():
    assert K.clasificar("IOLCAMA", SNAP)["nivel"] == 1
    assert K.clasificar("NVDA", SNAP)["nivel"] == 5          # cayó 43%
    assert K.clasificar("SPY", SNAP)["nivel"] == 2           # cayó menos que 5%
    assert K.clasificar("GD30", SNAP)["rubro"] == "soberanos_ny"   # sin la D del MCP
    assert K.clasificar("GGALD", SNAP)["rubro"] == "bancos"


def test_sin_historial_usa_nivel_del_rubro_y_tipo_iol():
    c = K.clasificar("XYZ", SNAP, tipo_iol="CEDEARS")
    assert c["rubro"] == "cedears" and c["nivel"] == K.RUBROS["cedears"][2] and c["caida"] is None


# ---------- comportamiento ----------

def test_observacion_sin_datos_personales():
    o = observar(portfolio(NVDA=600_000, IOLCAMA=400_000), actividades(("NVDA", "Compra", 100)), SNAP, "2026-12-12")
    assert o.invertido and o.composicion["acciones"] == 60 and o.composicion["pesos"] == 40
    assert o.rubros == {"tecnologia_eeuu": 60.0, "dinero": 40.0}
    assert o.compras == {"tecnologia_eeuu": 1}
    assert o.cercano == "agresivo"
    guardado = json.dumps(o.to_dict())
    assert "600000" not in guardado and "total" not in guardado     # solo porcentajes


def test_cuenta_sin_posiciones():
    o = observar({"total_valuation": 26_000_000, "positions": []}, {"operations": []}, SNAP, "2026-12-12")
    assert not o.invertido and o.liquidez == 100


def test_venta_en_baja():
    ops = actividades(("GGAL", "Compra", 5000), ("GGAL", "Venta", 4500), ("SPY", "Compra", 100), ("SPY", "Venta", 99))
    o = observar(portfolio(IOLCAMA=100), ops, SNAP, "2026-12-12")
    assert o.ventas_en_baja == ["GGAL"]


def test_adaptadores_ignoran_lo_incompleto():
    assert posiciones({"positions": [{"symbol": "X", "valuation": None}, {"valuation": 5}]}) == []
    assert operaciones({"operations": [{"symbol": "X", "operation_type": "Compra", "status": "Cancelada"}]}) == []


# ---------- seguimiento ----------

def lector(*semanas):
    """Devuelve una cartera distinta en cada lectura y cuenta cuántas veces se llamó al MCP."""
    llamadas = []

    def leer(desde, hasta):
        llamadas.append((desde, hasta))
        return semanas[min(len(llamadas), len(semanas)) - 1]
    return leer, llamadas


def test_lee_como_maximo_una_vez_por_dia():
    store = G.HistorialMemoria()
    leer, llamadas = lector((portfolio(IOLCAMA=1), actividades()))
    assert G.actualizar("u", leer, SNAP, store, HOY)
    assert G.actualizar("u", leer, SNAP, store, HOY + timedelta(hours=5)) is None
    assert G.actualizar("u", leer, SNAP, store, HOY + timedelta(days=1))
    assert len(llamadas) == 2 and llamadas[1][0] == "2026-12-13"     # la segunda pide desde el día siguiente


def simular(declarado, cartera, semanas, swipe=None, ops=None):
    store = G.HistorialMemoria()
    leer, _ = lector((cartera, ops or actividades()), (cartera, actividades()))   # las compras, solo la 1.ª semana
    r = None
    for i in range(semanas):
        r = G.revisar("u", leer, SNAP, store, declarado, HOY + timedelta(days=7 * i), swipe)
    return r, store


def test_conservador_que_compra_tecnologia_se_recategoriza_cuando_se_sostiene():
    cartera = portfolio(NVDA=500_000, GOOGL=200_000, IOLCAMA=300_000)
    ops = actividades(("NVDA", "Compra", 100), ("GOOGL", "Compra", 100))
    r, _ = simular("conservador", cartera, 2, ops=ops)
    assert r["estado"] == "observando" and r["direccion"] == 1 and r["faltan_dias"] == 14
    r, store = simular("conservador", cartera, 4, ops=ops)
    assert r["estado"] == "recategorizar" and r["avisar"]
    assert r["sugerencia"]["rehacer_test"]["url"] == G.URL_TEST
    assert "En este período compraste 2 veces en Tecnología de EE.UU." in r["evidencia"]
    assert r["sugerencia"]["categoria"]["nombre"].startswith("Audaz")
    assert store.cargar("u")["avisos"] == ["2027-01-02"]


def test_no_avisa_dos_veces_en_30_dias():
    cartera = portfolio(NVDA=900_000, IOLCAMA=100_000)
    r, store = simular("conservador", cartera, 5)
    assert r["estado"] == "recategorizar" and not r["avisar"]       # avisó la semana anterior
    assert len(store.cargar("u")["avisos"]) == 1


def test_en_linea():
    r, _ = simular("conservador", portfolio(IOLCAMA=500_000, TZXD7=250_000, GD30D=250_000), 4)
    assert r["estado"] == "en_linea" and not r["avisar"]


def test_agresivo_que_vende_en_baja_va_hacia_conservador():
    obs = [Observacion(fecha=(date(2026, 11, 10) + timedelta(days=7 * i)).isoformat(), invertido=True,
                       composicion={"pesos": 10, "cer": 10, "usd": 40, "acciones": 40}, rubros={"bancos": 40},
                       nivel_rubro={"bancos": 5}, cercano="agresivo", ventas_en_baja=["GGAL"]) for i in range(5)]
    r = G.evaluar(obs, "agresivo", SNAP, date(2026, 12, 12))
    assert r["estado"] == "recategorizar" and r["direccion"] == -1
    assert any("GGAL" in e for e in r["evidencia"])


def test_sin_inversiones_manda_el_recordatorio_del_calendario():
    vacia = ({"total_valuation": 0, "positions": []}, {"operations": []})
    store = G.HistorialMemoria()
    leer, _ = lector(vacia)
    G.revisar("u", leer, SNAP, store, "moderado", HOY)
    r = G.revisar("u", leer, SNAP, store, "moderado", HOY + timedelta(days=3))
    assert r["estado"] == "sin_datos" and r["recordatorio"]["id"] == "cobro"
    r = G.revisar("u", leer, SNAP, store, "moderado", HOY + timedelta(days=4))
    assert r["recordatorio"] is None                                   # día sin aviso


def test_archivo_guarda_y_recupera(tmp_path):
    store = G.HistorialArchivo(str(tmp_path))
    leer, _ = lector((portfolio(SPY=1000), actividades()))
    G.actualizar(G.clave_usuario("123"), leer, SNAP, store, HOY)
    assert store.cargar(G.clave_usuario("123"))["observaciones"][0].rubros == {"indices_eeuu": 100.0}
    assert "123" not in os.listdir(tmp_path)[0]


# ---------- categoría a medida ----------

def swipe_mixto():
    r = {}
    while (c := S.siguiente(SNAP, r)):
        r[c["id"]] = "si" if c["mercado"] in ("pesos", "cedears") else "no"
    return S.perfil_desde_respuestas(r, SNAP)


def test_nombre_a_medida_y_mapa_contra_el_swipe():
    obs = [observar(portfolio(IOLCAMA=700_000, NVDA=300_000), actividades(), SNAP, "2026-12-12")]
    cat = C.categoria(obs, "conservador", SNAP, swipe_mixto())
    assert cat["nombre"] == "Prudente, audaz en Tecnología de EE.UU."
    tec = next(f for f in cat["mapa"] if f["rubro"] == "tecnologia_eeuu")
    assert tec["nivel_real"] == 5 and tec["estado"] in ("comodo", "por_encima")
    assert [o["id"] for o in cat["opciones"]] == ["declarado", "a_medida"]    # observado = declarado: no se repite


def test_escalones_del_mismo_rubro():
    e = C.escalones("tecnologia_eeuu", 3, SNAP)
    assert e["subir"]["ticker"] == "GOOGL" and e["subir"]["nivel"] == 4
    assert e["bajar"] is None or e["bajar"]["nivel"] < 3


# ---------- incentivos ----------

def test_incentivos_con_datos_reales():
    p = swipe_mixto()
    todos = {i["id"]: i for i in I.todos(SNAP, p, 500_000, 40)}
    assert set(todos) == {"fantasma", "cobro", "costo", "tasas", "misiones"}
    assert todos["costo"]["perdida"] == pytest.approx(500_000 * (1.0217 ** (40 / 30) - 1), rel=1e-6)
    assert todos["cobro"]["cobro_usd"] > 0 and todos["cobro"]["dias"] <= 60
    assert todos["misiones"]["pasos"][1]["hecho"] and not todos["misiones"]["pasos"][2]["hecho"]
    assert all("No es recomendación" in i["aviso"] for i in todos.values())


def test_fantasma_solo_pesos_da_valor():
    f = I.cartera_fantasma(SNAP, None, 10_000)
    assert f["valor_hoy"] == pytest.approx(10_000 * (1 + SNAP["historial"]["IOLCAMA"]["rend_periodo"]), rel=1e-6)
