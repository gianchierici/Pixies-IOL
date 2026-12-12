"""Motor de impacto: qué pasó en el mercado y cómo le pega a ESTA cartera, por tipo de inversión.

Cada sección: Lo nuevo (novedades, máx. 3) → Cómo te afecta (impacto) → Opciones para mantener tu perfil.
Reglas simples y fijas (sin machine learning):
  pesos:    inflación mensual > caución mensual (TNA/12)  → 🔴 bad  (tus pesos pierden poder de compra)
  cer:      hay bonos CER con tasa real > 0               → 🟢 ok   (le ganan a la inflación)
  usd:      algún bono paga en ≤ 45 días                  → 🟢 ok   (cobrás pronto)
  acciones: conservador con acciones                       → 🔴 bad  (no corresponde a su perfil)
            conservador sin acciones                       → info
            movimiento máximo del día < 2%                 → 🟡 warn (sin cambio relevante)
            movimiento ≥ 2%                                → 🟡 warn (con el dato)
Orden de las secciones: primero lo más grave (bad > warn > ok > info), a igual estado la que más pesa en la cartera.
"""
from __future__ import annotations

from .opciones import caucion_mensual, fecha, opciones_para, pct, pesos
from .perfiles import AVISO_LEGAL, Cartera, alineacion, desvios, nombre, objetivo, validar_perfil

ETIQUETAS = {"pesos": "Caución y FCI", "cer": "Bonos que ajustan por inflación (CER)", "usd": "Bonos en dólares",
             "acciones": "Acciones"}
SEVERIDAD = {"bad": 0, "warn": 1, "ok": 2, "info": 3}
DIAS_COBRO_PROXIMO = 45
MOVIMIENTO_RELEVANTE = 0.02
MAX_NOVEDADES = 3


def _ajuste_perfil(tipo: str, cartera: Cartera, perfil: str) -> str:
    d = desvios(cartera.composicion, perfil)[tipo]
    obj = objetivo(perfil)[tipo]
    if abs(d) < 5:
        return f"Tenés {cartera.composicion.get(tipo, 0):.0f}%, en línea con tu perfil ({obj}%)."
    return (f"Tenés {cartera.composicion.get(tipo, 0):.0f}% y tu perfil {nombre(perfil)} sugiere {obj:.0f}%: "
            f"{'te sobran' if d > 0 else 'te faltan'} {abs(d):.0f} puntos.")


# ---------- reglas por tipo (puras) ----------

def seccion_pesos(snap: dict, cartera: Cartera, perfil: str) -> dict:
    tna, ipc = snap["caucion"]["tna"], snap["ipc"]["var"]
    mensual = caucion_mensual(tna)
    monto = cartera.monto("pesos")
    pierde = ipc > mensual
    novedades = [f"La caución paga {pct(tna)} anual: {pct(mensual, 2)} por mes.",
                 f"La inflación del último mes ({snap['ipc'].get('mes', 's/d')}) fue {pct(ipc, 2)}."]
    if pierde:
        perdida = monto * (ipc - mensual)
        impacto = (f"La caución hoy le pierde a la inflación: tus {pesos(monto)} en pesos pierden "
                   f"~{pesos(perdida)} de poder de compra por mes. " + _ajuste_perfil("pesos", cartera, perfil))
    else:
        impacto = (f"La caución le gana a la inflación por {pct(mensual - ipc, 2)} por mes. "
                   + _ajuste_perfil("pesos", cartera, perfil))
    return _seccion("pesos", "bad" if pierde else "ok", cartera, novedades, impacto,
                    [snap.get("fuentes", {}).get("caucion", "MCP"), snap.get("fuentes", {}).get("ipc", "INDEC")],
                    opciones_para("cer" if pierde and objetivo(perfil)["cer"] else "pesos", perfil, snap,
                                  max(monto, 100_000)))


def seccion_cer(snap: dict, cartera: Cartera, perfil: str) -> dict:
    positivos = [b for b in snap.get("cer", []) if b["tir_real"] > 0]
    negativos = [b for b in snap.get("cer", []) if b["tir_real"] <= 0]
    novedades = []
    if positivos:
        mejor = max(positivos, key=lambda b: b["tir_real"])
        novedades.append(f"Los bonos CER pagan inflación + hasta {pct(mejor['tir_real'])} ({mejor['ticker']}).")
    if negativos:
        novedades.append(f"Los más cortos ({', '.join(b['ticker'] for b in negativos[:3])}) pagan menos que la inflación.")
    impacto = ("Protegen tus pesos de la inflación si los tenés hasta el vencimiento. "
               + _ajuste_perfil("cer", cartera, perfil))
    return _seccion("cer", "ok" if positivos else "warn", cartera, novedades, impacto,
                    [snap.get("fuentes", {}).get("cer", "MCP")],
                    opciones_para("cer", perfil, snap, max(cartera.monto("cer"), 100_000)))


def seccion_usd(snap: dict, cartera: Cartera, perfil: str) -> dict:
    bonos = snap.get("usd", [])
    pronto = sorted((b for b in bonos if b.get("dias") is not None and b["dias"] <= DIAS_COBRO_PROXIMO),
                    key=lambda b: b["dias"])
    novedades = []
    if pronto:
        fechas = sorted({b["proximo_pago"] for b in pronto})
        novedades.append(f"Hay pagos de bonos en dólares el {', '.join(fecha(f) for f in fechas[:2])} "
                         f"({', '.join(b['ticker'] for b in pronto[:3])}...).")
    if bonos:
        tirs = [b["tir"] for b in bonos]
        novedades.append(f"Rinden entre {pct(min(tirs))} y {pct(max(tirs))} anual en dólares.")
    novedades.append(f"El dólar MEP está en {pesos(snap['mep'])}.")
    tiene = cartera.composicion.get("usd", 0) > 0
    impacto = ((f"Si tenés estos bonos, cobrás pronto: el pago llega en dólares a tu cuenta. " if pronto and tiene
                else "") + _ajuste_perfil("usd", cartera, perfil))
    return _seccion("usd", "ok" if pronto and tiene else "info", cartera, novedades, impacto,
                    [snap.get("fuentes", {}).get("usd", "MCP"), snap.get("fuentes", {}).get("mep", "MCP")],
                    opciones_para("usd", perfil, snap, max(cartera.monto("usd"), 100_000)))


def seccion_acciones(snap: dict, cartera: Cartera, perfil: str) -> dict:
    acc = snap.get("acciones", [])
    tiene = cartera.composicion.get("acciones", 0) > 0
    fuentes = [snap.get("fuentes", {}).get("acciones", "API REST IOL")]
    if objetivo(perfil)["acciones"] == 0:
        if tiene:
            return _seccion("acciones", "bad", cartera, [],
                            f"Tu perfil {nombre(perfil)} no incluye acciones y tenés {cartera.composicion['acciones']:.0f}% en "
                            "ellas: pueden caer mucho en pocos días.", fuentes, [])
        return _seccion("acciones", "info", cartera, [], "Tu perfil no incluye acciones.", fuentes, [])
    novedades = []
    if acc:
        mayor = max(acc, key=lambda a: abs(a["var"]))
        if abs(mayor["var"]) < MOVIMIENTO_RELEVANTE:
            novedades.append(f"Día tranquilo: ninguna se movió más de {pct(MOVIMIENTO_RELEVANTE, 0)} "
                             f"(la que más, {mayor['ticker']} {'+' if mayor['var'] >= 0 else ''}{pct(mayor['var'], 2)}).")
        else:
            novedades.append(f"{mayor['ticker']} se movió {'+' if mayor['var'] >= 0 else ''}{pct(mayor['var'], 2)} hoy.")
    impacto = _ajuste_perfil("acciones", cartera, perfil)
    return _seccion("acciones", "warn", cartera, novedades, impacto, fuentes,
                    opciones_para("acciones", perfil, snap, max(cartera.monto("acciones"), 100_000)))


def _seccion(tipo, estado, cartera: Cartera, novedades, impacto, fuentes, opciones) -> dict:
    return {"tipo": tipo, "estado": estado, "etiqueta": ETIQUETAS[tipo],
            "peso": cartera.composicion.get(tipo, 0), "monto": round(cartera.monto(tipo), 2),
            "novedades": novedades[:MAX_NOVEDADES], "fuentes": [f for f in fuentes if f], "impacto": impacto,
            "opciones": opciones}


def secciones(snap: dict, cartera: Cartera, perfil: str) -> list[dict]:
    perfil = validar_perfil(perfil)
    s = [seccion_pesos(snap, cartera, perfil), seccion_cer(snap, cartera, perfil),
         seccion_usd(snap, cartera, perfil), seccion_acciones(snap, cartera, perfil)]
    return sorted(s, key=lambda x: (SEVERIDAD[x["estado"]], -x["peso"]))


# ---------- pantalla de inicio ----------

FRASES = {
    ("pesos", "bad"): "Tus pesos en caución le pierden a la inflación.",
    ("pesos", "ok"): "Tus pesos en caución le ganan a la inflación.",
    ("acciones", "bad"): "Tenés acciones y tu perfil no las incluye.",
    ("usd", "ok"): "Se vienen cobros de tus bonos en dólares.",
    ("cer", "ok"): "Los bonos CER protegen de la inflación.",
}


def inicio(snap: dict, perfil: str, cartera: Cartera) -> dict:
    """Respuesta de GET /inicio según el contrato."""
    perfil = validar_perfil(perfil)
    sec = secciones(snap, cartera, perfil)
    alin = alineacion(cartera.composicion, perfil)
    principal = sec[0]
    frase = FRASES.get((principal["tipo"], principal["estado"]), "Semana sin cambios importantes para tu cartera.")
    conclusion = (f"Tu cartera vale {pesos(cartera.total)} y está {alin:.0f}% alineada con tu perfil {nombre(perfil)}. "
                  f"Lo más importante: {frase[0].lower() + frase[1:]}")
    return {"perfil": nombre(perfil), "total": cartera.total, "cartera": cartera.composicion, "alineacion": alin,
            "frase": frase, "conclusion": conclusion, "secciones": sec, "asof": snap.get("asof"),
            "objetivo": objetivo(perfil), "desvios": desvios(cartera.composicion, perfil),
            "aviso": AVISO_LEGAL}
