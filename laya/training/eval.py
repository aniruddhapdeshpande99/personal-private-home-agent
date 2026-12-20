"""Score a running laya-serve on the held-out exam, per question. Usage: python eval.py [URL]
Exits 0 only on the swap rule: tool >= 0.90, target >= 0.90, every other question >= 0.85."""
import json
import pathlib
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent))
from app.core import tools  # noqa: E402

QS = tools.questions()
FLOOR = {"tool": 0.90, "target": 0.90}


def passes(scores):
    return all(s >= FLOOR.get(q, 0.85) for q, s in scores.items())


def ask(url, text):
    body = json.dumps({"state": text, "model": "home", "questions": QS}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        a = json.load(r)["answers"]
        return {k: a[k]["choice"] for k in QS}


def main(url):
    cases = [json.loads(l) for l in (HERE / "cases.jsonl").read_text().splitlines() if l.strip()]
    ask(url, cases[0]["text"])
    ok, times, wrong = dict.fromkeys(QS, 0), [], []
    for c in cases:
        t = time.time()
        got = ask(url, c["text"])
        times.append(time.time() - t)
        for k in QS:
            ok[k] += got[k] == c["expected"][k]
            if got[k] != c["expected"][k]:
                wrong.append(f"  {c['text'][:60]!r}: {k} {got[k]} (want {c['expected'][k]})")
    n, times = len(cases), sorted(times)
    scores = {k: ok[k] / n for k in QS}
    print(" ".join(f"{k} {ok[k]}/{n}" for k in QS))
    print(f"p50 {1000 * times[n // 2]:.0f} ms; swap rule {'PASSES' if passes(scores) else 'FAILS'}")
    print("\n".join(wrong))
    return scores


if __name__ == "__main__":
    sys.exit(0 if passes(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8790/v1/systemone")) else 1)
