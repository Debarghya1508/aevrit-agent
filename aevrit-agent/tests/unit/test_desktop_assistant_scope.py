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


def test_picker_only_opens_user_selected_supported_items(tmp_path):
    note = tmp_path / 'note.txt'
    note.write_text('synthetic', encoding='utf-8')
    unsafe = tmp_path / 'program.exe'
    unsafe.write_bytes(b'synthetic')
    selected, opened = [str(note)], []
    assistant = DesktopAssistant(picker=lambda _: selected[0], file_opener=lambda path: opened.append(path) or True)
    assistant.start_assistance()
    assert assistant.assistance_action('select_file')['status'] == 'opened'
    assert opened == [note]
    assert assistant.assistance_action('select_file', str(note))['status'] == 'blocked'
    selected[0] = str(unsafe)
    assert assistant.assistance_action('select_file')['status'] == 'blocked'
    selected[0] = str(tmp_path)
    assert assistant.assistance_action('select_folder')['status'] == 'opened'
    selected[0] = None
    assert assistant.assistance_action('select_file')['status'] == 'cancelled'


def test_stopping_while_picker_is_open_prevents_open(tmp_path):
    entered, release = threading.Event(), threading.Event()
    note = tmp_path / 'note.txt'
    note.write_text('synthetic', encoding='utf-8')
    opened, result = [], []
    def pick(_):
        entered.set()
        assert release.wait(2)
        return str(note)
    assistant = DesktopAssistant(picker=pick, file_opener=lambda path: opened.append(path) or True)
    assistant.start_assistance()
    thread = threading.Thread(target=lambda: result.append(assistant.assistance_action('select_file')))
    thread.start()
    assert entered.wait(1)
    assistant.stop_assistance()
    release.set()
    thread.join(2)
    assert not thread.is_alive() and result[0]['status'] == 'blocked' and not opened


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
