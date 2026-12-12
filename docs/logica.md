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
| `GET /seguimiento?perfil=` | `seguimiento.revisar(clave, leer, snap, store, perfil, ahora, swipe)` | `{estado, direccion, dias, evidencia, texto, avisar, sugerencia?, recordatorio?}` |
| `GET /categoria?perfil=` | `categorias.categoria(observaciones, perfil, snap, swipe)` | `{nombre, base, mapa, escalones, opciones, aviso}` |
| `GET /incentivos?ahorro=&dias=` | `incentivos.todos(snap, swipe, ahorro, dias)` | `[{id, titulo, texto, fuente, aviso, ...}]` |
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

## Seguimiento periódico y recategorización (`catalogo`, `comportamiento`, `seguimiento`, `categorias`)

1. **Una lectura por día por usuario**, después del cierre: `get_portfolio` + `get_activities` desde el día
   siguiente a la lectura anterior (2 llamadas de solo lectura; nunca órdenes). `seguimiento.toca_leer` hace de caché.
   `leer(desde, hasta) -> (portfolio, actividades)` lo arma la parte de datos con el cliente MCP.
2. `comportamiento.observar` arma una **Observacion** sin datos personales: % por tipo y por rubro, nivel de riesgo
   real por rubro (1 Quieto … 5 Montaña rusa, según la peor caída de `get_price_history`), compras del período por rubro
   y ventas > 5% debajo del precio de compra. Se guarda en `.datos_usuarios/<hash>.json` (en `.gitignore`;
   clave = sha256 del id con la sal `SEGUIMIENTO_SAL`).
3. `seguimiento.evaluar`: `en_linea` · `observando` (hay desvío, todavía no sostenido) · `recategorizar`
   (≥ 4 lecturas en 35 días, 75% hacia el mismo lado, desde hace ≥ 21 días). Vender en baja cuenta como "más conservador".
   Avisa como máximo una vez cada 30 días. La sugerencia trae el link al test oficial, la categoría y nuevas opciones.
4. `categorias.categoria`: nombre a medida ("Prudente, audaz en Tecnología de EE.UU."), mapa por rubro contra lo que
   aceptó en el swipe (`comodo` / `por_encima` / `no_entiende`), **escalones** (un instrumento más movido y uno más
   tranquilo del mismo rubro) y 3 opciones para elegir: perfil del test, el observado y el a medida.
   No cambia el perfil regulatorio: para eso hay que rehacer el test de IOL.
5. Rubros: tabla fija en `catalogo.TICKERS` (el MCP no da sector). Lo que no está, por `get_asset_info.type`.

## Incentivos al primer depósito (`incentivos.py`, también dentro de `POST /primer-paso`)

`fantasma` (lo que habría hecho $10.000 en lo que eligió desde el 01/09) · `cobro` (próximo pago de un bono en
dólares con sus ahorros) · `costo` (lo que perdió por inflación desde que abrió la cuenta) · `tasas` (fondo de dinero
vs. caución vs. BADLAR vs. inflación) · `misiones` (checklist; el depósito desbloquea seguimiento y categoría).
Si no invirtió, el job diario devuelve `recordatorio`: uno solo, los días 1, 3, 7, 14, 21 y 30.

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
- VERIFICAR los nombres de campos de `positions` y `operations` del MCP con una cuenta que tenga operaciones
  (la de prueba no tiene): los adaptadores de `comportamiento.py` aceptan varias variantes.
- Umbrales del seguimiento (21 días, 75%, aviso cada 30 días) y cortes de nivel (1/5/15/30% de caída): a calibrar.
- Monto mínimo del fondo de dinero: VERIFICAR (`validate_fci_subscription` pide aceptar el reglamento primero).

## Scripts y maqueta

- `scripts/generar_snapshot.py`, `scripts/historial.py`, `scripts/mercados.py`: bajan del MCP y la API de IOL los datos
  reales del snapshot (solo consultas, nunca órdenes). Necesitan el cliente de Posta (`POSTA_DIR`).
- `docs/maqueta/onboarding.dc.html`: maqueta interactiva del flujo cliente sin depósito → swipe → mapa → primer paso,
  con los datos reales incrustados. Versión navegable: https://claude.ai/artifact/C4vsRRzDy9zepZ3vwLWT1i
