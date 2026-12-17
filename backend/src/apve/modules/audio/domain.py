from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

_WORDS = re.compile(r"[+-]?\d+(?:[.,]\d+)?(?:\s*%)?|[^\W\d_]+(?:[’'-][^\W\d_]+)*")
_EDITORIAL_WORDS = re.compile(
    r"[+-]?\d+(?:[.,]\d+)?(?:\s*%)?|p\.\s*ej\.|"
    r"(?:Sr|Sra|Dr|Dra|aprox|etc)\.|[^\W\d_]+(?:[’'-][^\W\d_]+)*|[%$€&+=]",
    re.IGNORECASE,
)
_READINGS = {
    "p. ej.": "por ejemplo",
    "sr.": "señor",
    "sra.": "señora",
    "dr.": "doctor",
    "dra.": "doctora",
    "aprox.": "aproximadamente",
    "etc.": "etcétera",
    "%": "por ciento",
    "$": "dólares",
    "€": "euros",
    "&": "y",
    "+": "más",
    "=": "igual a",
    "API": "a pe i",
    "CPU": "ce pe u",
    "FPS": "efe pe ese",
    "IA": "i a",
    "URL": "u erre ele",
}
_NUMBERS = (
    "cero",
    "uno",
    "dos",
    "tres",
    "cuatro",
    "cinco",
    "seis",
    "siete",
    "ocho",
    "nueve",
    "diez",
    "once",
    "doce",
    "trece",
    "catorce",
    "quince",
    "dieciséis",
    "diecisiete",
    "dieciocho",
    "diecinueve",
    "veinte",
    "veintiuno",
    "veintidós",
    "veintitrés",
    "veinticuatro",
    "veinticinco",
    "veintiséis",
    "veintisiete",
    "veintiocho",
    "veintinueve",
)
_TENS = ("treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa")
_HUNDREDS = (
    "ciento",
    "doscientos",
    "trescientos",
    "cuatrocientos",
    "quinientos",
    "seiscientos",
    "setecientos",
    "ochocientos",
    "novecientos",
)


class AudioError(Exception):
    """Local media, model or speech cannot be processed under the requested profile."""


class ProviderUnavailable(AudioError):
    """An optional local runtime or approved model is missing."""


MAX_SCRIPT_CHARACTERS = 16_384


@dataclass(frozen=True, slots=True)
class ScriptWord:
    original: str
    spoken: str
    original_start: int
    original_end: int
    normalized_start: int
    normalized_end: int


@dataclass(frozen=True, slots=True)
class NormalizedScript:
    original: str
    spoken: str
    words: tuple[ScriptWord, ...]


def _whole_number(value: int) -> str:
    if value < 30:
        return _NUMBERS[value]
    if value < 100:
        tens, units = divmod(value, 10)
        return _TENS[tens - 3] + (f" y {_NUMBERS[units]}" if units else "")
    if value == 100:
        return "cien"
    if value < 1000:
        hundreds, remainder = divmod(value, 100)
        return _HUNDREDS[hundreds - 1] + (f" {_whole_number(remainder)}" if remainder else "")
    thousands, remainder = divmod(value, 1000)
    prefix = "mil" if thousands == 1 else f"{_whole_number(thousands)} mil"
    return prefix + (f" {_whole_number(remainder)}" if remainder else "")


def _pronounce(word: str) -> str:
    match = re.fullmatch(r"([+-]?)([0-9]+)(?:[.,]([0-9]+))?(\s*%)?", word)
    if match is None:
        return unicodedata.normalize("NFC", word).casefold()
    sign, digits, fraction, percentage = match.groups()
    if len(digits) > 6 or (len(digits) > 1 and digits.startswith("0")):
        whole = " ".join(_NUMBERS[int(digit)] for digit in digits)
    else:
        whole = _whole_number(int(digits))
    prefix = {"+": "más ", "-": "menos ", "": ""}[sign]
    decimal = " coma " + " ".join(_NUMBERS[int(digit)] for digit in fraction) if fraction else ""
    return prefix + whole + decimal + (" por ciento" if percentage else "")


def normalize_spanish(
    text: str, *, pronunciation: Mapping[str, str] | None = None
) -> NormalizedScript:
    if not 1 <= len(text) <= MAX_SCRIPT_CHARACTERS:
        raise AudioError("La longitud del guion debe estar entre 1 y 16384 caracteres.")
    words: list[ScriptWord] = []
    parts: list[str] = []
    original_end = 0
    normalized_end = 0
    tokenizer = _WORDS if pronunciation is None else _EDITORIAL_WORDS
    for match in tokenizer.finditer(text):
        original = match.group()
        if len(original) > 160:
            raise AudioError("El guion incluye una palabra de más de 160 caracteres.")
        before = text[original_end : match.start()]
        spoken = _pronounce(original)
        if pronunciation is not None:
            key = " ".join(original.split())
            spoken = (
                pronunciation.get(key)
                or _READINGS.get(key)
                or _READINGS.get(key.casefold())
                or spoken
            )
            if original in "$€&+=":
                before = before or (" " if parts else "")
        if len(spoken) > 160:
            raise AudioError("La pronunciación de una palabra supera 160 caracteres.")
        parts.extend((before, spoken))
        normalized_start = normalized_end + len(before)
        normalized_end = normalized_start + len(spoken)
        original_end = match.end()
        words.append(
            ScriptWord(
                original, spoken, match.start(), original_end, normalized_start, normalized_end
            )
        )
        if (
            pronunciation is not None
            and original in "$€&+="
            and re.match(r"\w", text[original_end:])
        ):
            parts.append(" ")
            normalized_end += 1
    parts.append(text[original_end:])
    normalized = "".join(parts)
    if not words or len(normalized) > MAX_SCRIPT_CHARACTERS:
        raise AudioError("El guion normalizado está vacío o supera 16384 caracteres.")
    return NormalizedScript(text, normalized, tuple(words))
