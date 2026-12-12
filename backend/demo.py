"""Casos simulados para probar el seguimiento sin una cuenta con operaciones (la de prueba no tiene).

Cada caso es una cartera (ticker → pesos) y las operaciones de la primera semana. `simular` corre el job diario
una vez por semana durante N semanas con un historial en memoria (no se guarda nada).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import seguimiento as G
from .perfiles import PerfilGranular

INICIO = datetime(2026, 11, 14, 18, 0)        # el job corre después del cierre

CASOS: dict[str, dict] = {
    "tecnologia": {"nombre": "Compra tecnología de EE.UU.",
                   "cartera": {"NVDA": 500_000, "GOOGL": 200_000, "IOLCAMA": 300_000},
                   "ops": [("NVDA", "Compra", 100), ("GOOGL", "Compra", 100)]},
    "bancos": {"nombre": "Se anima con bancos y energía argentinos",
               "cartera": {"GGAL": 300_000, "YPFD": 200_000, "IOLCAMA": 300_000, "TZXD7": 200_000},
               "ops": [("GGAL", "Compra", 5000), ("YPFD", "Compra", 5800)]},
    "equilibrado": {"nombre": "Cartera equilibrada",
                    "cartera": {"IOLCAMA": 250_000, "TZXD7": 250_000, "GD30D": 350_000, "SPY": 150_000},
                    "ops": [("SPY", "Compra", 100)]},
    "tranquilo": {"nombre": "Todo en fondo de dinero y CER",
                  "cartera": {"IOLCAMA": 800_000, "TZXD7": 200_000}, "ops": []},
    "vende_en_baja": {"nombre": "Dice aguantar caídas pero vende cuando bajan",
                      "cartera": {"GGAL": 300_000, "YPFD": 200_000, "GD30D": 300_000, "IOLCAMA": 200_000},
                      "ops": [("GGAL", "Compra", 5000), ("GGAL", "Venta", 4400)]},
    "sin_deposito": {"nombre": "Abrió la cuenta y nunca depositó", "cartera": {}, "ops": []},
}


def _respuestas(caso: dict, semana: int) -> tuple[dict, dict]:
    c = caso["cartera"]
    portfolio = {"total_valuation": (sum(c.values()) + 50_000) if c else 0,
                 "positions": [{"symbol": t, "valuation": v, "average_entry_price": None} for t, v in c.items()]}
    ops = caso["ops"] if semana == 0 else []
    return portfolio, {"movements": [], "operations": [
        {"symbol": t, "operation_type": lado, "price": p, "status": "Terminada"} for t, lado, p in ops]}


def simular(perfil: str, caso_id: str, semanas: int, snap: dict, swipe: PerfilGranular | None = None,
            ahorro: float = 500_000) -> dict:
    caso = CASOS[caso_id]
    store = G.HistorialMemoria()
    semana = {"n": 0}

    def leer(desde, hasta):
        return _respuestas(caso, semana["n"])

    linea, r = [], None
    for i in range(max(1, min(semanas, 12))):
        semana["n"] = i
        ahora = INICIO + timedelta(days=7 * i)
        r = G.revisar("demo", leer, snap, store, perfil, ahora, swipe, ahorro)
        linea.append({"fecha": ahora.date().isoformat(), "estado": r["estado"], "avisar": r["avisar"],
                      "recordatorio": (r.get("recordatorio") or {}).get("titulo")})
    return {**r, "caso": caso["nombre"], "linea": linea}
