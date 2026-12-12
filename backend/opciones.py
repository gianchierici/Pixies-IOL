"""Tarjetas en criollo: Qué es / Cuánto ganás con $X / Qué puede salir mal / Cuándo tenés la plata.

Todos los números salen del snapshot (MCP de IOL, API REST, BCRA, INDEC). Fórmulas simples y a la vista:
  - caución:  ganancia = monto × TNA × días / 365          (TNA = tasa nominal anual, interés simple)
  - CER:      valor en 1 año ≈ (1 + IPC mensual)^12 × (1 + tasa real) − 1, suponiendo que la inflación
              sigue como el último dato del INDEC (supuesto explícito en la tarjeta)
  - USD:      dólares = pesos / MEP; ganancia en 1 año ≈ dólares × TIR
  - riesgo de precio ≈ duración modificada × cambio de tasa (1 punto de tasa → ~duración % de precio)
"""
from __future__ import annotations


from .perfiles import PERFILES, PerfilGranular, nombre, objetivo, validar_perfil

# Duración máxima (en años) por perfil: cuanto más larga, más se mueve el precio si cambian las tasas
DURACION_MAX = {"conservador": 1.5, "moderado": 3.0, "agresivo": 99.0}
# Ley de los bonos en dólares aceptada por perfil: ley NY da más protección legal si hay default
LEYES = {"conservador": ("NY",), "moderado": ("NY", "AR"), "agresivo": ("NY", "AR")}


# ---------- formato ----------

def pesos(x: float) -> str:
    return "$" + f"{x:,.0f}".replace(",", ".")


def dolares(x: float) -> str:
    return "US$" + f"{x:,.0f}".replace(",", ".")


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f}".replace(".", ",") + "%"


def fecha(iso: str | None) -> str:
    if not iso:
        return "s/d"
    a, m, d = iso[:10].split("-")
    return f"{d}/{m}/{a}"


def tarjeta(nombre, tipo, que_es, cuanto, riesgo, cuando, fuente) -> dict:
    return {"nombre": nombre, "tipo": tipo, "que_es": que_es, "cuanto": cuanto, "riesgo": riesgo,
            "cuando": cuando, "fuente": fuente}


# ---------- cálculos (puros) ----------

def caucion_mensual(tna: float) -> float:
    """TNA / 12: así se informa la tasa mensual de una caución o un plazo fijo."""
    return tna / 12


def ganancia_caucion(monto: float, tna: float, dias: int) -> float:
    return monto * tna * dias / 365


def rendimiento_cer_anual(tir_real: float, ipc_mensual: float) -> float:
    return (1 + ipc_mensual) ** 12 * (1 + tir_real) - 1


def rendimiento_cer(tir_real: float, ipc_mensual: float, dias: int) -> float:
    """Lo mismo para un plazo en días (si el bono vence antes del año, no se promete un año)."""
    return (1 + ipc_mensual) ** (dias / (365 / 12)) * (1 + tir_real) ** (dias / 365) - 1


def dias_entre(desde_iso: str | None, hasta_iso: str | None) -> int | None:
    from datetime import date
    if not desde_iso or not hasta_iso:
        return None
    return (date.fromisoformat(hasta_iso[:10]) - date.fromisoformat(desde_iso[:10])).days


def ganancia_usd_anual(monto_pesos: float, mep: float, tir: float) -> tuple[float, float]:
    usd = monto_pesos / mep
    return usd, usd * tir


# ---------- tarjetas por tipo ----------

def tarjeta_caucion(snap: dict, monto: float, dias: int = 30) -> dict:
    tna = snap["caucion"]["tna"]
    return tarjeta(
        f"Caución a {snap['caucion'].get('dias', 1)} día", "pesos",
        "Le prestás pesos a otros inversores por pocos días y el mercado (BYMA) garantiza que te devuelvan.",
        f"Con {pesos(monto)} a {dias} días: ~{pesos(ganancia_caucion(monto, tna, dias))} "
        f"(TNA {pct(tna)}, {pct(caucion_mensual(tna), 2)} por mes, antes de comisiones).",
        "Muy bajo de no cobrar. Pero si la inflación es mayor que la tasa, tus pesos compran menos.",
        "Al terminar el plazo que elijas (desde 1 día).",
        snap.get("fuentes", {}).get("caucion", "MCP get_caucion_rates"),
    )


def tarjeta_cer(b: dict, snap: dict, monto: float) -> dict:
    ipc = snap["ipc"]["var"]
    dias_vto = dias_entre(snap.get("asof"), b.get("vto"))
    dias = min(365, dias_vto) if dias_vto and dias_vto > 0 else 365
    plazo = "en un año" if dias == 365 else f"al vencimiento (en {dias} días)"
    r = rendimiento_cer(b["tir_real"], ipc, dias)
    return tarjeta(
        b["ticker"], "cer",
        "Bono del Tesoro que ajusta por inflación (CER) y además paga una tasa por encima de ella.",
        f"Si la inflación sigue en {pct(ipc, 2)} por mes, con {pesos(monto)} {plazo} tendrías "
        f"~{pesos(monto * (1 + r))}: inflación + {pct(b['tir_real'])} anual.",
        f"Si la inflación baja, ganás menos. Si vendés antes de que venza, el precio puede bajar: "
        f"si las tasas suben 1 punto, cae ~{pct(b['dur'] / 100)}.",
        f"Al vencimiento, el {fecha(b.get('vto'))}. Se puede vender antes en el mercado.",
        snap.get("fuentes", {}).get("cer", "MCP get_yield_curve") + "; inflación: " + snap.get("fuentes", {}).get("ipc", "INDEC"),
    )


def tarjeta_usd(b: dict, snap: dict, monto: float) -> dict:
    usd, gan = ganancia_usd_anual(monto, snap["mep"], b["tir"])
    return tarjeta(
        b["ticker"], "usd",
        f"Bono del Estado argentino en dólares (ley {'Nueva York' if b['ley'] == 'NY' else 'argentina'}).",
        f"Con {pesos(monto)} comprás ~{dolares(usd)} (MEP {pesos(snap['mep'])}). Si lo tenés un año, "
        f"ganás ~{dolares(gan)} ({pct(b['tir'])} anual) si el país paga.",
        f"Depende de que Argentina pague. Si sube el riesgo país, el precio baja: ~{pct(b['dur'] / 100)} "
        f"por cada punto de tasa.",
        f"Próximo pago el {fecha(b.get('proximo_pago'))}"
        + (f" (en {b['dias']} días)" if b.get("dias") is not None else "") + ".",
        snap.get("fuentes", {}).get("usd", "MCP get_yield_curve"),
    )


def tarjeta_accion(a: dict, snap: dict, monto: float) -> dict:
    return tarjeta(
        a["ticker"], "acciones",
        "Parte de una empresa. No paga una tasa: ganás si sube el precio (y con dividendos, si los hay).",
        f"No hay ganancia fija. Hoy se movió {'+' if a['var'] >= 0 else ''}{pct(a['var'], 2)}: "
        f"con {pesos(monto)}, son {pesos(monto * a['var'])}.",
        "Es lo más riesgoso: puede bajar mucho en pocos días.",
        "Cuando la vendas (la plata llega al día hábil siguiente).",
        snap.get("fuentes", {}).get("acciones", "API REST IOL"),
    )


# ---------- qué opciones mostrar ----------

def _dur_max(perfil, tipo: str) -> float:
    if isinstance(perfil, PerfilGranular):
        return perfil.duracion_max.get(tipo, DURACION_MAX[perfil.cercano])
    return DURACION_MAX[perfil]


def _leyes(perfil) -> tuple:
    return LEYES[perfil.cercano if isinstance(perfil, PerfilGranular) else perfil]


def opciones_para(tipo: str, perfil: str, snap: dict, monto: float, n: int = 2) -> list[dict]:
    """Hasta n tarjetas del tipo pedido que entran en el perfil. Orden: mayor rendimiento dentro de lo permitido."""
    perfil = validar_perfil(perfil)
    if tipo == "pesos":
        return [tarjeta_caucion(snap, monto)] if snap.get("caucion", {}).get("tna") else []
    if tipo == "cer":
        c = [b for b in snap.get("cer", []) if b["tir_real"] > 0 and b["dur"] <= _dur_max(perfil, "cer")]
        return [tarjeta_cer(b, snap, monto) for b in sorted(c, key=lambda b: -b["tir_real"])[:n]]
    if tipo == "usd":
        c = [b for b in snap.get("usd", []) if b["ley"] in _leyes(perfil) and b["dur"] <= _dur_max(perfil, "usd")]
        return [tarjeta_usd(b, snap, monto) for b in sorted(c, key=lambda b: -b["tir"])[:n]]
    if tipo == "acciones":
        if objetivo(perfil)["acciones"] == 0:
            return []                                    # acciones nunca para conservador
        return [tarjeta_accion(a, snap, monto) for a in snap.get("acciones", [])[:n]]
    raise ValueError(f"tipo desconocido: {tipo}")


def explorar(perfil, snap: dict, monto: float = 1_000_000, riesgoso: bool = False) -> dict:
    """Opciones del perfil y, si se pide, las del perfil siguiente más arriesgado (con aviso)."""
    perfil = validar_perfil(perfil)
    obj = objetivo(perfil)
    opciones = [t for tipo in obj if obj[tipo] > 0 for t in opciones_para(tipo, perfil, snap, monto)]
    out = {"opciones": opciones, "riesgosas": [], "aviso": None}
    base = perfil.cercano if isinstance(perfil, PerfilGranular) else perfil
    i = PERFILES.index(base)
    if riesgoso and i < len(PERFILES) - 1:
        siguiente = PERFILES[i + 1]
        vistos = {o["nombre"] for o in opciones}
        out["riesgosas"] = [t for tipo, v in objetivo(siguiente).items() if v > 0
                            for t in opciones_para(tipo, siguiente, snap, monto) if t["nombre"] not in vistos]
        out["aviso"] = (f"Estas opciones corresponden a un perfil {siguiente}: pueden subir y bajar más de lo que "
                        f"tu perfil {nombre(perfil)} acepta. Si cambiaste tu forma de invertir, rehacé el test de IOL.")
    return out
