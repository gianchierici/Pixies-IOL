# Datos (integrado sobre el stack de `feat/api-simulacion`)

Un solo cliente del MCP: `backend/iol_mcp.py` (OAuth, solo lectura por lista `PERMITIDAS`, caché por herramienta,
ritmo mínimo entre llamadas, renovación del token). Un solo snapshot: `backend/mercado.py` (MCP + BCRA + INDEC, con
respaldo en el último snapshot bueno y en `backend/datos/snapshot_ejemplo.json`).

## Correr

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m uvicorn backend.api:app --port 8000      # web en /, API en /docs
```
Conectar la cuenta: botón "Conectar mi cuenta IOL" en la web, o `python -m backend.iol_mcp login`.

## Simulación de un bono (tarjeta "cuánto ganás y cuándo")

`GET /api/simular?ticker=TZX28&monto=100000&moneda=ARS` → `backend/simular.py` sobre `simulate_fixed_income_by_amount`
(calcula, no compra; necesita la cuenta conectada):
```json
{"cuanto": "Con $100.000 cobrás $118.904 en total: ganás $18.904 (18,9%) si lo tenés hasta el final.",
 "cuando": "Cobrás todo junto el 30/06/2028.", "cobras_total": 118904.06, "tir": 0.11858, "pagos": [...]}
```
`validate_order` queda bloqueada a propósito (y no devuelve costos: solo valida).

## Fuentes oficiales (verificadas el 12/12)

- BCRA v4 `GET https://api.bcra.gob.ar/estadisticas/v4.0/monetarias/{id}?limit=1`: 1 reservas (MUSD), 4 dólar
  minorista, 5 mayorista, 7 BADLAR privados (% TNA). Publica con 1-3 días de atraso.
- INDEC `148.3_INIVELNAL_DICI_M_26` en apis.datos.gob.ar: variación mensual = índice / índice anterior − 1.
- `get_activities` usa `start_date` / `end_date`; `get_asset_quote` exige `term` (t0 | t1); `get_caucion_rates` da la tasa en %.
- Medido: el MCP atiende en serie (mandar llamadas en paralelo tarda más) y el access token dura 15 min.
