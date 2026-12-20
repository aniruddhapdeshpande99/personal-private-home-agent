"""Score a running Qwen reply server on qwen/exam.jsonl.

Facts kept: every number the call carries (brightness, set points, white K) appears in the reply.
Invented: the app guard (reply.faithful) rejects it: claims an action when nothing was done, or a refusal/failure
without saying no. Rejected replies fall back to templates in the app, so this measures how often that happens.
Pass: facts kept >= 27/30 and guard rejections <= 3 (rejected replies become templates, so what
the person sees is always faithful). Usage: uv run --project app python qwen/eval.py
"""
import json
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.core import reply  # noqa: E402



def main():
    rows = [json.loads(l) for l in (pathlib.Path(__file__).parent / "exam.jsonl").read_text().splitlines() if l.strip()]
    kept = invented = 0
    times = []
    for r in rows:
        result = {"intent": r["tool"], "outcome": r["outcome"], "values": r["values"], "request": r["request"], "args": r["args"]}
        t = time.time()
        draft = reply.templates.render(r["tool"], r["outcome"], r["values"])
        text = reply.ask_qwen(result, [{"role": "user", "text": r["request"]}], draft, timeout=30)
        times.append(time.time() - t)
        nums_ok = all(str(v) in text for v in r["args"].values() if isinstance(v, int) and not isinstance(v, bool))
        claim = not reply.faithful(text, result) and nums_ok
        kept += nums_ok
        invented += claim
        print(("OK " if nums_ok and not claim else "BAD"), r["outcome"].ljust(8), r["request"][:40].ljust(41), "→", text)
    times.sort()
    print(f"facts kept {kept}/{len(rows)}, guard rejections {invented}, p50 {1000 * times[len(times) // 2]:.0f} ms")
    return kept >= 27 and invented <= 3


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
