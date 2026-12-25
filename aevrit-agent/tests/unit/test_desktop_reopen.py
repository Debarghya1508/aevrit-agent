from types import SimpleNamespace

from desktop import aevrit_desktop


def test_second_launch_requests_window_restore(monkeypatch):
    calls = []
    monkeypatch.setattr(aevrit_desktop, "acquire_single_instance_mutex", lambda: None)
    monkeypatch.setattr(aevrit_desktop, "restore_existing_window", lambda: calls.append("restore"))
    assert aevrit_desktop.run_desktop_app() == 0
    assert calls == ["restore"]


def test_restore_existing_window_uses_target_window(monkeypatch):
    calls = []

    class FakeFunction:
        def __init__(self, func):
            self.func = func
        def __call__(self, *args):
            return self.func(*args)

    user32 = SimpleNamespace(
        FindWindowW=FakeFunction(lambda cls, title: 42 if title == "AEVRIT Studio — Personal Intelligence OS" else None),
        ShowWindow=FakeFunction(lambda hwnd, mode: calls.append(("show", hwnd, mode))),
        SetForegroundWindow=FakeFunction(lambda hwnd: calls.append(("foreground", hwnd))),
    )
    monkeypatch.setattr(aevrit_desktop.ctypes, "windll", SimpleNamespace(user32=user32))
    assert aevrit_desktop.restore_existing_window() is True
    assert calls == [("show", 42, 9), ("foreground", 42)]
