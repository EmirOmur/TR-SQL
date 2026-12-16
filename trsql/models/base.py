"""Model-agnostic inference interface."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class GenerationConfig:
    do_sample: bool = False
    temperature: float = 0.0
    max_new_tokens: int = 512
    seed: int = 42
    thinking_mode: bool = False
    batch_size: int = 1

    @classmethod
    def from_dict(cls, d: dict) -> "GenerationConfig":
        known = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GenerationOutput:
    text: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float | None = None
    error_type: str | None = None      # infrastructure error class (never a semantic judgement)
    error_message: str | None = None
    meta: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error_type is None


class BaseModelAdapter:
    """Subclasses implement load/generate/unload. `is_control` marks oracle / negative-control
    adapters whose outputs must never be reported as model performance."""

    is_control = False

    def __init__(self, model_cfg: dict):
        self.cfg = model_cfg
        self.name = model_cfg.get("name", "unknown")

    def load(self) -> None:
        pass

    def generate(self, prompt: str, gen: GenerationConfig, record: dict | None = None) -> GenerationOutput:
        raise NotImplementedError

    def generate_batch(self, prompts: list[str], gen: GenerationConfig,
                       records: list[dict] | None = None) -> list[GenerationOutput]:
        records = records or [None] * len(prompts)
        return [self.generate(p, gen, r) for p, r in zip(prompts, records)]

    def unload(self) -> None:
        pass

    def describe(self) -> dict:
        """Provenance recorded with every run (revision, quantization, backend version...)."""
        return {"name": self.name, "backend": self.cfg.get("backend"), "model_id": self.cfg.get("model_id"),
                "model_revision": self.cfg.get("model_revision"), "quantization": self.cfg.get("quantization"),
                "dtype": self.cfg.get("dtype"), "is_control": self.is_control}


def create_adapter(model_cfg: dict) -> BaseModelAdapter:
    backend = model_cfg.get("backend")
    if backend == "oracle":
        from trsql.models.controls import OracleAdapter
        return OracleAdapter(model_cfg)
    if backend == "negative_control":
        from trsql.models.controls import NegativeControlAdapter
        return NegativeControlAdapter(model_cfg)
    if backend == "ollama":
        from trsql.models.ollama_adapter import OllamaAdapter
        return OllamaAdapter(model_cfg)
    if backend == "openai_compatible":
        from trsql.models.openai_compat import OpenAICompatibleAdapter
        return OpenAICompatibleAdapter(model_cfg)
    if backend == "transformers":
        from trsql.models.transformers_adapter import TransformersAdapter
        return TransformersAdapter(model_cfg)
    raise ValueError(f"Unknown backend {backend!r}")
