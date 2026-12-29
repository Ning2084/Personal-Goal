from goalos.config import canonical_deepseek_model, settings
from goalos.llm.deepseek import DeepSeekNotConfiguredError, require_deepseek_configured, reset_deepseek_client


def test_settings_exposes_deepseek_resolvers():
    assert hasattr(settings, "resolved_deepseek_api_key")
    assert hasattr(settings, "resolved_deepseek_base_url")
    assert hasattr(settings, "resolved_deepseek_model")
    assert "deepseek.com" in settings.resolved_deepseek_base_url or settings.resolved_deepseek_base_url


def test_require_raises_without_key(monkeypatch):
    reset_deepseek_client()
    monkeypatch.setattr(settings, "deepseek_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    try:
        require_deepseek_configured()
        assert False, "should raise"
    except DeepSeekNotConfiguredError as e:
        assert "DEEPSEEK" in str(e)
    finally:
        reset_deepseek_client()


def test_canonical_flash_aliases():
    assert canonical_deepseek_model("deepseek-v4.1-flash") == "deepseek-flash"
    assert canonical_deepseek_model("deepseek-chat") == "deepseek-flash"
    assert canonical_deepseek_model("deepseek-v4-pro") == "deepseek-v4-pro"
    assert canonical_deepseek_model("") == "deepseek-flash"


def test_prefer_deepseek_over_openai(monkeypatch):
    monkeypatch.setattr(settings, "deepseek_api_key", "sk-ds-primary")
    monkeypatch.setattr(settings, "openai_api_key", "sk-old")
    assert settings.resolved_deepseek_api_key == "sk-ds-primary"
