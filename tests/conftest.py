import pytest


@pytest.fixture(autouse=True)
def _no_ambient_api_key(monkeypatch):
    """No test depends on a real key in the environment; tests that need one set it themselves."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
