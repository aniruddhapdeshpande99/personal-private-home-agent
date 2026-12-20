# Part 1 — Laya decision service (design, approved 2026-12-14)

## Intent
A fast local "first call" on every chat message: which kind of request is it. The Laya app (part 2) uses the
answer to route — home-control tools, the chat writer, or Claude — and applies fixed risk rules per intent.
Laya never writes text and never decides risk on its own (baseline test: its yes/no risk answer was unusable).

## Decided (owner)
- Model: `convaiinnovations/laya-multilingual` (322M, one model for English, Hindi, Hinglish), fully fine-tuned on
  our labelled requests. Baseline 0.67 → 0.90 on the 30-request held-out exam, ECE 0.28 → 0.09 (`spikes/laya-baseline`).
  English `laya` and a two-model Router rejected: worse on Hindi, double memory and fine-tuning.
- Runs in a **Podman** container, **GPU first** (~19-25 ms/request, ~1.7 GB VRAM measured), **processor as automatic backup**
  (~210 ms, 2.7 GB RAM). `nvidia-container-toolkit` + CDI (`/etc/cdi/nvidia.yaml`, `nvidia-cdi-refresh.path`
  enabled) installed 2026-12-14.
- Python dependencies managed by **uv** (`pyproject.toml` + `uv.lock`); no system pip.
- Marathi: last item of the whole build (architecture.md, build order).

## Design
- **Server:** upstream `laya-serve` (`laya[serve]`), `POST /v1/systemone` with `{state, questions}`.
  No custom web framework in this part.
- **Image:** `Containerfile`, base `python:3.12-slim` (Debian 13); deps installed with uv from the lock file;
  non-root user. CUDA libraries come from the PyTorch wheels; the driver is injected by CDI at run time.
- **Model files:** `~/.local/share/svengali-remote/laya/<version>/`, mounted read-only; never in git.
  Training scripts move from `spikes/laya-baseline/` to `laya/training/`; `uv run` rebuilds a checkpoint.
- **Device choice at start:** entrypoint sets `LAYA_DEVICE=cuda` if `torch.cuda.is_available()`, else `cpu`, and logs it.
- **Services (Quadlet, user):** `laya.container` (GPU device, port `127.0.0.1:8790`). If it cannot start because the
  GPU device is missing, `laya-cpu.container` (same image, no device, same port) takes over. Restart always.
- **Network:** published on `127.0.0.1:8790` only; nothing on the tailnet.

## Tests (written first)
- Quadlet/Containerfile settings: loopback-only port, non-root, read-only model mount, GPU device on the main unit only.
- Live: "dim the hall to 30%" → `set_brightness` in < 100 ms on GPU; CPU unit answers the same; tailnet IP:8790 refuses.
- Exam: the served model scores ≥ 0.85 on `exam.jsonl`.

## Out of scope (part 2)
Risk rules, room/value parsing, chat, tool calls, profiles.

## Noted for part 2: test copy ("staging")
Live app on the tailnet default port; a **test copy on `:8080`** (admin only) built from any branch with
`./deploy.sh test <branch>`, promoted with `./deploy.sh live`. The `:8080` tailnet mapping is created up front because
Remote Control may not change `tailscale serve`. Cloud Claude sessions push branches; the home session deploys them.

## As built (2026-12-14, after review)
- **Model:** `home-v2`, retrained after the review found exam requests inside decorated training rows (now filtered by
  substring). Exam: **27/30 (0.90)**, ECE 0.09; GPU p50 ~25 ms, ~1.7 GB graphics memory; processor p50 ~215 ms.
  Files: `~/.local/share/svengali-remote/laya/home-v2/` → mounted read-only at `/models/home-v2`.
  `laya/training/build.sh [cpu|cuda] [version]` defaults to `home-v2`.
- **Image tag `localhost/laya:home-v1` is not the model version** (the image holds no model); do not "fix" it to match.
  Bases pinned by digest; `uv sync --locked`.
- **Callers send `"model": "home"`** (LAYA_DEFAULT_MODEL is only a no-language fallback).
- **Failover:** GPU unit has `Environment=LAYA_REQUIRE_CUDA=1` (exits 3 without a working GPU), `OnFailure=laya-cpu.service`,
  `Conflicts=`+`After=laya-cpu.service` (stops and waits for the backup, so they never race for :8790),
  start limit 3 per 300 s, `RestartPreventExitStatus=2 126` (2 = model missing/unreadable, 126 = device missing).
  Backup: `LAYA_THREADS=4`, `Conflicts=laya.service`, `RestartPreventExitStatus=2`. Both: `DefaultDependencies=false`
  (Podman's network-online wait timed out at 90 s here), `NoNewPrivileges`, `DropCapability=all`.
  Once on the backup, Laya stays there until `laya` is started again (`install-laya.sh` does stop → reset-failed → start).
- **Checks:** `smoke.sh` `laya` and `laya-loopback-only`.
