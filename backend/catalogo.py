"""Catálogo: a qué tipo y rubro pertenece cada instrumento y qué tan movido es (nivel 1 a 5).

- El RUBRO sale de una tabla fija (abajo): el MCP da el tipo de activo (`get_asset_info.type`) pero no el sector.
- El NIVEL no sale de la tabla: se calcula con la peor caída real del instrumento (`get_price_history`, campo
  `historial` del snapshot). Solo si no hay historial se usa el nivel típico del rubro.

Niveles (peor caída en el período):  1 Quieto (<1%) · 2 Tranquilo (<5%) · 3 Se mueve (<15%) · 4 Movido (<30%)
                                     · 5 Montaña rusa (≥30%)
"""
from __future__ import annotations

NIVELES = {1: "Quieto", 2: "Tranquilo", 3: "Se mueve", 4: "Movido", 5: "Montaña rusa"}
CORTES = (0.01, 0.05, 0.15, 0.30)

# rubro: (tipo de la cartera, nombre para la persona, nivel típico si no hay historial, mercado del swipe)
RUBROS: dict[str, tuple[str, str, int, str]] = {
    "dinero": ("pesos", "Fondos de dinero y caución", 1, "pesos"),
    "tasa_fija": ("pesos", "Bonos a tasa fija en pesos", 2, "pesos"),
    "cer": ("cer", "Bonos que ajustan por inflación", 2, "cer"),
    "fondo_usd": ("usd", "Fondos en dólares", 1, "dolares"),
    "soberanos_ny": ("usd", "Bonos del Estado en dólares (ley Nueva York)", 3, "dolares"),
    "soberanos_ar": ("usd", "Bonos del Estado en dólares (ley argentina)", 3, "dolares"),
    "on": ("usd", "Bonos de empresas (ON)", 2, "on"),
    "bancos": ("acciones", "Bancos argentinos", 5, "acciones_ar"),
    "energia": ("acciones", "Energía y petróleo argentino", 5, "acciones_ar"),
    "servicios": ("acciones", "Servicios públicos argentinos (luz, gas, telecomunicaciones)", 5, "acciones_ar"),
    "materiales": ("acciones", "Industria argentina (aluminio, acero, cemento)", 4, "acciones_ar"),
    "acciones_ar": ("acciones", "Otras acciones argentinas", 5, "acciones_ar"),
    "indices_eeuu": ("acciones", "Canastas amplias de EE.UU. (ETF)", 3, "cedears"),
    "tecnologia_eeuu": ("acciones", "Tecnología de EE.UU.", 4, "cedears"),
    "defensivas_eeuu": ("acciones", "Consumo y salud de EE.UU. (defensivas)", 3, "cedears"),
    "cedears": ("acciones", "Otras empresas de EE.UU. (CEDEARs)", 4, "cedears"),
}

TICKERS: dict[str, str] = {
    **dict.fromkeys(["IOLCAMA", "PRCPPEB", "CAUCION"], "dinero"),
    **dict.fromkeys(["T30A7"], "tasa_fija"),
    **dict.fromkeys(["IOLDOLD"], "fondo_usd"),
    **dict.fromkeys(["YMCXO", "TTCAO", "VSCRO"], "on"),
    **dict.fromkeys(["GGAL", "BMA", "BBAR", "SUPV", "VALO"], "bancos"),
    **dict.fromkeys(["YPFD", "PAMP", "VIST", "TGSU2", "TGNO4", "CEPU"], "energia"),
    **dict.fromkeys(["TRAN", "EDN", "TECO2", "METR", "CECO2"], "servicios"),
    **dict.fromkeys(["ALUA", "TXAR", "LOMA", "HARG"], "materiales"),
    **dict.fromkeys(["SPY", "RSP", "DIA", "IWM", "BRKB"], "indices_eeuu"),
    **dict.fromkeys(["QQQ", "NVDA", "AAPL", "GOOGL", "MSFT", "AMZN", "META", "MELI", "TSLA"], "tecnologia_eeuu"),
    **dict.fromkeys(["XLP", "XLV", "KO", "PG", "JNJ", "WMT", "PEP"], "defensivas_eeuu"),
}

# get_asset_info.type → rubro genérico (VERIFICAR los nombres exactos de los tipos que devuelve el MCP)
POR_TIPO_IOL = {"ACCIONES": "acciones_ar", "CEDEARS": "cedears", "TITULOSPUBLICOS": "soberanos_ar",
                "OBLIGACIONESNEGOCIABLES": "on", "FONDOCOMUNDEINVERSION": "dinero", "LETRAS": "tasa_fija"}


def nivel_de(caida: float) -> int:
    """Peor caída (0.12 = 12%) → nivel de 1 a 5."""
    return 1 + sum(caida >= c for c in CORTES)


def _en_snapshot(ticker: str, snap: dict) -> tuple[str, str] | None:
    """(rubro, ticker como figura en el snapshot) si el bono o fondo está en el snapshot."""
    for t in (ticker, ticker + "D"):                # el MCP usa GD30D; en la cartera puede figurar GD30
        b = next((b for b in snap.get("usd", []) if b["ticker"] == t), None)
        if b:
            return ("soberanos_ny" if b.get("ley") == "NY" else "soberanos_ar"), t
        if any(b["ticker"] == t for b in snap.get("cer", [])):
            return "cer", t
        f = next((f for f in snap.get("fci", []) if f["ticker"] == t), None)
        if f:
            return ("fondo_usd" if f.get("moneda") == "USD" else "dinero"), t
    return None


def clasificar(ticker: str, snap: dict, tipo_iol: str | None = None) -> dict:
    """Rubro, tipo y nivel de un instrumento. `tipo_iol` = get_asset_info.type, por si no está en la tabla."""
    t = (ticker or "").upper().strip()
    rubro, clave = TICKERS.get(t), t
    if not rubro:
        hit = _en_snapshot(t, snap)
        if hit:
            rubro, clave = hit
    if not rubro and len(t) > 3 and t[-1] in "DC" and t[:-1] in TICKERS:   # GGALD = GGAL en dólares
        rubro, clave = TICKERS[t[:-1]], t[:-1]
    if not rubro:
        rubro = POR_TIPO_IOL.get((tipo_iol or "").upper().replace(" ", ""), "acciones_ar")
    tipo, nombre_rubro, nivel_tipico, mercado = RUBROS[rubro]
    h = snap.get("historial", {}).get(clave) or snap.get("historial", {}).get(t)
    if h:
        caida = max(0.0, -h["peor_caida_periodo"])
        nivel, origen = nivel_de(caida), f"peor caída real desde {h['desde']}"
    else:
        caida, nivel, origen = None, nivel_tipico, "nivel típico del rubro (sin historial)"
    return {"ticker": t, "rubro": rubro, "nombre_rubro": nombre_rubro, "tipo": tipo, "mercado": mercado,
            "caida": caida, "nivel": nivel, "nivel_nombre": NIVELES[nivel], "origen_nivel": origen}


def instrumentos(snap: dict) -> list[dict]:
    """Todo lo que tiene historial en el snapshot, clasificado (para proponer escalones)."""
    return [clasificar(t, snap) for t in snap.get("historial", {})]
