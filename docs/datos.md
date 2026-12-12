# Datos (rama `feat/datos`)

## Instalar y entrar a IOL (una vez por máquina)

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m backend.mcp_client login     # abre el navegador: entrar y elegir "solo lectura"
```
El token queda en `.iol_tokens.json` (en `.gitignore`, nunca se sube) y se renueva solo.

## Usar el snapshot

```python
from backend.mercado import get_snapshot
snap = get_snapshot()          # MERCADO_FUENTE=fijo (default) | vivo
```
- `fijo`: `backend/datos/snapshot_ejemplo.json`. Plan B offline: anda sin red ni login.
- `vivo`: curvas USD (NY y AR), CER, caución y MEP del MCP (≈ 2 s, después caché de 60 s), más:
  - `bcra` (API BCRA v4, caché 1 h): `mayorista` y `minorista` ($ por USD), `badlar` (decimal, TNA),
    `reservas` (millones de USD) y `fechas` (fecha de cada dato: el BCRA publica con 1-3 días de atraso).
  - `ipc` (INDEC vía datos.gob.ar, caché 1 h): `{mes, var, prev}` en decimal.
  - Si el BCRA o el INDEC fallan, ese bloque queda del fijo; si falla el MCP, todo el mercado queda del fijo.
  Acciones, historial y FCI siguen saliendo del fijo.
- `snap["fuente_datos"]` dice de dónde salió: `vivo`, `fijo` o `fijo (MCP no disponible: ...)`. Mostrarlo en la web.

## Llamar al MCP directo

```python
from backend.mcp_client import llamar
curva, caucion = llamar([("get_yield_curve", {"curve_id": "ars-cer-soberana"}), ("get_caucion_rates", {"currency": "ARS"})])
```
Misma interfaz que el cliente "Posta" de los scripts: en `scripts/` alcanza con cambiar
`from posta.iol_mcp import llamar` por `from backend.mcp_client import llamar`.

Reglas que el cliente hace cumplir:
- Solo herramientas `get_*`, `list_*`, `simulate_*`, `validate_*`. Cualquier otra (`place_order`, `update_access_mode`…) tira
  `HerramientaNoPermitida` antes de salir a la red.
- Máximo 30 llamadas por minuto por proceso (`IOL_MAX_POR_MINUTO`).

Variables opcionales: `IOL_MCP_URL`, `IOL_TOKENS`, `IOL_CALLBACK_PORT` (8765), `IOL_MCP_TIMEOUT` (30 s).
