"""Incentivos para el primer depósito: razones concretas, con datos reales, para dar el primer paso.

Todos usan el snapshot (MCP, INDEC, BCRA) y lo que la persona eligió en el swipe; ninguno promete rendimientos.
  fantasma   "Si el 01/09 hubieras puesto $10.000 en lo que elegiste, hoy tendrías $X" (get_price_history)
  cobro      "El GD30 paga el 09/01: con tus ahorros cobrarías US$X ese día" (get_yield_curve, próximo pago)
  costo      "Desde que abriste la cuenta, tus ahorros quietos perdieron $X" (IPC del INDEC)
  tasas      fondo de dinero vs. caución vs. plazo fijo (BADLAR) vs. inflación, en una sola tabla
  misiones   checklist corta; al depositar se desbloquea el seguimiento y la categoría a medida
`recordatorio(dias)` elige UNO por día según el calendario (para el job diario: nunca más de un aviso por día).
"""
from __future__ import annotations

from datetime import date

from .opciones import dolares, fecha, pct, pesos
from .perfiles import PerfilGranular

MONTO = 10_000
POR_DEFECTO = ["IOLCAMA"]                       # si no hizo el swipe: lo más simple
CALENDARIO = {1: "fantasma", 3: "cobro", 7: "costo", 14: "tasas", 21: "misiones", 30: "fantasma"}
AVISO = "Datos reales de mercado. Rendimientos pasados no aseguran rendimientos futuros. No es recomendación de inversión."


def _en_dolares(ticker: str, snap: dict) -> bool:
    return (any(b["ticker"] == ticker for b in snap.get("usd", []))
            or any(f["ticker"] == ticker and f.get("moneda") == "USD" for f in snap.get("fci", [])))


def _meses(desde: str, hasta: str) -> float:
    return (date.fromisoformat(hasta[:10]) - date.fromisoformat(desde[:10])).days / 30


def cartera_fantasma(snap: dict, swipe: PerfilGranular | None = None, monto: float = MONTO) -> dict | None:
    hist = snap.get("historial", {})
    elegidos = [t for t in (swipe.aceptados if swipe else []) if t in hist] or [t for t in POR_DEFECTO if t in hist]
    if not elegidos:
        return None
    parte = monto / len(elegidos)
    lineas, total_ars, ars = [], 0.0, 0
    for t in elegidos:
        h = hist[t]
        r = h["rend_periodo"]
        moneda = "en dólares" if _en_dolares(t, snap) else "en pesos"
        lineas.append({"ticker": t, "rend": r, "texto": f"{t.rstrip('D') if moneda == 'en dólares' else t}: "
                                                          f"{'+' if r >= 0 else '−'}{pct(abs(r))} {moneda}"})
        if moneda == "en pesos":
            total_ars += parte * (1 + r)
            ars += 1
    h0 = hist[elegidos[0]]
    meses = _meses(h0["desde"], h0["hasta"])
    perdida_banco = monto * ((1 + snap["ipc"]["var"]) ** meses - 1)
    texto = f"Si el {fecha(h0['desde'])} hubieras puesto {pesos(monto)} en lo que elegiste"
    if ars == len(elegidos):
        texto += f", hoy tendrías ~{pesos(total_ars)} (+{pesos(total_ars - monto)})."
    else:
        texto += ", así les fue: " + "; ".join(l["texto"] for l in lineas) + "."
    texto += f" Quietos en el banco habrían perdido ~{pesos(perdida_banco)} de poder de compra."
    return {"id": "fantasma", "titulo": "Lo que habría pasado", "texto": texto, "lineas": lineas,
            "valor_hoy": round(total_ars, 2) if ars == len(elegidos) else None,
            "fuente": snap.get("fuentes", {}).get("historial", "MCP get_price_history")}


def proximo_cobro(snap: dict, swipe: PerfilGranular | None = None, ahorro: float = 500_000) -> dict | None:
    bonos = [b for b in snap.get("usd", []) if b.get("dias") and b.get("pago_proximo") and b.get("precio")]
    elegidos = [b for b in bonos if swipe and b["ticker"] in swipe.aceptados]
    def cobro_de(b):                                    # precio y pago son por cada 100 nominales
        return ahorro / snap["mep"] / b["precio"] * b["pago_proximo"]
    b = max(elegidos or [b for b in bonos if b["ticker"] == "GD30D"] or bonos, key=cobro_de, default=None)
    if not b:
        return None
    cobro = cobro_de(b)
    return {"id": "cobro", "titulo": "Un cobro que se viene", "ticker": b["ticker"], "dias": b["dias"],
            "cobro_usd": round(cobro, 2),
            "texto": f"El bono {b['ticker'].rstrip('D')} paga el {fecha(b['proximo_pago'])} (en {b['dias']} días). "
                     f"Con {pesos(ahorro)} cobrarías ~{dolares(cobro)} ese día, entre intereses y devolución de "
                     "capital. Para cobrarlo hay que tenerlo antes de la fecha de corte (unos días antes del pago).",
            "fuente": snap.get("fuentes", {}).get("usd", "MCP get_yield_curve")}


def costo_acumulado(dias: int, snap: dict, ahorro: float = 500_000) -> dict:
    dias = max(dias, 30)                       # menos de un mes: se muestra el costo de un mes
    perdida = ahorro * ((1 + snap["ipc"]["var"]) ** (dias / 30) - 1)
    return {"id": "costo", "titulo": "Lo que cuesta esperar", "perdida": round(perdida, 2),
            "texto": f"En {dias} días, {pesos(ahorro)} quietos pierden ~{pesos(perdida)} de poder de compra "
                     f"(con la inflación de {pct(snap['ipc']['var'], 2)} por mes del último dato).",
            "fuente": snap.get("fuentes", {}).get("ipc", "INDEC")}


def comparar_tasas(snap: dict) -> dict:
    filas = []
    fci = next((f for f in snap.get("fci", []) if f.get("moneda", "ARS") == "ARS"), None)
    if fci:
        filas.append({"nombre": f"Fondo de dinero ({fci['nombre']})", "mensual": (1 + fci["rend_diario"]) ** 30 - 1,
                      "nota": "La sacás cuando quieras"})
    if snap.get("caucion", {}).get("tna"):
        filas.append({"nombre": "Caución", "mensual": snap["caucion"]["tna"] / 12,
                      "nota": f"Desde {pesos(snap['caucion'].get('min') or 0)}"})
    if snap.get("bcra", {}).get("badlar"):
        filas.append({"nombre": "Plazo fijo grande (tasa BADLAR del BCRA)", "mensual": snap["bcra"]["badlar"] / 12,
                      "nota": "Referencia: los bancos suelen pagar menos a montos chicos"})
    ipc = snap["ipc"]["var"]
    for f in filas:
        f["le_gana"] = f["mensual"] > ipc
    filas.sort(key=lambda f: -f["mensual"])
    filas.append({"nombre": f"Inflación ({snap['ipc'].get('mes', 'último mes')})", "mensual": ipc, "nota": "INDEC",
                  "le_gana": None})
    return {"id": "tasas", "titulo": "Cuánto paga cada opción por mes", "filas": filas,
            "texto": ("Comparado por mes, con los datos de hoy." if any(f["le_gana"] for f in filas[:-1]) else
                      "Con el último dato de inflación ninguna le gana, pero todas pierden mucho menos que dejar la "
                      "plata quieta."),
            "fuente": "MCP (fondos y caución), BCRA (BADLAR), INDEC (inflación)"}


def misiones(swipe: PerfilGranular | None = None, deposito: bool = False, invirtio: bool = False,
             mercados: int = 0) -> dict:
    pasos = [
        {"id": "cuenta", "texto": "Abrir tu cuenta en IOL", "hecho": True},
        {"id": "mapa", "texto": "Armar tu mapa de inversiones (2 minutos)", "hecho": swipe is not None},
        {"id": "deposito", "texto": "Hacer tu primer depósito (cualquier monto)", "hecho": deposito},
        {"id": "inversion", "texto": f"Tu primera inversión de {pesos(MONTO)}", "hecho": invirtio},
        {"id": "diversificar", "texto": "Tener inversiones en 3 mercados distintos", "hecho": mercados >= 3},
    ]
    hechos = sum(p["hecho"] for p in pasos)
    return {"id": "misiones", "titulo": f"Tu camino: {hechos} de {len(pasos)}", "pasos": pasos,
            "progreso": round(hechos / len(pasos), 2),
            "desbloquea": "Con tu primer depósito se activa el seguimiento de tu cartera real y tu categoría a medida.",
            "texto": next((p["texto"] for p in pasos if not p["hecho"]), "¡Completaste todo!")}


def todos(snap: dict, swipe: PerfilGranular | None = None, ahorro: float = 500_000, dias: int = 0) -> list[dict]:
    """Todos los incentivos disponibles, del más concreto al más general."""
    out = [cartera_fantasma(snap, swipe), proximo_cobro(snap, swipe, ahorro), costo_acumulado(dias, snap, ahorro),
           comparar_tasas(snap), misiones(swipe)]
    return [{**i, "aviso": AVISO} for i in out if i]


def recordatorio(dias: int, snap: dict, swipe: PerfilGranular | None = None, ahorro: float = 500_000) -> dict | None:
    """El incentivo que toca hoy según el calendario (o None: no se manda nada ese día)."""
    clave = CALENDARIO.get(dias)
    if not clave:
        return None
    return next((i for i in todos(snap, swipe, ahorro, dias) if i["id"] == clave), None)
