"""Carteras sugeridas oficiales del equipo de Research de IOL (lo que se muestra si la persona no entiende nada).

Fuente: "Portafolios sugeridos Argentina - Diciembre 2026" (IOL Research, 02/12/2026)
https://www.invertironline.com/research/reportes
Los tickers y % se copian tal cual del reporte; precios y caídas salen del MCP (datos reales del día).
Hay que actualizar esta tabla cuando IOL publique el reporte del mes siguiente.
"""
from __future__ import annotations

from .opciones import fecha, pct, pesos

REPORTE = {
    "titulo": "Portafolios sugeridos Argentina - Diciembre 2026",
    "fecha": "2026-12-02",
    "url": "https://www.invertironline.com/posts/reportes/portafolios-sugeridos-argentina-diciembre-01-12-2026",
}

CARTERAS = {
    "estable": {
        "nombre": "Inversiones más estables",
        "url": "https://www.invertironline.com/posts/portafolio-inversiones-mas-estables-argentina-diciembre-01-12-2026",
        "composicion": [  # (ticker, %, qué es)
            ("IOLDOLD", 20, "Fondo en dólares de IOL"), ("AO27D", 15, "Bono del Tesoro en dólares (vence 10/2027)"),
            ("IOLCAMA", 5, "Fondo de dinero en pesos de IOL"), ("T30A7", 5, "Bono en pesos a tasa fija (vence 04/2027)"),
            ("TTCAO", 5, "Obligación negociable de Tecpetrol"), ("VSCRO", 5, "Obligación negociable de Vista Energy"),
            ("YMCXO", 5, "Obligación negociable de YPF"),
            ("XLP", 5, "CEDEAR: empresas de consumo de EE.UU."), ("QQQ", 10, "CEDEAR: tecnológicas de EE.UU. (Nasdaq 100)"),
            ("BRKB", 5, "CEDEAR: Berkshire Hathaway"), ("XLV", 10, "CEDEAR: empresas de salud de EE.UU."),
            ("RSP", 10, "CEDEAR: las 500 empresas grandes de EE.UU., en partes iguales"),
        ],
    },
}


def cartera_sugerida(snap: dict, clave: str = "estable", monto: float = 100_000) -> dict:
    """La cartera oficial de IOL con los datos reales de cada instrumento y cuánto va a cada uno."""
    c = CARTERAS[clave]
    h = snap.get("historial", {})
    items = []
    for ticker, peso, que_es in c["composicion"]:
        d = h.get(ticker)
        item = {"ticker": ticker, "peso": peso, "que_es": que_es, "monto": round(monto * peso / 100, 2)}
        if d:
            item["ultimos_3_meses"] = d["rend_periodo"]
            item["peor_caida"] = max(0.0, -d["peor_caida_periodo"])
            caida = (f"peor caída: −{pct(item['peor_caida'])}" if item["peor_caida"] > 0.0005
                     else "prácticamente nunca bajó")
            item["texto"] = (f"{que_es}. Últimos 3 meses: {'+' if d['rend_periodo'] >= 0 else '−'}"
                             f"{pct(abs(d['rend_periodo']))}; {caida}.")
        else:
            item["texto"] = que_es + ". (sin datos de precio hoy)"
        items.append(item)
    total = sum(p for _, p, _ in c["composicion"])
    peor = sum(i["peso"] * i.get("peor_caida", 0) for i in items) / total
    return {
        "nombre": c["nombre"], "items": items, "monto": monto,
        "resumen": (f"Si ponés {pesos(monto)} repartidos así, cada instrumento cae distinto: en los últimos 3 meses "
                    f"el promedio de sus peores caídas fue −{pct(peor)}."),
        "fuente": f"IOL Research, \"{REPORTE['titulo']}\" ({fecha(REPORTE['fecha'])}). Precios: MCP de IOL.",
        "url": c["url"],
    }


def por_mercado(snap: dict, tickers_del_mercado: set[str]) -> list[dict]:
    """Los instrumentos de la cartera oficial que son de un mercado (para quien no entiende ese mercado)."""
    return [i for i in cartera_sugerida(snap)["items"] if i["ticker"] in tickers_del_mercado]
