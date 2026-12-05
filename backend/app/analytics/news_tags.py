"""Headline tags (SPEC §18): Results, Policy or News. Pure keyword rules, case-insensitive, whole words."""

from __future__ import annotations

import re
from typing import Literal

Tag = Literal["results", "policy", "news"]

_RESULTS = re.compile(
    r"\b(q[1-4]|quarter(?:ly)?|results?|profit|earnings|revenue|ebitda|net income|fy2\d)\b", re.I
)
_POLICY = re.compile(
    r"\b(rbi|sebi|government|govt|ministry|policy|budget|tariffs?|gst|tax(?:es)?|duty|cabinet|"
    r"regulations?|regulators?|regulatory|ban|subsid(?:y|ies)|import|export curbs?|centre|ministers?)\b",
    re.I,
)


def tag(title: str) -> Tag:
    if _RESULTS.search(title):
        return "results"
    return "policy" if _POLICY.search(title) else "news"
