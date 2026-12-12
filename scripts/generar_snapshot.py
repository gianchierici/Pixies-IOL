"""Genera backend/datos/snapshot_ejemplo.json con datos reales: curvas USD y CER, caución (MCP) y acciones (API REST).

Usa el cliente MCP/REST de Posta (escrito hoy en la hackathon). Ruta: variable POSTA_DIR
(por defecto ../hackathon-iol/posta). Credenciales: solo por variables de entorno, nunca en el repo.
Uso: python scripts/generar_snapshot.py 
"""
import os, sys
sys.path.insert(0, os.environ.get("POSTA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "hackathon-iol", "posta")))
import json, sys
from posta.iol_mcp import llamar
from posta.iol_rest import cliente
r = llamar([("get_yield_curve", {"curve_id": "usd-ley-nueva-york"}), ("get_yield_curve", {"curve_id": "usd-ley-argentina"}),
            ("get_yield_curve", {"curve_id": "ars-cer-soberana"}), ("get_caucion_rates", {"currency": "ARS"})])
ny, arg, cer, cau = r
def usd(c, ley):
    return [{"ticker": p["ticker"], "ley": ley, "tir": round(p["tir"], 5), "dur": round(p["modified_duration"], 3),
             "precio": p["dirty_price"], "proximo_pago": (p.get("next_payment_date") or "")[:10] or None,
             "dias": p.get("days_to_next_payment"), "pago_proximo": p.get("next_payment"), "mep": p.get("mep")}
            for p in c["points"] if p["state"] == "fitted"]
bonos_usd = usd(ny, "NY") + usd(arg, "AR")
cer_l = [{"ticker": p["ticker"], "tir_real": round(p["tir"], 5), "vto": p.get("maturity_date"), "dur": round(p["modified_duration"], 3),
          "precio": p["dirty_price"]} for p in cer["points"] if p["state"] == "fitted"]
c1 = min(cau["result"], key=lambda x: x["days"])
api = cliente()
acc = []
for t in ["GGAL", "YPFD", "PAMP", "BMA"]:
    q = api.cotizacion(t)
    acc.append({"ticker": t, "precio": q["precio"], "var": round(q["variacion_dia"], 5)})
al30 = next(b for b in bonos_usd if b["ticker"] == "AL30D")
snap = {
 "asof": min(ny["as_of"], arg["as_of"], cer["as_of"]),
 "caucion": {"tna": c1["rate"] / 100, "min": c1["min_amount"], "dias": c1["days"]},
 "ipc": {"mes": "2026-10", "var": 0.0217, "prev": None},
 "bcra": {"mayorista": 1629.0, "minorista": None, "badlar": 0.235, "reservas": None},
 "mep": round(al30["mep"], 2),
 "usd": bonos_usd, "cer": cer_l, "acciones": acc,
 "fuentes": {"caucion": "MCP get_caucion_rates", "usd": "MCP get_yield_curve (usd-ley-nueva-york, usd-ley-argentina)",
             "cer": "MCP get_yield_curve (ars-cer-soberana)", "acciones": "API REST IOL /broker/market-data/{s}/quote",
             "mep": "MCP get_yield_curve (MEP implícito AL30D)",
             "ipc": "EJEMPLO (foto de referencia del prompt, 12/12 14:07): reemplazar por INDEC vía datos.gob.ar (tarea A)",
             "bcra": "EJEMPLO (foto de referencia del prompt): reemplazar por API BCRA v4 (tarea A)"},
}
import os
os.makedirs(sys.argv[1], exist_ok=True)
json.dump(snap, open(os.path.join(sys.argv[1], "snapshot_ejemplo.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(snap["asof"], "| caución", snap["caucion"], "| usd", len(bonos_usd), "| cer", len(cer_l), "| acciones", acc)
print("próximos pagos USD:", sorted({b["proximo_pago"] for b in bonos_usd if b["proximo_pago"]})[:5])
