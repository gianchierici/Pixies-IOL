# Lógica del producto (rama `feat/logica`)

Funciones puras: reciben el snapshot de mercado (`mercado.get_snapshot()`, contrato en `docs/contratos.md`) y
devuelven el JSON de cada endpoint. No hacen llamadas de red: se pueden usar con
`backend/datos/snapshot_ejemplo.json` hasta que esté la parte de datos.

| Endpoint | Función | Devuelve |
|---|---|---|
| `GET /inicio?perfil=` | `impacto.inicio(snap, perfil, cartera)` | `{perfil, total, cartera, alineacion, frase, conclusion, secciones, asof, aviso}` |
| `GET /explorar?perfil=&riesgoso=` | `opciones.explorar(perfil, snap, monto, riesgoso)` | `{opciones, riesgosas, aviso}` |
| `GET /swipe` | `swipe.tarjetas(snap)` | `[{id, tipo, nivel, titulo, rinde, peor_caida, ejemplo, explicacion, fuente}]` |
| `POST /perfil {respuestas: {id: si\|no\|no_entiendo}}` | `swipe.resumen(swipe.perfil_desde_respuestas(resp, tarjetas))` | `{objetivo, lineas, cercano, no_entiende, aclaracion}` |
| `POST /primer-paso {respuestas, ahorro}` | `primer_paso.primer_paso(perfil, snap, ahorro)` | `{costo_esperar, paso, cta, aviso, si_depositas_todo?}` |
| `POST /verificar {texto}` | `verificador.verificar(texto, snap, monto)` | `{puntaje, nivel, titulo, motivos, alternativa, aclaracion}` |

```python
from backend.perfiles import CARTERAS_EJEMPLO
from backend.impacto import inicio
r = inicio(snap, "moderado", CARTERAS_EJEMPLO["moderado"])   # cartera de ejemplo si no hay OAuth
```

- **Tarjeta** (formato fijo): `{nombre, tipo, que_es, cuanto, riesgo, cuando, fuente}`.
- **Sección**: `{tipo, estado: ok|warn|bad|info, etiqueta, peso, monto, novedades (máx. 3), fuentes, impacto, opciones}`,
  ordenadas por gravedad y después por peso en la cartera.
- `perfiles.alineacion(composicion, perfil)` = 100 − Σ|cartera − objetivo| / 2.

## Flujo nuevo (feedback de mentores de IOL)

1. **Cliente sin depósito** (`primer_paso.sin_deposito({saldo_ars, saldo_usd, posiciones})`, datos de `get_balance` + `get_portfolio`).
2. **Swipe**: 7 tarjetas con instrumentos reales y 3 botones: "Lo compraría" (`si`), "No lo compraría" (`no`),
   "No lo entiendo" (`no_entiendo` → mostrar `explicacion` de la tarjeta).
3. **Perfil granular** (`PerfilGranular`): se puede pasar como `perfil` a `inicio`, `explorar` y `opciones_para`.
   La API puede guardarlo en memoria de la sesión (no persistir datos personales).
4. **Primer paso**: costo de esperar + $10.000 en un instrumento que eligió + botón "Depositar en IOL" (`cta.url` VERIFICAR).

## Campos del snapshot que usa la lógica

`asof`, `caucion.tna`, `ipc.var` (decimal mensual), `ipc.mes`, `mep`,
`usd[]: {ticker, ley: NY|AR, tir, dur, proximo_pago, dias}`, `cer[]: {ticker, tir_real, vto, dur}`,
`acciones[]: {ticker, precio, var}`,
`historial{ticker: {peor_dia, fecha_peor_dia, peor_caida_periodo, rend_periodo, desde, hasta}}` (de `get_price_history`, cierres completos),
`fci[]: {ticker, nombre, rend_diario, minimo}` (de `get_fci_funds` + historial de la cuotaparte), `fuentes{}` (texto de la fuente de cada bloque, se muestra en las tarjetas).
Tasas en decimal (0.20 = 20%). Ojo: `get_caucion_rates` del MCP la devuelve en % (20): dividir por 100.

## Decisiones para revisar con el equipo

- "Duplicá en N días" suma como señal (+30) **y** como tasa (100% en N días, +40): sin eso "Duplicá tu plata en 30 días"
  daba 30 puntos = verde.
- Caución mensual = TNA / 12 (así se informa); la ganancia de la tarjeta usa días/365.
- Opciones por perfil: duración máxima 1,5 / 3 años (conservador / moderado) y, en dólares, solo ley Nueva York para conservador.
- Señales por palabras: "clave" o "depositá" pueden dar falsos positivos en mensajes legítimos (suman, no deciden solos).
- Swipe: pesos suma doble punto (plata disponible) y nunca queda en 0. Aceptar todo da 25% por tipo (≈ moderado).
- Monto mínimo del fondo de dinero: VERIFICAR (`validate_fci_subscription` pide aceptar el reglamento primero).

## Scripts y maqueta

- `scripts/generar_snapshot.py`, `scripts/historial.py`, `scripts/mercados.py`: bajan del MCP y la API de IOL los datos
  reales del snapshot (solo consultas, nunca órdenes). Necesitan el cliente de Posta (`POSTA_DIR`).
- `docs/maqueta/onboarding.dc.html`: maqueta interactiva del flujo cliente sin depósito → swipe → mapa → primer paso,
  con los datos reales incrustados. Versión navegable: https://claude.ai/artifact/C4vsRRzDy9zepZ3vwLWT1i
