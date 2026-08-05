#!/usr/bin/env python3
from __future__ import annotations

import base64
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
BASE_FRAME = EP_DIR / "imagegen2_镜头首尾帧" / "镜头02_首帧.png"
CHARACTER_REF = ROOT / "治愈系" / "人物" / "灯豆.png"
TABLE_STOOL_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_高桌和半高凳子.png"
JELLY_SET_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_果冻盘子勺子.png"
IMAGEGEN2_CLI = Path.home() / ".codex" / "skills" / "imagegen2" / "scripts" / "image_gen.py"

OUT_DIR = EP_DIR / "镜头02尾帧候选"
PROMPT_DIR = OUT_DIR / "prompts"

MODEL = "gpt-image-2"
SIZE = "1024x1536"
QUALITY = "high"
MAX_ATTEMPTS = 3


PROMPT = """
Edit the uploaded base frame to create shot 02 end frame candidates for image-to-video generation.

Use the base frame as the primary image. Preserve almost everything from the base frame:
- Dengdou's position, body pose, scale, identity, face, stool position, table position, plate position, spoon position, grass background, camera angle, lighting, and composition must stay nearly unchanged.
- The white plate must remain at the LEFT EDGE of the tabletop, close to Dengdou's short hand.
- Dengdou must remain standing full body on the large stool, with the same short hand near the plate.

Only change the jelly action:
- The pink transparent jelly with one strawberry inside has just started rolling/sliding out of the plate toward the RIGHT.
- The jelly should be partly out of the plate or just outside the right rim of the plate, touching the tabletop near the plate.
- It should only move a small distance to the right, around the left-middle area of the tabletop, not the far right side.
- The jelly remains whole, soft, translucent, slightly tilted or squashed from rolling; the strawberry inside remains visible.

Reference use:
- Use the Dengdou character reference only to preserve identity.
- Use the table/stool reference only to preserve prop proportions.
- Use the jelly/plate/spoon reference only to preserve jelly and plate style.

Hard constraints:
No new characters, no animals, no text, no logo, no watermark, no poster, no advertisement, no extra spoon, no extra plate, no extra jelly, no mouth, no teeth. Do not move Dengdou. Do not move the plate. Do not move the spoon. Do not change the table/stool layout. Do not let the jelly fall off the table yet.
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


def generate_candidate(client: OpenAI, out: Path) -> None:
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
            save_image_item(result.data[0], out)
            return
        except Exception as exc:
            print(f"attempt {attempt}/{MAX_ATTEMPTS} failed for {out.name}: {exc}", file=sys.stderr)
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(6 * attempt)
        finally:
            for handle in handles:
                handle.close()


def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PROMPT_DIR.mkdir(parents=True, exist_ok=True)
    (PROMPT_DIR / "镜头02_尾帧候选_prompt.txt").write_text(PROMPT + "\n", encoding="utf-8")

    client = make_client()
    for idx in range(1, 4):
        out = OUT_DIR / f"镜头02_尾帧候选{idx:02d}.png"
        if out.exists():
            print(f"skip existing: {out}")
            continue
        print(f"generate: {out.name}")
        generate_candidate(client, out)


if __name__ == "__main__":
    run()
