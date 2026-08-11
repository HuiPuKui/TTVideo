#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
IMAGE_GEN = Path(
    __import__("os").environ.get(
        "CODEX_HOME",
        str(Path.home() / ".codex"),
    )
) / "skills" / "imagegen2" / "scripts" / "image_gen.py"
PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
OUTPUT_DIR = ROOT / "output" / "imagegen2" / "治愈系04集"
FINAL_DIR = ROOT / "治愈系" / "04集" / "镜头"


SHOTS = [
    {
        "name": "01_推雪球",
        "prompt": "01_推雪球.txt",
        "images": [
            ROOT / "治愈系" / "04集" / "环境" / "灯豆_带围巾.png",
            ROOT / "治愈系" / "04集" / "环境" / "环境.png",
        ],
        "out": OUTPUT_DIR / "01.png",
    },
    {
        "name": "02_举雪球",
        "prompt": "02_举雪球.txt",
        "images": [
            OUTPUT_DIR / "01.png",
            ROOT / "治愈系" / "04集" / "环境" / "灯豆_带围巾.png",
            ROOT / "治愈系" / "04集" / "环境" / "环境.png",
        ],
        "out": OUTPUT_DIR / "02.png",
    },
    {
        "name": "03_装眼睛鼻子",
        "prompt": "03_装眼睛鼻子.txt",
        "images": [
            OUTPUT_DIR / "02.png",
            ROOT / "治愈系" / "04集" / "环境" / "灯豆_带围巾.png",
            ROOT / "治愈系" / "04集" / "环境" / "环境.png",
        ],
        "out": OUTPUT_DIR / "03.png",
    },
    {
        "name": "04_开心跳起来",
        "prompt": "04_开心跳起来.txt",
        "images": [
            OUTPUT_DIR / "03.png",
            ROOT / "治愈系" / "04集" / "环境" / "灯豆_带围巾.png",
            ROOT / "治愈系" / "04集" / "环境" / "环境.png",
        ],
        "out": OUTPUT_DIR / "04.png",
    },
    {
        "name": "05_回头看镜头",
        "prompt": "05_回头看镜头.txt",
        "images": [
            OUTPUT_DIR / "04.png",
            ROOT / "治愈系" / "04集" / "环境" / "灯豆_带围巾.png",
            ROOT / "治愈系" / "04集" / "环境" / "环境.png",
        ],
        "out": OUTPUT_DIR / "05.png",
    },
    {
        "name": "06_做小雪人",
        "prompt": "06_做小雪人.txt",
        "images": [
            OUTPUT_DIR / "05.png",
        ],
        "out": OUTPUT_DIR / "06.png",
    },
    {
        "name": "07_举小雪人",
        "prompt": "07_举小雪人.txt",
        "images": [
            OUTPUT_DIR / "06.png",
        ],
        "out": OUTPUT_DIR / "07.png",
    },
]


def build_prompt(prompt_path: Path) -> str:
    base = (PROMPT_DIR / "base.txt").read_text(encoding="utf-8").strip()
    shot = prompt_path.read_text(encoding="utf-8").strip()
    return f"{base}\n\n{shot}\n"


def run_shot(shot: dict, *, dry_run: bool, force: bool, retries: int) -> None:
    out_path: Path = shot["out"]
    if out_path.exists() and not force:
        print(f"[skip] {shot['name']}: {out_path} already exists")
        return

    missing_images = [image_path for image_path in shot["images"] if not image_path.exists()]
    missing_generated = [
        image_path for image_path in missing_images if OUTPUT_DIR in image_path.parents
    ]
    missing_external = [
        image_path for image_path in missing_images if image_path not in missing_generated
    ]
    if missing_external:
        raise FileNotFoundError(
            "Missing required reference image(s): "
            + ", ".join(str(path) for path in missing_external)
        )
    if dry_run and missing_generated:
        print(f"[dry-run] {shot['name']}: waits for generated dependency")
        for image_path in missing_generated:
            print(f"  missing until earlier shot runs: {image_path}")
        print(f"  output: {out_path}")
        return

    prompt_path = PROMPT_DIR / shot["prompt"]
    prompt = build_prompt(prompt_path)
    cmd = [
        sys.executable,
        str(IMAGE_GEN),
        "edit",
        "--model",
        "gpt-image-2",
        "--size",
        "1152x2048",
        "--quality",
        "high",
        "--output-format",
        "png",
        "--no-augment",
        "--prompt",
        prompt,
        "--out",
        str(out_path),
    ]
    for image_path in shot["images"]:
        cmd.extend(["--image", str(image_path)])

    if dry_run:
        cmd.append("--dry-run")

    for attempt in range(1, retries + 1):
        print(f"[run] {shot['name']} attempt {attempt}/{retries}")
        result = subprocess.run(cmd)
        if result.returncode == 0:
            return
        if attempt == retries:
            result.check_returncode()
        wait_seconds = min(45, 10 * attempt)
        print(f"[retry] {shot['name']} failed, waiting {wait_seconds}s before retry")
        time.sleep(wait_seconds)


def copy_to_final() -> None:
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for i in range(1, 8):
        src = OUTPUT_DIR / f"{i:02d}.png"
        dst = FINAL_DIR / f"{i:02d}.png"
        if not src.exists():
            raise FileNotFoundError(f"Missing generated image: {src}")
        shutil.copy2(src, dst)
        print(f"[copy] {src} -> {dst}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-generate 治愈系 04集 keyframes with imagegen2")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without generating images")
    parser.add_argument("--force", action="store_true", help="Overwrite existing output files")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Copy generated images from output/imagegen2 into the project镜头 folder",
    )
    parser.add_argument("--retries", type=int, default=3, help="Attempts per shot")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for shot in SHOTS:
        run_shot(shot, dry_run=args.dry_run, force=args.force, retries=args.retries)

    if args.publish and not args.dry_run:
        copy_to_final()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
