"""Hugging Face Transformers backend (greedy decoding). Requires torch + transformers (not installed
by default in p7-trsql; see README). Weights are NOT downloaded unless `allow_download: true`."""
from __future__ import annotations

import gc
import time

from trsql.models.base import BaseModelAdapter, GenerationConfig, GenerationOutput


class TransformersAdapter(BaseModelAdapter):
    def __init__(self, model_cfg: dict):
        super().__init__(model_cfg)
        self.model = None
        self.tok = None

    def load(self) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        kw = {"revision": self.cfg.get("model_revision"), "local_files_only": not self.cfg.get("allow_download", False)}
        dtype = {"bfloat16": torch.bfloat16, "float16": torch.float16, "float32": torch.float32}.get(
            self.cfg.get("dtype", "bfloat16"), "auto")
        quant = None
        if self.cfg.get("quantization") in ("4bit", "8bit"):
            from transformers import BitsAndBytesConfig
            quant = BitsAndBytesConfig(load_in_4bit=self.cfg["quantization"] == "4bit",
                                       load_in_8bit=self.cfg["quantization"] == "8bit")
        self.tok = AutoTokenizer.from_pretrained(self.cfg["model_id"], **kw)
        self.model = AutoModelForCausalLM.from_pretrained(self.cfg["model_id"], torch_dtype=dtype,
                                                          device_map=self.cfg.get("device", "auto"),
                                                          quantization_config=quant, **kw)
        self.model.eval()

    def _render(self, prompt: str, gen: GenerationConfig) -> str:
        msgs = [{"role": "user", "content": prompt}]
        try:
            return self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True,
                                                enable_thinking=bool(gen.thinking_mode))
        except TypeError:
            return self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)

    def generate(self, prompt: str, gen: GenerationConfig, record=None) -> GenerationOutput:
        import torch
        torch.manual_seed(gen.seed)
        text = self._render(prompt, gen)
        inputs = self.tok(text, return_tensors="pt").to(self.model.device)
        t = time.perf_counter()
        try:
            with torch.no_grad():
                out = self.model.generate(**inputs, max_new_tokens=gen.max_new_tokens, do_sample=False,
                                          pad_token_id=self.tok.pad_token_id or self.tok.eos_token_id)
        except torch.cuda.OutOfMemoryError as e:
            torch.cuda.empty_cache()
            return GenerationOutput(text=None, error_type="MODEL_ERROR", error_message=f"CUDA OOM: {e}"[:300])
        latency = (time.perf_counter() - t) * 1000
        new = out[0][inputs["input_ids"].shape[1]:]
        return GenerationOutput(text=self.tok.decode(new, skip_special_tokens=True),
                                input_tokens=int(inputs["input_ids"].shape[1]), output_tokens=int(new.shape[0]),
                                latency_ms=round(latency, 1))

    def describe(self) -> dict:
        d = super().describe()
        try:
            import torch
            import transformers
            d["backend_version"] = transformers.__version__
            d["torch"] = torch.__version__
            if torch.cuda.is_available():
                d["gpu_max_memory_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2 ** 20)
        except ImportError:
            pass
        return d

    def unload(self) -> None:
        self.model = None
        self.tok = None
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except ImportError:
            pass
