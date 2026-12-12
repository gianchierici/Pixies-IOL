# Copiloto Inversor · Los Pixies (HackaIOL 2026)

Una app que mira el mercado **a través de tu perfil inversor y de tu cartera real de IOL**. Te explica en
criollo qué pasó hoy y cómo te afecta, y si todavía no invertiste te ayuda a dar el primer paso.

Usa el **MCP de IOL** solo para consultar (acceso de solo lectura). **Nunca opera, compra, vende ni mueve
plata**: para eso siempre está la app de IOL. Es información de mercado según tu perfil, no una
recomendación de inversión.

---

## Cómo ejecutarla

Requisito: **Python 3.11 o más nuevo** ([python.org](https://www.python.org/downloads/); al instalarlo,
marcá "Add python.exe to PATH").

1. **Doble clic en `iniciar.bat`.**
   - La primera vez crea el entorno `.venv` e instala las dependencias (tarda 1 o 2 minutos).
   - Levanta el servidor y abre la app en el navegador: **http://127.0.0.1:8000**.
   - Dejá abierta la ventana negra: si la cerrás, se cierra la app.
2. **Iniciá sesión con tu cuenta de IOL.** Arriba a la derecha, tocá **"Conectar mi cuenta IOL"**.
   Se abre el login oficial de IOL: entrás con tu usuario y aceptás el acceso de **solo lectura**.
   Al volver, arriba dice **"Cuenta IOL conectada"**.
   - Tu clave la ves solo vos en la página de IOL; la app nunca la ve.
   - El permiso se guarda en la carpeta `.iol_mcp/` de tu compu (no se sube al repo). Para sacarlo,
     tocá **"Desconectar"**.
   - Sin conectar, la app igual funciona con una **cartera de ejemplo** y datos reales del MCP del 12/12.

> La primera vez que conectás la cuenta, la app trae los datos en vivo del MCP en segundo plano (1 o 2
> minutos: el MCP atiende de a una consulta). Mientras tanto muestra el último dato bueno; arriba dice
> *"Trayendo datos en vivo del MCP de IOL…"* y la pantalla se actualiza sola cuando llegan.

Sin el `.bat` (Mac, Linux o a mano):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # en Mac/Linux: .venv/bin/python
.venv/Scripts/python -m uvicorn backend.api:app --port 8000   # web en /, API en /docs
```

---

## El flujo de la app, paso a paso

### 1. Mi perfil: lo primero que pregunta

Cada vez que abrís la app, lo primero es **"¿Cuál es tu perfil inversor?"**:

| Perfil | Qué significa | Cartera que sugiere |
|---|---|---|
| **Conservador** | Priorizás no perder. | 50% pesos · 25% CER · 25% dólares · 0% acciones |
| **Moderado** | Querés crecer de a poco, aceptando algunas subas y bajas. | 25% pesos · 25% CER · 35% dólares · 15% acciones |
| **Agresivo** | Buscás el mayor crecimiento y aceptás caídas fuertes. | 10% pesos · 10% CER · 40% dólares · 40% acciones |

Elegí el perfil que te dio **el test oficial de IOL**. Si no lo sabés, o sentís que no te representa, tocá
**"Armá tu mapa a medida"** (paso 5).

**Todo lo que ves después cambia según el perfil.** Lo podés cambiar cuando quieras: desde el botón
**"Perfil …"** de arriba o con los botones Conservador / Moderado / Agresivo del inicio. Probá cambiarlo
con la misma cartera para ver cómo cambia la app.

### 2. Inicio: tu día, según tu perfil

De arriba hacia abajo:

1. **Si tu cuenta está en $0**, primero aparece un bloque que te invita a depositar:
   - lo que te cuesta esperar (con la inflación del INDEC);
   - tu primer paso con $10.000;
   - dos razones con datos reales: lo que habría pasado si invertías hace 3 meses y el próximo cobro de
     un bono en dólares;
   - el botón **"Quiero depositar"**.
2. **Mi cuenta de IOL**: total, plata sin invertir, plata invertida y tus posiciones. Cada posición
   muestra su rubro y qué tan movida es, del 1 (Quieto) al 5 (Montaña rusa), según su peor caída real.
3. **Lo más importante**: una frase con lo que más pesa hoy en tu cartera. Por ejemplo: *"Tus pesos en
   caución le pierden a la inflación"*.
4. **Tu cartera contra tu perfil**:
   - para cada tipo de inversión, una barra con lo que **tenés** y una marca con lo que **sugiere tu
     perfil**;
   - la diferencia: *"te sobran 27 puntos"*, *"te faltan 25"* o *"en línea"*;
   - arriba, el % de alineación.
5. **Noticias del día · IOL Research**: la app baja el reporte diario público *"Noticias de Mercado"* de
   IOL. Lo ordena según cuánto te toca y debajo de cada noticia agrega **"Cómo te afecta"**:
   - **Te toca directo**: la noticia nombra algo que tenés. Ejemplo: *"tenés NVDA ($600.000)…"*.
   - **En tu cartera**: tenés plata en ese tipo de inversión. Ejemplo: *"Tenés 35% en bonos en dólares:
     subieron, esa parte vale más hoy"*.
   - **En tu perfil**: no lo tenés, pero tu perfil lo incluye.
   - **No afecta a tu perfil**: queda al final, plegada. Ejemplo: las noticias de acciones para un
     conservador.

   Los textos y los números de las noticias son de IOL, sin cambios; el "cómo te afecta" lo arma la app.
   Con **"Leer la noticia de IOL"** ves el texto completo, y el título lleva al reporte original.
6. **Tu cartera, parte por parte**: una sección por tipo de inversión, ordenada de lo más urgente a lo
   menos urgente. Cada una tiene:
   - **Lo nuevo**: los datos del día. Ejemplo: la caución al 20% anual contra una inflación de 2,17% por
     mes.
   - **Cómo te afecta**.
   - **Opciones para mantener tu perfil**: tarjetas con qué es, cuánto ganás, qué puede salir mal y
     cuándo tenés la plata, todo con datos reales.

> **Ver con una cartera de ejemplo / Ver con mi cuenta**: con la cuenta conectada podés alternar entre tu
> cartera real y una de ejemplo.

### 3. Mis inversiones

Una tarjeta por cada cosa que tenés (y por la plata sin invertir):
- **Hoy**: cuánto se movió y cuánto ganaste o perdiste en pesos.
- **Lo que viene**: el próximo pago de tus bonos y cuánto cobrarías.
- **Cómo te afecta**: explicado según el tipo de inversión.

Además, **escenarios con números** para toda la cartera (*"si pasa X, a tu cartera le pasa Y"*): sube el
riesgo país, suben las tasas, el dólar MEP sube 10%, la inflación viene más alta, las acciones repiten su
peor caída. Son para entender la cartera, no predicciones.

### 4. Explorar

Muestra las opciones que entran en tu perfil: caución, bonos CER, bonos en dólares y acciones, cada una
con su tarjeta. Si tildás **"Ver también opciones de perfiles más arriesgados"**, aparece un escalón más
de riesgo, con aviso.

### 5. Mi mapa: tu perfil, mercado por mercado

Un perfil no siempre refleja lo que querés: podés ser conservador en pesos y animarte con CEDEARs. Acá
respondés con **inversiones reales**: cada tarjeta muestra cuánto rinde, su **peor caída real desde el
1/9** y cuánto habrías visto si ponías $100.000.

| Botón | Qué pasa |
|---|---|
| **Lo compraría** | Te muestra algo **más movido** del mismo mercado. |
| **No lo compraría** | Te muestra algo **más tranquilo**. |
| **No lo entiendo** | Te explica ese mercado en criollo y sigue con el próximo. |

Recorre 6 mercados: pesos (fondos, tasa fija), CER, dólares (fondo, AO27, GD30, AO29), bonos de empresas
(ON), CEDEARs (SPY, XLP, QQQ, NVDA) y acciones argentinas. Al final te muestra **tu mapa**: en cada
mercado, si te animás y hasta qué caída, si es "para aprender" o si por ahora no.

- Si marcaste "No lo entiendo" en un mercado, te muestra **lo que sugiere IOL Research** ahí.
- Si no entendiste nada, te muestra la cartera oficial **"Inversiones más estables"** de IOL Research,
  con sus porcentajes y datos reales.

El mapa no reemplaza el test oficial de IOL, que es obligatorio.

### 6. Primer depósito

Pensado para quien abrió la cuenta y todavía no depositó:

- **Cuánto tenés quieto** y **hace cuántos días abriste la cuenta**: con eso calcula lo que perdiste por
  inflación.
- **Tu primer paso**: $10.000 en algo que **elegiste vos** en el mapa, con lo que ganarías en un mes y si
  le gana a la inflación. Si no le gana, lo dice.
- **Más razones para empezar**:
  - lo que habría pasado si invertías hace 3 meses;
  - el próximo cobro de un bono;
  - una tabla que compara tasas (fondo de dinero, caución, plazo fijo e inflación);
  - misiones para avanzar.
- **Depositar en IOL**: el depósito lo hacés siempre en IOL; la app no mueve plata.

### 7. Seguimiento

Compara lo que **declarás** (tu perfil) con lo que **hacés** (tu cartera y tus operaciones, leídas una
vez por día).

- Si durante semanas invertís distinto, por ejemplo vendés en baja o comprás cosas más movidas, te sugiere
  **rehacer el test oficial**.
- Te muestra tu **categoría a medida**. Ejemplo: *"Prudente, audaz en Tecnología de EE.UU."*.
- Te ofrece escalones: un instrumento más movido y otro más tranquilo del mismo rubro.

Hay casos de demo para ver cómo reacciona según cómo invierte cada persona y cuántas semanas pasan.

### 8. Simulación

**"¿Qué tan acertadas fueron las recomendaciones?"**: elegís desde cuándo (3 a 12 meses) y un monto, y la
app simula con el **historial real del MCP** cómo le habría ido a la cartera de cada perfil. La primera vez
tarda hasta un minuto y medio, porque baja el historial; después queda guardado.

Arriba, **el plan con tu plata**: si seguís las recomendaciones de la web con el saldo real de tu cuenta,
cuánto ganarías en N meses, con los supuestos a la vista y un escenario "si sale mal". Lo compara con dejar
la plata quieta y con ponerla toda en caución. Es una simulación: no se mueve nada.

### 9. Prueba real (cuenta de la hackathon)

Ejecuta los planes de la web con la **plata ficticia de la hackathon**: 3 carteras en paralelo
(conservador, moderado y agresivo), cada una con un tercio de tus pesos y de tus dólares.

1. **Fijá el plan** con tu saldo de ahora. Todavía no se envía nada.
2. Para cada orden, apretá el botón: la app la **valida** con el MCP (`validate_order` /
   `validate_caucion`).
3. IOL te devuelve un **link de confirmación de un solo uso** y la confirmás vos en IOL.

**La app nunca envía órdenes sola** y si IOL responde con el flujo automático, no se manda nada. Para
validar órdenes, la conexión tiene que estar en modo **"confirmar operaciones"**; en solo lectura IOL no lo
permite. El botón *"Cambiar modo en IOL"* te lleva a cambiarlo. Después, la pantalla compara el valor de
cada cartera con lo que se proyectaba y con haber dejado la plata quieta.

---

## Qué datos usa

| Dato | De dónde sale |
|---|---|
| Curvas de bonos en dólares y CER, caución, cotizaciones, historial de precios, fondos | **MCP de IOL** (solo lectura) |
| Tu saldo, posiciones y operaciones | **MCP de IOL** (`get_portfolio`, `get_activities`), con tu cuenta conectada |
| Inflación | INDEC (apis.datos.gob.ar) |
| Dólar oficial, BADLAR, reservas | API del BCRA v4 |
| Noticias del día | IOL Research, reporte diario *"Noticias de Mercado"* (página pública) |
| Carteras sugeridas | IOL Research, *"Portafolios sugeridos Argentina – Diciembre 2026"* |

Cuidado de la API: caché por herramienta, ritmo mínimo entre llamadas, el snapshot se renueva cada 5
minutos en segundo plano y las noticias se bajan como mucho una vez por hora.

## Estructura

```
iniciar.bat          ejecutar la app (Windows)
backend/api.py       API FastAPI + sirve la web
backend/iol_mcp.py   cliente del MCP de IOL (OAuth, solo lectura)
backend/mercado.py   snapshot de mercado (MCP + BCRA + INDEC)
backend/cuenta.py    tu cuenta real
backend/perfiles.py  perfiles, objetivos y alineación
backend/impacto.py   cómo afecta el mercado a cada parte de tu cartera
backend/opciones.py  tarjetas en criollo
backend/noticias.py  noticias diarias de IOL Research y "cómo te afecta"
backend/swipe.py     mapa a medida por mercado
backend/primer_paso.py, incentivos.py   primer depósito
backend/seguimiento.py, comportamiento.py, categorias.py, catalogo.py   seguimiento y categoría a medida
backend/simulacion.py   simulación hacia atrás
backend/plan.py      plan con tu plata (proyección con el saldo real)
backend/mis_inversiones.py   cada tenencia y escenarios
backend/ejecucion.py prueba real: plan, validación y link de confirmación (nunca place_*)
frontend/index.html  la web
docs/                contratos y detalle de cada parte
tests/               pytest
```

Tests: `.venv/Scripts/python -m pytest -q`.

---

*Prototipo hecho en la hackathon de IOL. No es un sitio oficial de IOL. Información de mercado según tu
perfil; no es recomendación de inversión.*
