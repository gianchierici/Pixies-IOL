"""Perfil granular con instrumentos reales: "Lo compraría" / "No lo compraría" / "No lo entiendo".

En vez de un cuestionario, mostramos instrumentos de verdad con su rendimiento y su PEOR CAÍDA real
(desde el máximo, en los últimos 3 meses, con cierres diarios del MCP `get_price_history`).
Por cada tipo de inversión hay una opción más tranquila y otra más movida; lo que la persona acepta
define cuánta caída tolera en ESE tipo. Así alguien puede ser conservador en pesos y arriesgado en acciones.

Respuestas: "si" (lo compraría), "no" (no lo compraría), "no_entiendo".
Objetivo de cartera: cada tipo suma puntos según el nivel aceptado (0 nada, 1 la tranquila, 2 la movida);
pesos siempre tiene al menos 1 punto (plata disponible para emergencias). Después se pasa a %.
Esto NO reemplaza el test oficial de IOL (lo exige la CNV): es un mapa de preferencias que lo complementa.
"""
from __future__ import annotations

from .opciones import fecha, pct, pesos
from .perfiles import TIPOS, PerfilGranular, perfil_cercano

RESPUESTAS = ("si", "no", "no_entiendo")
# (tipo, ticker, nivel): 1 = la opción más tranquila del tipo, 2 = la más movida
INSTRUMENTOS = [
    ("pesos", "PRCPPEB", 1),
    ("cer", "TZXD7", 1), ("cer", "TZX28", 2),
    ("usd", "GD30D", 1), ("usd", "GD35D", 2),
    ("acciones", "GGAL", 2), ("acciones", "YPFD", 2),
]
EXPLICACIONES = {
    "pesos": "Un fondo de dinero junta la plata de muchas personas y la presta a muy corto plazo. "
             "Rinde un poco todos los días y la podés sacar cuando quieras.",
    "cer": "Un bono CER es un préstamo al Estado que se ajusta por inflación: si los precios suben 2%, tu plata "
           "también sube 2%, y además te pagan una tasa extra. Si lo vendés antes de que venza, el precio puede moverse.",
    "usd": "Un bono en dólares es un préstamo al Estado argentino que te devuelve dólares con intereses. "
           "Si el mercado duda de que el país pague, el precio baja (y sube cuando confía).",
    "acciones": "Una acción es un pedacito de una empresa. No paga una tasa fija: ganás si a la empresa le va bien "
                "y el precio sube. Es lo que más se mueve: puede subir o bajar mucho en pocos días.",
}
SIN_DATOS = "sin datos"


def _bono(snap: dict, lista: str, ticker: str) -> dict | None:
    return next((b for b in snap.get(lista, []) if b["ticker"] == ticker), None)


def tarjeta(tipo: str, ticker: str, nivel: int, snap: dict) -> dict | None:
    h = snap.get("historial", {}).get(ticker)
    if not h:
        return None
    desde = fecha(h["desde"])
    caida = max(0.0, -h["peor_caida_periodo"])
    peor = (f"Su peor caída desde {desde}: −{pct(caida)}" if caida > 0
            else f"Desde {desde} nunca bajó")
    if tipo == "pesos":
        f = next((f for f in snap.get("fci", []) if f["ticker"] == ticker), None)
        if not f:
            return None
        mensual = (1 + f["rend_diario"]) ** 30 - 1
        titulo = f["nombre"] + " (fondo de dinero)"
        rinde = (f"Rinde ~{pct(mensual, 2)} por mes y la sacás en el día. "
                 f"La inflación fue {pct(snap['ipc']['var'], 2)} el último mes.")
        dur = 0.0
    elif tipo == "cer":
        b = _bono(snap, "cer", ticker)
        if not b:
            return None
        titulo, dur = f"Bono CER {ticker} (vence el {fecha(b['vto'])})", b["dur"]
        rinde = f"Paga la inflación + {pct(b['tir_real'])} por año."
    elif tipo == "usd":
        b = _bono(snap, "usd", ticker)
        if not b:
            return None
        titulo, dur = f"Bono en dólares {ticker[:-1] if ticker.endswith('D') else ticker} (ley {b['ley']})", b["dur"]
        rinde = f"Paga {pct(b['tir'])} por año en dólares si el país cumple."
    else:
        titulo, dur = f"Acción de {ticker}", 0.0
        rinde = f"No paga una tasa. En los últimos 3 meses: {'+' if h['rend_periodo'] >= 0 else '−'}{pct(abs(h['rend_periodo']))}."
    return {"id": ticker, "tipo": tipo, "nivel": nivel, "titulo": titulo, "rinde": rinde,
            "peor_caida": (f"{peor}. Su peor día: −{pct(-h['peor_dia'])} ({fecha(h['fecha_peor_dia'])})."
                           if h["peor_dia"] < 0 else f"{peor}."),
            "ejemplo": (f"Si hubieras puesto $100.000, en el peor momento habrías visto {pesos(100_000 * (1 - caida))}."
                        if caida > 0 else "Si hubieras puesto $100.000, nunca habrías visto menos."),
            "explicacion": EXPLICACIONES[tipo], "caida": caida, "dur": dur,
            "fuente": snap.get("fuentes", {}).get("historial", "MCP get_price_history")}


def tarjetas(snap: dict) -> list[dict]:
    """Las tarjetas del swipe, en orden de menos a más movida. Las que no tienen datos se saltean."""
    out = [tarjeta(t, k, n, snap) for t, k, n in INSTRUMENTOS]
    return [t for t in out if t]


def perfil_desde_respuestas(respuestas: dict[str, str], cartas: list[dict]) -> PerfilGranular:
    for k, v in respuestas.items():
        if v not in RESPUESTAS:
            raise ValueError(f"respuesta inválida para {k}: {v!r} (válidas: {', '.join(RESPUESTAS)})")
    por_id = {c["id"]: c for c in cartas}
    nivel, caida, dur, no_entiende = {t: 0 for t in TIPOS}, {t: 0.0 for t in TIPOS}, {}, []
    for t in TIPOS:
        propias = [c for c in cartas if c["tipo"] == t]
        si = [c for c in propias if respuestas.get(c["id"]) == "si"]
        if si:
            nivel[t] = max(c["nivel"] for c in si)
            caida[t] = max(c["caida"] for c in si)
            if t in ("cer", "usd"):
                dur[t] = max(c["dur"] for c in si) + 0.25          # margen para bonos parecidos
        elif any(respuestas.get(c["id"]) == "no_entiendo" for c in propias):
            no_entiende.append(t)
    puntos = dict(nivel)
    puntos["pesos"] = max(1, puntos["pesos"] * 2)                  # siempre algo de plata disponible
    total = sum(puntos.values())
    obj = {t: round(100 * puntos[t] / total, 1) for t in TIPOS}
    obj["pesos"] = round(100 - sum(obj[t] for t in TIPOS if t != "pesos"), 1)
    aceptados = [c["id"] for c in cartas if respuestas.get(c["id"]) == "si"]
    return PerfilGranular(objetivo=obj, caida_max=caida, duracion_max=dur, no_entiende=no_entiende,
                          cercano=perfil_cercano(obj), aceptados=aceptados)


NOMBRES = {"pesos": "pesos", "cer": "bonos que ajustan por inflación", "usd": "bonos en dólares",
           "acciones": "acciones"}


def resumen(p: PerfilGranular) -> dict:
    """Lo que la app le muestra a la persona al terminar el swipe."""
    lineas = []
    for t in TIPOS:
        if t in p.no_entiende:
            lineas.append(f"En {NOMBRES[t]}: marcaste que no lo entendés. Te lo explicamos antes de mostrarte opciones.")
        elif p.caida_max.get(t, 0) > 0:
            lineas.append(f"En {NOMBRES[t]}: aceptás caídas de hasta {pct(p.caida_max[t])}.")
        elif p.objetivo.get(t, 0) > 0:
            lineas.append(f"En {NOMBRES[t]}: preferís que no baje.")
        else:
            lineas.append(f"En {NOMBRES[t]}: por ahora no.")
    return {"objetivo": p.objetivo, "lineas": lineas, "cercano": p.cercano, "no_entiende": p.no_entiende,
            "aclaracion": "Es un mapa de tus preferencias por tipo de inversión. No reemplaza el test de perfil "
                          "inversor de IOL, que es obligatorio."}
