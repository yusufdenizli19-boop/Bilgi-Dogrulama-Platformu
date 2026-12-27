"""Model kullanılabilirlik kontrolü testleri."""

from types import SimpleNamespace

from src.model_checker import check_model_availability


def test_check_local_mode() -> None:
    ok, msg = check_model_availability("local", "local-ocr-web")
    assert ok is True
    assert "Yerel mod" in msg


def test_check_ollama_installed_and_missing_models(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.model_checker.requests.get",
        lambda url, timeout=12: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"models": [{"name": "qwen2.5vl:latest"}]},
        ),
    )

    ok1, msg1 = check_model_availability("ollama", "qwen2.5vl", base_url="http://localhost:11434/v1")
    assert ok1 is True
    assert "kurulu" in msg1

    ok2, msg2 = check_model_availability("ollama", "llama3.2-vision", base_url="http://localhost:11434/v1")
    assert ok2 is False
    assert "ollama pull llama3.2-vision" in msg2


def test_check_openai_compat_status_codes(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.model_checker.requests.post",
        lambda *a, **kw: SimpleNamespace(status_code=200, text="ok"),
    )
    ok, msg = check_model_availability("groq", "llama-3.3-70b-versatile", api_key="gsk_123")
    assert ok is True

    monkeypatch.setattr(
        "src.model_checker.requests.post",
        lambda *a, **kw: SimpleNamespace(status_code=429, text="quota"),
    )
    ok_429, msg_429 = check_model_availability("groq", "llama-3.3-70b-versatile", api_key="gsk_123")
    assert ok_429 is False
    assert "429" in msg_429
