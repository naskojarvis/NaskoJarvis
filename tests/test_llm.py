import weakref

from nasko import llm


def test_ask_keeps_the_gemini_client_alive_during_the_call(monkeypatch):
    """Regression: a temporary Client got garbage-collected mid-call -> 'client has been closed' (google-genai 3.x)."""
    class Models:
        def __init__(self, owner):
            self._owner = weakref.ref(owner)          # like the real SDK: .models doesn't keep the Client alive

        def generate_content(self, **kw):
            if self._owner() is None:
                raise RuntimeError("Cannot send a request, as the client has been closed.")
            return type("R", (), {"text": " fine "})()

    class FakeClient:
        @property
        def models(self):
            return Models(self)

    monkeypatch.setattr(llm, "client", lambda: FakeClient())
    assert llm.ask("hello") == "fine"
