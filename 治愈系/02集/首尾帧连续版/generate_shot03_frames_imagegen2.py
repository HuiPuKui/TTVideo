#!/usr/bin/env python3
from __future__ import annotations

import base64
import shutil
import ssl
import sys
import time
import urllib.request
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any

from openai import OpenAI


ROOT = Path(__file__).resolve().parents[3]
EP_DIR = ROOT / "治愈系" / "02集" / "首尾帧连续版"
FRAME_DIR = EP_DIR / "imagegen2_镜头首尾帧"
PROMPT_DIR = EP_DIR / "imagegen2_prompts"
BASE_FRAME = FRAME_DIR / "镜头02_尾帧.png"
SHOT03_START = FRAME_DIR / "镜头03_首帧.png"
SHOT03_END = FRAME_DIR / "镜头03_尾帧.png"

CHARACTER_REF = ROOT / "治愈系" / "人物" / "灯豆.png"
TABLE_STOOL_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_高桌和半高凳子.png"
JELLY_SET_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_果冻盘子勺子.png"
IMAGEGEN2_CLI = Path.home() / ".codex" / "skills" / "imagegen2" / "scripts" / "image_gen.py"

MODEL = "gpt-image-2"
SIZE = "1024x1536"
QUALITY = "high"
MAX_ATTEMPTS = 3


PROMPT = """
Create shot 03 end frame for image-to-video generation by editing the uploaded clean shot 02 end frame.

Primary reference: use the uploaded shot 02 end frame as the exact layout reference. Preserve the same camera angle, vertical 9:16 framing, grass background, lighting, wooden table, stool size, plate position, spoon position, and overall composition.

Required changes for shot 03 end frame:
1. The pink transparent jelly with exactly one strawberry inside has rolled farther to the RIGHT from its shot 02 position. It is now at the middle-right/front edge area of the tabletop, approximately where the user marked the red box in their annotation: on the tabletop front edge, about two-thirds across from the left, just about to slip off. It is still touching the tabletop, not falling yet. It should look whole, soft, translucent, slightly squashed from rolling.
2. Dengdou has hurried down from the stool and moved to the grass below/right of the table, around the area under the front tabletop leg where the user marked the second red box. Dengdou is full body visible on the grass on the RIGHT SIDE of the front table leg. Dengdou MUST face RIGHT and slightly UP toward the jelly on the tabletop edge. The cream face opening and two black bead eyes must point to the viewer's right/up-right. The body torso also faces right/up-right, not left, not backward, not toward the stool.
3. Because the table is taller than Dengdou, Dengdou is reaching upward/rightward with very short rounded mitten-like hands to catch the jelly. The hands must be simple soft rounded stubs, with no fingers, no human hand shape, no claws.
4. The stool remains on the left side of the table. The small white plate remains on the left side of the tabletop. The small spoon remains near the plate/tabletop, not enlarged.

Character identity:
Use the Dengdou character reference: cream-yellow wool-felt body, orange-red five-lobed lantern fruit shell hood, two black bead eyes, no mouth, no teeth. Only one Dengdou.

Hard constraints:
No red boxes, no annotation marks, no text, no logo, no watermark, no poster, no advertisement, no extra characters, no animals, no mouth, no teeth, no fingers. Do not make the jelly fall to the ground yet. Do not move the plate from the left side of the table. Keep the table and stool proportions consistent with the table/stool reference. Dengdou must not stand backwards; Dengdou must not face left; Dengdou's face opening, eyes, torso, and reaching arms must all face the viewer's right/up-right toward the jelly.
""".strip()


def load_imagegen2_module() -> Any:
    spec = spec_from_file_location("imagegen2_client", IMAGEGEN2_CLI)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load imagegen2 client: {IMAGEGEN2_CLI}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_client() -> OpenAI:
    imagegen2 = load_imagegen2_module()
    imagegen2._ensure_api_key(False)
    return OpenAI(
        api_key=imagegen2._get_api_key(),
        base_url=imagegen2._get_base_url(),
        timeout=240.0,
    )


def save_image_item(item: Any, out: Path) -> None:
    data = item.model_dump() if hasattr(item, "model_dump") else dict(item)
    b64 = data.get("b64_json")
    if b64:
        out.write_bytes(base64.b64decode(b64))
        return
    url = data.get("url") or data.get("image_url") or data.get("output_url")
    if url:
        context = ssl._create_unverified_context()
        with urllib.request.urlopen(url, timeout=240, context=context) as response:
            out.write_bytes(response.read())
        return
    raise RuntimeError(f"ImageGen2 returned no b64_json/url fields. Fields: {list(data.keys())}")


def generate_end(client: OpenAI) -> None:
    refs = [BASE_FRAME, CHARACTER_REF, TABLE_STOOL_REF, JELLY_SET_REF]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        handles = []
        try:
            handles = [open(path, "rb") for path in refs]
            result = client.images.edit(
                model=MODEL,
                image=handles,
                prompt=PROMPT,
                size=SIZE,
                quality=QUALITY,
                output_format="png",
            )
            if not result.data:
                raise RuntimeError("empty image data")
            save_image_item(result.data[0], SHOT03_END)
            return
        except Exception as exc:
            print(f"attempt {attempt}/{MAX_ATTEMPTS} failed: {exc}", file=sys.stderr)
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(6 * attempt)
        finally:
            for handle in handles:
                handle.close()


def run() -> None:
    PROMPT_DIR.mkdir(parents=True, exist_ok=True)
    (PROMPT_DIR / "镜头03_尾帧_prompt.txt").write_text(PROMPT + "\n", encoding="utf-8")
    shutil.copyfile(BASE_FRAME, SHOT03_START)
    client = make_client()
    generate_end(client)
    print(f"start: {SHOT03_START}")
    print(f"end: {SHOT03_END}")


if __name__ == "__main__":
    run()
