"""Extrai termos recorrentes dos títulos para sugerir palavras-chave candidatas."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

STOPWORDS = {
    "a", "o", "os", "as", "de", "da", "do", "das", "dos", "e", "em", "para",
    "com", "sem", "por", "um", "uma", "no", "na", "nos", "nas", "ao", "à",
    "kit", "novo", "nova", "original", "promoção", "promocao", "frete",
}

TOKEN_RE = re.compile(r"[a-z0-9]+")


def normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def tokenize_title(title: str) -> list[str]:
    tokens = TOKEN_RE.findall(normalize_text(title))
    return [token for token in tokens if token not in STOPWORDS and len(token) > 2]


def extract_title_terms(titles: list[str], top_n: int = 12) -> list[tuple[str, int]]:
    counter: Counter[str] = Counter()
    for title in titles:
        counter.update(set(tokenize_title(title)))
    return counter.most_common(top_n)
