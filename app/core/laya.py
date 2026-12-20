"""Ask the local Laya service which tool a request needs, and its choices (target, power, colour, ...)."""
import os
from typing import NamedTuple

import httpx

URL = "http://127.0.0.1:8790/v1/systemone"
LAYA_URL = os.environ.get("LAYA_URL", URL)  # the test copy can point at a candidate model


class Decided(NamedTuple):
    values: dict   # question -> Laya's choice
    conf: dict     # question -> confidence 0..1


def decide(state: str, post=httpx.post, url: str | None = None) -> Decided:
    """Every tool question in one call. Laya down or odd answers: 'other' at zero confidence (never an action)."""
    from app.core.tools import questions  # here: tools is the single source of the questions
    try:
        r = post(url or LAYA_URL, json={"state": state, "model": "home", "questions": questions()}, timeout=5)
        r.raise_for_status()
        a = r.json()["answers"]
        return Decided({k: v["choice"] for k, v in a.items()}, {k: float(v.get("confidence", 0.0)) for k, v in a.items()})
    except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        return Decided({"tool": "other"}, {"tool": 0.0})
