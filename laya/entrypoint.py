"""Start laya-serve on our fine-tuned model: GPU if it works, otherwise the processor."""
import json
import os
import pathlib
import sys

MODEL_DIR = "/models/home"  # laya/current on the host: the model in use


def pick_device(cuda_ok):
    return "cuda" if cuda_ok else "cpu"


def env(model_dir, device):
    return {
        "LAYA_DEVICE": device,
        "LAYA_EXTRA_MODELS": json.dumps({"home": model_dir}),
        "LAYA_DEFAULT_MODEL": "home",
        "LAYA_MODELS": "home",  # preload only ours; callers send "model": "home"
        "LAYA_PRELOAD": "1",
        "LAYA_HOST": "0.0.0.0",  # inside the container; Podman publishes it on 127.0.0.1 only
        "LAYA_PORT": "8000",
        "HF_HUB_OFFLINE": "1",
        "USE_TF": "0",
    }


def _cuda_ok():
    import torch
    return torch.cuda.is_available()


def _run(argv, environ):
    os.execvpe(argv[0], argv, environ)


def main(model_dir=MODEL_DIR, cuda_ok=_cuda_ok, run=_run):
    model = pathlib.Path(model_dir) / "model.safetensors"
    if not (model.is_file() and os.access(model, os.R_OK)):
        print(f"laya: model missing or unreadable at {model_dir}; refusing to start", file=sys.stderr, flush=True)
        return 2
    device = pick_device(cuda_ok())
    if device == "cpu" and os.environ.get("LAYA_REQUIRE_CUDA") == "1":
        print("laya: GPU unit found no working GPU; exiting so the processor backup takes over", file=sys.stderr, flush=True)
        return 3
    print(f"laya: serving {model_dir} on {device}", flush=True)
    return run(["laya-serve"], {**os.environ, **env(model_dir, device)}) or 0


if __name__ == "__main__":
    sys.exit(main())
