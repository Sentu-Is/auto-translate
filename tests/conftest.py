from __future__ import annotations

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="ejecuta pruebas que realizan solicitudes reales a DeepL",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-integration"):
        return
    skip = pytest.mark.skip(
        reason="requiere --run-integration y consume cuota de DeepL"
    )
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
