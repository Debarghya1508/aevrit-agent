"""Gmail batch retrieval retains successful items when a lookup fails."""
from backend.integrations.gmail import service


def test_gmail_batch_uses_service_endpoint_and_reports_partial(monkeypatch):
    from backend.main import gmail_messages

    transport = object()
    observed = {}

    class ListRequest:
        def execute(self):
            return {"messages": [{"id": "first"}, {"id": "second"}], "nextPageToken": "next"}

    class Messages:
        def list(self, **kwargs):
            return ListRequest()
        def get(self, **kwargs):
            return kwargs["id"]

    class Batch:
        def __init__(self):
            self.callbacks = []
        def add(self, request, callback):
            self.callbacks.append((request, callback))
        def execute(self, **kwargs):
            observed.update(kwargs)
            self.callbacks[0][1]("1", {"id": "first", "threadId": "thread"}, None)
            self.callbacks[1][1]("2", None, RuntimeError("synthetic failure"))

    class Api:
        _http = transport
        def users(self):
            return self
        def messages(self):
            return Messages()
        def new_batch_http_request(self):
            observed["discovered"] = True
            return Batch()

    monkeypatch.setattr(service, "_service", lambda: Api())
    result = gmail_messages()
    assert observed == {"discovered": True, "http": transport}
    assert result["partial"] is True
    assert result["failed_count"] == 1
    assert result["next_page_token"] == "next"
    assert result["messages"][0]["thread_id"] == "thread"
