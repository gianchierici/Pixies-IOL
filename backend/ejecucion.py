"""Prueba real con la plata ficticia de la hackathon: ejecutar los planes de la web y medir qué pasa.

- Tres carteras en paralelo (conservador, moderado, agresivo), cada una con 1/3 de los pesos y 1/3 de los dólares.
- Sin cambiar de moneda: los pesos van a lo que se compra en pesos (caución, CER, acciones) con los % del perfil
  entre esos tipos, y los dólares a los bonos en dólares que elige el perfil (ley y duración máxima).
- Instrumentos: los mismos que recomienda la web (opciones.opciones_para).
- Cada orden se VALIDA con el MCP (validate_order / validate_caucion) solo cuando la persona aprieta el botón.
  En modo "confirmar operaciones" IOL devuelve un link de un solo uso: la persona confirma en IOL. La app nunca
  llama a place_*; si IOL responde con el flujo automático, la orden NO se envía.
- El registro (qué se pidió, a qué precio de referencia, cuándo) queda en .datos_usuarios/ejecucion.json.
- Resultados: valor de cada cartera con los precios de ahora (MCP) contra lo que proyectábamos y contra haber
  dejado la plata quieta, prorrateado por el tiempo transcurrido.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

from .opciones import opciones_para, pct, pesos
from .perfiles import OBJETIVOS, PERFILES

ARCHIVO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".datos_usuarios", "ejecucion.json")
MINIMO_ORDEN = {"ARS": 10_000, "USD": 10}
TIPOS_ARS = ("pesos", "cer", "acciones")


# ---------- plan ejecutable ----------

def _ref(ticker: str, tipo: str, snap: dict) -> tuple[float | None, str]:
    """Precio de referencia (por 100 nominales en bonos, por acción en acciones) y moneda."""
    if tipo == "usd":
        b = next((x for x in snap.get("usd", []) if x["ticker"] == ticker), None)
        return (b or {}).get("precio"), "USD"
    if tipo == "cer":
        b = next((x for x in snap.get("cer", []) if x["ticker"] == ticker), None)
        return (b or {}).get("precio"), "ARS"
    if tipo == "acciones":
        a = next((x for x in snap.get("acciones", []) if x["ticker"] == ticker), None)
        return (a or {}).get("precio"), "ARS"
    return None, "ARS"


def armar(saldo_ars: float, saldo_usd: float, snap: dict) -> dict:
    """Las tres carteras con sus órdenes (todavía sin validar)."""
    carteras = {}
    ars, usd = saldo_ars / 3, saldo_usd / 3
    for perfil in PERFILES:
        obj = OBJETIVOS[perfil]
        peso_ars = {t: obj[t] for t in TIPOS_ARS if obj[t] > 0}
        tot = sum(peso_ars.values())
        ordenes = []
        for tipo, w in peso_ars.items():
            monto = ars * w / tot
            ops = opciones_para(tipo, perfil, snap, monto)
            ops = ops[:1] if tipo == "pesos" else ops
            if not ops:
                continue
            for o in ops:
                ordenes.append(_orden(perfil, tipo, o["nombre"], monto / len(ops), snap))
        if usd > 0:
            ops = opciones_para("usd", perfil, snap, usd * snap["mep"])
            for o in ops:
                ordenes.append(_orden(perfil, "usd", o["nombre"], usd / len(ops), snap))
        carteras[perfil] = {"perfil": perfil, "ars": round(ars, 2), "usd": round(usd, 2),
                            "ordenes": [o for o in ordenes if o["monto"] >= MINIMO_ORDEN[o["moneda"]]]}
    return {"carteras": carteras, "mep": snap["mep"], "caucion": snap["caucion"], "creado": datetime.now().isoformat()}


def _orden(perfil: str, tipo: str, ticker: str, monto: float, snap: dict) -> dict:
    precio, moneda = _ref(ticker, tipo, snap)
    oid = f"{perfil}:{tipo}:{ticker}"
    if tipo == "pesos":
        dias = snap["caucion"].get("dias") or 1
        args = {"amount": round(monto, 2), "days": dias, "currency": "ARS", "caucion_type": "colocadora",
                "rationale": "Prueba del plan " + perfil + " del Copiloto con plata ficticia de la hackathon"}
        return {"id": oid, "cartera": perfil, "tipo": tipo, "ticker": "CAUCION", "nombre": f"Caución a {dias} día(s)",
                "monto": round(monto, 2), "moneda": "ARS", "herramienta": "validate_caucion", "args": args,
                "precio_ref": None, "unidades": None, "tna": snap["caucion"]["tna"], "estado": "pendiente"}
    args = {"asset": ticker, "market": "BCBA", "side": "buy", "type": "market", "settlement_term": "t1",
            "amount": round(monto, 2),
            "rationale": "Prueba del plan " + perfil + " del Copiloto con plata ficticia de la hackathon"}
    unidades = (monto / precio * (100 if tipo in ("usd", "cer") else 1)) if precio else None
    return {"id": oid, "cartera": perfil, "tipo": tipo, "ticker": ticker, "nombre": ticker, "monto": round(monto, 2),
            "moneda": moneda, "herramienta": "validate_order", "args": args, "precio_ref": precio,
            "unidades": unidades, "estado": "pendiente"}


# ---------- registro ----------

def cargar(ruta: str = ARCHIVO) -> dict | None:
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def guardar(reg: dict, ruta: str = ARCHIVO) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)


def ordenes(reg: dict) -> list[dict]:
    return [o for c in reg["carteras"].values() for o in c["ordenes"]]


# ---------- validar (botón de la persona) ----------

def interpretar(resp: dict) -> dict:
    """Respuesta de validate_* → estado de la orden. Nunca ejecuta."""
    if not isinstance(resp, dict) or resp.get("error"):
        return {"estado": "error", "mensaje": (resp or {}).get("mensaje") if isinstance(resp, dict) else str(resp)}
    if resp.get("confirmation_url"):
        return {"estado": "a_confirmar", "url": resp["confirmation_url"], "vence": resp.get("expires_at")}
    if resp.get("validation_id"):
        return {"estado": "modo_automatico",
                "mensaje": "Tu conexión está en modo automático: la app no ejecuta órdenes sola. Cambiá a "
                           "'confirmar operaciones' para recibir el link de confirmación."}
    if resp.get("valid") is False or resp.get("messages") or resp.get("validation_messages"):
        msgs = resp.get("messages") or resp.get("validation_messages") or []
        texto = "; ".join(m.get("message", str(m)) if isinstance(m, dict) else str(m) for m in msgs) or "Orden inválida"
        return {"estado": "invalida", "mensaje": texto}
    if resp.get("requires_ddjj"):
        return {"estado": "invalida", "mensaje": "IOL pide una declaración jurada para esta orden."}
    return {"estado": "error", "mensaje": str(resp)[:300]}


def validar(reg: dict, cliente, cartera: str | None = None) -> list[dict]:
    """Valida las órdenes pendientes (o con error/vencidas) de una cartera o de todas. Una llamada por orden."""
    hechas = []
    for o in ordenes(reg):
        if cartera and o["cartera"] != cartera:
            continue
        if o["estado"] in ("confirmada", "a_confirmar") and not _vencida(o):
            continue
        r = interpretar(cliente.validar(o["herramienta"], o["args"]))
        o.update(r)
        o["validada"] = datetime.now().isoformat()
        hechas.append({"id": o["id"], **r})
    return hechas


def _vencida(o: dict) -> bool:
    if o["estado"] != "a_confirmar" or not o.get("vence"):
        return False
    try:
        return datetime.fromisoformat(o["vence"].replace("Z", "+00:00")).timestamp() < datetime.now().timestamp()
    except ValueError:
        return False


def marcar_confirmada(reg: dict, oid: str, snap: dict) -> bool:
    """La persona confirmó en IOL: se toma el precio y el MEP de ahora como punto de partida."""
    for o in ordenes(reg):
        if o["id"] == oid and o["estado"] != "confirmada":
            o["estado"] = "confirmada"
            o["confirmada"] = datetime.now().isoformat()
            o["mep_inicio"] = snap["mep"]
            p = _precio_ahora(o, snap) if o["tipo"] != "pesos" else None
            if p:
                o["precio_ref"] = p
                o["unidades"] = o["monto"] / p * (100 if o["tipo"] in ("usd", "cer") else 1)
            return True
    return False


# ---------- resultados ----------

def _precio_ahora(o: dict, snap: dict) -> float | None:
    return _ref(o["ticker"], o["tipo"], snap)[0]


def _valor(o: dict, snap: dict, ahora: datetime) -> tuple[float, float]:
    """(valor inicial en pesos, valor actual en pesos) de una orden confirmada."""
    mep0, mep = o.get("mep_inicio") or snap["mep"], snap["mep"]
    if o["tipo"] == "pesos":
        d = (ahora - datetime.fromisoformat(o["confirmada"])).total_seconds() / 86400
        return o["monto"], o["monto"] * (1 + o["tna"] * d / 365)
    p = _precio_ahora(o, snap) or o["precio_ref"]
    if not o.get("unidades") or not p:
        v0 = o["monto"] * (mep0 if o["moneda"] == "USD" else 1)
        return v0, v0
    factor = 100 if o["tipo"] in ("usd", "cer") else 1
    if o["moneda"] == "USD":
        return o["monto"] * mep0, o["unidades"] * p / factor * mep
    return o["monto"], o["unidades"] * p / factor


def _esperado(o: dict, snap: dict, dias: float) -> float:
    """Lo que proyectábamos para esta orden en `dias` días (mismos supuestos que plan.py)."""
    ipc = snap["ipc"]["var"]
    if o["tipo"] == "pesos":
        return o["tna"] * dias / 365
    if o["tipo"] == "cer":
        b = next((x for x in snap.get("cer", []) if x["ticker"] == o["ticker"]), {"tir_real": 0})
        return (1 + ipc) ** (dias / 30) * (1 + b["tir_real"]) ** (dias / 365) - 1
    if o["tipo"] == "usd":
        b = next((x for x in snap.get("usd", []) if x["ticker"] == o["ticker"]), {"tir": 0})
        return (1 + b["tir"]) ** (dias / 365) - 1
    return 0.0


def resultados(reg: dict, snap: dict, ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now()
    ipc = snap["ipc"]["var"]
    out = {}
    for perfil, c in reg["carteras"].items():
        conf = [o for o in c["ordenes"] if o["estado"] == "confirmada"]
        filas, v0, v1, esp = [], 0.0, 0.0, 0.0
        for o in conf:
            a, b = _valor(o, snap, ahora)
            dias = (ahora - datetime.fromisoformat(o["confirmada"])).total_seconds() / 86400
            e = a * _esperado(o, snap, dias)
            v0, v1, esp = v0 + a, v1 + b, esp + e
            filas.append({"id": o["id"], "ticker": o["ticker"], "tipo": o["tipo"], "invertido": round(a, 2),
                          "valor": round(b, 2), "ganancia": round(b - a, 2), "esperado": round(e, 2),
                          "desde": o["confirmada"]})
        inicio = min((o["confirmada"] for o in conf), default=None)
        dias = (ahora - datetime.fromisoformat(inicio)).total_seconds() / 86400 if inicio else 0
        ars_conf = sum(o["monto"] for o in conf if o["moneda"] == "ARS")
        quieta = -ars_conf * ((1 + ipc) ** (dias / 30) - 1)      # poder de compra que habrían perdido los pesos
        out[perfil] = {"perfil": perfil, "ordenes_confirmadas": len(conf), "ordenes_total": len(c["ordenes"]),
                       "invertido": round(v0, 2), "valor": round(v1, 2), "ganancia": round(v1 - v0, 2),
                       "pct": round((v1 - v0) / v0, 5) if v0 else 0.0, "esperado": round(esp, 2),
                       "quieta_real": round(quieta, 2), "desde": inicio, "horas": round(dias * 24, 1),
                       "posiciones": filas}
    return {"carteras": out, "asof": snap.get("asof"), "mep": snap["mep"],
            "aviso": "Plata ficticia de la hackathon. Valores con los precios del MCP de ahora; la caución suma su "
                     "interés por tiempo transcurrido. No es recomendación de inversión."}


def para_web(reg: dict) -> dict:
    """Plan + estado de cada orden, sin los argumentos internos."""
    cs = {}
    for p, c in reg["carteras"].items():
        cs[p] = {**{k: c[k] for k in ("perfil", "ars", "usd")},
                 "ordenes": [{k: o.get(k) for k in ("id", "tipo", "ticker", "nombre", "monto", "moneda", "estado",
                                                    "url", "vence", "mensaje", "precio_ref")} for o in c["ordenes"]]}
    return {"carteras": cs, "creado": reg["creado"], "mep": reg["mep"]}
