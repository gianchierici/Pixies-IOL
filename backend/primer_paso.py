"""Hook del primer depósito: para el cliente que abrió la cuenta y nunca depositó.

1. Detectarlo: saldo cero en pesos y en dólares y ninguna posición (MCP get_balance + get_portfolio).
2. "Lo que te cuesta esperar": plata quieta en el banco pierde la inflación cada mes (IPC del INDEC).
3. "Tu primer paso": un monto chico en la opción que la persona ACEPTÓ en el swipe, con lo que gana
   en un mes, calculado con datos reales. Prioridad: la que le gana a la inflación con menos riesgo.
4. Botón "Depositar en IOL". La app nunca deposita ni opera: solo lleva a la pantalla de IOL.
"""
from __future__ import annotations

from . import incentivos
from .opciones import dias_entre, fecha, ganancia_usd_anual, pct, pesos, rendimiento_cer, tarjeta_caucion
from .perfiles import PerfilGranular

MONTO_PRIMER_PASO = 10_000
ORDEN = ("cer", "pesos", "usd")           # acciones no son un buen primer paso
DIAS_MES = 30


def sin_deposito(cuenta: dict) -> bool:
    """cuenta = {saldo_ars, saldo_usd, posiciones} (lo arma la parte de datos desde el MCP)."""
    return not cuenta.get("saldo_ars") and not cuenta.get("saldo_usd") and not cuenta.get("posiciones")


def costo_de_esperar(monto: float, snap: dict) -> dict:
    ipc = snap["ipc"]["var"]
    perdida = monto * ipc
    return {"monto": monto, "inflacion_mensual": ipc, "perdida_mensual": round(perdida, 2),
            "texto": f"Tus {pesos(monto)} quietos en el banco pierden ~{pesos(perdida)} de poder de compra por mes "
                     f"(la inflación fue {pct(ipc, 2)} en {snap['ipc'].get('mes', 'el último mes')}).",
            "fuente": snap.get("fuentes", {}).get("ipc", "INDEC")}


def _fci(snap: dict, monto: float, ticker: str | None = None) -> dict | None:
    """Fondo de dinero en pesos (el elegido, o el primero de la lista)."""
    pesos_ = [f for f in snap.get("fci", []) if f.get("moneda", "ARS") == "ARS"]
    f = next((f for f in pesos_ if f["ticker"] == ticker), None) or next(iter(pesos_), None)
    if not f:
        return None
    mensual = (1 + f["rend_diario"]) ** DIAS_MES - 1
    return {"tipo": "pesos", "nombre": f["nombre"], "ticker": f["ticker"], "rend_mes": mensual,
            "ganancia_dia": round(monto * f["rend_diario"], 2), "ganancia_mes": round(monto * mensual, 2),
            "cuando": "La sacás cuando quieras, en el día.",
            "minimo": f.get("minimo"), "fuente": snap.get("fuentes", {}).get("fci", "MCP")}


def _cer(snap: dict, monto: float, perfil: PerfilGranular) -> dict | None:
    # solo los bonos que la persona marcó "Lo compraría": no le proponemos algo que no eligió
    c = [b for b in snap.get("cer", []) if b["tir_real"] > 0 and b["ticker"] in perfil.aceptados]
    if not c:
        return None
    b = max(c, key=lambda b: b["tir_real"])
    r = rendimiento_cer(b["tir_real"], snap["ipc"]["var"], DIAS_MES)
    dias_vto = dias_entre(snap.get("asof"), b.get("vto"))
    return {"tipo": "cer", "nombre": f"Bono CER {b['ticker']}", "ticker": b["ticker"], "rend_mes": r,
            "ganancia_dia": round(monto * r / DIAS_MES, 2), "ganancia_mes": round(monto * r, 2),
            "cuando": f"Vence en {dias_vto} días; lo podés vender antes en el mercado (el precio puede moverse).",
            "minimo": None, "fuente": snap.get("fuentes", {}).get("cer", "MCP get_yield_curve")}


def _usd(snap: dict, monto: float, perfil: PerfilGranular) -> dict | None:
    c = [b for b in snap.get("usd", []) if b["ticker"] in perfil.aceptados]
    if not c:
        return None
    b = max(c, key=lambda b: b["tir"])
    _, gan_anual = ganancia_usd_anual(monto, snap["mep"], b["tir"])
    return {"tipo": "usd", "nombre": f"Bono en dólares {b['ticker']}", "ticker": b["ticker"], "rend_mes": b["tir"] / 12,
            "ganancia_dia": None, "ganancia_mes": round(gan_anual / 12 * snap["mep"], 2),
            "cuando": f"Próximo pago el {fecha(b.get('proximo_pago'))}.",
            "minimo": None, "fuente": snap.get("fuentes", {}).get("usd", "MCP get_yield_curve")}


def elegir(perfil: PerfilGranular, snap: dict, monto: float) -> dict:
    """La opción del primer paso: un instrumento que la persona marcó "Lo compraría", en orden de prioridad
    (CER primero porque le gana a la inflación; después el fondo de dinero; después dólares)."""
    for tipo in ORDEN:
        if tipo in perfil.no_entiende or perfil.objetivo.get(tipo, 0) <= 0:
            continue
        o = {"cer": lambda: _cer(snap, monto, perfil),
             "pesos": lambda: next((_fci(snap, monto, f["ticker"]) for f in snap.get("fci", [])
                                    if f["ticker"] in perfil.aceptados and f.get("moneda", "ARS") == "ARS"), None),
             "usd": lambda: _usd(snap, monto, perfil)}[tipo]()
        if o:
            return o
    return _fci(snap, monto)                # por defecto, lo más simple: fondo de dinero


def primer_paso(perfil: PerfilGranular, snap: dict, ahorro: float = 500_000,
                monto: float = MONTO_PRIMER_PASO, dias: int = 0) -> dict:
    """Pantalla del primer depósito. `ahorro` = lo que la persona dice que tiene quieto;
    `dias` = días desde que abrió la cuenta (para el costo acumulado de los incentivos)."""
    o = elegir(perfil, snap, monto)
    ipc = snap["ipc"]["var"]
    gana = o["rend_mes"] > ipc
    comparacion = (f"le gana a la inflación ({pct(ipc, 2)} por mes)" if gana
                   else f"pierde menos que dejarla quieta (la inflación fue {pct(ipc, 2)})")
    texto = (f"Tu primer paso: {pesos(monto)} en {o['nombre']}. En un mes serían ~{pesos(monto + o['ganancia_mes'])} "
             f"(+{pesos(o['ganancia_mes'])}, {pct(o['rend_mes'], 2)}): {comparacion}.")
    out = {
        "costo_esperar": costo_de_esperar(ahorro, snap),
        "paso": {**o, "monto": monto, "le_gana_a_la_inflacion": gana, "texto": texto},
        "cta": {"texto": "Depositar en IOL", "url": None,
                "nota": "VERIFICAR con IOL el link directo a la pantalla de depósito. La app no deposita ni opera."},
        "incentivos": incentivos.todos(snap, perfil, ahorro, dias),
        "aviso": "Información de mercado según tus preferencias. No es recomendación de inversión.",
    }
    if ahorro >= snap.get("caucion", {}).get("min", float("inf")):
        out["si_depositas_todo"] = tarjeta_caucion(snap, ahorro)
    return out
