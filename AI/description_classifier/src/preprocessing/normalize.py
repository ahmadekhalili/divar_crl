"""Importable callables shared by TF-IDF fitting, inference and duplicate detection."""

import re
import unicodedata
from functools import lru_cache

from hazm import Normalizer, WordTokenizer

DIGIT_RUN = re.compile(r"\d(?:[ \t\-().\u200c]*\d)*")


@lru_cache(maxsize=2)
def _normalizer(**options: bool) -> Normalizer:
    # Cache only Hazm dictionaries and settings, never advertisement text.
    return Normalizer(
        correct_spacing=options["correct_spacing"],
        remove_diacritics=options["remove_diacritics"],
        remove_specials_chars=options["remove_specials_chars"],
        decrease_repeated_chars=options["decrease_repeated_chars"],
        persian_style=options["persian_style"],
        persian_numbers=options["persian_numbers"],
        unicodes_replacement=options["unicodes_replacement"],
        seperate_mi=options["seperate_mi"],
    )


@lru_cache(maxsize=2)
def _tokenizer(join_verb_parts: bool) -> WordTokenizer:
    return WordTokenizer(join_verb_parts=join_verb_parts)


def tokenize_word(text: str, *, join_verb_parts: bool) -> list[str]:
    return _tokenizer(join_verb_parts).tokenize(text)


def normalize_word(text: str, settings: dict, lowercase: bool = True) -> str:
    def replace(match: re.Match) -> str:
        value = match.group()
        if sum(ch.isdecimal() for ch in value) >= settings["min_digits"]:
            return settings["placeholder"]
        return value

    text = unicodedata.normalize("NFC", text)
    if settings["mask_numbers"]:
        text = DIGIT_RUN.sub(replace, text)
    text = _normalizer(**settings["word"]).normalize(text)
    text = " ".join(text.split())
    return text.lower() if lowercase else text


def normalize_char(text: str, settings: dict) -> str:
    """Preserve the complete layout, original alphabet, digit shapes and punctuation."""
    opts = settings["char"]
    if opts["unicode_form"] != "NFC":
        raise ValueError("Only NFC is supported for character features.")
    text = unicodedata.normalize("NFC", text)
    if opts["normalize_newlines"]:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def has_content(text: str) -> bool:
    return any(unicodedata.category(c)[0] in "LNPS" and c != "ـ" for c in text)
