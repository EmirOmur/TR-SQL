"""OpenAI-compatible local endpoint (vLLM `vllm serve`, llama.cpp server, LM Studio ...).

The API key (if any) is read from the environment variable named in `api_key_env`; never hardcoded.
"""
from __future__ import annotations

import os
import time

from trsql.models.base import BaseModelAdapter, GenerationConfig, GenerationOutput


class OpenAICompatibleAdapter(BaseModelAdapter):
    def __init__(self, model_cfg: dict):
        super().__init__(model_cfg)
        self.base_url = model_cfg.get("base_url", "http://localhost:8000/v1").rstrip("/")
        self.model = model_cfg["model_id"]
        key_env = model_cfg.get("api_key_env")
        self.api_key = os.environ.get(key_env) if key_env else None
        self.timeout = float(model_cfg.get("request_timeout_s", 600))

    def load(self) -> None:
        import requests
        r = requests.get(self.base_url + "/models", headers=self._headers(), timeout=10)
        r.raise_for_status()
        ids = [m.get("id") for m in r.json().get("data", [])]
        if self.model not in ids:
            raise RuntimeError(f"Model {self.model!r} not served at {self.base_url}; served: {ids}")

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def generate(self, prompt: str, gen: GenerationConfig, record=None) -> GenerationOutput:
        import requests
        payload = {"model": self.model, "messages": [{"role": "user", "content": prompt}],
                   "temperature": 0.0 if not gen.do_sample else gen.temperature,
                   "max_tokens": gen.max_new_tokens, "seed": gen.seed}
        extra = self.cfg.get("extra_body") or {}
        if self.cfg.get("supports_thinking") and "chat_template_kwargs" not in extra:
            extra = {**extra, "chat_template_kwargs": {"enable_thinking": bool(gen.thinking_mode)}}
        payload.update(extra)
        t = time.perf_counter()
        try:
            r = requests.post(self.base_url + "/chat/completions", json=payload, headers=self._headers(),
                              timeout=self.timeout)
        except requests.RequestException as e:
            return GenerationOutput(text=None, error_type="MODEL_ERROR", error_message=str(e)[:500])
        latency = (time.perf_counter() - t) * 1000
        if r.status_code != 200:
            return GenerationOutput(text=None, latency_ms=latency, error_type="MODEL_ERROR",
                                    error_message=f"HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        usage = data.get("usage") or {}
        return GenerationOutput(text=data["choices"][0]["message"].get("content") or "",
                                input_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
                                latency_ms=round(latency, 1),
                                meta={"finish_reason": data["choices"][0].get("finish_reason")})
