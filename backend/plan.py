"""Plan con tu plata: si seguís las recomendaciones de la web con el saldo REAL de tu cuenta, ¿cuánto ganarías?

1. Saldo: pesos y dólares de tu cuenta (MCP get_portfolio). Nada se mueve: es una simulación.
2. Plan: los % del perfil (perfiles.OBJETIVOS) y los MISMOS instrumentos que muestra la web (opciones.opciones_para).
   Los dólares que ya tenés van primero a la parte en dólares; si sobran o faltan, se compran/venden a MEP.
3. Proyección a N meses, con supuestos a la vista:
     caución .......... la tasa de hoy se mantiene (interés simple, renovando)
     bonos CER ........ inflación igual al último dato del INDEC + la tasa real que da IOL
                        (MCP simulate_fixed_income_by_amount: nominales y cobro al vencimiento)
     bonos en dólares . rinden su TIR en dólares (MCP simulate_fixed_income_by_amount: nominales, cobros)
     acciones ......... base: precio sin cambios (no proyectamos subas)
     dólar MEP ........ base: igual que hoy
   Escenario "si sale mal": riesgo país +2 puntos, tasas reales +1 punto, acciones repiten su peor caída de los
   últimos meses. Se compara con dejar la plata quieta y con ponerla toda en caución.
Sin comisiones ni impuestos. No es recomendación de inversión.
"""
from __future__ import annotations

from .opciones import dolares, opciones_para, pct, pesos
from .perfiles import OBJETIVOS, PerfilGranular, nombre, objetivo, validar_perfil

HORIZONTES = (1, 3, 6, 12)
AVISO = ("Simulación con los datos de hoy y supuestos a la vista: no asegura resultados. Sin comisiones ni impuestos. "
         "No es recomendación de inversión. No se envía ninguna orden.")
SUPUESTOS = [
    "Caución: la tasa de hoy se mantiene y se renueva.",
    "Bonos CER: la inflación sigue igual al último dato del INDEC; la tasa real es la que calcula IOL hoy.",
    "Bonos en dólares: rinden su TIR de hoy en dólares; el dólar MEP queda igual.",
    "Acciones: en el escenario base no proyectamos subas ni bajas.",
    "Si sale mal: el riesgo país sube 2 puntos, las tasas reales suben 1 punto y las acciones repiten su peor caída "
    "de los últimos meses.",
]


def _sim_bono(cliente, ticker: str, monto: float, moneda: str) -> dict | None:
    """Simulación oficial de IOL (no crea órdenes). None si no hay cliente o falla."""
    if cliente is None:
        return None
    r = cliente.varias([("simulate_fixed_income_by_amount",
                         {"ticker": ticker, "amount": round(monto, 2), "currency": moneda})])[0]
    return r if isinstance(r, dict) and "nominals" in r else None


def armar(perfil, saldo_ars: float, saldo_usd: float, snap: dict, cliente=None) -> dict:
    """El plan: qué comprar y cuánto, con los saldos reales."""
    perfil = validar_perfil(perfil)
    mep = snap["mep"]
    total = saldo_ars + saldo_usd * mep
    obj = dict(objetivo(perfil))
    lineas = []
    for tipo in ("pesos", "cer", "usd", "acciones"):
        monto_tipo = total * obj[tipo] / 100
        if monto_tipo <= 0:
            continue
        ops = opciones_para(tipo, perfil, snap, monto_tipo)
        if tipo == "pesos":
            ops = ops[:1]
        if not ops:                                    # sin opciones de ese tipo: queda en caución
            obj["pesos"] += obj[tipo]
            continue
        for o in ops:
            lineas.append({"ticker": o["nombre"], "tipo": tipo, "monto": monto_tipo / len(ops), "tarjeta": o})
    # si no quedó caución y sobró % para pesos, agregarla
    if not any(l["tipo"] == "pesos" for l in lineas) and obj["pesos"] > 0:
        c = opciones_para("pesos", perfil, snap, total * obj["pesos"] / 100)
        if c:
            lineas.append({"ticker": c[0]["nombre"], "tipo": "pesos", "monto": total * obj["pesos"] / 100, "tarjeta": c[0]})

    usd_necesario = sum(l["monto"] for l in lineas if l["tipo"] == "usd") / mep
    cambio = usd_necesario - saldo_usd                 # >0 comprás dólares MEP, <0 vendés
    for l in lineas:
        b = next((x for x in snap.get("usd", []) if x["ticker"] == l["ticker"]), None)
        c = next((x for x in snap.get("cer", []) if x["ticker"] == l["ticker"]), None)
        l["moneda"] = "USD" if b else "ARS"
        l["monto_usd"] = round(l["monto"] / mep, 2) if b else None
        l["peso"] = round(100 * l["monto"] / total, 1) if total else 0
        if b:
            l["bono"] = {"tir": b["tir"], "dur": b["dur"], "proximo_pago": b.get("proximo_pago")}
            l["iol"] = _sim_bono(cliente, l["ticker"], l["monto_usd"], "USD_MEP")
        elif c:
            l["bono"] = {"tir_real": c["tir_real"], "dur": c["dur"], "vto": c.get("vto")}
            l["iol"] = _sim_bono(cliente, l["ticker"], l["monto"], "ARS")
        else:
            l["iol"] = None
    return {"perfil": nombre(perfil), "total": round(total, 2), "saldo_ars": saldo_ars, "saldo_usd": saldo_usd,
            "mep": mep, "objetivo": obj, "lineas": lineas,
            "cambio": {"usd": round(cambio, 2), "texto": (
                f"Comprás ~{dolares(cambio)} a dólar MEP con pesos." if cambio > 1 else
                f"Vendés ~{dolares(-cambio)} a dólar MEP para invertir en pesos." if cambio < -1 else
                "Usás los dólares que ya tenés.")}}


def _rend_linea(l: dict, meses: int, snap: dict, mal: bool) -> float:
    """Rendimiento en pesos de una línea del plan a `meses` meses."""
    ipc, dias = snap["ipc"]["var"], meses * 30
    if l["tipo"] == "pesos":
        return snap["caucion"]["tna"] * dias / 365
    if l["tipo"] == "cer":
        r = (1 + ipc) ** meses * (1 + l["bono"]["tir_real"]) ** (meses / 12) - 1
        return r - (l["bono"]["dur"] * 0.01 if mal else 0)
    if l["tipo"] == "usd":
        r = (1 + l["bono"]["tir"]) ** (meses / 12) - 1
        return r - (l["bono"]["dur"] * 0.02 if mal else 0)
    if l["tipo"] == "acciones":
        if not mal:
            return 0.0
        h = snap.get("historial", {}).get(l["ticker"])
        return h["peor_caida_periodo"] if h else -0.30
    return 0.0


def proyectar(plan: dict, snap: dict) -> dict:
    ipc = snap["ipc"]["var"]
    total, ars, usd_ars = plan["total"], plan["saldo_ars"], plan["saldo_usd"] * plan["mep"]
    tna = snap["caucion"]["tna"]
    horizontes = []
    for m in HORIZONTES:
        infl = (1 + ipc) ** m - 1
        base = sum(l["monto"] * _rend_linea(l, m, snap, False) for l in plan["lineas"])
        mal = sum(l["monto"] * _rend_linea(l, m, snap, True) for l in plan["lineas"])
        quieta = 0.0                                   # nominal: los pesos no crecen y el MEP queda igual
        caucion = total * tna * m * 30 / 365
        real = lambda g: (total + g) / (1 + infl) - total            # noqa: E731 — ganancia en pesos de hoy
        horizontes.append({
            "meses": m, "inflacion": round(infl, 4),
            "base": {"ganancia": round(base, 2), "pct": round(base / total, 4), "real": round(real(base), 2)},
            "si_sale_mal": {"ganancia": round(mal, 2), "pct": round(mal / total, 4), "real": round(real(mal), 2)},
            "quieta": {"ganancia": quieta, "real": round(real(quieta), 2),
                       "texto": f"Tus pesos pierden la inflación; los dólares quedan iguales"},
            "todo_caucion": {"ganancia": round(caucion, 2), "real": round(real(caucion), 2)},
            "vs_quieta": round(real(base) - real(quieta), 2),
            "por_linea": [{"ticker": l["ticker"], "ganancia": round(l["monto"] * _rend_linea(l, m, snap, False), 2)}
                          for l in plan["lineas"]],
        })
    return {"horizontes": horizontes, "supuestos": SUPUESTOS}


def resumen(plan: dict, proy: dict, meses: int = 12) -> str:
    h = next(x for x in proy["horizontes"] if x["meses"] == meses)
    return (f"Con tus {pesos(plan['saldo_ars'])} y {dolares(plan['saldo_usd'])}, si seguís el plan {plan['perfil']} "
            f"durante {meses} {'mes' if meses == 1 else 'meses'} ganarías ~{pesos(h['base']['ganancia'])} "
            f"({pct(h['base']['pct'])}). Contra dejarla quieta, son ~{pesos(h['vs_quieta'])} más de poder de compra. "
            f"Si sale mal: {'+' if h['si_sale_mal']['ganancia'] >= 0 else '−'}{pesos(abs(h['si_sale_mal']['ganancia']))}.")


def para_web(plan: dict, proy: dict) -> dict:
    lineas = []
    for l in plan["lineas"]:
        iol = l.get("iol") or {}
        x = {"ticker": l["ticker"], "tipo": l["tipo"], "monto": round(l["monto"], 2), "monto_usd": l["monto_usd"],
             "peso": l["peso"], "moneda": l["moneda"], "que_es": l["tarjeta"]["que_es"],
             "riesgo": l["tarjeta"]["riesgo"], "cuando": l["tarjeta"]["cuando"], "fuente": l["tarjeta"]["fuente"]}
        if iol:
            prox = iol.get("next_payment") or {}
            x["iol"] = {"nominales": iol.get("nominals"), "tir": iol.get("tir"),
                        "total_a_cobrar": iol.get("total_to_collect"), "ganancia_total": iol.get("gain"),
                        "ganancia_total_pct": iol.get("gain_pct"), "vencimiento": (iol.get("maturity_date") or "")[:10],
                        "proximo_pago": {"fecha": (prox.get("date") or "")[:10], "monto": prox.get("amount")},
                        "moneda_pago": iol.get("payment_currency"),
                        "fuente": "MCP simulate_fixed_income_by_amount (simulación de IOL, no crea órdenes)"}
        lineas.append(x)
    return {**{k: plan[k] for k in ("perfil", "total", "saldo_ars", "saldo_usd", "mep", "objetivo", "cambio")},
            "lineas": lineas, **proy, "resumen": resumen(plan, proy), "aviso": AVISO}
