from src.glossary_manager import GlossaryManager


def test_glossary_only_replaces_complete_words(tmp_path):
    glossary = GlossaryManager(tmp_path / "glossary.json")
    glossary.set_terms({"jugador": "player", "cámara": "camera"})

    result = glossary.apply("Jugador y jugadores usan la cámara.")

    assert result == "Player y jugadores usan la camera."
