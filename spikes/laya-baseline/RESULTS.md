# Laya baseline (throwaway spike, 2026-12-13)

laya 0.6.0, `convaiinnovations/laya-multilingual`, RTX 3070 Laptop (cuda), offline. 30 labelled requests
(18 English, 5 Hindi, 7 Hinglish). Load 7.1 s, 22 ms per request (3 questions).

| question | correct |
|---|---|
| intent (14-way choice) | 20/30 — en 12/18, hi 4/5, hinglish 4/7 |
| room (4-way choice) | 20/30 — defaults to "bedroom" when no room is named |
| risky (noul) | 22/30 but inverted where it matters: "reboot the PC" 0.05, "unlock the front door" 0.03, Hindi "bedroom light on" 0.92 |

Errors: query vs control (lock_query → lock_control in en/hi/hinglish), weak "other" (wifi off → lights_off;
"why does jellyfin buffer" → jellyfin), over-confident (wrong at 1.0).

Decision input: Laya for intent only; risk = fixed rule on intent; room/values parsed in code; fine-tune with
`laya-train` on ~200–300 labelled requests, these 30 kept as the held-out exam.

## Fine-tune (504 template requests: 248 en / 128 hi / 128 hinglish, balanced; full fine-tune on CPU)

`laya-train` JSONL with the descriptive 14-way intent question, 4 epochs, `--shuffle-options`, 50 items held for
calibration. Head-only (`--freeze-encoder`) gave no gain; full fine-tune needs ~5 GB, which the GPU lacks while
Superwhisper holds 3.2 GB, so it ran on CPU.

| exam (30 held-out) | before | after |
|---|---|---|
| accuracy | 0.667 | **0.900** |
| ECE | 0.282 | **0.094** |
| Brier (multi) | 0.557 | 0.190 |

GPU inference 19 ms/request. Misses (all ≥0.95 confident, so gating cannot catch them): "turn off wifi on the PC" →
pc_power (safe: risky by rule); "why does jellyfin keep buffering" → jellyfin (harmless); "darwaza khol do" → other
(safe: escalates). Template data + small exam → expect lower accuracy on real phrasing; log intent + correction
(no chat text) and retrain periodically. Risk stays a fixed rule per intent.
