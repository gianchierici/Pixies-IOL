"""Simulación hacia atrás: ¿qué tan acertadas habrían sido las recomendaciones de la API para cada perfil?

Cómo se arma (sin mirar el futuro):
  1. Se elige una fecha pasada D (por defecto, hace 6 meses).
  2. En D se aplican LAS MISMAS reglas de opciones.opciones_para / perfiles.OBJETIVOS, con datos que existían en D:
       pesos     → fondo de dinero IOLCAMA (la caución no tiene historial en el MCP; es su reemplazo más parecido)
       usd       → TIR y duración calculadas en D con el precio de D y el cronograma de pagos; se filtra por ley y
                   duración máxima del perfil y se toman las 2 de mayor TIR (igual que la API hoy)
       cer       → bonos CER cero cupón (TZX/X) que vencían dentro de la duración máxima del perfil; se toman los 2
                   de vencimiento más largo (con la curva CER con pendiente positiva, son los de mayor tasa real)
       acciones  → GGAL e YPFD (las dos primeras del snapshot, como la API), solo si el perfil las incluye
  3. Se compra en D y se mantiene hasta hoy (sin rebalancear). Los cupones y amortizaciones de los bonos se cobran
     y quedan en dólares (no se reinvierten).
  4. Se compara con: dejar la plata quieta, fondo de dinero, dólar MEP e inflación (INDEC).

Qué se considera "acertada":
  - le ganó a la inflación (rendimiento real > 0),
  - su peor caída quedó dentro de lo que acepta el perfil (TOLERANCIA),
  - los perfiles quedaron ordenados: más riesgo → más caída posible (coherencia entre perfiles),
  - y por bono: la TIR que "prometía" en D contra lo que rindió de verdad (anualizado, en dólares).

Datos: MCP de IOL (get_price_history, get_fixed_income_analytics, get_yield_curve) e INDEC. Solo lectura.
Limitaciones (se muestran en la respuesta): pagos pasados reconstruidos con el cronograma; sin comisiones.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from .opciones import DURACION_MAX, LEYES
from .perfiles import OBJETIVOS, PERFILES

TOLERANCIA = {"conservador": 0.05, "moderado": 0.15, "agresivo": 0.30}   # peor caída aceptable por perfil
FONDO_PESOS = "IOLCAMA"
ACCIONES_REGLA = ["GGAL", "YPFD"]
MEP_ARS, MEP_USD = "AL30", "AL30D"
N_OPCIONES = 2
NOTAS = [
    "Se aplican las reglas de la API con los datos que había en la fecha de inicio: no se usa información posterior.",
    "Pesos: fondo de dinero IOLCAMA en lugar de caución (la caución no tiene historial en el MCP).",
    "CER: solo bonos cero cupón; se eligen los de vencimiento más largo dentro del perfil (aproxima la mayor tasa real).",
    "Bonos en dólares: los pagos entre la fecha de inicio y hoy se reconstruyen con el cronograma (misma frecuencia y "
    "monto del próximo pago).",
    "Compra en la fecha de inicio y se mantiene hasta hoy, sin comisiones ni rebalanceo. No es recomendación de inversión.",
]


# ---------- fechas y series ----------

def sumar_meses(d: date, m: int) -> date:
    y, mes = divmod(d.month - 1 + m, 12)
    y += d.year
    mes += 1
    return date(y, mes, min(d.day, calendar.monthrange(y, mes)[1]))


def ajustar_splits(s: list[tuple[str, float]]) -> tuple[list[tuple[str, float]], list[str]]:
    """Detecta splits (el precio se divide o multiplica por un entero de un día para otro, ±4%) y ajusta los
    precios anteriores, como hacen los gráficos ajustados. Devuelve la serie ajustada y las fechas de split."""
    precios = [p for _, p in s]
    splits = []
    for i in range(len(precios) - 1, 0, -1):
        r = precios[i] / precios[i - 1]
        for k in range(2, 21):
            if abs(r * k - 1) < 0.04:            # split k:1 (el precio se divide por k)
                factor = 1 / k
            elif abs(r / k - 1) < 0.04:          # contrasplit 1:k
                factor = k
            else:
                continue
            precios[:i] = [x * factor for x in precios[:i]]
            splits.append(s[i][0])
            break
    return [(f, p) for (f, _), p in zip(s, precios)], sorted(splits)


def serie(barras: list[dict]) -> list[tuple[str, float]]:
    s = sorted((b["date"], b["close"]) for b in barras if b.get("close", 0) > 0)
    return ajustar_splits(s)[0]


def precio_en(s: list[tuple[str, float]], d: str, max_dias: int = 10) -> float | None:
    """Último cierre en o antes de d (si no es más viejo que max_dias)."""
    ant = None
    for f, p in s:
        if f > d:
            break
        ant = (f, p)
    if not ant or (date.fromisoformat(d) - date.fromisoformat(ant[0])).days > max_dias:
        return None
    return ant[1]


# ---------- bonos ----------

def flujos(cashflow: list[dict], desde: str, emision: str | None = None) -> list[tuple[str, float]]:
    """Pagos (fecha, monto por 100 nominales originales) posteriores a `desde`: los futuros del MCP y los pasados
    reconstruidos hacia atrás con la misma frecuencia y el monto del próximo pago (nunca antes de la emisión)."""
    desde = max(desde, (emision or "")[:10])
    fut = sorted(((c["date"][:10], c["cash_flow"]) for c in cashflow if c.get("cash_flow")), key=lambda x: x[0])
    if not fut:
        return []
    if len(fut) >= 2:
        a, b = date.fromisoformat(fut[0][0]), date.fromisoformat(fut[1][0])
        periodo = max(1, round((b.year - a.year) * 12 + (b.month - a.month)))
    else:
        periodo = 6
    pasados, k = [], 1
    primero = date.fromisoformat(fut[0][0])
    while True:
        f = sumar_meses(primero, -periodo * k)
        if f.isoformat() <= desde:
            break
        pasados.append((f.isoformat(), fut[0][1]))
        k += 1
    return sorted(pasados) + [x for x in fut if x[0] > desde]


def tir(precio: float, pagos: list[tuple[str, float]], d: str) -> float | None:
    """TIR anual efectiva (bisección) de comprar a `precio` en d y cobrar `pagos`."""
    d0 = date.fromisoformat(d)
    t = [((date.fromisoformat(f) - d0).days / 365, m) for f, m in pagos if f > d]
    if not t or precio <= 0:
        return None

    def vp(r):
        return sum(m / (1 + r) ** x for x, m in t) - precio
    lo, hi = -0.9, 5.0
    if vp(lo) * vp(hi) > 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if vp(lo) * vp(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def duracion_mod(r: float, pagos: list[tuple[str, float]], d: str) -> float:
    d0 = date.fromisoformat(d)
    t = [((date.fromisoformat(f) - d0).days / 365, m) for f, m in pagos if f > d]
    vp = sum(m / (1 + r) ** x for x, m in t)
    return sum(x * m / (1 + r) ** x for x, m in t) / vp / (1 + r) if vp else 0.0


# ---------- selección con las reglas de la API ----------

def seleccion(perfil: str, d: str, datos: dict) -> dict[str, list[dict]]:
    obj = OBJETIVOS[perfil]
    out: dict[str, list[dict]] = {"pesos": [], "cer": [], "usd": [], "acciones": []}
    if precio_en(datos["series"].get(FONDO_PESOS, []), d):
        out["pesos"] = [{"ticker": FONDO_PESOS, "moneda": "ARS"}]
    if obj["usd"]:
        cands = []
        for b in datos["usd"]:
            p = precio_en(datos["series"].get(b["ticker"], []), d)
            pagos = flujos(b["cashflow"], d, b.get("emision"))
            r = tir(p, pagos, d) if p else None
            if r is None:
                continue
            dur = duracion_mod(r, pagos, d)
            if b["ley"] in LEYES[perfil] and dur <= DURACION_MAX[perfil]:
                cands.append({"ticker": b["ticker"], "moneda": "USD", "tir_prometida": r, "dur": round(dur, 2),
                              "ley": b["ley"], "pagos": pagos})
        out["usd"] = sorted(cands, key=lambda x: -x["tir_prometida"])[:N_OPCIONES]
    if obj["cer"]:
        d0 = date.fromisoformat(d)
        cands = []
        for b in datos["cer"]:
            if not b.get("vto") or not b["ticker"].startswith(("TZX", "X")):
                continue
            anios = (date.fromisoformat(b["vto"]) - d0).days / 365
            if 30 / 365 < anios <= DURACION_MAX[perfil] and precio_en(datos["series"].get(b["ticker"], []), d):
                cands.append({"ticker": b["ticker"], "moneda": "ARS", "vto": b["vto"], "dur": round(anios, 2)})
        out["cer"] = sorted(cands, key=lambda x: -x["dur"])[:N_OPCIONES]
    if obj["acciones"]:
        out["acciones"] = [{"ticker": t, "moneda": "ARS"} for t in ACCIONES_REGLA
                           if precio_en(datos["series"].get(t, []), d)]
    return out


# ---------- simulación ----------

def _mep(datos: dict, f: str) -> float | None:
    a, b = precio_en(datos["series"].get(MEP_ARS, []), f), precio_en(datos["series"].get(MEP_USD, []), f)
    return a / b if a and b else None


def inflacion(ipc: list[tuple[str, float]], desde: str, hasta: str) -> float | None:
    """Inflación entre dos fechas con el índice mensual del INDEC (interpolado dentro del mes y, después del último
    dato, extendido con la última variación mensual)."""
    if len(ipc) < 2:
        return None
    meses = {m[:7]: v for m, v in ipc}
    ult_var = ipc[-1][1] / ipc[-2][1] - 1

    def indice(d: str) -> float:
        dd = date.fromisoformat(d)
        m = dd.strftime("%Y-%m")
        base_mes, extra = m, 0
        while base_mes not in meses:                      # después del último dato publicado
            dd2 = sumar_meses(date.fromisoformat(base_mes + "-01"), -1)
            base_mes, extra = dd2.strftime("%Y-%m"), extra + 1
            if extra > 24:
                raise ValueError("sin datos de inflación")
        v = meses[base_mes] * (1 + ult_var) ** extra
        sig = sumar_meses(date.fromisoformat(m + "-01"), 1).strftime("%Y-%m")
        g = (meses[sig] / meses[m] - 1) if (sig in meses and m in meses) else ult_var
        return v * (1 + g) ** ((dd.day - 1) / 30)
    return indice(hasta) / indice(desde) - 1


def _caida_max(valores: list[float]) -> float:
    pico, dd = valores[0], 0.0
    for v in valores:
        pico = max(pico, v)
        dd = min(dd, v / pico - 1)
    return dd


def simular(perfil: str, desde: str, hasta: str, monto: float, datos: dict) -> dict:
    sel = seleccion(perfil, desde, datos)
    obj = dict(OBJETIVOS[perfil])
    for t in ("cer", "usd", "acciones"):                 # si no hay opciones de un tipo, ese % queda en pesos
        if obj[t] and not sel[t]:
            obj["pesos"] += obj[t]
            obj[t] = 0
    mep0 = _mep(datos, desde)
    posiciones = []
    for tipo, items in sel.items():
        for it in items:
            peso = obj[tipo] / 100 / len(items)
            if not peso:
                continue
            s = datos["series"][it["ticker"]]
            p0 = precio_en(s, desde)
            m = monto * peso
            unidades = (m / mep0) / p0 if it["moneda"] == "USD" else m / p0
            posiciones.append({**it, "tipo": tipo, "peso": round(peso * 100, 1), "monto": m, "unidades": unidades,
                               "p0": p0})
    fechas = sorted({f for t in (FONDO_PESOS, MEP_USD) for f, _ in datos["series"].get(t, []) if desde <= f <= hasta})
    valores = []
    for f in fechas:
        mep = _mep(datos, f) or mep0
        v = 0.0
        for p in posiciones:
            precio = precio_en(datos["series"][p["ticker"]], f, 30) or p["p0"]
            if p["moneda"] == "USD":
                cobrado = sum(mo for fp, mo in p.get("pagos", []) if desde < fp <= f)
                v += p["unidades"] * (precio + cobrado) * mep
            else:
                v += p["unidades"] * precio
        valores.append(v)
    mep1 = _mep(datos, hasta) or mep0
    dias = (date.fromisoformat(hasta) - date.fromisoformat(desde)).days or 1
    detalle = []
    for p in posiciones:
        p1 = precio_en(datos["series"][p["ticker"]], hasta, 30) or p["p0"]
        cobrado = sum(mo for fp, mo in p.get("pagos", []) if desde < fp <= hasta)
        if p["moneda"] == "USD":
            r_usd = (p1 + cobrado) / p["p0"] - 1
            r_ars = (1 + r_usd) * mep1 / mep0 - 1
            anual = (1 + r_usd) ** (365 / dias) - 1
        else:
            r_ars, r_usd, anual = p1 / p["p0"] - 1, None, None
        detalle.append({"ticker": p["ticker"], "tipo": p["tipo"], "peso": p["peso"], "rend_ars": round(r_ars, 4),
                        "rend_usd": None if r_usd is None else round(r_usd, 4),
                        "tir_prometida": round(p["tir_prometida"], 4) if p.get("tir_prometida") is not None else None,
                        "rend_anual_usd": None if anual is None else round(anual, 4),
                        "cobrado_usd_cada_100": round(cobrado, 2) if p["moneda"] == "USD" else None,
                        "dur": p.get("dur")})
    rend = valores[-1] / monto - 1 if valores else 0.0
    return {"perfil": perfil, "desde": desde, "hasta": hasta, "objetivo": obj, "rend": round(rend, 4),
            "caida_max": round(_caida_max(valores), 4) if valores else 0.0, "valor_final": round(valores[-1], 2) if valores else monto,
            "instrumentos": detalle, "serie": [round(v / monto * 100, 2) for v in valores], "fechas": fechas}


def referencias(desde: str, hasta: str, fechas: list[str], datos: dict) -> dict:
    s = datos["series"]
    f0 = precio_en(s.get(FONDO_PESOS, []), desde)
    mep0 = _mep(datos, desde)
    out = {"quieta": {"nombre": "Dejarla quieta", "serie": [100.0] * len(fechas), "rend": 0.0}}
    if f0:
        ser = [round((precio_en(s[FONDO_PESOS], f) or f0) / f0 * 100, 2) for f in fechas]
        out["fondo"] = {"nombre": "Solo fondo de dinero (IOLCAMA)", "serie": ser, "rend": round(ser[-1] / 100 - 1, 4)}
    if mep0:
        ser = [round((_mep(datos, f) or mep0) / mep0 * 100, 2) for f in fechas]
        out["mep"] = {"nombre": "Dólar MEP", "serie": ser, "rend": round(ser[-1] / 100 - 1, 4)}
    return out


def evaluar(resultados: dict[str, dict], infl: float | None) -> dict:
    ev = {}
    for p, r in resultados.items():
        real = (1 + r["rend"]) / (1 + infl) - 1 if infl is not None else None
        dentro = -r["caida_max"] <= TOLERANCIA[p]
        prom = [i for i in r["instrumentos"] if i["tir_prometida"] is not None]
        ev[p] = {"rend_real": None if real is None else round(real, 4), "le_gano_a_la_inflacion": None if real is None else real > 0,
                 "caida_dentro_del_perfil": dentro, "tolerancia": TOLERANCIA[p],
                 "promesas": [{"ticker": i["ticker"], "prometia": i["tir_prometida"], "rindio": i["rend_anual_usd"],
                               "cumplio": i["rend_anual_usd"] is not None and i["rend_anual_usd"] >= i["tir_prometida"] * 0.8}
                              for i in prom]}
        aciertos = [ev[p]["le_gano_a_la_inflacion"], dentro] + [x["cumplio"] for x in ev[p]["promesas"]]
        aciertos = [a for a in aciertos if a is not None]
        ev[p]["puntaje"] = round(100 * sum(aciertos) / len(aciertos)) if aciertos else None
    caidas = [-resultados[p]["caida_max"] for p in PERFILES if p in resultados]
    coherente = all(caidas[i] <= caidas[i + 1] + 0.005 for i in range(len(caidas) - 1))
    return {"perfiles": ev, "coherencia": coherente,
            "coherencia_texto": ("Los perfiles quedaron ordenados: más riesgo, más caída posible." if coherente else
                                 "Los perfiles no quedaron ordenados por riesgo en este período: revisar las reglas.")}


def _texto(perfil: str, r: dict, ev: dict, infl: float | None, refs: dict) -> str:
    from .opciones import pct
    e = ev["perfiles"][perfil]
    partes = [f"Si hace {r['dias']} días hubieras seguido las recomendaciones para un perfil {perfil}, hoy tendrías "
              f"{'+' if r['rend'] >= 0 else '−'}{pct(abs(r['rend']))} en pesos"]
    if infl is not None:
        partes.append(f" ({'+' if e['rend_real'] >= 0 else '−'}{pct(abs(e['rend_real']))} después de la inflación)")
    partes.append(f". Su peor caída fue {pct(-r['caida_max'])}: "
                  + ("dentro de lo que acepta tu perfil." if e["caida_dentro_del_perfil"]
                     else f"más de lo que acepta tu perfil ({pct(TOLERANCIA[perfil], 0)})."))
    if "fondo" in refs:
        mejor = r["rend"] > refs["fondo"]["rend"]
        partes.append(f" {'Le ganó' if mejor else 'Le perdió'} al fondo de dinero solo ({pct(refs['fondo']['rend'])}).")
    return "".join(partes)


def correr(perfil: str, meses: int, monto: float, datos: dict, hoy: date) -> dict:
    hasta = (hoy - timedelta(days=1)).isoformat()             # último cierre completo
    desde_d = sumar_meses(hoy, -meses)
    # primer día con datos desde la fecha pedida
    fechas_fondo = [f for f, _ in datos["series"].get(FONDO_PESOS, []) if f >= desde_d.isoformat()]
    if not fechas_fondo:
        raise ValueError("No hay historial suficiente en el MCP para ese período.")
    desde = fechas_fondo[0]
    res = {p: simular(p, desde, hasta, monto, datos) for p in PERFILES}
    infl = inflacion(datos.get("ipc", []), desde, hasta)
    fechas = res[perfil]["fechas"]
    refs = referencias(desde, hasta, fechas, datos)
    ev = evaluar(res, infl)
    dias = (date.fromisoformat(hasta) - date.fromisoformat(desde)).days
    for r in res.values():
        r["dias"] = dias
        r.pop("fechas")
    notas = NOTAS + [f"{t}: precios ajustados por split del {', '.join(f[8:10] + '/' + f[5:7] for f in fs)}."
                     for t, fs in datos.get("splits", {}).items()]
    return {"perfil": perfil, "desde": desde, "hasta": hasta, "dias": dias, "monto": monto,
            "inflacion": None if infl is None else round(infl, 4), "fechas": fechas, "resultados": res,
            "referencias": refs, "evaluacion": ev, "texto": _texto(perfil, res[perfil], ev, infl, refs),
            "notas": notas, "aviso": "Simulación con datos pasados: no asegura resultados futuros. "
                                     "No es recomendación de inversión."}


# ---------- datos desde el MCP ----------

def datos_desde_mcp(c, meses: int, hoy: date, ipc_serie: list[tuple[str, float]]) -> dict:
    """Baja lo necesario del MCP (con caché): curvas de hoy (para saber qué bonos hay y su ley), cronogramas,
    historiales de precios. ~50 llamadas la primera vez; después salen de la caché."""
    desde = sumar_meses(hoy, -13).isoformat()     # siempre 13 meses: una sola bajada sirve para 3, 6, 9 o 12
    hasta = hoy.isoformat()
    usd = []
    for ley, curva in (("NY", "usd-ley-nueva-york"), ("AR", "usd-ley-argentina")):
        for p in c.llamar("get_yield_curve", {"curve_id": curva}).get("points", []):
            if p.get("state") == "fitted":
                usd.append({"ticker": p["ticker"], "ley": ley})
    cer = [{"ticker": p["ticker"], "vto": (p.get("maturity_date") or "")[:10] or None}
           for p in c.llamar("get_yield_curve", {"curve_id": "ars-cer-soberana"}).get("points", [])
           if p.get("state") == "fitted"]
    analiticas = c.varias([("get_fixed_income_analytics", {"ticker": b["ticker"]}) for b in usd])
    for b, a in zip(usd, analiticas):
        b["cashflow"] = a.get("cashflow", []) if isinstance(a, dict) else []
        b["emision"] = ((a.get("calculation_inputs") or {}).get("issue_date") or "")[:10] if isinstance(a, dict) else ""
    tickers = ([b["ticker"] for b in usd] + [b["ticker"] for b in cer if b["ticker"].startswith(("TZX", "X"))]
               + [FONDO_PESOS, MEP_ARS, MEP_USD] + ACCIONES_REGLA)
    tickers = list(dict.fromkeys(tickers))
    hist = c.varias([("get_price_history", {"symbol": t, "market": "BCBA", "from_date": desde, "to_date": hasta})
                     for t in tickers])
    series, splits = {}, {}
    bonos = {b["ticker"] for b in usd} | {b["ticker"] for b in cer}
    for t, h in zip(tickers, hist):
        if isinstance(h, dict) and h.get("bars"):
            crudo = sorted((b["date"], b["close"]) for b in h["bars"] if b.get("close", 0) > 0)
            # bonos y MEP sin ajuste: sus saltos son pagos de cupón, no splits (ojo: YPFD termina en D y es acción)
            es_bono = t in bonos or t in (MEP_ARS, MEP_USD)
            series[t], sp = (crudo, []) if es_bono else ajustar_splits(crudo)
            if sp:
                splits[t] = sp
    return {"usd": usd, "cer": cer, "series": series, "ipc": ipc_serie, "splits": splits}
