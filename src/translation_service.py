from __future__ import annotations

import importlib
import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from src.cache_manager import CacheManager, build_cache_key
from src.glossary_manager import GlossaryManager

LOGGER = logging.getLogger(__name__)


class TranslationError(Exception):
    """Base translation error safe to surface to the user."""


class ModelLoadError(TranslationError):
    pass


class ModelNotReadyError(TranslationError):
    pass


class DeviceUnavailableError(TranslationError):
    pass


class InputLimitError(TranslationError):
    pass


@dataclass(frozen=True)
class TranslationResult:
    translations: list[str]
    elapsed_ms: float
    cache_hits: int
    device: str

    @property
    def text(self) -> str:
        if len(self.translations) != 1:
            raise ValueError("El resultado contiene más de una traducción")
        return self.translations[0]

    @property
    def from_cache(self) -> bool:
        return self.cache_hits == len(self.translations)


class TranslationService:
    """Owns one Marian model/tokenizer instance and performs local inference."""

    def __init__(
        self,
        config: dict[str, Any],
        *,
        cache: CacheManager | None = None,
        glossary: GlossaryManager | None = None,
        torch_module: ModuleType | Any | None = None,
        tokenizer_factory: Callable[[str], Any] | None = None,
        model_factory: Callable[[str], Any] | None = None,
    ) -> None:
        translation = config["translation"]
        self.model_name = str(translation["model"])
        self.source_language = str(translation["source_language"])
        self.target_language = str(translation["target_language"])
        self.requested_device = str(translation["device"]).lower()
        self.max_input_characters = int(translation["max_input_characters"])
        self.num_beams = int(translation["num_beams"])
        self.use_cache = bool(translation["use_cache"])
        self.cache = cache
        self.glossary = glossary

        self._torch = torch_module
        self._tokenizer_factory = tokenizer_factory
        self._model_factory = model_factory
        self._tokenizer: Any | None = None
        self._model: Any | None = None
        self._device: str | None = None
        self._cuda_available: bool | None = None
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self._loaded = False
        self.last_inference_ms = 0.0

    @property
    def is_ready(self) -> bool:
        return self._loaded

    @property
    def device(self) -> str | None:
        return self._device

    @property
    def cuda_available(self) -> bool | None:
        return self._cuda_available

    @staticmethod
    def select_device(requested: str, cuda_available: bool) -> str:
        normalized = requested.lower()
        if normalized == "auto":
            return "cuda" if cuda_available else "cpu"
        if normalized == "cuda":
            if not cuda_available:
                raise DeviceUnavailableError(
                    "Se solicitó CUDA, pero PyTorch no detecta una GPU compatible"
                )
            return "cuda"
        if normalized == "cpu":
            return "cpu"
        raise DeviceUnavailableError(f"Dispositivo no válido: {requested}")

    def load(self) -> None:
        with self._load_lock:
            if self._loaded:
                return
            started = time.perf_counter()
            try:
                torch_module = self._torch or importlib.import_module("torch")
                self._torch = torch_module
                if self._tokenizer_factory is None or self._model_factory is None:
                    transformers = importlib.import_module("transformers")
                    self._tokenizer_factory = lambda name: (
                        transformers.AutoTokenizer.from_pretrained(name)
                    )
                    self._model_factory = lambda name: (
                        transformers.MarianMTModel.from_pretrained(name)
                    )
                cuda_available = bool(torch_module.cuda.is_available())
                self._cuda_available = cuda_available
                self._device = self.select_device(self.requested_device, cuda_available)
                LOGGER.info("Cargando modelo %s en %s", self.model_name, self._device)
                tokenizer = self._tokenizer_factory(self.model_name)
                model = self._model_factory(self.model_name)
                model.to(self._device)
                model.eval()
                self._tokenizer = tokenizer
                self._model = model
                self._loaded = True
                elapsed_ms = (time.perf_counter() - started) * 1000
                LOGGER.info("Modelo cargado en %.1f ms", elapsed_ms)
            except TranslationError:
                raise
            except Exception as exc:
                self._tokenizer = None
                self._model = None
                self._device = None
                LOGGER.exception("Error al cargar el modelo")
                raise ModelLoadError(
                    f"No se pudo cargar el modelo '{self.model_name}': {exc}"
                ) from exc

    def translate(self, texts: str | Sequence[str]) -> TranslationResult:
        if not self._loaded or self._model is None or self._tokenizer is None:
            raise ModelNotReadyError("El modelo todavía no está listo")
        single = isinstance(texts, str)
        source_texts = [texts] if single else list(texts)
        if not source_texts:
            return TranslationResult([], 0.0, 0, self._device or "cpu")
        for text in source_texts:
            if not isinstance(text, str):
                raise TranslationError("Todos los elementos deben ser texto")
            if not text.strip():
                raise TranslationError("El texto está vacío")
            if len(text) > self.max_input_characters:
                raise InputLimitError(
                    f"El texto supera el límite de {self.max_input_characters} caracteres"
                )

        started = time.perf_counter()
        results: list[str | None] = [None] * len(source_texts)
        missing_texts: list[str] = []
        missing_indices: list[int] = []
        missing_keys: list[str] = []
        cache_hits = 0

        for index, text in enumerate(source_texts):
            key = self._cache_key(text)
            cached = (
                self.cache.get(key)
                if self.use_cache and self.cache is not None
                else None
            )
            if cached is not None:
                results[index] = cached
                cache_hits += 1
            else:
                prepared = self.glossary.apply(text) if self.glossary else text
                missing_texts.append(prepared)
                missing_indices.append(index)
                missing_keys.append(key)

        if missing_texts:
            generated = self._infer(missing_texts)
            for index, key, translated in zip(
                missing_indices, missing_keys, generated, strict=True
            ):
                results[index] = translated
                if self.use_cache and self.cache is not None:
                    self.cache.set(key, translated)

        elapsed_ms = (time.perf_counter() - started) * 1000
        self.last_inference_ms = elapsed_ms
        LOGGER.info(
            "Traducción completada: items=%d cache_hits=%d inferencia_ms=%.1f",
            len(source_texts),
            cache_hits,
            elapsed_ms,
        )
        return TranslationResult(
            translations=[value for value in results if value is not None],
            elapsed_ms=elapsed_ms,
            cache_hits=cache_hits,
            device=self._device or "cpu",
        )

    def _infer(self, texts: list[str]) -> list[str]:
        assert self._torch is not None
        assert self._model is not None
        assert self._tokenizer is not None
        with self._inference_lock, self._torch.inference_mode():
            inputs = self._tokenizer(
                texts,
                return_tensors="pt",
                padding=True,
                truncation=True,
            )
            if hasattr(inputs, "to"):
                inputs = inputs.to(self._device)
            elif isinstance(inputs, dict):
                inputs = {
                    key: value.to(self._device) if hasattr(value, "to") else value
                    for key, value in inputs.items()
                }
            generated = self._model.generate(
                **inputs,
                num_beams=self.num_beams,
            )
            return list(
                self._tokenizer.batch_decode(
                    generated,
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True,
                )
            )

    def _cache_key(self, text: str) -> str:
        options: dict[str, Any] = {"num_beams": self.num_beams}
        if self.glossary:
            options["glossary"] = self.glossary.fingerprint
        return build_cache_key(
            text,
            model=self.model_name,
            source_language=self.source_language,
            target_language=self.target_language,
            generation_options=options,
        )

    def close(self) -> None:
        with self._load_lock:
            model = self._model
            device = self._device
            self._loaded = False
            self._model = None
            self._tokenizer = None
            if model is not None and device == "cuda":
                try:
                    model.to("cpu")
                    if self._torch is not None:
                        self._torch.cuda.empty_cache()
                except Exception:
                    LOGGER.exception(
                        "No se pudieron liberar por completo los recursos CUDA"
                    )
            self._device = None
