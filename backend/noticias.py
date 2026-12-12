"""Noticias del día de IOL Research ("Noticias de Mercado") y cómo afectan a TU cartera según TU perfil.

Fuente: el reporte diario público de IOL Research, una página por día:
  https://www.invertironline.com/posts/reportes/rdm-noticiasdemercado-DD-MM-AAAA
Se busca el más reciente (hasta 7 días hacia atrás), se baja UNA vez por hora como máximo y se guarda en
backend/datos/noticias/<fecha>.json (si no hay internet, se usa el último guardado).

Cada noticia (<li> del reporte, con su titular en negrita) se clasifica con reglas fijas:
  - tipo de inversión que toca (pesos / cer / usd / acciones), por palabras clave
  - tickers que menciona: "(NVDA)", "GD29 (+2,22%)"
  - dirección: suba / baja / neutra, por verbos ("rebote", "se desploma"...)
Y el impacto se arma con la cartera y el perfil:
  directo      la noticia nombra un activo que TENÉS                          (relevancia 3)
  tu_cartera   tenés plata en ese tipo de inversión                             (2 + peso)
  tu_perfil    no tenés, pero tu perfil incluye ese tipo                        (1 + objetivo)
  no_aplica    tu perfil no incluye ese tipo (ej. acciones para conservador)    (0)
Los textos de las noticias son de IOL, sin cambiar números; lo nuestro es solo el "cómo te afecta".
"""
from __future__ import annotations

import glob
import html as htmlmod
import json
import os
import re
import time
from datetime import date, timedelta

from .opciones import pesos
from .perfiles import Cartera, nombre, objetivo

URL = "https://www.invertironline.com/posts/reportes/rdm-noticiasdemercado-{d:%d-%m-%Y}"
CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "noticias")
DIAS_ATRAS = 7
REFRESCO_SEG = 3600
POR_TIPO = 2
SECCIONES = ("Resumen Mercado Internacional", "Resumen Mercado Local", "Renta Variable Argentina",
             "Macroeconomía Argentina")
NOMBRE_TIPO = {"pesos": "pesos (caución y fondos)", "cer": "bonos que ajustan por inflación",
               "usd": "dólares y bonos en dólares", "acciones": "acciones y CEDEARs"}

PALABRAS = {
    "usd": ["riesgo país", "soberanos", "globales", "bonares", "bonos en dólares", "dólar mep", "ccl", "contado con",
            "obligaciones negociables", "eurobonos"],
    "cer": ["cer", "inflación", "ipc", "duales", "licitación"],
    "pesos": ["caución", "tasa de", "tasas de", "plazo fijo", "badlar", "lecap", "letras capitalizables", "boncap",
              "compró divisas", "compras de divisas", "reservas"],
    "acciones": ["merval", "acciones", "s&p", "nasdaq", "wall street", "cedear", "dow jones"],
}
RE_BONO = re.compile(r"\b(?:GD|AL|AE|AO|AN|TZX|TX|T\d)[A-Z0-9]{1,4}\b")
RE_PAREN = re.compile(r"\(([A-Z][A-Z0-9.]{1,5})\)")
NO_TICKER = {"USD", "DXY", "BTC", "WTI", "CABA", "IPC", "BCRA", "INDEC", "PBI", "FMI", "IA"}
SUBE = ("sube", "subió", "suben", "subieron", "rebot", "avanz", "alza", "gana", "ganó", "récord", "mejora",
        "recuper", "extendieron", "trepa", "repunt")
BAJA = ("cae", "cayó", "caen", "cayeron", "baja", "bajó", "bajan", "desplom", "retroced", "pierde", "perdió",
        "caída", "hundi", "derrumb", "desaceler")

FRASE = {
    ("usd", "sube"): "subieron los bonos en dólares: esa parte de tu cartera vale más hoy.",
    ("usd", "baja"): "bajaron los bonos en dólares: esa parte vale menos hoy (si no vendés, seguís cobrando sus pagos).",
    ("usd", "neutra"): "esto mueve el precio de los bonos en dólares y del dólar MEP.",
    ("cer", "sube"): "más inflación hace que tus bonos CER ajusten más.",
    ("cer", "baja"): "menos inflación: tus bonos CER ajustan menos, pero tu plata en pesos pierde menos.",
    ("cer", "neutra"): "la inflación y las licitaciones del Tesoro definen cuánto pagan los bonos CER.",
    ("pesos", "sube"): "esto empuja las tasas en pesos: puede rendir más la caución o el fondo de dinero.",
    ("pesos", "baja"): "esto puede bajar las tasas en pesos: rinde menos la plata en caución o fondos.",
    ("pesos", "neutra"): "esto influye en cuánto rinde tu plata en pesos (caución, fondos de dinero).",
    ("acciones", "sube"): "fue un día de suba para las acciones: esa parte de tu cartera vale más.",
    ("acciones", "baja"): "fue un día de baja para estas acciones: esa parte de tu cartera vale menos hoy.",
    ("acciones", "neutra"): "esto mueve el precio de las acciones y CEDEARs.",
}


# ---------- bajar y leer el reporte ----------

def _texto(fragmento: str) -> str:
    return re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", "", fragmento))).strip()


def parsear(html: str, url: str = "") -> dict:
    """Del HTML del reporte: título, resumen y las noticias por sección."""
    titulo = _texto((re.search(r"<title>(.*?)</title>", html, re.S) or [None, ""])[1]).split(" | ")[0]
    resumen = htmlmod.unescape((re.search(r'<meta name="description" content="([^"]*)"', html) or [None, ""])[1])
    cortes = [(m.start(), _texto(m.group(1))) for m in re.finditer(r"<h1[^>]*>(.*?)</h1>", html, re.S)]
    noticias = []
    for k, (ini, sec) in enumerate(cortes):
        if sec not in SECCIONES:
            continue
        fin = cortes[k + 1][0] if k + 1 < len(cortes) else len(html)
        for li in re.findall(r"<li[^>]*>(.*?)</li>", html[ini:fin], re.S):
            texto = _texto(li)
            if len(texto) < 40:
                continue
            fuerte = re.search(r"<strong[^>]*>(.*?)</strong>", li, re.S)
            titular = _texto(fuerte.group(1)) if fuerte else ""
            if len(titular) < 25:                       # la negrita es solo un nombre: usar la primera oración
                titular = re.split(r"(?<=[.])\s", texto)[0]
            noticias.append({"seccion": sec, "titular": titular.rstrip(". "), "texto": texto})
    return {"titulo": titulo, "resumen": resumen, "url": url, "noticias": noticias}


def _archivo(d: date) -> str:
    return os.path.join(CARPETA, f"{d:%Y-%m-%d}.json")


def guardados() -> list[str]:
    return sorted(glob.glob(os.path.join(CARPETA, "*.json")))


def _bajar(d: date, get) -> dict | None:
    r = get(URL.format(d=d))
    if r is None or getattr(r, "status_code", 200) != 200:
        return None
    rep = parsear(r.content.decode("utf-8", "replace") if hasattr(r, "content") else r.text, URL.format(d=d))
    if not rep["noticias"]:
        return None
    rep["fecha"] = d.isoformat()
    os.makedirs(CARPETA, exist_ok=True)
    tmp = _archivo(d) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _archivo(d))
    return rep


_memo: dict = {"t": 0.0, "rep": None}


def ultimo(hoy: date | None = None, get=None, forzar: bool = False) -> dict | None:
    """El reporte más reciente: de memoria (1 h), de internet o del último guardado."""
    if not forzar and _memo["rep"] and time.time() - _memo["t"] < REFRESCO_SEG:
        return _memo["rep"]
    hoy = hoy or date.today()
    if get is None:
        import httpx
        def get(u):
            try:
                return httpx.get(u, timeout=15, follow_redirects=True, headers={"User-Agent": "copiloto-hackathon"})
            except httpx.HTTPError:
                return None
    rep = None
    for i in range(DIAS_ATRAS + 1):
        d = hoy - timedelta(days=i)
        if os.path.exists(_archivo(d)) and i > 0:        # días pasados no cambian: usar lo guardado
            rep = json.load(open(_archivo(d), encoding="utf-8"))
            break
        rep = _bajar(d, get)
        if rep:
            break
    if not rep and guardados():
        rep = json.load(open(guardados()[-1], encoding="utf-8"))
    if rep:
        _memo.update(t=time.time(), rep=rep)
    return rep


# ---------- clasificar ----------

def _tiene(texto: str, palabras: list[str]) -> bool:
    """Palabra completa ("cer" no matchea "cerró")."""
    return any(re.search(r"(?<![a-záéíóúñ])" + re.escape(p) + r"(?![a-záéíóúñ])", texto) for p in palabras)


def _cabeza(n: dict, oraciones: int = 2) -> str:
    """Titular + primeras oraciones: lo que dice la noticia, sin el contexto de más abajo."""
    return (n["titular"] + " " + " ".join(re.split(r"(?<=[.])\s", n["texto"])[:oraciones])).lower()


def clasificar(n: dict) -> dict:
    cabeza = _cabeza(n)
    tickers = sorted({x for x in RE_PAREN.findall(n["texto"]) if x not in NO_TICKER} | set(RE_BONO.findall(n["texto"])))
    bonos = [x for x in tickers if RE_BONO.fullmatch(x)]
    empresas = [x for x in tickers if x not in bonos]
    if n["seccion"] == "Resumen Mercado Internacional":
        # lo de afuera solo toca la cartera si habla de acciones (CEDEARs); lo demás es contexto
        tipos = ["acciones"] if empresas or _tiene(cabeza, PALABRAS["acciones"]) else []
    elif n["seccion"] == "Renta Variable Argentina":
        tipos = ["acciones"]
    else:
        tipos = [k for k, pals in PALABRAS.items() if _tiene(cabeza, pals)]
        if empresas and "acciones" not in tipos:
            tipos.append("acciones")
    if any(re.match(r"(GD|AL|AE|AO|AN)\d", x) for x in bonos) and "usd" not in tipos:
        tipos.insert(0, "usd")
    if any(x.startswith(("TZX", "TX")) for x in bonos) and "cer" not in tipos:
        tipos.append("cer")
    cab1 = _cabeza(n, 1)
    s, b = sum(cab1.count(w) for w in SUBE), sum(cab1.count(w) for w in BAJA)
    return {**n, "tipos": tipos, "tickers": tickers, "direccion": "sube" if s > b else "baja" if b > s else "neutra"}


# ---------- cómo te afecta ----------

def _may(t: str) -> str:
    return t[:1].upper() + t[1:]


def impacto(n: dict, cartera: Cartera, perfil, posiciones: list[dict] | None = None) -> dict:
    """Relevancia y texto de "cómo te afecta" para UNA noticia clasificada."""
    obj = objetivo(perfil)
    tengo = {p["ticker"].upper(): p for p in (posiciones or [])}
    directos = [tk for tk in n["tickers"] if tk in tengo or tk.rstrip("D") in tengo]
    if directos:
        p = tengo.get(directos[0]) or tengo[directos[0].rstrip("D")]
        tipo = p.get("tipo") or (n["tipos"] or ["acciones"])[0]
        return {"nivel": "directo", "relevancia": 3.0, "tipo": tipo,
                "texto": f"Te toca directo: tenés {directos[0]} ({pesos(p['valor'])}). "
                         + _may(FRASE[(tipo, n["direccion"])])}
    if not n["tipos"]:
        return {"nivel": "contexto", "relevancia": 0.2, "tipo": None,
                "texto": "Contexto general del mercado: no toca directamente ninguna parte de tu cartera."}
    # el tema principal de la noticia es el primero; se usa el primero que tengas, o el primero de tu perfil
    mejor = (next((t for t in n["tipos"] if cartera.composicion.get(t, 0) > 0), None)
             or next((t for t in n["tipos"] if obj[t] > 0), None) or n["tipos"][0])
    peso, meta = cartera.composicion.get(mejor, 0), obj[mejor]
    if peso > 0:
        aviso = (f" Tu perfil {nombre(perfil)} no incluye {NOMBRE_TIPO[mejor]}." if meta == 0 else "")
        return {"nivel": "tu_cartera", "relevancia": 2 + peso / 100, "tipo": mejor,
                "texto": f"Tenés {peso:.0f}% de tu cartera ({pesos(cartera.monto(mejor))}) en {NOMBRE_TIPO[mejor]}: "
                         + FRASE[(mejor, n["direccion"])] + aviso}
    if meta > 0:
        return {"nivel": "tu_perfil", "relevancia": 1 + meta / 100, "tipo": mejor,
                "texto": f"Hoy no tenés {NOMBRE_TIPO[mejor]}, pero tu perfil {nombre(perfil)} sugiere {meta:.0f}%: "
                         + FRASE[(mejor, n["direccion"])]}
    return {"nivel": "no_aplica", "relevancia": 0.0, "tipo": mejor,
            "texto": f"No afecta a tu perfil {nombre(perfil)}: no incluye {NOMBRE_TIPO[mejor]}."}


def del_dia(rep: dict | None, cartera: Cartera, perfil, posiciones: list[dict] | None = None, maximo: int = 6) -> dict:
    """Respuesta de GET /api/noticias: las noticias ordenadas por cuánto te afectan."""
    if not rep:
        return {"disponible": False, "noticias": [], "otras": [],
                "texto": "No pudimos traer el reporte diario de IOL Research."}
    items = []
    for n in rep["noticias"]:
        c = clasificar(n)
        items.append({**c, "impacto": impacto(c, cartera, perfil, posiciones)})
    items.sort(key=lambda x: -x["impacto"]["relevancia"])
    tuyas = [i for i in items if i["impacto"]["nivel"] in ("directo", "tu_cartera")]
    principales, por_tipo = [], {}
    for i in items:                       # variedad: como mucho POR_TIPO noticias del mismo tipo de inversión
        t = i["impacto"]["tipo"]
        if i["impacto"]["relevancia"] >= 1 and len(principales) < maximo and por_tipo.get(t, 0) < POR_TIPO:
            principales.append(i)
            por_tipo[t] = por_tipo.get(t, 0) + 1
    return {
        "disponible": True, "titulo": rep["titulo"], "resumen": rep["resumen"], "url": rep["url"],
        "fecha": rep.get("fecha"), "noticias": principales,
        "otras": [i for i in items if i not in principales],
        "texto": (f"IOL Research publicó {len(items)} noticias. {len(tuyas)} tocan algo que tenés en tu cartera"
                  + (f" y {len(principales) - len(tuyas)} entran en tu perfil {nombre(perfil)}." if len(principales) > len(tuyas)
                     else ".")),
        "fuente": f"IOL Research, \"{rep['titulo']}\". Los textos son de IOL; el \"cómo te afecta\" es del Copiloto.",
    }
