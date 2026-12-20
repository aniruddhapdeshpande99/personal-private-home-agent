# Part 1 — Laya decision service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (owner: Sonnet-only subagents; inline here). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Laya (fine-tuned `laya-multilingual`) served by `laya-serve` in a rootless Podman container on 127.0.0.1:8790, GPU first, processor backup.

**Architecture:** One image (python:3.12-slim + uv-locked `laya[serve]`), an entrypoint that picks cuda/cpu, the model mounted read-only from `~/.local/share/svengali-remote/laya/home-v2`, two Quadlet user units (GPU main, CPU backup via `OnFailure`).

**Tech Stack:** Python 3.12, uv, laya 0.6 (FastAPI/uvicorn inside), Podman 6 + Quadlet, NVIDIA CDI.

**Spec:** docs/superpowers/specs/2026-12-14-laya-service-design.md

## Global Constraints
- Python deps only via uv (`pyproject.toml` + `uv.lock`, `uv sync --frozen` in the image). No system pip.
- Images built with Podman from a `Containerfile`; container runs as a non-root user; rootless Podman.
- Port published on `127.0.0.1:8790` only. Nothing on the tailnet.
- Model files never in git; live under `~/.local/share/svengali-remote/laya/`.
- `HF_HUB_OFFLINE=1` in the container: no network model downloads at run time.
- Tests: Python `unittest` (repo convention), run with `uv run python -m unittest discover -s tests`.

## Review Focus
1. GPU device missing (CDI file gone) → main unit fails; backup unit must take over and answer.
2. Model directory missing or unreadable → container must fail loudly (not serve a built-in model silently).
3. Port must not be reachable on the tailnet IP or 0.0.0.0.
4. Image rebuild must be reproducible from `uv.lock` (no unpinned installs).
5. Exam leakage: training generator must never emit an exam request.

---

### Task 1: Training scripts out of the spike
**Files:** Create `laya/training/{gen.py,eval.py,build.sh,cases.jsonl}`; `git mv` from `spikes/laya-baseline/`; Test: `tests/test_laya_training.py`
- [ ] Step 1: Failing tests: `gen.build_rows()` is deterministic (two calls equal), returns 480–520 rows, every intent ≥ 25, no row text equals an exam text (case-insensitive).
- [ ] Step 2: Run → FAIL (module missing).
- [ ] Step 3: Move files; refactor `gen.py` so `build_rows() -> list[dict]` is importable and `main()` writes `train.jsonl`/`exam.jsonl`. `build.sh` = gen → `laya-train` (JSONL, cpu or cuda arg) → copy checkpoint to `~/.local/share/svengali-remote/laya/home-v2`. `eval.py URL` scores `exam.jsonl` against a running server.
- [ ] Step 4: Run → PASS. Install the existing `ckpt-full` as `home-v2` (no retrain needed).
- [ ] Step 5: Commit.

### Task 2: Image and entrypoint
**Files:** Create `laya/Containerfile`, `laya/entrypoint.py`, `laya/pyproject.toml` + `laya/uv.lock` (own uv project: `laya[serve]==0.6.0`); Test: `tests/test_laya_image.py`
- [ ] Step 1: Failing tests: `entrypoint.pick_device(cuda_ok: bool) -> str` gives "cuda"/"cpu"; `entrypoint.env(model_dir, device) -> dict` sets `LAYA_DEVICE`, `LAYA_EXTRA_MODELS={"home": model_dir}`, `LAYA_DEFAULT_MODEL=home`, `LAYA_PRELOAD=1`, `LAYA_HOST=0.0.0.0`, `LAYA_PORT=8000`, `HF_HUB_OFFLINE=1`; `entrypoint.main` exits non-zero when `model_dir/config.json` is missing. Containerfile text: `FROM docker.io/library/python:3.12-slim`, `uv sync --frozen`, a `USER` line that is not root.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement; entrypoint `exec`s `laya-serve` with the env. Verify `LAYA_DEFAULT_MODEL` accepts an extra-model name; if not, rule and pass `model` per request instead.
- [ ] Step 4: Run → PASS; `podman build -t localhost/laya:home-v2 laya/` succeeds.
- [ ] Step 5: Commit.

### Task 3: Quadlet units and installer
**Files:** Create `laya/quadlet/laya.container`, `laya/quadlet/laya-cpu.container`, `install-laya.sh`; Test: `tests/test_laya_units.py`
- [ ] Step 1: Failing tests: both units `PublishPort=127.0.0.1:8790:8000`; model `Volume=...:/models/home-v2:ro`; `AddDevice=nvidia.com/gpu=all` in main only; main `[Unit] OnFailure=laya-cpu.service`; cpu `Conflicts=laya.service`; `Restart=always` in both; `[Install] WantedBy=default.target` in main only.
- [ ] Step 2: Run → FAIL.
- [ ] Step 3: Implement; installer runs tests, builds image, copies units to `~/.config/containers/systemd/`, `systemctl --user daemon-reload`, starts `laya`.
- [ ] Step 4: Run → PASS; `systemctl --user is-active laya` = active.
- [ ] Step 5: Commit.

### Task 4: Live checks and fallback
**Files:** Modify `smoke.sh` (+`laya` check), `tests/test_smoke.py`
- [ ] Step 1: Failing test: smoke.sh has `check laya ` and `check laya-loopback-only `.
- [ ] Step 2–3: Add checks: POST "dim the hall to 30%" → `set_brightness`; nothing listening on 0.0.0.0:8790 / tailnet IP.
- [ ] Step 4: Live: `eval.py` ≥ 0.85 on exam; GPU p50 < 100 ms. Fallback: `systemctl --user stop laya; systemctl --user start laya-cpu` → same answer; then back to `laya`. GPU-missing drill: start main with a bogus CDI name in a throwaway copy → `OnFailure` starts cpu.
- [ ] Step 5: Commit; push.

### Task 5: Review and merge
- [ ] Whole-branch review on Sonnet (code-reviewer.md + Review Focus), fix Critical/Important test-first, PR, merge (owner authorised merging).
