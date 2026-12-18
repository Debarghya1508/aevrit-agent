"""No live desktop access: all Sentinel context uses synthetic fixtures."""
import pytest

from backend.sentinel.context import ContextDenied, ContextStore, ForegroundWindow, MAX_ITEMS, MAX_TEXT_CHARS


class FakeDesktop:
    def foreground(self):
        return ForegroundWindow("Synthetic window", 42, r"C:\Apps\Example.exe")

    def displays(self):
        return [{"left": 0, "top": 0, "width": 800, "height": 600}]


def test_opt_in_exclusion_and_no_implicit_capture():
    store = ContextStore(FakeDesktop(), {"example.EXE"})
    with pytest.raises(ContextDenied): store.desktop_snapshot()
    with pytest.raises(ContextDenied): store.start()
    store.start(user_authorized=True)
    with pytest.raises(ContextDenied): store.desktop_snapshot()
    store.stop()


def test_explicit_text_deletion_stop_and_limits():
    store = ContextStore(FakeDesktop())
    store.start(user_authorized=True)
    assert store.desktop_snapshot()["foreground"].process_id == 42
    item_id = store.attach_text("synthetic", source="user_clipboard")
    assert store.get(item_id) == {"text": "synthetic", "source": "user_clipboard"}
    assert store.delete(item_id)
    assert store.get(item_id) is None
    with pytest.raises(ValueError): store.attach_text("x", source="screen")
    with pytest.raises(ValueError): store.attach_text("x" * (MAX_TEXT_CHARS + 1), source="user_text")
    for _ in range(MAX_ITEMS): store.attach_text("x", source="user_text")
    with pytest.raises(ValueError): store.attach_text("x", source="user_text")
    store.stop()
    with pytest.raises(ContextDenied): store.get(item_id)
    store.start(user_authorized=True)
    assert store.get(item_id) is None
