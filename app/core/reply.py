"""Write the reply. Qwen (local, no tools) only phrases facts already decided; templates whenever it is off,
slow (4 s), empty, or drops a number it was given."""
import json
import re

import httpx

from . import templates

URL = "http://127.0.0.1:8792/v1/chat/completions"
SYSTEM = ("You are the voice of a private home assistant. Rewrite the draft reply so it sounds natural and friendly, "
          "in one or two short sentences, in the language the person wrote in (English, Hindi or Hinglish). "
          "Keep exactly the same meaning: if the draft asks a question, ask it; if it says something cannot be done or "
          "failed, say so. Keep every number. Do not add any fact, action or offer.")
# Outcomes where nothing was done: a reply that claims an action is wrong (live exam: "Your home folder was deleted").
NOT_DONE = {"confirm", "ask", "handoff"}
CLAIMS = re.compile(r"\b(done|i've|i have|has been|have been|was|were|turned (on|off)|switched (on|off)|is now|are now|"
                    r"is running|unlocked|deleted|restarted|rebooted|started|stopped|kar diya|kar di|ho gaya|ho gayi)\b"
                    r"|कर दिया|कर दी|हो गया", re.I)
NEGATION = re.compile(r"\b(not|no|can't|cannot|couldn't|won't|unable|didn't|off-limits|only|nahi|nahin|sorry)\b|n't|नहीं",
                      re.I)


def faithful(text, result):
    values, outcome = result.get("values", {}), result["outcome"]
    nums = [v for k, v in values.items() if k in ("level", "temp")]
    nums += [v for v in (result.get("args") or {}).values() if isinstance(v, int) and not isinstance(v, bool)]
    if not all(re.search(rf"(?<!\d){v}(?!\d)", text) for v in nums):  # every number the call carries
        return False
    if outcome in NOT_DONE and CLAIMS.search(text):
        return False
    if outcome in ("refused", "failed") and not NEGATION.search(text):
        return False
    return True


def ask_qwen(result: dict, history: list, draft: str, post=httpx.post, url: str = URL, timeout: float = 4) -> str:
    """Qwen's raw rewrite of the draft (thinking removed); raises on network or format errors."""
    asked = result.get("request") or next((m["text"] for m in reversed(history) if m["role"] == "user"), "")
    facts = json.dumps({"request": asked, "did": result.get("intent"), "args": result.get("args", {}),
                        "result": result.get("outcome"), "draft": draft}, ensure_ascii=False)
    body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": facts}],
            "max_tokens": 80, "temperature": 0.7, "chat_template_kwargs": {"enable_thinking": False}}
    r = post(url, json=body, timeout=timeout)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"] or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def write(result: dict, history: list, qwen_on: bool, post=httpx.post, url: str = URL) -> str:
    fallback = templates.render(result["intent"], result["outcome"], result.get("values", {}))
    if not qwen_on or result["outcome"] in ("confirm", "handoff"):  # a card's meaning is never Qwen's wording
        return fallback
    try:
        text = ask_qwen(result, history, fallback, post=post, url=url)
    except (httpx.HTTPError, OSError, KeyError, IndexError, ValueError, TypeError):
        return fallback
    return text if text and faithful(text, result) else fallback
