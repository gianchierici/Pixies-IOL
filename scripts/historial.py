"""Agrega al snapshot la peor caída real de cada instrumento (MCP get_price_history) y el fondo de dinero.

Usa el cliente MCP/REST de Posta (escrito hoy en la hackathon). Ruta: variable POSTA_DIR
(por defecto ../hackathon-iol/posta). Credenciales: solo por variables de entorno, nunca en el repo.
Uso: python scripts/historial.py backend/datos/snapshot_ejemplo.json
"""
import os, sys
sys.path.insert(0, os.environ.get("POSTA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "hackathon-iol", "posta")))
import json, math, statistics as st, sys
from posta.iol_mcp import llamar
TICK = ["PRCPPEB", "TZXD7", "TZX28", "GD30D", "AL30D", "GD35D", "GGAL", "YPFD"]
r = llamar([("get_price_history", {"symbol": t, "market": "BCBA", "from_date": "2026-09-01", "to_date": "2026-12-12"}) for t in TICK])
out = {}
for t, h in zip(TICK, r):
    if isinstance(h, Exception) or "bars" not in h:
        print(t, "sin datos", h); continue
    b = [x for x in sorted(h["bars"], key=lambda x: x["date"]) if x["date"] < "2026-12-12" and x["close"] > 0]
    ret = [(b[i]["date"], b[i]["close"] / b[i - 1]["close"] - 1) for i in range(1, len(b))]
    peor = min(ret, key=lambda x: x[1])
    ult20 = [x[1] for x in ret[-20:]]
    # peor caída acumulada desde un máximo (drawdown) en el período
    pico, dd = b[0]["close"], 0.0
    for x in b:
        pico = max(pico, x["close"]); dd = min(dd, x["close"] / pico - 1)
    out[t] = {"peor_dia": round(peor[1], 5), "fecha_peor_dia": peor[0], "peor_caida_periodo": round(dd, 5),
              "sigma_1d": round(st.stdev(ult20), 5), "ruedas": len(ret), "desde": b[0]["date"], "hasta": b[-1]["date"],
              "rend_periodo": round(b[-1]["close"] / b[0]["close"] - 1, 5)}
    print(t, out[t])
p = sys.argv[1]
s = json.load(open(p, encoding="utf-8"))
s["historial"] = out
s["fuentes"]["historial"] = "MCP get_price_history (cierres diarios 01/09-11/12/2026)"
s["fci"] = [{"ticker": "PRCPPEB", "nombre": "Premier Renta Corto Plazo En Pesos", "tipo": "plazo_fijo_pesos",
             "rend_diario": round((1 + out["PRCPPEB"]["rend_periodo"]) ** (1 / ((__import__('datetime').date.fromisoformat(out['PRCPPEB']['hasta']) - __import__('datetime').date.fromisoformat(out['PRCPPEB']['desde'])).days)) - 1, 7),
             "minimo": None, "requiere_reglamento": True}]
s["fuentes"]["fci"] = "MCP get_fci_funds + get_price_history (cuotaparte); mínimo: VERIFICAR (validate_fci_subscription pide aceptar el reglamento)"
json.dump(s, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("fci:", s["fci"])
