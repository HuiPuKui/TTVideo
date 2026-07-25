#!/usr/bin/env python3
"""Generate ten first-person shot-05 start-frame candidates with ImageGen2."""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
IMAGEGEN_CLI = Path.home() / ".codex/skills/imagegen2/scripts/image_gen.py"
OUTPUT_ROOT = HERE / "批量生成_10组_第一人称"

PROMPT_FILE = HERE / "镜头05_第一人称首帧批量提示词.txt"
SHOT04_SCREENSHOT = HERE / "参考图/镜头04_进入漩涡截图.png"
VORTEX_REFERENCE = (
    PROJECT_ROOT / "潜水员戴夫/第01集_美术设定/imagegen2_outputs/04_漩涡入口_场景设定.png"
)
DAVE_REFERENCE = (
    PROJECT_ROOT / "潜水员戴夫/第01集_美术设定/imagegen2_outputs/06_戴夫_水下行动版_三视图.png"
)

MODEL = "gpt-image-2"
SIZE = "2048x1152"
QUALITY = "high"
GROUP_COUNT = 10
MAX_WORKERS = 3


def validate_inputs() -> None:
    required = [
        IMAGEGEN_CLI,
        PROMPT_FILE,
        SHOT04_SCREENSHOT,
        VORTEX_REFERENCE,
        DAVE_REFERENCE,
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing required files:\n" + "\n".join(missing))


def group_dir(index: int) -> Path:
    return OUTPUT_ROOT / f"组{index:02d}"


def generate_candidate(index: int) -> Path:
    destination = group_dir(index) / "镜头05_首帧.png"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        print(f"[skip] group {index:02d}: {destination}", flush=True)
        return destination

    base_prompt = PROMPT_FILE.read_text(encoding="utf-8")
    variation_prompt = (
        base_prompt
        + f"\n候选变化要求：这是独立候选组{index:02d}。"
        + "所有连续性和第一人称约束必须保持不变，只允许自然改变细小气泡、"
        + "悬浮颗粒、手腕角度、旋流细纹和冷光分布；不要改变漩涡洞口方向、"
        + "水域结构、戴夫装备颜色或镜头叙事。"
    )
    command = [
        sys.executable,
        str(IMAGEGEN_CLI),
        "edit",
        "--model",
        MODEL,
        "--quality",
        QUALITY,
        "--size",
        SIZE,
        "--prompt",
        variation_prompt,
        "--image",
        str(SHOT04_SCREENSHOT),
        "--image",
        str(VORTEX_REFERENCE),
        "--image",
        str(DAVE_REFERENCE),
        "--out",
        str(destination),
    ]

    print(f"[start] group {index:02d}", flush=True)
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Group {index:02d} failed:\n{result.stdout}\n{result.stderr}"
        )
    print(f"[done] group {index:02d}: {destination}", flush=True)
    return destination


def run_batch() -> None:
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(generate_candidate, index): index
            for index in range(1, GROUP_COUNT + 1)
        }
        for future in as_completed(futures):
            index = futures[future]
            try:
                future.result()
            except Exception as exc:  # noqa: BLE001
                failures.append(f"group {index:02d}: {exc}")
    if failures:
        raise RuntimeError("Generation failures:\n" + "\n".join(failures))


def make_contact_sheet() -> Path:
    thumb_size = (512, 288)
    label_height = 32
    columns = 2
    rows = (GROUP_COUNT + columns - 1) // columns
    sheet = Image.new(
        "RGB",
        (thumb_size[0] * columns, (thumb_size[1] + label_height) * rows),
        "#11151b",
    )
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for index in range(1, GROUP_COUNT + 1):
        column = (index - 1) % columns
        row = (index - 1) // columns
        x = column * thumb_size[0]
        y = row * (thumb_size[1] + label_height)
        candidate = Image.open(group_dir(index) / "镜头05_首帧.png").convert("RGB")
        candidate = candidate.resize(thumb_size, Image.Resampling.LANCZOS)
        sheet.paste(candidate, (x, y))
        draw.text((x + 8, y + thumb_size[1] + 9), f"Group {index:02d}", fill="white", font=font)

    output = OUTPUT_ROOT / "镜头05_10组第一人称联系表.jpg"
    sheet.save(output, quality=92)
    return output


def write_manifest(contact_sheet: Path) -> None:
    manifest = {
        "model": MODEL,
        "size": SIZE,
        "quality": QUALITY,
        "group_count": GROUP_COUNT,
        "references": {
            "shot04_screenshot": str(SHOT04_SCREENSHOT),
            "vortex": str(VORTEX_REFERENCE),
            "dave": str(DAVE_REFERENCE),
        },
        "prompt": str(PROMPT_FILE),
        "contact_sheet": str(contact_sheet),
    }
    (OUTPUT_ROOT / "生成清单.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    validate_inputs()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    print("Generating ten first-person shot-05 start frames...", flush=True)
    run_batch()
    contact_sheet = make_contact_sheet()
    write_manifest(contact_sheet)
    print(f"All candidates completed. Contact sheet: {contact_sheet}", flush=True)


if __name__ == "__main__":
    main()
