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
- `vivo`: curvas USD (NY y AR), CER, caución, MEP y acciones del MCP (1ª carga ≈ 5 s; después caché de 60 s que se
  renueva de fondo: la web recibe el dato anterior al instante mientras se actualiza), más:
  - `fci` (cuotaparte de los últimos 30 días con get_price_history, caché 1 h): `rend_diario` real de cada fondo.
  - `bcra` (API BCRA v4, caché 1 h): `mayorista` y `minorista` ($ por USD), `badlar` (decimal, TNA),
    `reservas` (millones de USD) y `fechas` (fecha de cada dato: el BCRA publica con 1-3 días de atraso).
  - `ipc` (INDEC vía datos.gob.ar, caché 1 h): `{mes, var, prev}` en decimal.
  - Si el BCRA o el INDEC fallan, ese bloque queda del fijo; si falla el MCP, todo el mercado queda del fijo.
  El historial (peor caída de cada instrumento) sigue saliendo del fijo.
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

## Para la API (C)

| Endpoint sugerido | Función | Devuelve |
|---|---|---|
| (todos) | `mercado.get_snapshot()` | el snapshot; llamarla una vez al arrancar el server para precalentar la caché (la 1ª vez en vivo tarda ≈ 4 s) |
| `GET /inicio?perfil=&real=` | `cartera.obtener(snap, perfil, real)` → `["cartera"]` a `impacto.inicio` | `{cartera: Cartera, cuenta, sin_invertir, detalle, tipo_de_cambio, fuente}`; sin login → cartera de ejemplo (`fuente: "ejemplo"`) |
| `GET /simular?ticker=&monto=&moneda=` | `simular.simular_bono(ticker, monto, moneda)` | `{cuanto, cuando, cobras_total, ganancia, ganancia_pct, tir, vence, pagos[], fuente}` |
| `GET /validar?ticker=&monto=` | `simular.validar_compra(ticker, monto)` | `{valida, estado, texto, avisos, fuente}` |

- `cartera.obtener(...)["cuenta"]` es la entrada de `primer_paso.sin_deposito`.
- `validate_order` **no devuelve costos ni comisiones**: solo `validated` o `requires_ddjj` (bonos en dólares piden declaración
  jurada). Para "Ver costo real" usar `simular_bono` (cuánto cobrás y cuándo, con precios de IOL).
- La cuenta de la hackatón tiene $10.000.000 y US$10.000 sin invertir y ninguna posición.

## Antes de la demo: refrescar el plan B offline

```bash
.venv/Scripts/python scripts/actualizar_fijo.py      # ≈ 1 min; pisa backend/datos/snapshot_ejemplo.json
```
Baja el snapshot vivo + el historial (peor caída real desde el 01/09) y lo guarda como el fijo. Si el MCP no
responde, no toca nada. Reemplaza a `scripts/generar_snapshot.py` + `scripts/historial.py` sin depender de "Posta"
(verificado: da los mismos números de historial que los scripts de B).
