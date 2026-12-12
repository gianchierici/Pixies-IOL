"""Baja historial real de los instrumentos de las carteras de IOL Research (FCI, LECAP, ON, CEDEARs).

Usa el cliente MCP/REST de Posta (escrito hoy en la hackathon). Ruta: variable POSTA_DIR
(por defecto ../hackathon-iol/posta). Credenciales: solo por variables de entorno, nunca en el repo.
Uso: python scripts/mercados.py salida.json
"""
import os, sys
sys.path.insert(0, os.environ.get("POSTA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "hackathon-iol", "posta")))
import json, sys
from posta.iol_mcp import llamar
T = ["IOLDOLD","IOLCAMA","AO27D","AO29D","T30A7","YMCXO","TTCAO","VSCRO","QQQ","XLV","RSP","XLP","BRKB","NVDA","GOOGL","SPY","AAPL"]
r = llamar([("get_price_history", {"symbol": t, "market": "BCBA", "from_date": "2026-09-01", "to_date": "2026-12-12"}) for t in T]
         + [("get_asset_info", {"symbol": t, "market": "BCBA"}) for t in T])
out = {}
for i, t in enumerate(T):
    h, info = r[i], r[len(T)+i]
    if isinstance(h, Exception) or not h.get("bars"):
        print(t, "SIN HISTORIAL", str(h)[:120], "| info:", str(info)[:150]); continue
    b = [x for x in sorted(h["bars"], key=lambda x: x["date"]) if x["date"] < "2026-12-12" and x["close"] > 0]
    ret = [(b[k]["date"], b[k]["close"]/b[k-1]["close"]-1) for k in range(1,len(b))]
    peor = min(ret, key=lambda x: x[1]); pico, dd = b[0]["close"], 0.0
    for x in b: pico = max(pico, x["close"]); dd = min(dd, x["close"]/pico-1)
    out[t] = {"peor_dia": round(peor[1],5), "fecha_peor_dia": peor[0], "peor_caida_periodo": round(dd,5),
              "rend_periodo": round(b[-1]["close"]/b[0]["close"]-1,5), "desde": b[0]["date"], "hasta": b[-1]["date"],
              "ultimo": b[-1]["close"], "tipo_iol": info.get("type") if isinstance(info, dict) else None,
              "descripcion": info.get("description") if isinstance(info, dict) else None,
              "moneda": info.get("currency") if isinstance(info, dict) else None}
    print(t, out[t])
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
