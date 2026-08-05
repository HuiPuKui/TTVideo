#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path


SCRIPT = Path(__file__).with_name("generate_shot03_frames_imagegen2.py")
BASE = Path(__file__).resolve().parent
FRAME_DIR = BASE / "imagegen2_镜头首尾帧"
OUT_DIR = BASE / "镜头03尾帧朝向候选"


def load_module():
    spec = importlib.util.spec_from_file_location("shot03", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load shot03 generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    module = load_module()
    client = module.make_client()
    shutil.copyfile(module.BASE_FRAME, module.SHOT03_START)
    for idx in range(1, 4):
        candidate = OUT_DIR / f"镜头03_尾帧朝向候选{idx:02d}.png"
        if candidate.exists():
            print(f"skip existing: {candidate}")
            continue
        print(f"generate candidate {idx}")
        module.generate_end(client)
        shutil.copyfile(module.SHOT03_END, candidate)
    print(f"candidates: {OUT_DIR}")


if __name__ == "__main__":
    run()
