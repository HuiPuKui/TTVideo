#!/usr/bin/env python
"""
Generate a Gemini / Nano Banana image through the TravelToken gateway.

Default mode uses the Gemini native route:
  POST /v1beta/models/{model}:generateContent

Optional batch mode uses:
  GET  /v1/images/batches/models
  POST /v1/images/batches
  GET  /v1/images/batches/{id}
  GET  /v1/images/batches/{id}/download

Usage:
  $env:NANOBANANA_API_KEY="sk-..."
  python nanobanana_image.py --prompt "a cute kitten" --out kitty.jpg --insecure
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests


DEFAULT_BASE_URL = "https://code.shoestravel.xin"
DEFAULT_MODEL = "gemini-3.1-flash-image-preview"
TERMINAL_STATUSES = {"completed", "failed", "cancelled", "output_deleted"}


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def make_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def headers(api_key: str, content_type: bool = True, extra: dict[str, str] | None = None) -> dict[str, str]:
    result = {"Authorization": f"Bearer {api_key}"}
    if content_type:
        result["Content-Type"] = "application/json"
    if extra:
        result.update(extra)
    return result


def response_text(response: requests.Response) -> str:
    content_type = response.headers.get("content-type") or ""
    if "text/html" in content_type.lower():
        match = re.search(r"<title>(.*?)</title>", response.text, re.S | re.I)
        title = re.sub(r"\s+", " ", match.group(1)).strip() if match else "HTML page"
        return f"{title}; url={response.url}"
    try:
        payload = response.json()
    except ValueError:
        return response.text[:2000]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or payload)
    return json.dumps(payload, ensure_ascii=False)[:2000]


def request_json(
    session: requests.Session,
    method: str,
    url: str,
    request_headers: dict[str, str],
    timeout: int,
    insecure: bool,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = session.request(
        method,
        url,
        headers=request_headers,
        json=payload,
        timeout=timeout,
        verify=not insecure,
    )
    if response.status_code >= 400:
        die(f"{method} {url} -> HTTP {response.status_code}: {response_text(response)}")
    try:
        return response.json()
    except ValueError:
        die(f"{method} {url} returned non-JSON: {response_text(response)}")


def write_metadata(out_path: Path, metadata: dict[str, Any]) -> None:
    out_path.with_suffix(out_path.suffix + ".json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def decode_data_url(value: str) -> tuple[bytes, str]:
    match = re.match(r"^data:([^;,]+)?;base64,(.*)$", value, flags=re.DOTALL)
    if match:
        mime_type = match.group(1) or "image/png"
        return base64.b64decode(match.group(2)), mime_type
    return base64.b64decode(value), "image/png"


def suffix_for_mime_type(mime_type: str | None) -> str:
    if not mime_type:
        return ".png"
    return mimetypes.guess_extension(mime_type.split(";", 1)[0].strip()) or ".png"


def save_image_value(
    session: requests.Session,
    value: str,
    out_path: Path,
    timeout: int,
    insecure: bool,
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if value.startswith("http://") or value.startswith("https://"):
        response = session.get(value, timeout=timeout, verify=not insecure)
        if response.status_code >= 400:
            die(f"image download -> HTTP {response.status_code}: {response_text(response)}")
        if not out_path.suffix:
            out_path = out_path.with_suffix(suffix_for_mime_type(response.headers.get("content-type")))
        out_path.write_bytes(response.content)
        return out_path

    image_bytes, mime_type = decode_data_url(value)
    if not out_path.suffix:
        out_path = out_path.with_suffix(suffix_for_mime_type(mime_type))
    out_path.write_bytes(image_bytes)
    return out_path


def walk_json(value: Any) -> list[Any]:
    seen: list[Any] = []

    def visit(item: Any) -> None:
        seen.append(item)
        if isinstance(item, dict):
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return seen


def find_image_value(payload: dict[str, Any]) -> str | None:
    for item in walk_json(payload):
        if isinstance(item, dict):
            inline_data = item.get("inlineData") or item.get("inline_data")
            if isinstance(inline_data, dict):
                data = inline_data.get("data")
                mime_type = inline_data.get("mimeType") or inline_data.get("mime_type") or "image/png"
                if isinstance(data, str) and len(data) > 100:
                    return f"data:{mime_type};base64,{data}"
            for key in ("b64_json", "base64", "image_base64", "image"):
                value = item.get(key)
                if isinstance(value, str) and len(value) > 100:
                    return value
            image_url = item.get("image_url")
            if isinstance(image_url, dict):
                url = image_url.get("url")
                if isinstance(url, str) and url:
                    return url
            if isinstance(image_url, str) and image_url:
                return image_url
            url = item.get("url")
            if isinstance(url, str) and (url.startswith("data:image/") or url.startswith("http")):
                return url
        if isinstance(item, str):
            data_match = re.search(r"data:image/[^;]+;base64,[A-Za-z0-9+/=\\r\\n]+", item)
            if data_match:
                return data_match.group(0)
            markdown_match = re.search(r"!\[[^\\]]*\\]\\((https?://[^)]+)\\)", item)
            if markdown_match:
                return markdown_match.group(1)
    return None


def generate_native(args: argparse.Namespace) -> None:
    session = make_session()
    base_url = args.base_url.rstrip("/")
    url = f"{base_url}/v1beta/models/{args.model}:generateContent"
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": args.prompt,
                    }
                ],
            }
        ],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
        },
    }
    response_json = request_json(
        session,
        "POST",
        url,
        headers(args.api_key),
        args.timeout,
        args.insecure,
        payload,
    )
    image_value = find_image_value(response_json)
    if not image_value:
        write_metadata(Path(args.out), {"endpoint": url, "model": args.model, "prompt": args.prompt, "response": response_json})
        die("Gemini native response did not contain inlineData; metadata was saved next to the requested output path")

    out_path = save_image_value(session, image_value, Path(args.out), args.timeout, args.insecure)
    response_without_image = json.loads(json.dumps(response_json, ensure_ascii=False))

    def redact(item: Any) -> None:
        if isinstance(item, dict):
            inline_data = item.get("inlineData") or item.get("inline_data")
            if isinstance(inline_data, dict) and isinstance(inline_data.get("data"), str):
                inline_data["data"] = "<omitted>"
            for value in item.values():
                redact(value)
        elif isinstance(item, list):
            for child in item:
                redact(child)

    redact(response_without_image)
    write_metadata(out_path, {"endpoint": url, "model": args.model, "prompt": args.prompt, "response": response_without_image})
    print(str(out_path.resolve()))


def generate_chat(args: argparse.Namespace) -> None:
    session = make_session()
    url = f"{args.base_url.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": args.model,
        "messages": [
            {
                "role": "user",
                "content": args.prompt,
            }
        ],
    }
    response_json = request_json(
        session,
        "POST",
        url,
        headers(args.api_key),
        args.timeout,
        args.insecure,
        payload,
    )
    image_value = find_image_value(response_json)
    if not image_value:
        write_metadata(Path(args.out), {"endpoint": url, "model": args.model, "prompt": args.prompt, "response": response_json})
        die("chat response did not contain an image; metadata was saved next to the requested output path")

    out_path = save_image_value(session, image_value, Path(args.out), args.timeout, args.insecure)
    response_without_image = json.loads(json.dumps(response_json, ensure_ascii=False))
    redacted = find_image_value(response_without_image)
    if redacted:
        def redact(item: Any) -> None:
            if isinstance(item, dict):
                for key, value in list(item.items()):
                    if value == redacted:
                        item[key] = "<omitted>"
                    else:
                        redact(value)
            elif isinstance(item, list):
                for child in item:
                    redact(child)
        redact(response_without_image)
    write_metadata(out_path, {"endpoint": url, "model": args.model, "prompt": args.prompt, "response": response_without_image})
    print(str(out_path.resolve()))


def generate_batch(args: argparse.Namespace) -> None:
    session = make_session()
    base_url = args.base_url.rstrip("/")
    models_url = f"{base_url}/v1/images/batches/models"
    models_payload = request_json(session, "GET", models_url, headers(args.api_key), args.timeout, args.insecure)
    model_ids = [str(item.get("id") or "") for item in models_payload.get("data", []) if isinstance(item, dict)]
    if not model_ids:
        die(f"no batch image models available: {models_payload}")
    model = args.model if args.model in model_ids else model_ids[0]

    out_path = Path(args.out)
    submit_url = f"{base_url}/v1/images/batches"
    submit_payload = {
        "model": model,
        "task_name": args.task_name or out_path.stem,
        "image_size": "1K",
        "response_mime_type": "image/png",
        "items": [
            {
                "custom_id": "img_001",
                "prompt": args.prompt,
                "output_count": 1,
            }
        ],
    }
    submit_json = request_json(
        session,
        "POST",
        submit_url,
        headers(args.api_key, extra={"Idempotency-Key": f"nb-{int(time.time())}"}),
        args.timeout,
        args.insecure,
        submit_payload,
    )
    batch_id = str(submit_json.get("id") or submit_json.get("batch_id") or "").strip()
    if not batch_id:
        die(f"batch submit response missing id: {submit_json}")

    status_url = f"{base_url}/v1/images/batches/{batch_id}"
    download_url = f"{base_url}/v1/images/batches/{batch_id}/download"
    while True:
        status_json = request_json(session, "GET", status_url, headers(args.api_key), args.timeout, args.insecure)
        status = str(status_json.get("status") or "").lower()
        if status in TERMINAL_STATUSES:
            break
        time.sleep(args.poll_interval)

    if str(status_json.get("status") or "").lower() != "completed":
        die(f"batch did not complete successfully: {status_json}")

    download_response = session.get(download_url, headers=headers(args.api_key, content_type=False), timeout=args.timeout, verify=not args.insecure)
    if download_response.status_code >= 400:
        die(f"GET {download_url} -> HTTP {download_response.status_code}: {response_text(download_response)}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(download_response.content)
    write_metadata(
        out_path,
        {
            "endpoint": submit_url,
            "model": model,
            "prompt": args.prompt,
            "batch_id": batch_id,
            "status_url": status_url,
            "download_url": download_url,
            "submit_response": submit_json,
            "final_status": status_json,
        },
    )
    print(str(out_path.resolve()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an image with Gemini / Nano Banana.")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--base-url", default=os.getenv("NANOBANANA_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--api-key", default=os.getenv("NANOBANANA_API_KEY") or os.getenv("OPENAI_API_KEY"))
    parser.add_argument("--model", default=os.getenv("NANOBANANA_MODEL", DEFAULT_MODEL))
    parser.add_argument("--mode", choices=("native", "chat", "batch"), default="native")
    parser.add_argument("--task-name", default="")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--poll-interval", type=int, default=20)
    parser.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification.")
    args = parser.parse_args()

    if not args.api_key:
        die("set NANOBANANA_API_KEY or pass --api-key")
    if args.mode == "native":
        generate_native(args)
    elif args.mode == "chat":
        generate_chat(args)
    else:
        generate_batch(args)


if __name__ == "__main__":
    main()