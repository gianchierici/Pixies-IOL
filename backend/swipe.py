"""Perfil granular con instrumentos reales: "Lo compraría" / "No lo compraría" / "No lo entiendo".

Cada MERCADO es una escalera de instrumentos reales, de más tranquilo a más movido (según su peor caída
real desde el 01/09, cierres diarios del MCP `get_price_history`). La app se mueve por la escalera:
  - "Lo compraría"    → muestra uno más movido del mismo mercado (hasta el último)
  - "No lo compraría" → muestra uno más tranquilo (si no se lo mostró antes)
  - "No lo entiendo"  → explica el mercado y pasa al siguiente; se le muestran las sugerencias oficiales de IOL
Así queda medido cuánta caída acepta en CADA mercado: alguien puede ser conservador en pesos y arriesgado en CEDEARs.

Objetivo de cartera por tipo (pesos / cer / usd / acciones): cada tipo suma puntos según cuánto avanzó en sus
escaleras (0 nada, 1 la mitad tranquila, 2 la mitad movida); pesos siempre suma al menos 1 (plata disponible).
El orden de cada escalera sale de las caídas reales, no de lo que "se supone" (SPY cayó menos que XLP).
Esto NO reemplaza el test oficial de IOL (lo exige la CNV): es un mapa de preferencias que lo complementa.
"""
from __future__ import annotations

from . import recomendadas_iol
from .opciones import fecha, pct, pesos
from .perfiles import TIPOS, PerfilGranular, perfil_cercano

RESPUESTAS = ("si", "no", "no_entiendo")

# mercado: (tipo de la cartera, nombre, escalera de tickers de más tranquilo a más movido, explicación)
MERCADOS = {
    "pesos": ("pesos", "Pesos a corto plazo", ["IOLCAMA", "T30A7"],
              "Un fondo de dinero junta la plata de muchas personas y la presta a muy corto plazo: rinde un poco "
              "todos los días y la sacás cuando quieras. Un bono a tasa fija te dice hoy cuánto vas a cobrar al vencimiento."),
    "cer": ("cer", "Bonos que ajustan por inflación", ["TZXD7", "TZX28"],
            "Un bono CER es un préstamo al Estado que se ajusta por inflación: si los precios suben 2%, tu plata también, "
            "y además te pagan una tasa extra. Si lo vendés antes de que venza, el precio puede moverse."),
    "dolares": ("usd", "Dólares", ["IOLDOLD", "AO27D", "GD30D", "AO29D"],
                "Podés tener dólares que rindan: en un fondo en dólares o en bonos del Estado que te devuelven dólares "
                "con intereses. Si el mercado duda de que el país pague, el precio de los bonos baja."),
    "on": ("usd", "Bonos de empresas (ON)", ["TTCAO", "YMCXO"],
           "Una obligación negociable (ON) es un préstamo a una empresa (YPF, Tecpetrol...) que te paga intereses en "
           "dólares. Depende de que a la empresa le vaya bien para pagar."),
    "cedears": ("acciones", "Empresas de EE.UU. (CEDEARs)", ["SPY", "XLP", "QQQ", "NVDA"],
                "Un CEDEAR te permite comprar desde Argentina, en pesos, empresas de EE.UU. (Apple, Nvidia) o canastas "
                "de muchas empresas juntas (ETF). Sigue al precio en dólares de la empresa."),
    "acciones_ar": ("acciones", "Empresas argentinas", ["GGAL", "YPFD"],
                    "Una acción es un pedacito de una empresa argentina. No paga una tasa: ganás si la empresa crece y el "
                    "precio sube. Es lo que más se mueve."),
}
ORDEN_MERCADOS = list(MERCADOS)


# ---------- tarjetas ----------

def _signo(x: float) -> str:
    return ("+" if x >= 0 else "−") + pct(abs(x))


def _rinde(ticker: str, mercado: str, snap: dict) -> str:
    usd = next((b for b in snap.get("usd", []) if b["ticker"] == ticker), None)
    cer = next((b for b in snap.get("cer", []) if b["ticker"] == ticker), None)
    fci = next((f for f in snap.get("fci", []) if f["ticker"] == ticker), None)
    h = snap["historial"][ticker]
    if cer:
        return f"Paga la inflación + {pct(cer['tir_real'])} por año (vence el {fecha(cer['vto'])})."
    if usd:
        return f"Paga {pct(usd['tir'])} por año en dólares si el país cumple."
    if fci:
        mensual = (1 + fci["rend_diario"]) ** 30 - 1
        moneda = "dólares" if fci.get("moneda") == "USD" else "pesos"
        return f"Rindió ~{pct(mensual, 2)} por mes en {moneda} en los últimos 3 meses. Lo sacás cuando quieras."
    return f"No paga una tasa fija. En los últimos 3 meses: {_signo(h['rend_periodo'])}."


def tarjeta(ticker: str, mercado: str, nivel: int, snap: dict) -> dict | None:
    h = snap.get("historial", {}).get(ticker)
    if not h:
        return None
    tipo, nombre_mercado, escalera, explicacion = MERCADOS[mercado]
    caida = max(0.0, -h["peor_caida_periodo"])
    desde = fecha(h["desde"])
    peor = (f"Su peor caída desde {desde}: −{pct(caida)}. Su peor día: −{pct(-h['peor_dia'])} ({fecha(h['fecha_peor_dia'])})."
            if caida > 0.0005 else f"Desde {desde} prácticamente nunca bajó.")
    desc = snap.get("descripciones", {}).get(ticker) or next(
        (f["nombre"] for f in snap.get("fci", []) if f["ticker"] == ticker), ticker)
    dur = next((b["dur"] for b in snap.get("usd", []) + snap.get("cer", []) if b["ticker"] == ticker), 0.0)
    return {"id": ticker, "mercado": mercado, "nombre_mercado": nombre_mercado, "tipo": tipo, "nivel": nivel,
            "de": len(escalera), "titulo": desc, "rinde": _rinde(ticker, mercado, snap), "peor_caida": peor,
            "ejemplo": (f"Si hubieras puesto $100.000, en el peor momento habrías visto {pesos(100_000 * (1 - caida))}."
                        if caida > 0.0005 else "Si hubieras puesto $100.000, nunca habrías visto menos."),
            "explicacion": explicacion, "caida": caida, "dur": dur,
            "fuente": snap.get("fuentes", {}).get("historial", "MCP get_price_history")}


def escalera(mercado: str, snap: dict) -> list[dict]:
    tickers = MERCADOS[mercado][2]
    cartas = [tarjeta(t, mercado, i + 1, snap) for i, t in enumerate(tickers)]
    return [c for c in cartas if c]


def tarjetas(snap: dict) -> list[dict]:
    """Todas las tarjetas posibles (la app muestra solo las que pide `siguiente`)."""
    return [c for m in ORDEN_MERCADOS for c in escalera(m, snap)]


def _recorrer(cartas: list[dict], respuestas: dict[str, str]) -> dict | None:
    """Sigue la escalera según las respuestas. Devuelve la próxima tarjeta o None si el mercado terminó."""
    if not cartas:
        return None
    i = (len(cartas) - 1) // 2                       # se arranca por el medio de la escalera
    while True:
        r = respuestas.get(cartas[i]["id"])
        if r is None:
            return cartas[i]
        if r == "no_entiendo":
            return None
        if r == "si":
            if i + 1 >= len(cartas) or respuestas.get(cartas[i + 1]["id"]) is not None:
                return None
            i += 1
        else:
            if i == 0 or respuestas.get(cartas[i - 1]["id"]) is not None:
                return None
            i -= 1


def siguiente(snap: dict, respuestas: dict[str, str]) -> dict | None:
    """La próxima tarjeta a mostrar, o None si ya terminó el swipe."""
    validar(respuestas)
    for m in ORDEN_MERCADOS:
        c = _recorrer(escalera(m, snap), respuestas)
        if c:
            return c
    return None


def validar(respuestas: dict[str, str]) -> None:
    for k, v in respuestas.items():
        if v not in RESPUESTAS:
            raise ValueError(f"respuesta inválida para {k}: {v!r} (válidas: {', '.join(RESPUESTAS)})")


# ---------- perfil ----------

def por_mercado(respuestas: dict[str, str], snap: dict) -> dict[str, dict]:
    out = {}
    for m in ORDEN_MERCADOS:
        cartas = escalera(m, snap)
        si = [c for c in cartas if respuestas.get(c["id"]) == "si"]
        if si:
            tope = max(si, key=lambda c: c["nivel"])
            out[m] = {"estado": "acepta", "hasta": tope["id"], "caida_max": max(c["caida"] for c in si),
                      "nivel": tope["nivel"], "de": len(cartas)}
        elif any(respuestas.get(c["id"]) == "no_entiendo" for c in cartas):
            out[m] = {"estado": "no_entiende"}
        elif any(c["id"] in respuestas for c in cartas):
            out[m] = {"estado": "rechaza"}
        else:
            out[m] = {"estado": "sin_respuesta"}
    return out


def perfil_desde_respuestas(respuestas: dict[str, str], snap: dict) -> PerfilGranular:
    validar(respuestas)
    pm = por_mercado(respuestas, snap)
    puntos = {t: 0 for t in TIPOS}
    caida = {t: 0.0 for t in TIPOS}
    dur: dict[str, float] = {}
    for m, d in pm.items():
        if d["estado"] != "acepta":
            continue
        tipo = MERCADOS[m][0]
        puntos[tipo] = max(puntos[tipo], 2 if d["nivel"] > d["de"] / 2 else 1)
        caida[tipo] = max(caida[tipo], d["caida_max"])
        aceptadas = [c for c in escalera(m, snap) if respuestas.get(c["id"]) == "si"]
        if tipo in ("cer", "usd"):
            dur[tipo] = max(dur.get(tipo, 0.0), max(c["dur"] for c in aceptadas) + 0.25)
    no_entiende_tipos = [t for t in TIPOS if puntos[t] == 0 and any(
        pm[m]["estado"] == "no_entiende" for m in ORDEN_MERCADOS if MERCADOS[m][0] == t)]
    puntos["pesos"] = max(1, puntos["pesos"])                       # siempre algo de plata disponible
    total = sum(puntos.values())
    obj = {t: round(100 * puntos[t] / total, 1) for t in TIPOS}
    obj["pesos"] = round(100 - sum(obj[t] for t in TIPOS if t != "pesos"), 1)
    p = PerfilGranular(objetivo=obj, caida_max=caida, duracion_max=dur, no_entiende=no_entiende_tipos,
                       cercano=perfil_cercano(obj), aceptados=[k for k, v in respuestas.items() if v == "si"],
                       por_mercado=pm)
    return p


def no_entiende_nada(p: PerfilGranular) -> bool:
    estados = {d["estado"] for d in p.por_mercado.values()}
    return bool(estados) and estados <= {"no_entiende", "sin_respuesta"} and "no_entiende" in estados


def resumen(p: PerfilGranular, snap: dict) -> dict:
    """Lo que la app muestra al terminar el swipe: el mapa por mercado y, si hace falta, lo que sugiere IOL."""
    lineas, sugeridas = [], {}
    for m, d in p.por_mercado.items():
        nombre = MERCADOS[m][1]
        if d["estado"] == "acepta":
            lineas.append({"mercado": nombre, "estado": "acepta",
                           "texto": f"Hasta {d['hasta']}: aceptás caídas de hasta {pct(d['caida_max'])}."
                           if d["caida_max"] > 0.0005 else f"Hasta {d['hasta']}: preferís que no baje."})
        elif d["estado"] == "no_entiende":
            lineas.append({"mercado": nombre, "estado": "no_entiende", "texto": MERCADOS[m][3]})
            sug = recomendadas_iol.por_mercado(snap, set(MERCADOS[m][2]) | _parecidos(m))
            if sug:
                sugeridas[nombre] = sug
        elif d["estado"] == "rechaza":
            lineas.append({"mercado": nombre, "estado": "rechaza", "texto": "Por ahora no."})
    out = {"objetivo": p.objetivo, "lineas": lineas, "cercano": p.cercano, "sugeridas_iol": sugeridas,
           "aclaracion": "Es un mapa de tus preferencias por mercado. No reemplaza el test de perfil inversor de IOL, "
                         "que es obligatorio."}
    if no_entiende_nada(p):
        out["cartera_iol"] = recomendadas_iol.cartera_sugerida(snap)
    return out


def _parecidos(mercado: str) -> set[str]:
    """Instrumentos de la cartera oficial de IOL que son del mismo mercado aunque no estén en la escalera."""
    return {"on": {"VSCRO"}, "cedears": {"XLV", "RSP", "BRKB"}, "dolares": set(), "pesos": set()}.get(mercado, set())
