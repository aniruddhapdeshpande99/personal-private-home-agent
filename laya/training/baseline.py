"""The out-of-the-box Laya model on the exam, for comparison with a trained one (eval.py scores a server).

Run: USE_TF=0 HF_HUB_OFFLINE=1 uv run --group training python laya/training/baseline.py [cpu|cuda]
"""
import json
import pathlib
import sys

from eval import QS, passes

HERE = pathlib.Path(__file__).parent


def main(device):
    import laya
    cases = [json.loads(l) for l in (HERE / "cases.jsonl").read_text().splitlines() if l.strip()]
    agent = laya.load("convaiinnovations/laya-multilingual", device=device)
    ok = dict.fromkeys(QS, 0)
    for c in cases:
        a = agent.predict(c["text"], QS)["answers"]
        for k in QS:
            ok[k] += a[k]["choice"] == c["expected"][k]
    scores = {k: ok[k] / len(cases) for k in QS}
    print(" ".join(f"{k} {ok[k]}/{len(cases)}" for k in QS), "| swap rule", "passes" if passes(scores) else "fails")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cpu")
