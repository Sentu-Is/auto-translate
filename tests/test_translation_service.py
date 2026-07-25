from __future__ import annotations

from contextlib import nullcontext

import pytest

from src.cache_manager import CacheManager
from src.config_manager import ConfigManager
from src.translation_service import (
    DeviceUnavailableError,
    InputLimitError,
    TranslationService,
)


class FakeCuda:
    def __init__(self, available=False):
        self.available = available
        self.emptied = False

    def is_available(self):
        return self.available

    def empty_cache(self):
        self.emptied = True


class FakeTorch:
    def __init__(self, cuda_available=False):
        self.cuda = FakeCuda(cuda_available)

    @staticmethod
    def inference_mode():
        return nullcontext()


class FakeTokenizer:
    def __init__(self):
        self.inputs = []

    def __call__(self, texts, **_kwargs):
        self.inputs.append(list(texts))
        return {"source": list(texts)}

    @staticmethod
    def batch_decode(generated, **_kwargs):
        return list(generated)


class FakeModel:
    def __init__(self):
        self.device = None
        self.generate_calls = 0

    def to(self, device):
        self.device = device
        return self

    def eval(self):
        return self

    def generate(self, source, **_kwargs):
        self.generate_calls += 1
        return [f"EN:{text}" for text in source]


def make_service(*, device="auto", cuda=False, max_chars=2000):
    config = ConfigManager.defaults()
    config["translation"]["device"] = device
    config["translation"]["max_input_characters"] = max_chars
    tokenizer = FakeTokenizer()
    model = FakeModel()
    service = TranslationService(
        config,
        cache=CacheManager(),
        torch_module=FakeTorch(cuda),
        tokenizer_factory=lambda _name: tokenizer,
        model_factory=lambda _name: model,
    )
    return service, tokenizer, model


@pytest.mark.parametrize(
    ("requested", "cuda_available", "expected"),
    [("auto", False, "cpu"), ("auto", True, "cuda"), ("cpu", True, "cpu")],
)
def test_device_selection(requested, cuda_available, expected):
    assert TranslationService.select_device(requested, cuda_available) == expected


def test_explicit_cuda_fails_when_unavailable():
    with pytest.raises(DeviceUnavailableError):
        TranslationService.select_device("cuda", False)


def test_model_loads_once_and_translation_is_cached():
    service, _tokenizer, model = make_service()
    service.load()
    service.load()

    first = service.translate("Hola")
    second = service.translate("Hola")

    assert first.text == "EN:Hola"
    assert first.from_cache is False
    assert second.text == "EN:Hola"
    assert second.from_cache is True
    assert model.generate_calls == 1


def test_simulated_batch_translation():
    service, _tokenizer, _model = make_service()
    service.load()

    result = service.translate(["Uno", "Dos"])

    assert result.translations == ["EN:Uno", "EN:Dos"]


def test_input_character_limit():
    service, _tokenizer, _model = make_service(max_chars=3)
    service.load()

    with pytest.raises(InputLimitError):
        service.translate("cuatro")


def test_close_releases_cuda_model():
    service, _tokenizer, model = make_service(device="cuda", cuda=True)
    service.load()
    service.close()

    assert model.device == "cpu"
    assert service.is_ready is False
