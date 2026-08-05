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
CHARACTER_REF = ROOT / "治愈系" / "人物" / "灯豆.png"
TABLE_STOOL_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_高桌和半高凳子.png"
JELLY_SET_REF = ROOT / "治愈系" / "02集" / "环境" / "环境参考_果冻盘子勺子.png"
IMAGEGEN2_CLI = Path.home() / ".codex" / "skills" / "imagegen2" / "scripts" / "image_gen.py"

NODE_DIR = EP_DIR / "imagegen2_nodes"
FRAME_DIR = EP_DIR / "imagegen2_镜头首尾帧"
PROMPT_DIR = EP_DIR / "imagegen2_prompts"

MODEL = "gpt-image-2"
SIZE = "1024x1536"
QUALITY = "high"
MAX_ATTEMPTS = 3


COMMON = """
9:16 vertical start/end frame for image-to-video generation.

Use the uploaded references strictly:
1. Dengdou character reference: keep the same character identity, cream-yellow wool-felt body, orange-red five-lobed lantern fruit shell hood, two black bead eyes, no mouth, no teeth. Dengdou must be full body visible from hood tip to feet.
2. Table/stool reference: keep the same light-wood tall picnic table and matching large stool. The stool is about half the height of the table. Dengdou's height is about the same as the stool height when standing on the ground.
3. Jelly/plate/spoon reference: keep the same small white plate, pink transparent jelly with exactly one strawberry inside, and small spoon style if visible.

Scene: daytime outdoor green grass lawn with a few tiny white wildflowers, soft natural sunlight, cute healing miniature 3D style, gentle shallow depth of field.

Action logic:
- Dengdou starts standing on the stool, not on the ground, because the table is too high.
- The plate must begin on the LEFT EDGE of the tabletop, close to Dengdou, because Dengdou's hands are very short.
- The jelly slides/rolls slightly to the RIGHT across the tabletop, then falls from around the MIDDLE-RIGHT area of the table, not from the far corner.
- Dengdou hurriedly climbs/runs down to catch it, but because the table is taller than Dengdou and Dengdou's hands are short, Dengdou misjudges the falling path. The jelly falls beside Dengdou's hands and is not caught.

Hard constraints: only one Dengdou, no other people, no animals, no text, no subtitles, no logo, no watermark, no mouth, no teeth, no extra face details, no speech, no indoor kitchen. Keep object scale consistent: large half-height stool, tall wide table, small plate, small jelly.
""".strip()


NODES = [
    (
        "N01_镜头01首帧_站凳子碰左侧盘子.png",
        """
Opening frame. Dengdou is already standing full body on the large stool on the LEFT side of the tall wooden table. Dengdou's body height is about the same as the stool height. Dengdou leans forward with one very short hand touching or just about to touch the small white plate. The plate is placed at the LEFT EDGE of the tabletop, close enough for the short hand to reach. Pink transparent jelly with one strawberry sits in the plate. The wide tabletop extends clearly to the right.
""",
        True,
    ),
    (
        "N02_镜头01尾帧_镜头02首帧_果冻右偏.png",
        """
Next continuous frame. Dengdou remains full body standing on the large half-height stool at the LEFT side of the tall table. One short hand has nudged the plate at the left edge. The plate tilts only slightly. The pink jelly has wobbled and shifted toward the RIGHT side of the plate, about to slide out. The plate is still at the left tabletop edge.
""",
        True,
    ),
    (
        "N03_镜头02尾帧_镜头03首帧_果冻到桌面中部.png",
        """
Next continuous frame. The pink jelly has slipped out of the small white plate and rolled slightly right onto the tabletop. It is now around the CENTER area of the wide table, softly squashed and whole, strawberry still visible. The small white plate remains at the LEFT EDGE near the stool. Dengdou is still on the stool, noticing the jelly moving away.
""",
        True,
    ),
    (
        "N04_镜头03尾帧_镜头04首帧_灯豆跑下凳子.png",
        """
Next continuous frame. The pink jelly has rolled a little farther right and is now near the MIDDLE-RIGHT edge of the tall table, beginning to slide off. Dengdou has hurried down from the stool and is running from the left side around the table toward the right side on the grass. Dengdou is full body visible, small feet in motion, short arms starting to reach forward. The large stool remains at the table's left side; the small plate remains on the left tabletop edge.
""",
        True,
    ),
    (
        "N05_镜头04尾帧_镜头05首帧_从手旁边掉下.png",
        """
Next continuous frame. Dengdou has reached the right side of the tall table and stretches both very short hands upward to catch. Because the table is taller than Dengdou, the catch position is slightly wrong. The pink jelly is falling from the middle-right table edge, passing just BESIDE and slightly in front of Dengdou's open hands. Dengdou's hands are empty. The jelly is midair, whole and translucent, strawberry still visible. Do not show a spoon in this frame. Do not create a product ad, packaging, poster, text, labels, or any typography.
""",
        False,
    ),
    (
        "N06_镜头05尾帧_果冻落草地.png",
        """
Next continuous frame. The pink jelly has landed gently on the green grass below the middle-right side of the tall table. It is softly squashed into a rounded shape, whole, with the strawberry still inside. Dengdou stands full body nearby on the right side, looking down at the jelly with both short hands still empty in front. The tall table, the large half-height stool on the left, and the small white plate at the left tabletop edge remain visible. Do not show a spoon in this frame. Do not create a product ad, packaging, poster, text, labels, or any typography.
""",
        False,
    ),
]


FRAME_MAP = {
    "镜头01_首帧.png": NODES[0][0],
    "镜头01_尾帧.png": NODES[1][0],
    "镜头02_首帧.png": NODES[1][0],
    "镜头02_尾帧.png": NODES[2][0],
    "镜头03_首帧.png": NODES[2][0],
    "镜头03_尾帧.png": NODES[3][0],
    "镜头04_首帧.png": NODES[3][0],
    "镜头04_尾帧.png": NODES[4][0],
    "镜头05_首帧.png": NODES[4][0],
    "镜头05_尾帧.png": NODES[5][0],
}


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


def generate_node(
    client: OpenAI,
    prompt: str,
    out: Path,
    previous: Path | None,
    include_jelly_set_ref: bool,
) -> None:
    refs = []
    if previous is not None:
        refs.append(previous)
    refs.extend([CHARACTER_REF, TABLE_STOOL_REF])
    if include_jelly_set_ref:
        refs.append(JELLY_SET_REF)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        handles = []
        try:
            handles = [open(path, "rb") for path in refs]
            result = client.images.edit(
                model=MODEL,
                image=handles,
                prompt=prompt,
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
    NODE_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    PROMPT_DIR.mkdir(parents=True, exist_ok=True)

    client = make_client()
    previous: Path | None = None
    for filename, node_prompt, include_jelly_set_ref in NODES:
        out = NODE_DIR / filename
        prompt = f"{COMMON}\n\nFrame request:\n{node_prompt.strip()}\n"
        (PROMPT_DIR / filename.replace(".png", ".txt")).write_text(prompt, encoding="utf-8")
        if out.exists():
            print(f"skip existing node: {out}")
            previous = out
            continue
        print(f"generate imagegen2 node: {filename}")
        generate_node(client, prompt, out, previous, include_jelly_set_ref)
        previous = out

    for frame_name, node_name in FRAME_MAP.items():
        shutil.copyfile(NODE_DIR / node_name, FRAME_DIR / frame_name)
        print(f"frame: {frame_name} <- {node_name}")


if __name__ == "__main__":
    run()
