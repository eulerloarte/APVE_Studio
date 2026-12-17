"""Resolve historical visual labels for matching without rewriting saved content."""

from collections.abc import Iterable
from typing import cast, get_args

from .contracts import Typology

_CURRENT = frozenset(get_args(Typology))
_ALIASES: dict[str, Typology | None] = {
    "programacion": "tecnico-consola",
    "inteligencia-artificial": "tecnico-consola",
    "emprendimiento": "comparativa-negocios",
    "finanzas": "analisis-y-guia",
    "visualizacion-de-datos": "analisis-y-guia",
    "divulgacion": "analisis-y-guia",
    "hibrido": None,
}


def normalize_typologies(values: Iterable[str]) -> list[Typology]:
    current: dict[Typology, None] = {}
    for value in values:
        niche = cast(Typology, value) if value in _CURRENT else _ALIASES.get(value)
        if niche is not None:
            current[niche] = None
    return list(current)


def matching_stored_typologies(values: Iterable[Typology]) -> list[str]:
    scope = set(values)
    return sorted(scope | {alias for alias, niche in _ALIASES.items() if niche in scope})
