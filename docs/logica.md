# Lógica del producto (rama `feat/logica`)

Funciones puras: reciben el snapshot de mercado (`mercado.get_snapshot()`, contrato en `docs/contratos.md`) y
devuelven el JSON de cada endpoint. No hacen llamadas de red: se pueden usar con
`backend/datos/snapshot_ejemplo.json` hasta que esté la parte de datos.

| Endpoint | Función | Devuelve |
|---|---|---|
| `GET /inicio?perfil=` | `impacto.inicio(snap, perfil, cartera)` | `{perfil, total, cartera, alineacion, frase, conclusion, secciones, asof, aviso}` |
| `GET /explorar?perfil=&riesgoso=` | `opciones.explorar(perfil, snap, monto, riesgoso)` | `{opciones, riesgosas, aviso}` |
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

## Campos del snapshot que usa la lógica

`asof`, `caucion.tna`, `ipc.var` (decimal mensual), `ipc.mes`, `mep`,
`usd[]: {ticker, ley: NY|AR, tir, dur, proximo_pago, dias}`, `cer[]: {ticker, tir_real, vto, dur}`,
`acciones[]: {ticker, precio, var}`, `fuentes{}` (texto de la fuente de cada bloque, se muestra en las tarjetas).
Tasas en decimal (0.20 = 20%). Ojo: `get_caucion_rates` del MCP la devuelve en % (20): dividir por 100.

## Decisiones para revisar con el equipo

- "Duplicá en N días" suma como señal (+30) **y** como tasa (100% en N días, +40): sin eso "Duplicá tu plata en 30 días"
  daba 30 puntos = verde.
- Caución mensual = TNA / 12 (así se informa); la ganancia de la tarjeta usa días/365.
- Opciones por perfil: duración máxima 1,5 / 3 años (conservador / moderado) y, en dólares, solo ley Nueva York para conservador.
- Señales por palabras: "clave" o "depositá" pueden dar falsos positivos en mensajes legítimos (suman, no deciden solos).
