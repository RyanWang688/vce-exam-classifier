"""PROMETHEUS Phase VIII: Loopback-only local CUDA inference runtime & multimodal client."""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import Field

from mie.data.schemas import StrictModel

_ENGINE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LLAMA_SERVER_PATH = _ENGINE_ROOT / "tmp-models" / "llama-cpp" / "llama-server.exe"
DEFAULT_GGUF_DIR = _ENGINE_ROOT / "tmp-models" / "gguf"

_THINK_BLOCK_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


class LoopbackSecurityError(RuntimeError):
    """Raised whenever a non-loopback endpoint or unpermitted binary path is requested."""


class LocalModelSpec(StrictModel):
    """Versioned open-weight GGUF model specification for local RTX 3070 8GB deployment."""

    model_key: str
    hf_repo: str
    gguf_filename: str
    mmproj_filename: str | None = None
    license_spdx: str
    supports_vision: bool = False
    supports_thinking: bool = False
    is_embedding: bool = False
    ctx_size: int = 6144
    gpu_layers: int = 99
    flash_attn: bool = True
    default_temperature: float = 0.05
    max_tokens: int = 3072


BUILTIN_MODEL_SPECS: dict[str, LocalModelSpec] = {
    "omni-edu-pro-4b": LocalModelSpec(
        model_key="omni-edu-pro-4b",
        hf_repo="OpenDCAI/Omni-Edu-Pro-4B-GGUF",
        gguf_filename="OmniEdu-Pro-4B-Q4_K_M.gguf",
        mmproj_filename="mmproj-OmniEdu-Pro-4B-F16.gguf",
        license_spdx="Apache-2.0",
        supports_vision=True,
        supports_thinking=True,
        ctx_size=6144,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.05,
        max_tokens=3072,
    ),
    "qwen3-4b-thinking-2507": LocalModelSpec(
        model_key="qwen3-4b-thinking-2507",
        hf_repo="unsloth/Qwen3-4B-Thinking-2507-GGUF",
        gguf_filename="Qwen3-4B-Thinking-2507-Q4_K_M.gguf",
        mmproj_filename=None,
        license_spdx="Apache-2.0",
        supports_vision=False,
        supports_thinking=True,
        ctx_size=6144,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.05,
        max_tokens=3072,
    ),
    "openmath-nemotron-1.5b": LocalModelSpec(
        model_key="openmath-nemotron-1.5b",
        hf_repo="bartowski/nvidia_OpenMath-Nemotron-1.5B-GGUF",
        gguf_filename="nvidia_OpenMath-Nemotron-1.5B-Q4_K_M.gguf",
        mmproj_filename=None,
        license_spdx="CC-BY-4.0",
        supports_vision=False,
        supports_thinking=False,
        ctx_size=6144,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.05,
        max_tokens=2048,
    ),
    "qwen3-embedding-0.6b": LocalModelSpec(
        model_key="qwen3-embedding-0.6b",
        hf_repo="Qwen/Qwen3-Embedding-0.6B-GGUF",
        gguf_filename="Qwen3-Embedding-0.6B-Q8_0.gguf",
        mmproj_filename=None,
        license_spdx="Apache-2.0",
        supports_vision=False,
        supports_thinking=False,
        is_embedding=True,
        ctx_size=4096,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.0,
        max_tokens=0,
    ),
    "qwen3-8b": LocalModelSpec(
        model_key="qwen3-8b",
        hf_repo="Qwen/Qwen3-8B-GGUF",
        gguf_filename="Qwen3-8B-Q4_K_M.gguf",
        mmproj_filename=None,
        license_spdx="Apache-2.0",
        supports_vision=False,
        supports_thinking=True,
        is_embedding=False,
        ctx_size=6144,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.05,
        max_tokens=2048,
    ),
    "phi-4-mini-instruct": LocalModelSpec(
        model_key="phi-4-mini-instruct",
        hf_repo="unsloth/Phi-4-mini-instruct-GGUF",
        gguf_filename="Phi-4-mini-instruct-Q4_K_M.gguf",
        mmproj_filename=None,
        license_spdx="MIT",
        supports_vision=False,
        supports_thinking=False,
        is_embedding=False,
        ctx_size=6144,
        gpu_layers=99,
        flash_attn=True,
        default_temperature=0.05,
        max_tokens=2048,
    ),
}


def validate_loopback_url(url: str) -> str:
    """Enforce strictly local loopback endpoints (`127.0.0.1`, `localhost`, `::1`)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in _LOOPBACK_HOSTS:
        raise LoopbackSecurityError(f"Non-loopback inference URL blocked fail-closed: {url!r}")
    return url.rstrip("/")


def split_thinking_and_content(content: str | None, reasoning_content: str | None = None) -> tuple[str, str]:
    """Separate `<think>...</think>` trace or server `reasoning_content` cleanly from final text."""
    raw_c = content or ""
    raw_r = reasoning_content or ""
    found_thinks = [m.strip() for m in _THINK_BLOCK_RE.findall(raw_c)]
    clean_c = _THINK_BLOCK_RE.sub("", raw_c).strip()
    if found_thinks and not raw_r:
        raw_r = "\n\n".join(found_thinks)
    return clean_c, raw_r.strip()


def encode_image_data_url(image_path: Path) -> str:
    """Read a local image crop into a base64 data URI without touching remote URLs."""
    ext = image_path.suffix.lower()
    mime = _IMAGE_MIME_BY_EXT.get(ext)
    if mime is None:
        raise ValueError(f"Unsupported image suffix for multimodal encoding: {image_path.name!r}")
    data = image_path.read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ChatCompletionResult(StrictModel):
    """Structured telemetry & text output from a local foundation model completion."""

    model_key: str
    content: str
    reasoning_content: str = ""
    finish_reason: str = ""
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    predicted_per_second: float | None = None
    used_vision: bool = False
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class LocalFoundationClient:
    """OpenAI-compatible `httpx` client locked to a local loopback `llama-server`."""

    def __init__(
        self,
        spec: LocalModelSpec,
        base_url: str,
        *,
        timeout_s: float = 180.0,
    ) -> None:
        self.spec = spec
        self.base_url = validate_loopback_url(base_url)
        parsed = urlparse(self.base_url)
        self.port: int = int(parsed.port or (443 if parsed.scheme == "https" else 80))
        self.timeout_s = timeout_s

    def health_check(self) -> bool:
        try:
            r = httpx.get(f"{self.base_url}/health", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False

    def chat(
        self,
        user_prompt: str,
        *,
        system_prompt: str | None = None,
        image_paths: list[Path] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        enable_thinking: bool | None = None,
    ) -> ChatCompletionResult:
        """Send a single multimodal or text-only chat completion request to local `llama-server`."""
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        valid_imgs = [p for p in (image_paths or []) if p.exists() and p.suffix.lower() in _IMAGE_MIME_BY_EXT]
        used_vision = bool(valid_imgs and self.spec.supports_vision)
        if used_vision:
            user_blocks: list[dict[str, Any]] = [
                {"type": "image_url", "image_url": {"url": encode_image_data_url(p)}} for p in valid_imgs
            ]
            user_blocks.append({"type": "text", "text": user_prompt})
            messages.append({"role": "user", "content": user_blocks})
        else:
            messages.append({"role": "user", "content": user_prompt})

        payload: dict[str, Any] = {
            "model": self.spec.model_key,
            "messages": messages,
            "temperature": self.spec.default_temperature if temperature is None else temperature,
            "max_tokens": self.spec.max_tokens if max_tokens is None else max_tokens,
        }
        if self.spec.supports_thinking and enable_thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}

        t0 = time.perf_counter()
        resp = httpx.post(
            f"{self.base_url}/v1/chat/completions",
            json=payload,
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        choices = data.get("choices") or []
        if not choices:
            return ChatCompletionResult(model_key=self.spec.model_key, content="", latency_ms=dt_ms)
        choice0 = choices[0]
        msg = choice0.get("message") or {}
        clean_c, clean_r = split_thinking_and_content(msg.get("content"), msg.get("reasoning_content"))
        usage = data.get("usage") or {}
        timings = data.get("timings") or {}
        return ChatCompletionResult(
            model_key=self.spec.model_key,
            content=clean_c,
            reasoning_content=clean_r,
            finish_reason=str(choice0.get("finish_reason") or ""),
            latency_ms=dt_ms,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            predicted_per_second=float(timings["predicted_per_second"]) if timings.get("predicted_per_second") is not None else None,
            used_vision=used_vision,
            raw_metadata={"finish_reason": choice0.get("finish_reason"), "usage": usage},
        )

    def embed(
        self,
        texts: list[str],
        *,
        timeout_s: float | None = None,
    ) -> list[list[float]]:
        """Compute embedding vectors via local `llama-server /v1/embeddings` on loopback."""
        if not texts:
            return []
        t_out = self.timeout_s if timeout_s is None else timeout_s
        vectors: list[list[float]] = []
        for t in texts:
            safe_t = (t or " ")[:3600]
            resp = httpx.post(
                f"{self.base_url}/v1/embeddings",
                json={"model": self.spec.model_key, "input": [safe_t]},
                timeout=t_out,
            )
            resp.raise_for_status()
            data = resp.json()
            rows = sorted(data.get("data") or [], key=lambda item: int(item.get("index", 0)))
            vectors.append(list(map(float, rows[0].get("embedding") or [])) if rows else [])
        return vectors


def query_gpu_memory_mib() -> tuple[int | None, int | None]:
    """Query `(used_mib, free_mib)` on GPU 0 via `nvidia-smi`, or `(None, None)` if unavailable."""
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None, None
        first_line = r.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except Exception:
        pass
    return None, None


class LocalLlamaServerManager:
    """Lifecycle manager ensuring one loopback-bound CUDA `llama-server.exe` runs at a time."""

    def __init__(
        self,
        spec: LocalModelSpec | str,
        *,
        server_binary: Path | None = None,
        gguf_dir: Path | None = None,
        port: int = 0,
        startup_timeout_s: float = 90.0,
        auto_vram_guard: bool = True,
        include_mmproj: bool = True,
        n_parallel: int = 1,
    ) -> None:
        if isinstance(spec, str):
            if spec not in BUILTIN_MODEL_SPECS:
                raise KeyError(f"Unknown built-in model spec: {spec!r}")
            self.spec = BUILTIN_MODEL_SPECS[spec]
        else:
            self.spec = spec
        env_bin = os.environ.get("MIE_LLAMA_SERVER_BIN")
        self.server_binary = server_binary or (Path(env_bin) if env_bin else DEFAULT_LLAMA_SERVER_PATH)
        self.gguf_dir = gguf_dir or DEFAULT_GGUF_DIR
        self.port = port or _find_free_loopback_port()
        self.startup_timeout_s = startup_timeout_s
        self.auto_vram_guard = auto_vram_guard
        self.include_mmproj = include_mmproj
        self.n_parallel = max(1, int(n_parallel))
        self.effective_gpu_layers: int = self.spec.gpu_layers
        self._proc: subprocess.Popen[str] | None = None
        self._log_path: Path = Path(tempfile.gettempdir()) / f"mie-llama-server-{self.port}.log"
        self._log_fh: Any = None
        self.load_latency_ms: float = 0.0
        self.vram_used_mib: int | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def build_command(self) -> list[str]:
        if not self.server_binary.exists():
            raise FileNotFoundError(f"llama-server binary not found: {self.server_binary}")
        model_path = self.gguf_dir / self.spec.gguf_filename
        if not model_path.exists():
            raise FileNotFoundError(f"GGUF weights not found: {model_path}")
        mmproj_path: Path | None = None
        if self.include_mmproj and self.spec.mmproj_filename:
            mmproj_path = self.gguf_dir / self.spec.mmproj_filename
            if not mmproj_path.exists():
                raise FileNotFoundError(f"Multimodal projector GGUF not found: {mmproj_path}")

        ngl = int(self.spec.gpu_layers)
        if self.auto_vram_guard and ngl > 0:
            model_mb = model_path.stat().st_size / (1024.0 * 1024.0)
            mm_mb = mmproj_path.stat().st_size / (1024.0 * 1024.0) if mmproj_path is not None else 0.0
            kv_headroom = 1050.0 if model_mb > 3500.0 else (420.0 if (self.n_parallel == 1 and self.spec.ctx_size <= 2048) else 750.0)
            needed_mib = model_mb + mm_mb + kv_headroom
            _, free_mib = query_gpu_memory_mib()
            if free_mib is not None and free_mib < needed_mib:
                if free_mib < 1400:
                    ngl = 0
                else:
                    per_layer_mb = max(45.0, model_mb / 36.0)
                    ngl = max(0, min(ngl, int((free_mib - kv_headroom) / per_layer_mb)))
        self.effective_gpu_layers = ngl

        cmd = [
            str(self.server_binary),
            "-m",
            str(model_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            "-c",
            str(self.spec.ctx_size),
            "-np",
            str(self.n_parallel),
            "-ngl",
            str(ngl),
        ]
        if self.spec.flash_attn:
            cmd.extend(["--flash-attn", "on"])
        if self.spec.is_embedding:
            cmd.extend(["--embedding", "--pooling", "last", "--embd-normalize", "2", "-b", "2048", "-ub", "2048"])
        if mmproj_path is not None:
            cmd.extend(["--mmproj", str(mmproj_path)])
        return cmd

    def start(self) -> LocalFoundationClient:
        if self._proc is not None and self._proc.poll() is None:
            return LocalFoundationClient(self.spec, self.base_url)
        cmd = self.build_command()
        t0 = time.perf_counter()
        self._log_fh = self._log_path.open("w", encoding="utf-8", errors="replace")
        self._proc = subprocess.Popen(
            cmd,
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        deadline = time.perf_counter() + self.startup_timeout_s
        client = LocalFoundationClient(self.spec, self.base_url)
        while time.perf_counter() < deadline:
            if self._proc.poll() is not None:
                rc = self._proc.returncode
                self.stop()
                tail = self._log_path.read_text(encoding="utf-8", errors="replace")[-1200:] if self._log_path.exists() else ""
                raise RuntimeError(f"llama-server exited early (code={rc}): {tail}")
            if client.health_check():
                self.load_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                used, _ = query_gpu_memory_mib()
                self.vram_used_mib = used
                return client
            time.sleep(0.35)
        self.stop()
        tail = self._log_path.read_text(encoding="utf-8", errors="replace")[-1200:] if self._log_path.exists() else ""
        raise TimeoutError(f"llama-server did not become healthy within {self.startup_timeout_s}s: {tail}")

    def stop(self) -> None:
        if self._proc is None:
            if self._log_fh is not None:
                self._log_fh.close()
                self._log_fh = None
            return
        try:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=8.0)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=4.0)
        finally:
            self._proc = None
            if self._log_fh is not None:
                self._log_fh.close()
                self._log_fh = None

    def __enter__(self) -> LocalFoundationClient:
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()


def load_local_manifest(manifest_path: Path | None = None) -> list[dict[str, Any]]:
    """Read local GGUF SHA-256 and license verification manifest if present."""
    p = manifest_path or (_ENGINE_ROOT / "tmp-models" / "manifest.json")
    if not p.exists():
        return []
    return list(json.loads(p.read_text(encoding="utf-8")))
