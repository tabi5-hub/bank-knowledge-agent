from northwind_agent.config import Settings


def test_settings_read_environment(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "secret-value")

    settings = Settings(_env_file=None)

    assert settings.llm_model == "test-model"
    assert settings.llm_api_key.get_secret_value() == "secret-value"
    assert "secret-value" not in repr(settings)
