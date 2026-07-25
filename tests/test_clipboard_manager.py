from src.clipboard_manager import ClipboardManager


class FakeWin32Clipboard:
    CF_UNICODETEXT = 13

    def __init__(self):
        self.text = "original"
        self.opened = False

    def OpenClipboard(self):
        self.opened = True

    def CloseClipboard(self):
        self.opened = False

    def IsClipboardFormatAvailable(self, _format):
        return self.text is not None

    def GetClipboardData(self, _format):
        return self.text

    def EmptyClipboard(self):
        self.text = None

    def SetClipboardText(self, text, _format):
        self.text = text


def test_snapshot_and_restore_text_clipboard():
    backend = FakeWin32Clipboard()
    manager = ClipboardManager(backend)

    snapshot = manager.snapshot()
    manager.set_text("translation")
    manager.restore(snapshot)

    assert manager.get_text() == "original"
