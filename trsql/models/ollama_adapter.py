"""Ollama backend (local GGUF models via http://localhost:11434). Suitable for 8 GB GPUs."""
from __future__ import annotations

import os
import time

from trsql.models.base import BaseModelAdapter, GenerationConfig, GenerationOutput


class OllamaAdapter(BaseModelAdapter):
    def __init__(self, model_cfg: dict):
        super().__init__(model_cfg)
        self.base_url = (os.environ.get("OLLAMA_HOST") or model_cfg.get("base_url")
                         or "http://localhost:11434").rstrip("/")
        if not self.base_url.startswith("http"):
            self.base_url = "http://" + self.base_url
        self.model = model_cfg["model_id"]
        self.timeout = float(model_cfg.get("request_timeout_s", 600))
        self._show: dict = {}
        self._version = None

    def load(self) -> None:
        import requests
        tags = requests.get(self.base_url + "/api/tags", timeout=10).json().get("models", [])
        names = {m["name"]: m for m in tags}
        if self.model not in names and f"{self.model}:latest" not in names:
            raise RuntimeError(f"Ollama model {self.model!r} is not pulled. Available: {sorted(names)}. "
                               f"Pull it explicitly (user authorization required): ollama pull {self.model}")
        m = names.get(self.model) or names[f"{self.model}:latest"]
        self._digest = m.get("digest")
        self._details = m.get("details", {})
        self._version = requests.get(self.base_url + "/api/version", timeout=10).json().get("version")
        try:
            self._show = requests.post(self.base_url + "/api/show", json={"model": self.model}, timeout=30).json()
        except Exception:  # noqa: BLE001
            self._show = {}

    def describe(self) -> dict:
        d = super().describe()
        d.update({"backend_version": self._version, "model_revision": getattr(self, "_digest", None),
                  "quantization": (getattr(self, "_details", {}) or {}).get("quantization_level"),
                  "parameter_size": (getattr(self, "_details", {}) or {}).get("parameter_size"),
                  "family": (getattr(self, "_details", {}) or {}).get("family"),
                  "num_ctx": self.cfg.get("max_model_len")})
        return d

    def generate(self, prompt: str, gen: GenerationConfig, record=None) -> GenerationOutput:
        import requests
        options = {"temperature": 0.0 if not gen.do_sample else gen.temperature, "seed": gen.seed,
                   "num_predict": gen.max_new_tokens, "top_k": 1 if not gen.do_sample else None}
        if self.cfg.get("max_model_len"):
            options["num_ctx"] = int(self.cfg["max_model_len"])
        options = {k: v for k, v in options.items() if v is not None}
        payload = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "stream": False,
                   "options": options, "keep_alive": self.cfg.get("keep_alive", "10m")}
        if self.cfg.get("supports_thinking"):
            payload["think"] = bool(gen.thinking_mode)
        t = time.perf_counter()
        try:
            r = requests.post(self.base_url + "/api/chat", json=payload, timeout=self.timeout)
        except requests.RequestException as e:
            return GenerationOutput(text=None, error_type="MODEL_ERROR",
                                    error_message=f"{type(e).__name__}: {e}"[:500])
        latency = (time.perf_counter() - t) * 1000
        if r.status_code != 200:
            return GenerationOutput(text=None, latency_ms=latency, error_type="MODEL_ERROR",
                                    error_message=f"HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        msg = data.get("message", {})
        return GenerationOutput(
            text=msg.get("content", ""), input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"), latency_ms=round(latency, 1),
            meta={"thinking": msg.get("thinking"), "done_reason": data.get("done_reason"),
                  "total_duration_ns": data.get("total_duration")})

    def unload(self) -> None:
        import requests
        try:  # ask Ollama to free GPU memory
            requests.post(self.base_url + "/api/chat", json={"model": self.model, "messages": [], "keep_alive": 0},
                          timeout=30)
        except Exception:  # noqa: BLE001
            pass
