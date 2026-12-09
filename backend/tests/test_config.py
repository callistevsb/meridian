from backend.config import Settings


def test_secrets_are_masked_in_repr(monkeypatch):
    monkeypatch.setenv("ALPACA_KEY_ID", "PKTESTKEY123")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "supersecretvalue")
    s = Settings(_env_file=None)

    text = repr(s) + str(s)
    assert "PKTESTKEY123" not in text
    assert "supersecretvalue" not in text
    assert s.alpaca_key_id.get_secret_value() == "PKTESTKEY123"


def test_missing_keys_are_none(monkeypatch):
    monkeypatch.delenv("ALPACA_KEY_ID", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    s = Settings(_env_file=None)
    assert s.alpaca_key_id is None
