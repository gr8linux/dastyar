"""Explicit online model provisioning; inference does not download weights."""
import argparse
from pathlib import Path
from huggingface_hub import hf_hub_download, snapshot_download

ROOT = Path(__file__).resolve().parent
STT = {s: f"Systran/faster-whisper-{s}" for s in ("tiny", "base", "small", "medium")}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("size", choices=STT, default="small", nargs="?")
    args = p.parse_args()
    target = ROOT / "models" / f"whisper-{args.size}"
    if not all((target / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
        snapshot_download(STT[args.size], local_dir=target)
    else:
        print(f"Reusing {target}")
    for name in ("fa_IR-mana-medium.onnx", "fa_IR-mana-medium.onnx.json"):
        target = ROOT / "models" / "tts"
        if not (target / name).is_file():
            hf_hub_download("MahtaFetrat/Mana-Persian-Piper", name, local_dir=target)
        else:
            print(f"Reusing {target / name}")
