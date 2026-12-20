"""Pull the numbers and words a request carries: level %, colour, temperature, on/off. English, Hindi, Hinglish."""
import re

_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")
COLORS = {  # spoken word -> name the lights tool knows
    "warm white": "warm white", "गर्म सफेद": "warm white", "white": "white", "safed": "white", "सफेद": "white",
    "blue": "blue", "neela": "blue", "nila": "blue", "नीला": "blue", "red": "red", "laal": "red", "lal": "red",
    "लाल": "red", "green": "green", "hara": "green", "हरा": "green", "purple": "purple", "baingani": "purple",
    "बैंगनी": "purple", "yellow": "yellow", "peela": "yellow", "पीला": "yellow", "orange": "orange", "narangi": "orange",
    "pink": "pink", "gulabi": "pink", "गुलाबी": "pink",
}
_ON = r"\b(on|start|chalu|chaalu|jala|shuru)\b|चालू|जला|शुरू"
_OFF = r"\b(off|stop|band|bujha|shut)\b|बंद|बुझा"


def parse(text: str) -> dict:
    t = text.lower().translate(_DEVANAGARI)
    out = {}
    m = re.search(r"(\d{1,3})\s*(%|percent|pct|प्रतिशत|pratishat)", t)
    if m and 1 <= int(m.group(1)) <= 100:
        out["level"] = int(m.group(1))
    for word in sorted(COLORS, key=len, reverse=True):  # "warm white" before "white"
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", t):
            out["color"] = COLORS[word]
            break
    out.update(_set_points(t))
    m = re.search(r"\b(heat|cool|thermostat|temperature|temp|degrees?|ac|a/c|aircon|hvac)\b\D{0,12}(\d{2,3})|(\d{2,3})\s*(°|degrees?)", t)
    if m and not ("heat" in out and "cool" in out):  # a range sets both; one number is still "temp"
        n = int(m.group(2) or m.group(3))
        if 50 <= n <= 90:
            out["temp"] = n
    if re.search(_OFF, t):
        out["power"] = "off"
    elif re.search(_ON, t):
        out["power"] = "on"
    return out


def _set_points(t: str) -> dict:
    """Heat and cool from a range ("70 - 80", "80 to 70", "70 se 80") or named ("heat 68", "cooling 76")."""
    m = re.search(r"(?<![\d%])(\d{2})\s*(?:-|–|to|se|से|and)\s*(\d{2})(?!\s*(?:%|percent|प्रतिशत))", t)
    if m:
        a, b = sorted((int(m.group(1)), int(m.group(2))))
        return {"heat": a, "cool": b} if 50 <= a <= 90 and 50 <= b <= 90 and a != b else {}
    out = {}
    for key, word in (("heat", r"heat(?:ing)?"), ("cool", r"cool(?:ing)?")):
        m = re.search(rf"\b{word}\b\D{{0,8}}(\d{{2}})", t)
        if m and 50 <= int(m.group(1)) <= 90:
            out[key] = int(m.group(1))
    return out


_NAME = r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}"
_FILLER = r"\s*(?:please|preset|plz|na|karo|kar do)?\s*[.!?]*\s*$"


def preset_name(text: str) -> str | None:
    """The name to save a preset as: quoted, after "as / called / named", or before "naam"."""
    t = text.strip()
    for pat in (r"[\"“'‘]([^\"”'’]+)[\"”'’]",
                rf"\b(?:called|named)\s+(.+?){_FILLER}",
                rf"\bas\s+(?:a\s+preset\s+called\s+)?(.+?){_FILLER}",
                r"^(?:save\s+)?(.+?)\s+naam\b"):
        m = re.search(pat, t, re.I)
        if m:
            name = re.sub(r"^(?:a|the)\s+", "", m.group(1).strip(), flags=re.I)
            if name.lower() in {"a", "preset", "a preset", "this", "it", "that", "the lights", "lights"}:
                return None  # "save the lights as a preset": no name given
            return name if re.fullmatch(_NAME, name) else None
    return None
