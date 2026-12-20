# Personal Private Home Agent

Private phone-to-PC home control over Tailscale, with a calibrated **System 1 decision model** that
routes chat requests to allow-listed tools without an LLM in the decision path.

## What it does

From a phone, over the owner's tailnet only (no public ports), the web app lets you:

- control lights, presets and wall switches, and check the thermostat and front-door lock status (the lock is read-only);
- take a camera snapshot or a short live view;
- start and stop a media server;
- reach the PC through a Rescue page that restarts Claude Code Remote Control and repeats its login.

Requests are typed in English, Hindi or Hinglish.

## Architecture (as built)

Each diagram has numbered notes naming the design pattern behind each part. The HTML sources are in `docs/diagrams/`.

![Where each part runs](docs/diagrams/current-architecture.png)

![One request end to end](docs/diagrams/current-request.png)

![What runs in a container](docs/diagrams/current-deployment.png)

![How the System 1 model is trained and released](docs/diagrams/current-training.png)

## How a request is decided

1. **System 1 decision model (Laya).** A fast, non-autoregressive classifier answers multiple-choice
   questions about the message: which tool, which room, what setting. Its confidence is **calibrated**,
   so it can act on its own, ask a follow-up question, or refuse. The same input always gives the same
   answer, so it is tested like code.
2. **Typed tool call.** The app (FastAPI + LangGraph) turns the answer into one typed action.
3. **Host bridge.** A standard-library Python service on a Unix socket runs only allow-listed actions,
   with fixed argument lists and no shell. Keys for the lights stay with a separate credential-holding
   service; the app and the model never see them.

A small local LLM (Qwen3-1.7B on llama.cpp) can reword replies, but it never decides what runs.

## Training the System 1 model

- Base: `convaiinnovations/laya-multilingual` (laya 0.6.0), fully fine-tuned **on CPU**.
- Data: generated request templates in English, Hindi and Hinglish (`laya/training/gen.py`), with a
  held-out exam of hand-written requests that never enters training.
- Metrics: accuracy and calibration (ECE, Brier). First fine-tune on a 30-request held-out exam:
  accuracy 0.667 → 0.900, ECE 0.282 → 0.094 (`spikes/laya-baseline/RESULTS.md`).
- Release: each model is a numbered version swapped in behind a test copy of the app before going live.

## Security model

- **Zero-trust access:** Tailscale only; `tailscale serve` is the reverse proxy and adds the verified user login.
- **Least privilege:** rootless Podman containers with read-only filesystems, dropped capabilities and
  loopback-only ports; the bridge and the key-holding service run on the host with their own limits.
- **Allow-list over deny-list:** every host action is named and typed; anything else is refused.
- **Human in the loop:** thermostat changes need an explicit Yes.

## In design: secure MCP tool layer

The next stage moves tools behind a **Model Context Protocol (MCP) server** in its own container:
per-person roles, filtered tool lists, server-enforced one-time Yes tokens and an audit log. Compound
requests get a planner (local LLM first, a stronger model on retry) whose JSON recipe is checked by code
and by the System 1 model before anything runs. This is designed but **not in this code yet**.

## Stack

Python 3.12, FastAPI, LangGraph, laya (calibrated classifier), llama.cpp, rootless Podman with Quadlet
units, systemd user services, Tailscale, Claude Code Remote Control, uv. 328 tests (`unittest`).

## Layout

| Folder | What |
|---|---|
| `app/` | Web app, chat graph, Home and Admin pages, container files |
| `laya/` | System 1 model serving and training |
| `qwen/` | Local LLM for reply wording |
| `bridge/` | Host bridge (allow-listed actions) |
| `rescue/`, `rc/` | Rescue page and Remote Control setup |
| `docs/` | Architecture, design specs and plans |
| `tests/` | Test suite |

Run the tests with the app's dependencies installed: `python -m unittest discover -s tests`.
