"""Regenera backend/datos/snapshot_ejemplo.json con datos de ahora (plan B offline fresco para la demo).

Uso:  .venv/Scripts/python scripts/actualizar_fijo.py            # snapshot vivo + historial desde el 01/09
      .venv/Scripts/python scripts/actualizar_fijo.py --sin-historial
      .venv/Scripts/python scripts/actualizar_fijo.py --salida otro.json

Solo consultas (get_*). Necesita `python -m backend.mcp_client login` hecho. Si el MCP no responde, no pisa nada.
Con ~25 tickers de historial y el límite de 30 llamadas por minuto tarda alrededor de 1 minuto.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import historial, mercado  # noqa: E402

DESDE_HISTORIAL = "2026-09-01"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", default=str(mercado.RUTA_FIJO))
    ap.add_argument("--sin-historial", action="store_true")
    a = ap.parse_args()

    snap = mercado.get_snapshot("vivo")
    if snap.get("fuente_datos") != "vivo":
        print(f"El MCP no respondió ({snap.get('fuente_datos')}): no toco el archivo.", file=sys.stderr)
        return 1
    if not a.sin_historial:
        hoy = str(date.today())
        previo = snap.get("historial", {})
        snap["historial"] = historial.actualizar(list(previo), DESDE_HISTORIAL, hoy, previo)
        snap["fuentes"]["historial"] = f"MCP get_price_history (cierres diarios {DESDE_HISTORIAL} a {hoy}, sin la rueda en curso)"
    snap.pop("fuente_datos", None)
    Path(a.salida).write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK {a.salida} | asof {snap['asof']} | caución {snap['caucion']['tna']:.2%} | IPC {snap['ipc']['var']:.2%} "
          f"({snap['ipc']['mes']}) | usd {len(snap['usd'])} | cer {len(snap['cer'])} | historial {len(snap['historial'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
