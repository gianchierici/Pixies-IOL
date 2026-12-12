"""Mis inversiones: qué está pasando con CADA cosa que tenés y cuánto le pega a tu cartera, en pesos.

Por cada tenencia (o saldo sin invertir) se arma una tarjeta con:
  - hoy: variación del día y cuánto ganaste/perdiste en pesos (get_asset_quote)
  - lo que viene: próximo pago del bono y cuánto cobrarías (get_yield_curve / get_next_corporate_events)
  - cómo te afecta: frases simples según el tipo (bono en dólares, CER, acción, CEDEAR, fondo, plata quieta)
Y para toda la cartera, ESCENARIOS con números (sin predecir nada, solo "si pasa X, a tu cartera le pasa Y"):
  - sube el riesgo país 1 punto      → bonos en dólares caen ~duración %
  - suben las tasas reales 1 punto   → bonos CER caen ~duración %
  - el dólar MEP sube 10%            → dólares, bonos en dólares y CEDEARs suben ~10% en pesos
  - la inflación del mes es 1 punto más alta → la plata en pesos (quieta o en fondo/caución) pierde 1% más
  - las acciones repiten su peor caída de los últimos meses
Fórmulas a la vista; datos del MCP de IOL (solo lectura), INDEC y BCRA. No es recomendación de inversión.
"""
from __future__ import annotations

from .catalogo import RUBROS, clasificar
from .opciones import dolares, fecha, pct, pesos

AVISO = "Escenarios para entender tu cartera, no predicciones. No es recomendación de inversión."
DIAS_PAGO = 60                     # se muestran los pagos de los próximos 60 días
SUBA_MEP = 0.10
PUNTO = 0.01


def _bono_usd(t: str, snap: dict) -> dict | None:
    return next((b for b in snap.get("usd", []) if b["ticker"] in (t, t + "D")), None)


def _bono_cer(t: str, snap: dict) -> dict | None:
    return next((b for b in snap.get("cer", []) if b["ticker"] == t), None)


def _accion(t: str, snap: dict) -> dict | None:
    return next((a for a in snap.get("acciones", []) if a["ticker"] == t), None)


def _fondo(t: str, snap: dict) -> dict | None:
    return next((f for f in snap.get("fci", []) if f["ticker"] == t), None)


def _signo(x: float) -> str:
    return ("+" if x >= 0 else "−") + pct(abs(x), 2)


def _pesos_signo(x: float) -> str:
    return ("+" if x >= 0 else "−") + pesos(abs(x))


def enriquecer(tickers: list[str], snap: dict, cliente=None) -> dict:
    """Datos extra del MCP para lo que no está en el snapshot (con caché del cliente). Sin cliente: nada."""
    extra = {"quotes": {}, "historial": {}, "descripciones": {}, "eventos": {}}
    if cliente is None:
        return extra
    from datetime import date, timedelta
    from .mercado import historial as calc_historial
    hoy = date.today()
    for t in tickers:
        k = clasificar(t, snap)
        if k["tipo"] == "acciones" and not _accion(t, snap):
            q = cliente.varias([("get_asset_quote", {"symbol": t, "market": "BCBA", "term": "t1"})])[0]
            if isinstance(q, dict) and q.get("trade"):
                extra["quotes"][t] = {"precio": q["trade"]["lot_price"]["value"],
                                      "var": (q["trade"].get("variation") or 0) / 100}
        if t not in snap.get("historial", {}):
            h = cliente.varias([("get_price_history", {"symbol": t, "market": "BCBA",
                                                       "from_date": (hoy - timedelta(days=100)).isoformat(),
                                                       "to_date": hoy.isoformat()})])[0]
            if isinstance(h, dict) and h.get("bars"):
                x = calc_historial(h["bars"], hoy.isoformat())
                if x:
                    extra["historial"][t] = x
        if t not in snap.get("descripciones", {}):
            i = cliente.varias([("get_asset_info", {"symbol": t, "market": "BCBA"})])[0]
            if isinstance(i, dict):
                extra["descripciones"][t] = i.get("description")
        e = cliente.varias([("get_next_corporate_events", {"ticker": t})])[0]
        if isinstance(e, dict) and (e.get("next_ex_date") or e.get("next_payment_date")):
            extra["eventos"][t] = e
    return extra


def tarjeta(t: str, valor: float, total: float, snap: dict, extra: dict) -> dict:
    """Tarjeta de una tenencia: hoy, lo que viene, cómo te afecta y su aporte a cada escenario."""
    k = clasificar(t, snap)
    h = snap.get("historial", {}).get(t) or extra["historial"].get(t)
    desc = snap.get("descripciones", {}).get(t) or extra["descripciones"].get(t) or t
    ipc, mep = snap["ipc"]["var"], snap["mep"]
    hoy, viene, afecta = [], [], []
    esc = {"riesgo_pais": 0.0, "tasas_reales": 0.0, "mep": 0.0, "inflacion": 0.0, "acciones": 0.0}
    var_dia = None

    if (b := _bono_usd(t, snap)):
        tipo_txt = f"Bono en dólares (ley {'Nueva York' if b['ley'] == 'NY' else 'argentina'})"
        hoy.append(f"Rinde {pct(b['tir'])} anual en dólares si el país paga.")
        if b.get("dias") is not None and b["dias"] <= DIAS_PAGO and b.get("pago_proximo") and b.get("precio"):
            cobro = valor / mep / b["precio"] * b["pago_proximo"]
            viene.append(f"Paga el {fecha(b['proximo_pago'])} (en {b['dias']} días): cobrarías ~{dolares(cobro)} "
                         "entre intereses y devolución de capital.")
        afecta.append(f"Si sube el riesgo país 1 punto, su precio cae ~{pct(b['dur'] / 100)}: "
                      f"{_pesos_signo(-valor * b['dur'] * PUNTO)} para vos.")
        afecta.append("Está en dólares: si sube el MEP, en pesos vale más.")
        esc["riesgo_pais"] = -valor * b["dur"] * PUNTO
        esc["mep"] = valor * SUBA_MEP
    elif (b := _bono_cer(t, snap)):
        tipo_txt = "Bono que ajusta por inflación (CER)"
        hoy.append(f"Paga la inflación + {pct(b['tir_real'])} anual. Vence el {fecha(b.get('vto'))}.")
        mes = snap["ipc"].get("mes") or ""
        mes = f"{mes[5:7]}/{mes[:4]}" if len(mes) == 7 else "el último mes"
        afecta.append(f"La inflación de {mes} fue {pct(ipc, 2)}: tu bono ajusta "
                      f"~{_pesos_signo(valor * ipc)} por mes, además de la tasa.")
        afecta.append(f"Si las tasas reales suben 1 punto, su precio cae ~{pct(b['dur'] / 100)}: "
                      f"{_pesos_signo(-valor * b['dur'] * PUNTO)} (si lo tenés hasta el vencimiento, no te afecta).")
        esc["tasas_reales"] = -valor * b["dur"] * PUNTO
    elif (f := _fondo(t, snap)):
        mensual = (1 + f["rend_diario"]) ** 30 - 1
        en_usd = f.get("moneda") == "USD"
        tipo_txt = "Fondo en dólares" if en_usd else "Fondo de dinero en pesos"
        hoy.append(f"Rinde ~{pct(mensual, 2)} por mes ({_pesos_signo(valor * mensual)} por mes para vos).")
        if en_usd:
            afecta.append("Está en dólares: si sube el MEP, en pesos vale más.")
            esc["mep"] = valor * SUBA_MEP
        else:
            real = mensual - ipc
            afecta.append(f"Contra la inflación ({pct(ipc, 2)}) {'gana' if real >= 0 else 'pierde'} "
                          f"{pct(abs(real), 2)} por mes: {_pesos_signo(valor * real)} de poder de compra.")
            esc["inflacion"] = -valor * PUNTO
    else:
        q = _accion(t, snap) or extra["quotes"].get(t)
        cedear = k["mercado"] == "cedears"
        tipo_txt = "CEDEAR (empresa de EE.UU.)" if cedear else "Acción argentina"
        if q:
            var_dia = q["var"]
            hoy.append(f"Hoy {_signo(var_dia)}: {_pesos_signo(valor * var_dia)} en tu tenencia.")
        if h:
            hoy.append(f"En los últimos meses: {_signo(h['rend_periodo'])}.")
            caida = max(0.0, -h["peor_caida_periodo"])
            if caida > 0.005:
                afecta.append(f"Si repitiera su peor caída de estos meses (−{pct(caida)}), perderías "
                              f"~{pesos(valor * caida)}.")
                esc["acciones"] = -valor * caida
        if cedear:
            afecta.append("Sigue al precio en dólares de la empresa: si sube el MEP, en pesos sube parecido.")
            esc["mep"] = valor * SUBA_MEP
        else:
            afecta.append(f"Es del rubro {RUBROS[k['rubro']][1].lower()}: lo que pasa en ese sector la mueve.")
    if t in extra["eventos"]:
        e = extra["eventos"][t]
        viene.append(f"Evento corporativo: fecha de corte {fecha(e.get('next_ex_date'))}, "
                     f"pago {fecha(e.get('next_payment_date'))}.")
    return {"ticker": t, "nombre": desc, "tipo": k["tipo"], "tipo_txt": tipo_txt, "rubro": RUBROS[k["rubro"]][1],
            "nivel": k["nivel"], "nivel_nombre": k["nivel_nombre"], "valor": round(valor, 2),
            "peso": round(100 * valor / total, 1) if total else 0, "var_dia": var_dia,
            "impacto_dia": round(valor * var_dia, 2) if var_dia is not None else None,
            "hoy": hoy, "viene": viene, "afecta": afecta, "escenarios": esc}


def _saldo(nombre: str, valor: float, total: float, snap: dict, en_usd: bool) -> dict:
    ipc, tna = snap["ipc"]["var"], snap.get("caucion", {}).get("tna", 0)
    if en_usd:
        afecta = ["No rinde nada mientras esté quieto, pero sigue al dólar: si sube el MEP, en pesos vale más.",
                  f"Un bono en dólares de corto plazo rinde hoy {pct(min((b['tir'] for b in snap.get('usd', []) if b['ley'] == 'NY'), default=0))} anual o más."]
        esc = {"riesgo_pais": 0.0, "tasas_reales": 0.0, "mep": valor * SUBA_MEP, "inflacion": 0.0, "acciones": 0.0}
    else:
        afecta = [f"Quieta pierde la inflación: ~{pesos(valor * ipc)} de poder de compra por mes ({pct(ipc, 2)}).",
                  f"En caución ganaría ~{pesos(valor * tna / 12)} por mes ({pct(tna)} anual)."]
        esc = {"riesgo_pais": 0.0, "tasas_reales": 0.0, "mep": 0.0, "inflacion": -valor * PUNTO, "acciones": 0.0}
    return {"ticker": nombre, "nombre": nombre, "tipo": "usd" if en_usd else "pesos",
            "tipo_txt": "Saldo sin invertir", "rubro": "Plata disponible", "nivel": 1, "nivel_nombre": "Quieto",
            "valor": round(valor, 2), "peso": round(100 * valor / total, 1) if total else 0, "var_dia": None,
            "impacto_dia": None, "hoy": [], "viene": [], "afecta": afecta, "escenarios": esc}


ESCENARIOS = {
    "riesgo_pais": "Sube el riesgo país 1 punto",
    "tasas_reales": "Suben las tasas reales en pesos 1 punto",
    "mep": f"El dólar MEP sube {pct(SUBA_MEP, 0)}",
    "inflacion": "La inflación del mes es 1 punto más alta",
    "acciones": "Las acciones repiten su peor caída de estos meses",
}


def analizar(posiciones: list[dict], saldo_ars: float, saldo_usd_ars: float, snap: dict, extra: dict | None = None,
             origen: str = "tu cuenta de IOL") -> dict:
    """posiciones = [{ticker, valor}] en pesos. Devuelve tarjetas, escenarios y un resumen para la web."""
    extra = extra or {"quotes": {}, "historial": {}, "descripciones": {}, "eventos": {}}
    total = sum(p["valor"] for p in posiciones) + saldo_ars + saldo_usd_ars
    tarjetas = [tarjeta(p["ticker"], p["valor"], total, snap, extra) for p in posiciones if p["valor"] > 0]
    if saldo_ars > 0:
        tarjetas.append(_saldo("Pesos sin invertir", saldo_ars, total, snap, False))
    if saldo_usd_ars > 0:
        tarjetas.append(_saldo("Dólares sin invertir", saldo_usd_ars, total, snap, True))
    escenarios = []
    for k, nombre in ESCENARIOS.items():
        monto = sum(t["escenarios"][k] for t in tarjetas)
        if abs(monto) < 1:
            continue
        quienes = sorted((t for t in tarjetas if abs(t["escenarios"][k]) >= 1), key=lambda t: -abs(t["escenarios"][k]))
        escenarios.append({"id": k, "nombre": nombre, "monto": round(monto, 2),
                           "pct": round(monto / total, 4) if total else 0,
                           "por": [{"ticker": t["ticker"], "monto": round(t["escenarios"][k], 2)} for t in quienes[:4]]})
    escenarios.sort(key=lambda e: -abs(e["monto"]))
    dia = [t for t in tarjetas if t["impacto_dia"] is not None]
    hoy_total = sum(t["impacto_dia"] for t in dia)
    proximos = [{"ticker": t["ticker"], "texto": v} for t in tarjetas for v in t["viene"]]
    if escenarios:
        e = escenarios[0]
        frase = (f"Lo que más mueve tu cartera: «{e['nombre'].lower()}» → {_pesos_signo(e['monto'])} "
                 f"({_signo(e['pct'])}).")
    else:
        frase = "Tu cartera no tiene exposiciones fuertes a los escenarios que medimos."
    return {"origen": origen, "total": round(total, 2), "tarjetas": sorted(tarjetas, key=lambda t: -t["valor"]),
            "escenarios": escenarios, "hoy": {"monto": round(hoy_total, 2), "con_dato": len(dia)},
            "proximos": proximos, "frase": frase, "sin_inversiones": not posiciones, "asof": snap.get("asof"),
            "fuentes": "MCP de IOL (cotizaciones, curvas, historial, eventos), INDEC (inflación), BCRA",
            "aviso": AVISO}
