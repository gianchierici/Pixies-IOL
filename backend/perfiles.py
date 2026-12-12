"""Perfiles inversores: objetivos por tipo de inversión, carteras de ejemplo y alineación.

El perfil NO se calcula acá: lo elige el usuario según el test oficial de IOL (declaración regulada por la CNV).
https://iol.invertironline.com/User/MiPerfilCliente?evaluarPerfilInversor=True
El MCP y la API REST no exponen el perfil (verificado por el equipo): por eso la interfaz ProfileProvider
tiene una implementación manual hoy y una para el MCP el día que exista `get_investor_profile`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Union

TIPOS = ("pesos", "cer", "usd", "acciones")
# pesos = caución/FCI (plata en pesos de corto plazo) · cer = bonos que ajustan por inflación
# usd = bonos en dólares · acciones = renta variable

PERFILES = ("conservador", "moderado", "agresivo")

# % de la cartera que conviene tener en cada tipo según el perfil (suman 100)
OBJETIVOS: dict[str, dict[str, float]] = {
    "conservador": {"pesos": 50, "cer": 25, "usd": 25, "acciones": 0},
    "moderado": {"pesos": 25, "cer": 25, "usd": 35, "acciones": 15},
    "agresivo": {"pesos": 10, "cer": 10, "usd": 40, "acciones": 40},
}

AVISO_LEGAL = "Información de mercado según el perfil elegido. No es recomendación de inversión."


@dataclass
class Cartera:
    total: float                       # en pesos
    composicion: dict[str, float]      # % por tipo (suman 100)

    def monto(self, tipo: str) -> float:
        return self.total * self.composicion.get(tipo, 0) / 100


# Carteras de ejemplo para quien no conecta su cuenta (o no es cliente de IOL)
CARTERAS_EJEMPLO: dict[str, Cartera] = {
    "conservador": Cartera(1_500_000, {"pesos": 70, "cer": 15, "usd": 15, "acciones": 0}),
    "moderado": Cartera(2_450_000, {"pesos": 40, "cer": 0, "usd": 35, "acciones": 25}),
    "agresivo": Cartera(4_000_000, {"pesos": 15, "cer": 0, "usd": 35, "acciones": 50}),
}


@dataclass
class PerfilGranular:
    """Perfil a medida, por tipo de inversión (sale del swipe, ver swipe.py).

    objetivo:     % de la cartera por tipo (suman 100)
    caida_max:    peor caída real que la persona aceptó en cada tipo (0.15 = 15%); 0 si no aceptó ninguno
    duracion_max: años de duración máxima aceptada por tipo (bonos)
    no_entiende:  tipos donde marcó "No lo entiendo" (y ninguno "Lo compraría"): primero hay que explicarlos
    cercano:      perfil oficial más parecido (para comparar con el test de IOL)
    """
    objetivo: dict[str, float]
    caida_max: dict[str, float] = field(default_factory=dict)
    duracion_max: dict[str, float] = field(default_factory=dict)
    no_entiende: list[str] = field(default_factory=list)
    cercano: str = "moderado"
    aceptados: list[str] = field(default_factory=list)   # tickers que marcó "Lo compraría"
    por_mercado: dict[str, dict] = field(default_factory=dict)  # detalle del swipe por mercado

    @property
    def nombre(self) -> str:
        return "a medida"


Perfil = Union[str, PerfilGranular]


def validar_perfil(perfil: Perfil) -> Perfil:
    if isinstance(perfil, PerfilGranular):
        return perfil
    p = (perfil or "").strip().lower()
    if p not in PERFILES:
        raise ValueError(f"perfil desconocido: {perfil!r} (válidos: {', '.join(PERFILES)})")
    return p


def objetivo(perfil: Perfil) -> dict[str, float]:
    p = validar_perfil(perfil)
    return p.objetivo if isinstance(p, PerfilGranular) else OBJETIVOS[p]


def nombre(perfil: Perfil) -> str:
    p = validar_perfil(perfil)
    return p.nombre if isinstance(p, PerfilGranular) else p


def perfil_cercano(obj: dict[str, float]) -> str:
    """El perfil oficial cuyo objetivo se parece más (menor diferencia total)."""
    return min(PERFILES, key=lambda p: sum(abs(obj.get(t, 0) - OBJETIVOS[p][t]) for t in TIPOS))


def alineacion(composicion: dict[str, float], perfil: Perfil) -> float:
    """Qué tan parecida es la cartera al objetivo del perfil, de 0 a 100.

    alineación = 100 − Σ |cartera_tipo − objetivo_tipo| / 2
    Se divide por 2 porque cada punto que sobra en un tipo falta en otro: sin dividir, una cartera
    totalmente opuesta daría −100 en vez de 0.
    """
    obj = objetivo(perfil)
    desvio = sum(abs(composicion.get(t, 0) - obj[t]) for t in TIPOS)
    return round(max(0.0, 100 - desvio / 2), 1)


def desvios(composicion: dict[str, float], perfil: Perfil) -> dict[str, float]:
    """Puntos porcentuales de más (+) o de menos (−) por tipo respecto del objetivo."""
    obj = objetivo(perfil)
    return {t: composicion.get(t, 0) - obj[t] for t in TIPOS}


# ---------- de dónde sale el perfil ----------

class ProfileProvider(Protocol):
    def perfil(self) -> str: ...


class ManualProfileProvider:
    """Hoy: el usuario elige el perfil que le dio el test oficial de IOL."""

    def __init__(self, perfil: str):
        self._p = validar_perfil(perfil)

    def perfil(self) -> str:
        return self._p


class MCPProfileProvider:
    """Futuro: cuando IOL exponga `get_investor_profile` en el MCP (lo proponemos en el pitch)."""

    def __init__(self, llamar):
        self._llamar = llamar          # función que ejecuta una herramienta del MCP

    def perfil(self) -> str:
        raise NotImplementedError("El MCP de IOL todavía no expone el perfil inversor (get_investor_profile)")
