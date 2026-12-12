"""Categoría a medida: en qué rubros la persona se anima y en cuáles no, con un nombre que entienda.

En vez de "conservador / moderado / agresivo" para todo, se arma un mapa por rubro:
    rubro · cuánto pesa en su cartera · qué tan movido es lo que tiene (nivel real) · qué dijo aceptar (swipe)
y un nombre corto: base (Prudente / Equilibrado / Audaz) + los rubros donde se sale de esa base.
    ej.: "Prudente, audaz en Tecnología de EE.UU."   ·   "Audaz, prudente en Bonos que ajustan por inflación"

Para mantenerla activa se le ofrecen ESCALONES en los rubros que ya conoce: un instrumento un nivel más
movido (si quiere probar) y uno más tranquilo (si quiere bajar el riesgo), siempre con la caída real.
Esto NO cambia su perfil regulatorio: para eso tiene que volver a hacer el test oficial de IOL.
"""
from __future__ import annotations

from .catalogo import NIVELES, RUBROS, instrumentos, nivel_de
from .comportamiento import Observacion
from .opciones import pct
from .perfiles import PERFILES, PerfilGranular, validar_perfil

BASE = {"conservador": "Prudente", "moderado": "Equilibrado", "agresivo": "Audaz"}
PESO_RELEVANTE = 10          # % de la cartera para que un rubro cuente en el nombre
AVISO = ("Es una forma de describir cómo invertís, no un perfil regulatorio. Para cambiar tu perfil en IOL "
         "tenés que volver a hacer el test oficial. No es recomendación de inversión.")


def _promedio(obs: list[Observacion]) -> tuple[dict[str, float], dict[str, float]]:
    """Peso y nivel promedio por rubro en las observaciones con inversiones."""
    inv = [o for o in obs if o.invertido]
    if not inv:
        return {}, {}
    peso: dict[str, float] = {}
    nivel: dict[str, list[float]] = {}
    for o in inv:
        for r, p in o.rubros.items():
            peso[r] = peso.get(r, 0) + p / len(inv)
            nivel.setdefault(r, []).append(o.nivel_rubro.get(r, RUBROS[r][2]))
    return ({r: round(p, 1) for r, p in sorted(peso.items(), key=lambda x: -x[1])},
            {r: round(sum(v) / len(v), 2) for r, v in nivel.items()})


def _comodo(rubro: str, swipe: PerfilGranular | None) -> int | str | None:
    """Nivel que la persona dijo aceptar en el mercado de ese rubro: 1-5, 0 si lo rechazó, 'no_entiende' o None."""
    if not swipe:
        return None
    d = swipe.por_mercado.get(RUBROS[rubro][3], {})
    return {"acepta": lambda: nivel_de(d["caida_max"]), "rechaza": lambda: 0,
            "no_entiende": lambda: "no_entiende"}.get(d.get("estado"), lambda: None)()


def mapa(obs: list[Observacion], swipe: PerfilGranular | None = None) -> list[dict]:
    peso, nivel = _promedio(obs)
    filas = []
    for r, p in peso.items():
        real = nivel[r]
        com = _comodo(r, swipe)
        if com == "no_entiende":
            estado, texto = "no_entiende", "Lo tenés, pero en el swipe marcaste que no lo entendés: te lo explicamos."
        elif isinstance(com, int) and round(real) > com:
            estado = "por_encima"
            texto = (f"Lo que tenés es nivel \"{NIVELES[round(real)]}\" y dijiste aceptar "
                     + (f"hasta \"{NIVELES[com]}\"." if com else "no tener nada acá."))
        elif isinstance(com, int):
            estado, texto = "comodo", "Va con lo que dijiste aceptar."
        else:
            estado, texto = "sin_dato", "Todavía no nos dijiste cuánto riesgo aceptás acá."
        filas.append({"rubro": r, "nombre": RUBROS[r][1], "tipo": RUBROS[r][0], "peso": p, "nivel_real": real,
                      "nivel_nombre": NIVELES[round(real)], "comodo": com, "estado": estado, "texto": texto})
    return filas


def escalones(rubro: str, nivel_real: float, snap: dict) -> dict:
    """Un instrumento un nivel más movido y uno más tranquilo, del mismo rubro (o del mismo mercado)."""
    todos = instrumentos(snap)
    mismos = [i for i in todos if i["rubro"] == rubro] or [i for i in todos if i["mercado"] == RUBROS[rubro][3]]
    n = round(nivel_real)
    del_mercado = [i for i in todos if i["mercado"] == RUBROS[rubro][3]]

    def buscar(cond, orden):                     # primero en el mismo rubro; si no hay, en el mismo mercado
        return sorted((i for i in mismos if cond(i)), key=orden) or sorted((i for i in del_mercado if cond(i)), key=orden)
    arriba = buscar(lambda i: i["nivel"] > n, lambda i: (i["nivel"], i["caida"]))
    abajo = buscar(lambda i: i["nivel"] < n, lambda i: (-i["nivel"], -i["caida"]))

    def fmt(i, verbo):
        return {"ticker": i["ticker"], "nivel": i["nivel"], "nivel_nombre": i["nivel_nombre"], "caida": i["caida"],
                "texto": f"{verbo}: {snap.get('descripciones', {}).get(i['ticker'], i['ticker'])} "
                         f"({i['nivel_nombre'].lower()}, su peor caída real fue −{pct(i['caida'])})."}
    return {"subir": fmt(arriba[0], "Si querés probar algo un poco más movido") if arriba else None,
            "bajar": fmt(abajo[0], "Si querés algo más tranquilo") if abajo else None}


def nombre_categoria(base: str, filas: list[dict]) -> tuple[str, list[str], list[str]]:
    relevantes = [f for f in filas if f["peso"] >= PESO_RELEVANTE]
    audaz = [f["nombre"] for f in relevantes if f["nivel_real"] >= 4] if base != "Audaz" else []
    prudente = [f["nombre"] for f in relevantes if f["nivel_real"] <= 2] if base == "Audaz" else []
    nombre = base
    if audaz:
        nombre += ", audaz en " + " y ".join(audaz[:2])
    if prudente:
        nombre += ", prudente en " + " y ".join(prudente[:2])
    return nombre, audaz, prudente


def categoria(obs: list[Observacion], declarado: str, snap: dict, swipe: PerfilGranular | None = None) -> dict:
    """Respuesta de GET /categoria: nombre a medida, mapa por rubro, escalones y opciones para elegir."""
    declarado = validar_perfil(declarado)
    inv = [o for o in obs if o.invertido]
    observado = inv[-1].cercano if inv else (swipe.cercano if swipe else declarado)
    filas = mapa(obs, swipe)
    nombre, audaz, prudente = nombre_categoria(BASE[observado], filas)
    pasos = [{"rubro": f["nombre"], **escalones(f["rubro"], f["nivel_real"], snap)} for f in filas[:3]]
    opciones = [
        {"id": "declarado", "nombre": BASE[declarado], "texto": f"Seguir como {declarado} (tu test de IOL)."},
        {"id": "observado", "nombre": BASE[observado],
         "texto": f"Lo que muestra tu cartera: se parece a un perfil {observado}."},
        {"id": "a_medida", "nombre": nombre, "texto": "Tu mapa por rubro, con lo que tenés y lo que dijiste aceptar."},
    ]
    vistos, unicas = set(), []
    for o in opciones:                                  # sin repetir si dos opciones coinciden
        if o["nombre"] not in vistos:
            vistos.add(o["nombre"])
            unicas.append(o)
    return {"nombre": nombre, "base": BASE[observado], "declarado": declarado, "observado": observado,
            "audaz_en": audaz, "prudente_en": prudente, "mapa": filas, "escalones": pasos,
            "opciones": unicas, "aviso": AVISO}


assert set(BASE) == set(PERFILES)
