# -*- coding: utf-8 -*-
"""
本地视频生成任务 GUI 客户端

支持两种请求格式：
- omni-flash: 文生视频、1-3 张参考图生成、视频编辑
- wx_videos_aboard: 文生视频、首尾帧、多图参考、视频/音频参考

运行：
    python video_generator_gui.py
"""

from __future__ import annotations

import json
import os
import ssl
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import certifi


APP_TITLE = "视频生成任务客户端"
CONFIG_PATH = Path(__file__).with_suffix(".config.json")
TERMINAL_STATUSES = {"succeeded", "success", "completed", "complete", "failed", "error", "cancelled", "canceled"}


def lines_to_list(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def pretty_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def trim_text(value: str, limit: int = 120) -> str:
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def find_task_id(data: Any) -> str:
    """兼容不同服务常见的 task_id 返回位置。"""
    if not isinstance(data, dict):
        return ""

    candidate_keys = ("task_id", "taskId", "id", "job_id", "jobId")
    for key in candidate_keys:
        value = data.get(key)
        if isinstance(value, (str, int)):
            return str(value)

    nested = data.get("data")
    if isinstance(nested, dict):
        for key in candidate_keys:
            value = nested.get(key)
            if isinstance(value, (str, int)):
                return str(value)

    return ""


def extract_status(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("status", "state"):
        value = data.get(key)
        if isinstance(value, str):
            return value
    nested = data.get("data")
    if isinstance(nested, dict):
        for key in ("status", "state"):
            value = nested.get(key)
            if isinstance(value, str):
                return value
    return ""


def extract_first_url(data: Any) -> str:
    """从常见响应结构中找一个结果 URL，找不到则返回空字符串。"""
    preferred_keys = {
        "url",
        "video_url",
        "videoUrl",
        "output_url",
        "outputUrl",
        "download_url",
        "downloadUrl",
    }

    def walk(value: Any) -> str:
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value
        if isinstance(value, dict):
            for key in preferred_keys:
                found = value.get(key)
                if isinstance(found, str) and found.startswith(("http://", "https://")):
                    return found
            for child in value.values():
                found = walk(child)
                if found:
                    return found
        if isinstance(value, list):
            for child in value:
                found = walk(child)
                if found:
                    return found
        return ""

    return walk(data)


class ApiClient:
    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.api_key = api_key
        ca_file = os.environ.get("SSL_CERT_FILE") or certifi.where()
        self.ssl_context = ssl.create_default_context(cafile=ca_file)

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        url = urljoin(self.base_url, path.lstrip("/"))
        body = None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=120, context=self.ssl_context) as response:
                raw = response.read().decode("utf-8", errors="replace")
                if not raw.strip():
                    return {}
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {raw}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"网络请求失败: {exc.reason}") from exc

    def create_video(self, payload: dict[str, Any]) -> Any:
        return self._request("POST", "/v1/videos", payload)

    def get_video(self, task_id: str) -> Any:
        return self._request("GET", f"/v1/videos/{task_id}")


class VideoGeneratorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1120x840")
        self.minsize(980, 720)
        self.polling_task_ids: set[str] = set()
        self.task_counter = 0
        self.task_rows: dict[int, dict[str, Any]] = {}
        self._build_vars()
        self._build_ui()
        self._load_config()
        self._on_model_change()
        self._on_omni_mode_change()

    def _build_vars(self) -> None:
        self.base_url_var = tk.StringVar(value=os.environ.get("VIDEO_API_BASE_URL", "").strip())
        self.api_key_var = tk.StringVar(value=os.environ.get("VIDEO_API_KEY", "").strip())
        self.model_var = tk.StringVar(value="omni-flash")
        self.query_task_id_var = tk.StringVar()
        self.poll_var = tk.BooleanVar(value=True)
        self.poll_interval_var = tk.IntVar(value=5)
        self.concurrent_var = tk.IntVar(value=3)

        self.omni_mode_var = tk.StringVar(value="text")
        self.omni_aspect_var = tk.StringVar(value="16:9")
        self.omni_duration_var = tk.IntVar(value=8)
        self.omni_resolution_var = tk.StringVar(value="720p")

        self.wx_duration_var = tk.IntVar(value=10)
        self.wx_ratio_var = tk.StringVar(value="16:9")
        self.wx_resolution_var = tk.StringVar(value="720p")
        self.wx_first_image_var = tk.StringVar()
        self.wx_last_image_var = tk.StringVar()

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.rowconfigure(6, weight=2)

        top = ttk.Frame(self, padding=12)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        top.columnconfigure(3, weight=1)

        ttk.Label(top, text="API Base URL").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(top, textvariable=self.base_url_var).grid(row=0, column=1, sticky="ew", padx=(0, 12))
        ttk.Label(top, text="API Key").grid(row=0, column=2, sticky="w", padx=(0, 8))
        ttk.Entry(top, textvariable=self.api_key_var, show="*").grid(row=0, column=3, sticky="ew")

        model_bar = ttk.Frame(self, padding=(12, 0, 12, 8))
        model_bar.grid(row=1, column=0, sticky="ew")
        model_bar.columnconfigure(1, weight=1)
        ttk.Label(model_bar, text="模型").grid(row=0, column=0, sticky="w", padx=(0, 8))
        model_box = ttk.Combobox(
            model_bar,
            textvariable=self.model_var,
            values=("omni-flash", "wx_videos_aboard"),
            state="readonly",
            width=24,
        )
        model_box.grid(row=0, column=1, sticky="w")
        model_box.bind("<<ComboboxSelected>>", lambda _event: self._on_model_change())
        ttk.Button(model_bar, text="保存配置", command=self._save_config).grid(row=0, column=2, sticky="e")

        prompt_frame = ttk.LabelFrame(self, text="单任务提示词", padding=12)
        prompt_frame.grid(row=2, column=0, sticky="ew", padx=12)
        prompt_frame.columnconfigure(0, weight=1)
        self.prompt_text = tk.Text(prompt_frame, height=4, wrap="word")
        self.prompt_text.grid(row=0, column=0, sticky="ew")
        self.prompt_text.insert("1.0", "一段稳定清晰的商品展示视频，镜头自然推进，主体突出")

        self.model_container = ttk.Frame(self, padding=12)
        self.model_container.grid(row=3, column=0, sticky="nsew")
        self.model_container.columnconfigure(0, weight=1)
        self.model_container.rowconfigure(0, weight=1)

        self.omni_frame = self._build_omni_frame(self.model_container)
        self.wx_frame = self._build_wx_frame(self.model_container)

        batch_frame = ttk.LabelFrame(self, text="批量生成，每行一个 prompt，参数共用上方当前模型设置", padding=12)
        batch_frame.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 8))
        batch_frame.columnconfigure(0, weight=1)
        self.batch_text = tk.Text(batch_frame, height=4, wrap="word")
        self.batch_text.grid(row=0, column=0, sticky="ew")

        actions = ttk.Frame(self, padding=(12, 0, 12, 8))
        actions.grid(row=5, column=0, sticky="ew")
        actions.columnconfigure(5, weight=1)
        ttk.Button(actions, text="创建单任务", command=self.create_single_task).grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Button(actions, text="批量创建", command=self.create_batch_tasks).grid(row=0, column=1, sticky="w", padx=(0, 8))
        ttk.Label(actions, text="并发").grid(row=0, column=2, padx=(0, 4))
        ttk.Spinbox(actions, from_=1, to=20, textvariable=self.concurrent_var, width=5).grid(row=0, column=3, padx=(0, 12))
        ttk.Checkbutton(actions, text="创建后自动轮询", variable=self.poll_var).grid(row=0, column=4, padx=(0, 12))
        ttk.Entry(actions, textvariable=self.query_task_id_var).grid(row=0, column=5, sticky="ew", padx=(0, 8))
        ttk.Button(actions, text="查询 task_id", command=self.query_task).grid(row=0, column=6, padx=(0, 8))
        ttk.Button(actions, text="查询选中", command=self.query_selected_task).grid(row=0, column=7, padx=(0, 8))
        ttk.Label(actions, text="轮询秒").grid(row=0, column=8, padx=(0, 4))
        ttk.Spinbox(actions, from_=2, to=60, textvariable=self.poll_interval_var, width=5).grid(row=0, column=9)

        table_frame = ttk.LabelFrame(self, text="任务列表", padding=12)
        table_frame.grid(row=6, column=0, sticky="nsew", padx=12, pady=(0, 8))
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = ("local_id", "model", "task_id", "status", "prompt", "result_url", "error")
        self.task_table = ttk.Treeview(table_frame, columns=columns, show="headings", height=9)
        headers = {
            "local_id": "#",
            "model": "模型",
            "task_id": "task_id",
            "status": "状态",
            "prompt": "Prompt",
            "result_url": "结果URL",
            "error": "错误",
        }
        widths = {
            "local_id": 46,
            "model": 130,
            "task_id": 160,
            "status": 110,
            "prompt": 260,
            "result_url": 260,
            "error": 220,
        }
        for col in columns:
            self.task_table.heading(col, text=headers[col])
            self.task_table.column(col, width=widths[col], minwidth=40, stretch=col in {"prompt", "result_url", "error"})
        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.task_table.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.task_table.xview)
        self.task_table.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.task_table.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        self.task_table.bind("<<TreeviewSelect>>", lambda _event: self._sync_selected_task_id())

        table_actions = ttk.Frame(table_frame)
        table_actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(table_actions, text="复制选中URL", command=self.copy_selected_url).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(table_actions, text="导出任务JSON", command=self.export_tasks).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(table_actions, text="清空任务表", command=self.clear_tasks).grid(row=0, column=2)

        output_frame = ttk.LabelFrame(self, text="请求与响应", padding=12)
        output_frame.grid(row=7, column=0, sticky="nsew", padx=12, pady=(0, 12))
        output_frame.columnconfigure(0, weight=1)
        output_frame.rowconfigure(0, weight=1)
        self.rowconfigure(7, weight=2)
        self.output_text = tk.Text(output_frame, height=10, wrap="word")
        scroll = ttk.Scrollbar(output_frame, orient="vertical", command=self.output_text.yview)
        self.output_text.configure(yscrollcommand=scroll.set)
        self.output_text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

    def _build_omni_frame(self, parent: ttk.Frame) -> ttk.Frame:
        frame = ttk.LabelFrame(parent, text="Omni Flash 参数", padding=12)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="mode").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        mode_box = ttk.Combobox(frame, textvariable=self.omni_mode_var, values=("text", "ref", "edit"), state="readonly", width=16)
        mode_box.grid(row=0, column=1, sticky="w", pady=4)
        mode_box.bind("<<ComboboxSelected>>", lambda _event: self._on_omni_mode_change())

        ttk.Label(frame, text="aspect_ratio").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(frame, textvariable=self.omni_aspect_var, values=("16:9", "9:16"), state="readonly", width=16).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="duration").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(frame, textvariable=self.omni_duration_var, values=(4, 6, 8, 10), state="readonly", width=16).grid(row=2, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="resolution").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(frame, textvariable=self.omni_resolution_var, values=("720p", "1080p", "4k"), state="readonly", width=16).grid(row=3, column=1, sticky="w", pady=4)

        self.omni_urls_label = ttk.Label(frame, text="images_url，每行一个 URL")
        self.omni_urls_label.grid(row=4, column=0, sticky="nw", padx=(0, 8), pady=4)
        self.omni_urls_text = tk.Text(frame, height=5, wrap="word")
        self.omni_urls_text.grid(row=4, column=1, sticky="ew", pady=4)

        self.omni_hint = ttk.Label(frame, foreground="#555")
        self.omni_hint.grid(row=5, column=1, sticky="w", pady=(2, 0))
        return frame

    def _build_wx_frame(self, parent: ttk.Frame) -> ttk.Frame:
        frame = ttk.LabelFrame(parent, text="WX Videos 4图版参数", padding=12)
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)

        ttk.Label(frame, text="duration").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Spinbox(frame, from_=4, to=15, textvariable=self.wx_duration_var, width=12).grid(row=0, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="ratio").grid(row=0, column=2, sticky="w", padx=(12, 8), pady=4)
        ttk.Combobox(frame, textvariable=self.wx_ratio_var, values=("16:9", "9:16", "1:1"), state="readonly", width=12).grid(row=0, column=3, sticky="w", pady=4)

        ttk.Label(frame, text="resolution").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(frame, textvariable=self.wx_resolution_var, values=("720p",), state="readonly", width=12).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="first_image").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(frame, textvariable=self.wx_first_image_var).grid(row=2, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(frame, text="last_image").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(frame, textvariable=self.wx_last_image_var).grid(row=3, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(frame, text="referenceImages").grid(row=4, column=0, sticky="nw", padx=(0, 8), pady=4)
        self.wx_ref_images_text = tk.Text(frame, height=3, wrap="word")
        self.wx_ref_images_text.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(frame, text="referenceVideos").grid(row=5, column=0, sticky="nw", padx=(0, 8), pady=4)
        self.wx_ref_videos_text = tk.Text(frame, height=3, wrap="word")
        self.wx_ref_videos_text.grid(row=5, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(frame, text="referenceAudios").grid(row=6, column=0, sticky="nw", padx=(0, 8), pady=4)
        self.wx_ref_audios_text = tk.Text(frame, height=2, wrap="word")
        self.wx_ref_audios_text.grid(row=6, column=1, columnspan=3, sticky="ew", pady=4)

        ttk.Label(frame, text="首尾帧必须同时填写；参考图/视频/音频不能与首尾帧同时使用。", foreground="#555").grid(row=7, column=1, columnspan=3, sticky="w", pady=(2, 0))
        return frame

    def _on_model_change(self) -> None:
        self.omni_frame.grid_forget()
        self.wx_frame.grid_forget()
        if self.model_var.get() == "omni-flash":
            self.omni_frame.grid(row=0, column=0, sticky="nsew")
        else:
            self.wx_frame.grid(row=0, column=0, sticky="nsew")

    def _on_omni_mode_change(self) -> None:
        mode = self.omni_mode_var.get()
        if mode == "text":
            self.omni_hint.configure(text="text 模式会发送空 images_url。")
        elif mode == "ref":
            self.omni_hint.configure(text="ref 模式请填写 1-3 张公网参考图 URL；批量时每条 prompt 共用这些参考图。")
        else:
            self.omni_hint.configure(text="edit 模式第 1 行填写源视频 URL；批量时每条 prompt 共用这个源视频。")

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        self.base_url_var.set(data.get("base_url", self.base_url_var.get()))
        self.api_key_var.set(data.get("api_key", self.api_key_var.get()))

    def _save_config(self) -> None:
        data = {
            "base_url": self.base_url_var.get().strip(),
            "api_key": self.api_key_var.get().strip(),
        }
        CONFIG_PATH.write_text(pretty_json(data), encoding="utf-8")
        messagebox.showinfo(APP_TITLE, f"已保存到 {CONFIG_PATH}")

    def _client(self) -> ApiClient:
        base_url = self.base_url_var.get().strip()
        api_key = self.api_key_var.get().strip()
        if not base_url:
            raise ValueError("请填写 API Base URL，例如 https://api.example.com")
        if not api_key:
            raise ValueError("请填写 API Key")
        return ApiClient(base_url, api_key)

    def _single_prompt(self) -> str:
        prompt = self.prompt_text.get("1.0", "end").strip()
        if not prompt:
            raise ValueError("请填写单任务 prompt")
        return prompt

    def build_payload(self, prompt: str | None = None) -> dict[str, Any]:
        prompt = prompt if prompt is not None else self._single_prompt()
        if not prompt.strip():
            raise ValueError("prompt 不能为空")
        if self.model_var.get() == "omni-flash":
            return self._build_omni_payload(prompt.strip())
        return self._build_wx_payload(prompt.strip())

    def _build_omni_payload(self, prompt: str) -> dict[str, Any]:
        mode = self.omni_mode_var.get()
        urls = lines_to_list(self.omni_urls_text.get("1.0", "end"))

        if mode == "text":
            urls = []
        elif mode == "ref":
            if not 1 <= len(urls) <= 3:
                raise ValueError("omni-flash ref 模式需要 1-3 个 images_url")
        elif mode == "edit":
            if len(urls) < 1:
                raise ValueError("omni-flash edit 模式需要第 1 个 images_url 作为源视频 URL")

        return {
            "model": "omni-flash",
            "prompt": prompt,
            "mode": mode,
            "images_url": urls,
            "aspect_ratio": self.omni_aspect_var.get(),
            "duration": int(self.omni_duration_var.get()),
            "resolution": self.omni_resolution_var.get(),
        }

    def _build_wx_payload(self, prompt: str) -> dict[str, Any]:
        duration = int(self.wx_duration_var.get())
        if duration < 4 or duration > 15:
            raise ValueError("wx_videos_aboard duration 只支持 4-15 秒")

        first_image = self.wx_first_image_var.get().strip()
        last_image = self.wx_last_image_var.get().strip()
        reference_images = lines_to_list(self.wx_ref_images_text.get("1.0", "end"))
        reference_videos = lines_to_list(self.wx_ref_videos_text.get("1.0", "end"))
        reference_audios = lines_to_list(self.wx_ref_audios_text.get("1.0", "end"))

        has_first_last = bool(first_image or last_image)
        has_references = bool(reference_images or reference_videos or reference_audios)
        if has_first_last and not (first_image and last_image):
            raise ValueError("首尾帧模式必须同时填写 first_image 和 last_image")
        if has_first_last and has_references:
            raise ValueError("首尾帧模式不能同时使用 referenceImages/referenceVideos/referenceAudios")
        if len(reference_images) > 4:
            raise ValueError("referenceImages 最多 4 张")
        if len(reference_videos) > 3:
            raise ValueError("referenceVideos 最多 3 个")
        if len(reference_audios) > 1:
            raise ValueError("referenceAudios 最多 1 个")

        payload: dict[str, Any] = {
            "model": "wx_videos_aboard",
            "prompt": prompt,
            "duration": duration,
            "ratio": self.wx_ratio_var.get(),
            "resolution": self.wx_resolution_var.get(),
        }
        if has_first_last:
            payload["first_image"] = first_image
            payload["last_image"] = last_image
        if reference_images:
            payload["referenceImages"] = reference_images
        if reference_videos:
            payload["referenceVideos"] = reference_videos
        if reference_audios:
            payload["referenceAudios"] = reference_audios
        return payload

    def create_single_task(self) -> None:
        try:
            payload = self.build_payload()
            client = self._client()
            poll_enabled = bool(self.poll_var.get())
            poll_interval = max(2, int(self.poll_interval_var.get()))
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        row_id = self._add_task_row(payload)
        self._submit_many([(row_id, payload)], max_concurrent=1, client=client, poll_enabled=poll_enabled, poll_interval=poll_interval)

    def create_batch_tasks(self) -> None:
        prompts = lines_to_list(self.batch_text.get("1.0", "end"))
        if not prompts:
            messagebox.showerror(APP_TITLE, "请在批量生成区域填写 prompt，每行一个")
            return
        try:
            client = self._client()
            max_concurrent = max(1, int(self.concurrent_var.get()))
            poll_enabled = bool(self.poll_var.get())
            poll_interval = max(2, int(self.poll_interval_var.get()))
            payloads = [self.build_payload(prompt) for prompt in prompts]
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return

        jobs = []
        for payload in payloads:
            row_id = self._add_task_row(payload)
            jobs.append((row_id, payload))
        self._submit_many(jobs, max_concurrent=max_concurrent, client=client, poll_enabled=poll_enabled, poll_interval=poll_interval)

    def _submit_many(
        self,
        jobs: list[tuple[int, dict[str, Any]]],
        max_concurrent: int,
        client: ApiClient,
        poll_enabled: bool,
        poll_interval: int,
    ) -> None:
        self._log(f"开始提交 {len(jobs)} 个任务，并发 {max_concurrent}")
        semaphore = threading.Semaphore(max_concurrent)

        for row_id, payload in jobs:
            threading.Thread(target=self._submit_one_task, args=(row_id, payload, semaphore, client, poll_enabled, poll_interval), daemon=True).start()

    def _submit_one_task(
        self,
        row_id: int,
        payload: dict[str, Any],
        semaphore: threading.Semaphore,
        client: ApiClient,
        poll_enabled: bool,
        poll_interval: int,
    ) -> None:
        with semaphore:
            self._set_task(row_id, status="提交中")
            try:
                self._log_from_thread("POST /v1/videos\n" + pretty_json(payload))
                result = client.create_video(payload)
                task_id = find_task_id(result)
                status = extract_status(result) or "已创建"
                result_url = extract_first_url(result)
                self._set_task(row_id, task_id=task_id, status=status, result_url=result_url, response=result, error="")
                self._log_from_thread("创建任务响应\n" + pretty_json(result))
                if task_id:
                    self.after(0, lambda value=task_id: self.query_task_id_var.set(value))
                if task_id and poll_enabled:
                    self._poll_task(row_id, task_id, client, poll_interval)
            except Exception as exc:
                self._set_task(row_id, status="错误", error=str(exc))
                self._log_error_from_thread(exc)

    def _poll_task(self, row_id: int, task_id: str, client: ApiClient, poll_interval: int) -> None:
        key = f"{row_id}:{task_id}"
        if key in self.polling_task_ids:
            return
        self.polling_task_ids.add(key)
        try:
            while True:
                time.sleep(poll_interval)
                result = client.get_video(task_id)
                status = extract_status(result) or "轮询中"
                result_url = extract_first_url(result)
                self._set_task(row_id, status=status, result_url=result_url, response=result)
                self._log_from_thread(f"轮询响应 task_id={task_id}\n" + pretty_json(result))
                if status.lower() in TERMINAL_STATUSES:
                    break
        except Exception as exc:
            self._set_task(row_id, status="轮询错误", error=str(exc))
            self._log_error_from_thread(exc)
        finally:
            self.polling_task_ids.discard(key)

    def query_task(self) -> None:
        task_id = self.query_task_id_var.get().strip()
        if not task_id:
            messagebox.showerror(APP_TITLE, "请填写 task_id")
            return
        self._query_task_id(task_id, None)

    def query_selected_task(self) -> None:
        selected = self.task_table.selection()
        if not selected:
            messagebox.showerror(APP_TITLE, "请先在任务列表中选中一行")
            return
        row_id = int(selected[0])
        task_id = self.task_rows.get(row_id, {}).get("task_id", "")
        if not task_id:
            messagebox.showerror(APP_TITLE, "选中的任务还没有 task_id")
            return
        self._query_task_id(task_id, row_id)

    def _query_task_id(self, task_id: str, row_id: int | None) -> None:
        try:
            client = self._client()
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        self._log(f"GET /v1/videos/{task_id}")

        def worker() -> None:
            try:
                result = client.get_video(task_id)
                status = extract_status(result) or "已查询"
                result_url = extract_first_url(result)
                if row_id is not None:
                    self._set_task(row_id, status=status, result_url=result_url, response=result)
                self._log_from_thread("查询任务响应\n" + pretty_json(result))
            except Exception as exc:
                if row_id is not None:
                    self._set_task(row_id, status="查询错误", error=str(exc))
                self._log_error_from_thread(exc)

        threading.Thread(target=worker, daemon=True).start()

    def _add_task_row(self, payload: dict[str, Any]) -> int:
        self.task_counter += 1
        row_id = self.task_counter
        row = {
            "local_id": row_id,
            "model": payload.get("model", ""),
            "task_id": "",
            "status": "排队中",
            "prompt": payload.get("prompt", ""),
            "result_url": "",
            "error": "",
            "payload": payload,
            "response": None,
        }
        self.task_rows[row_id] = row
        self.task_table.insert("", "end", iid=str(row_id), values=self._row_values(row))
        return row_id

    def _set_task(self, row_id: int, **updates: Any) -> None:
        def apply() -> None:
            row = self.task_rows.get(row_id)
            if row is None:
                return
            row.update(updates)
            self.task_table.item(str(row_id), values=self._row_values(row))

        self.after(0, apply)

    def _row_values(self, row: dict[str, Any]) -> tuple[Any, ...]:
        return (
            row.get("local_id", ""),
            row.get("model", ""),
            row.get("task_id", ""),
            row.get("status", ""),
            trim_text(str(row.get("prompt", ""))),
            row.get("result_url", ""),
            trim_text(str(row.get("error", "")), 100),
        )

    def _sync_selected_task_id(self) -> None:
        selected = self.task_table.selection()
        if not selected:
            return
        row = self.task_rows.get(int(selected[0]))
        if row and row.get("task_id"):
            self.query_task_id_var.set(row["task_id"])

    def copy_selected_url(self) -> None:
        selected = self.task_table.selection()
        if not selected:
            messagebox.showerror(APP_TITLE, "请先选中一行")
            return
        row = self.task_rows.get(int(selected[0]), {})
        url = row.get("result_url", "")
        if not url:
            messagebox.showerror(APP_TITLE, "选中的任务还没有结果 URL")
            return
        self.clipboard_clear()
        self.clipboard_append(url)
        messagebox.showinfo(APP_TITLE, "已复制结果 URL")

    def export_tasks(self) -> None:
        if not self.task_rows:
            messagebox.showerror(APP_TITLE, "任务表为空")
            return
        path = filedialog.asksaveasfilename(
            title="导出任务JSON",
            defaultextension=".json",
            filetypes=(("JSON 文件", "*.json"), ("所有文件", "*.*")),
            initialfile="video_tasks.json",
        )
        if not path:
            return
        rows = [self.task_rows[key] for key in sorted(self.task_rows)]
        Path(path).write_text(pretty_json(rows), encoding="utf-8")
        messagebox.showinfo(APP_TITLE, f"已导出到 {path}")

    def clear_tasks(self) -> None:
        self.task_rows.clear()
        for item in self.task_table.get_children():
            self.task_table.delete(item)

    def _log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.output_text.insert("end", f"[{timestamp}] {message}\n\n")
        self.output_text.see("end")

    def _log_from_thread(self, message: str) -> None:
        self.after(0, lambda: self._log(message))

    def _log_error_from_thread(self, exc: Exception) -> None:
        self.after(0, lambda: self._log_error(exc))

    def _log_error(self, exc: Exception) -> None:
        self._log("错误\n" + str(exc))
        traceback.print_exception(type(exc), exc, exc.__traceback__)


if __name__ == "__main__":
    app = VideoGeneratorApp()
    app.mainloop()


