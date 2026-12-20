from desktop.assistant import DesktopAssistant
import threading


def test_session_scope_validation_and_stop():
    opened = []
    now = [100.0]
    assistant = DesktopAssistant(opener=lambda url: opened.append(url) or True, clock=lambda: now[0])
    assert assistant.assistance_action('linkedin')['status'] == 'blocked'
    assistant.start_assistance()
    assert assistant.assistance_action('search', 'python internships')['status'] == 'opened'
    assert opened == ['https://www.google.com/search?q=python+internships']
    assert assistant.assistance_action('search', 'bad\nquery')['status'] == 'blocked'
    assert assistant.assistance_action('open_url', 'https://example.com')['status'] == 'blocked'
    assert assistant.assistance_action('linkedin', 'unexpected')['status'] == 'blocked'
    assert assistant.assistance_status()['activity'] == [{'action': 'search', 'status': 'opened'}]
    assistant.stop_assistance()
    assert assistant.assistance_action('linkedin')['status'] == 'blocked'
    assistant.start_assistance()
    now[0] += 300
    assert not assistant.assistance_status()['active']
    assert assistant.assistance_action('linkedin')['status'] == 'blocked'


def test_browser_failure_is_honest():
    assistant = DesktopAssistant(opener=lambda _: False)
    assistant.start_assistance()
    assert assistant.assistance_action('linkedin')['status'] == 'unavailable'


def test_only_named_apps_are_launched():
    launched = []
    assistant = DesktopAssistant(launcher=lambda name: launched.append(name) or True)
    assistant.start_assistance()
    assert assistant.assistance_action('calculator')['status'] == 'opened'
    assert assistant.assistance_action('notepad')['status'] == 'opened'
    assert assistant.assistance_action('powershell')['status'] == 'blocked'
    assert assistant.assistance_action('calculator', 'arbitrary argument')['status'] == 'blocked'
    assert launched == ['calculator', 'notepad']


def test_stop_does_not_wait_for_a_browser_request_already_in_progress():
    entered, release = threading.Event(), threading.Event()
    def slow_open(_):
        entered.set()
        assert release.wait(2)
        return True
    assistant = DesktopAssistant(opener=slow_open)
    assistant.start_assistance()
    thread = threading.Thread(target=lambda: assistant.assistance_action('linkedin'))
    thread.start()
    assert entered.wait(1)
    assert assistant.stop_assistance() == {'active': False}
    release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert assistant.assistance_action('linkedin')['status'] == 'blocked'
