from pathlib import Path

from src import application


def test_application_root_uses_source_project(monkeypatch):
    monkeypatch.delattr(application.sys, "frozen", raising=False)

    assert application._application_root() == Path(application.__file__).resolve().parent.parent


def test_application_root_uses_executable_directory_when_frozen(
    monkeypatch, tmp_path
):
    executable = tmp_path / "SelectionTranslatorDeepL.exe"
    monkeypatch.setattr(application.sys, "frozen", True, raising=False)
    monkeypatch.setattr(application.sys, "executable", str(executable))

    assert application._application_root() == tmp_path
