"""Verificador antiestafa: compara lo que promete un mensaje con lo que paga HOY el mercado regulado.

Pasos:
 1. Extraer cada % prometido y su período, y anualizarlo: (1 + r)^n − 1
    (n = cuántos períodos entran en un año: 365 diarios, 52 semanales, 12 mensuales, 1 anual).
 2. Compararlo con el máximo real del día (snapshot del MCP):
      USD: la TIR más alta de las curvas de bonos en dólares.
      ARS: el CER más alto + inflación anualizada = (1 + tasa real) × (1 + IPC)^12 − 1.
 3. Sumar puntos por señal (una vez por señal):
      tasa > 3× el máximo real +40 · "garantizado / sin riesgo" +20 · urgencia +15 ·
      pide transferir o cripto +15 · duplicar +30 · pide datos o promete premio +20 ·
      link parecido a uno oficial (distancia de Levenshtein ≤ 3) +45
 4. Nivel: 0–30 verde · 31–60 amarillo · más de 60 rojo.
Siempre "señales de alerta", nunca "es una estafa": no tenemos forma de probarlo.
Levenshtein = cantidad mínima de letras a cambiar, agregar o borrar para pasar de un texto a otro
("invertir0nline.com" está a 1 de "invertironline.com").
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .opciones import opciones_para, pct

PUNTOS = {"tasa": 40, "garantia": 20, "urgencia": 15, "transferencia": 15, "duplicar": 30, "datos": 20, "link": 45}
VECES_MAXIMO = 3
LEVENSHTEIN_MAX = 3

OFICIALES = ("invertironline.com", "iolinversiones.com", "iol.com.ar", "cnv.gov.ar", "bcra.gob.ar", "byma.com.ar")

MILES = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?"
NUM = r"(" + MILES + r"|\d+(?:[.,]\d+)?)"
PERIODOS = [
    (r"diari[oa]s?|por d[ií]a|al d[ií]a|cada d[ií]a", 365, "diario"),
    (r"semanal(?:es)?|por semana|a la semana|cada semana", 52, "semanal"),
    (r"mensual(?:es)?|por mes|al mes|cada mes", 12, "mensual"),
    (r"anual(?:es)?|por a[nñ]o|al a[nñ]o|cada a[nñ]o", 1, "anual"),
]
SENIALES = {
    "garantia": r"garantiz|sin riesgo|asegurad|riesgo cero|100\s?% segur",
    "urgencia": r"solo hoy|s[oó]lo por hoy|hasta hoy|cupos? limitad|[uú]ltim[oa]s? (?:lugares|cupos|horas)|ya mismo"
                r"|ahora o nunca|no te (?:lo|la) pierdas|apurate|en las pr[oó]ximas \d+ ?h|antes de que se (?:acabe|termine)",
    "transferencia": r"\balias\b|\bcbu\b|\bcvu\b|transfer[ií]|deposit[aá]|\busdt\b|cripto|bitcoin|\bbtc\b|binance|wallet",
    "duplicar": r"duplic|triplic|multiplic\w* (?:tu|x)",
    "datos": r"(?:valid|confirm|verific|actualiz)\w* (?:tus|sus) datos|clave|contrase[nñ]a|token|c[oó]digo de verificaci"
             r"|premio|ganaste|sorteo|regalo",
}
MONEDA_USD = r"d[oó]lar|\busd\b|\busdt\b|u\$s|us\$"
LINK = r"(?:https?://)?(?:[a-z0-9-]+\.)+(?:com|net|org|io|xyz|info|online|site|top|app|ar|co|me|ly|gl)(?:\.ar)?(?:/[^\s)]*)?"


# ---------- piezas puras ----------

def numero(s: str) -> float:
    if re.fullmatch(MILES, s):          # "8.000.000" -> 8000000 ; "1.234,5" -> 1234.5
        s = s.replace(".", "")
    return float(s.replace(",", "."))


def anualizar(r: float, n: float) -> float:
    return (1 + r) ** n - 1


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def dominio(link: str) -> str:
    u = link if link.startswith("http") else "http://" + link
    d = (urlparse(u).hostname or "").lower()
    return d[4:] if d.startswith("www.") else d


def imita_oficial(link: str) -> str | None:
    """Devuelve el dominio oficial al que se parece (sin serlo), o None."""
    d = dominio(link)
    if not d or any(d == o or d.endswith("." + o) for o in OFICIALES):
        return None
    for o in OFICIALES:
        if levenshtein(d, o) <= LEVENSHTEIN_MAX:
            return o
    return None


def tasas_prometidas(texto: str) -> list[dict]:
    """Cada % con período, anualizado. "Duplicá en 30 días" cuenta como 100% en 30 días."""
    t = texto.lower()
    out = []
    for m in re.finditer(NUM + r"\s*%\s*(" + "|".join(p for p, _, _ in PERIODOS) + r")", t):
        r = numero(m.group(1)) / 100
        n, nombre = next((n, nom) for pat, n, nom in PERIODOS if re.fullmatch(pat, m.group(2)))
        out.append({"valor": r, "periodo": nombre, "anual": anualizar(r, n), "texto": m.group(0)})
    m = re.search(r"(duplic|triplic)\w*[^.\n]{0,30}?(\d+)\s*d[ií]as", t)
    if m:
        r, dias = (1.0 if m.group(1) == "duplic" else 2.0), int(m.group(2))
        out.append({"valor": r, "periodo": f"{dias} días", "anual": anualizar(r, 365 / dias), "texto": m.group(0)})
    return out


def maximo_real(snap: dict, moneda: str) -> tuple[float, str]:
    """Lo máximo que paga hoy el mercado regulado en esa moneda, y de dónde sale."""
    if moneda == "USD":
        b = max(snap["usd"], key=lambda b: b["tir"])
        return b["tir"], f"{b['ticker']}, el bono en dólares que más rinde hoy"
    c = max(snap["cer"], key=lambda b: b["tir_real"])
    infl = (1 + snap["ipc"]["var"]) ** 12 - 1
    return (1 + c["tir_real"]) * (1 + infl) - 1, f"{c['ticker']} (CER: inflación + {pct(c['tir_real'])})"


# ---------- verificación ----------

def nivel(puntaje: int) -> str:
    return "verde" if puntaje <= 30 else "amarillo" if puntaje <= 60 else "rojo"


def verificar(texto: str, snap: dict, monto: float = 1_000_000) -> dict:
    """Respuesta de POST /verificar según el contrato: {puntaje, nivel, motivos, alternativa}."""
    t = texto.lower()
    moneda = "USD" if re.search(MONEDA_USD, t) else "ARS"
    puntaje, motivos = 0, []

    tasas = tasas_prometidas(texto)
    if tasas:
        mayor = max(tasas, key=lambda x: x["anual"])
        tope, de_donde = maximo_real(snap, moneda)
        veces = mayor["anual"] / tope if tope > 0 else float("inf")
        anual_txt = "más de 10.000%" if mayor["anual"] >= 100 else pct(mayor["anual"], 0)
        comparacion = (f"Promete {mayor['texto']}: {anual_txt} por año en {'dólares' if moneda == 'USD' else 'pesos'}. "
                       f"Lo máximo que paga hoy el mercado regulado es {pct(tope)} ({de_donde})")
        if veces > VECES_MAXIMO:
            puntaje += PUNTOS["tasa"]
            veces_txt = "más de un millón de" if veces >= 1e6 else f"{veces:,.0f}".replace(",", ".")
            motivos.append(f"{comparacion}: {veces_txt} veces más (+{PUNTOS['tasa']}).")
        else:
            motivos.append(f"{comparacion}: está dentro de lo posible.")
    textos = {
        "garantia": "Dice que es garantizado o sin riesgo: en el mercado nadie puede garantizar ganancias",
        "urgencia": "Te apura (\"solo hoy\", \"cupos limitados\") para que no tengas tiempo de verificar",
        "transferencia": "Pide transferir a una cuenta o usar cripto: una inversión regulada se hace desde tu cuenta en un broker registrado",
        "duplicar": "Promete duplicar o multiplicar la plata",
        "datos": "Pide datos personales o claves, o promete un premio",
    }
    for clave, pat in SENIALES.items():
        if re.search(pat, t):
            puntaje += PUNTOS[clave]
            motivos.append(f"{textos[clave]} (+{PUNTOS[clave]}).")
    limpio = re.sub(r"\[\.\]|\(\.\)", ".", t)                      # "iol[.]com" -> "iol.com"
    for l in sorted(set(re.findall(LINK, limpio))):
        o = imita_oficial(l)
        if o:
            puntaje += PUNTOS["link"]
            motivos.append(f"El link {dominio(l)} se parece a {o} pero no es el sitio oficial (+{PUNTOS['link']}).")
            break

    puntaje = min(puntaje, 100)
    alt = opciones_para("usd" if moneda == "USD" else "cer", "conservador", snap, monto, n=1)
    if moneda == "ARS":
        alt = opciones_para("pesos", "conservador", snap, monto) + alt
    return {
        "puntaje": puntaje,
        "nivel": nivel(puntaje),
        "titulo": {"verde": "Sin señales de alerta importantes", "amarillo": "Hay señales de alerta",
                   "rojo": "Muchas señales de alerta"}[nivel(puntaje)],
        "motivos": motivos or ["No encontramos promesas de rendimiento ni señales de alerta conocidas."],
        "alternativa": {"texto": f"Lo que paga hoy el mercado regulado en {'dólares' if moneda == 'USD' else 'pesos'}, "
                                 f"en IOL:", "opciones": alt},
        "aclaracion": "Son señales de alerta, no una prueba. Verificá si quien te ofrece está registrado en la CNV: "
                      "https://www.cnv.gov.ar/SitioWeb/RegistrosPublicos",
    }
