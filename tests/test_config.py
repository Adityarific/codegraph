import pytest

from src.config import MissingSettingError, load_settings


def test_loads_required_settings(fake_env):
    settings = load_settings(fake_env)
    assert settings.neo4j_uri == "bolt://localhost:7687"
    assert settings.qdrant_url == "http://localhost:6333"


def test_missing_required_setting_raises(fake_env):
    del fake_env["NEO4J_PASSWORD"]
    with pytest.raises(MissingSettingError, match="NEO4J_PASSWORD"):
        load_settings(fake_env)


def test_empty_required_setting_raises(fake_env):
    fake_env["QDRANT_URL"] = "   "
    with pytest.raises(MissingSettingError, match="QDRANT_URL"):
        load_settings(fake_env)


def test_optional_settings_default_to_empty(fake_env):
    settings = load_settings(fake_env)
    assert settings.github_token == ""
    assert settings.target_repo == ""


def test_secrets_never_appear_in_repr(fake_env):
    fake_env["LLM_API_KEY"] = "sk-very-secret-key"
    fake_env["GITHUB_TOKEN"] = "ghp-very-secret-token"
    text = repr(load_settings(fake_env)) + str(load_settings(fake_env))
    assert "test-password-123" not in text
    assert "sk-very-secret-key" not in text
    assert "ghp-very-secret-token" not in text


def test_error_message_does_not_leak_other_secrets(fake_env):
    del fake_env["NEO4J_URI"]
    with pytest.raises(MissingSettingError) as error:
        load_settings(fake_env)
    assert "test-password-123" not in str(error.value)


def test_ollama_url_has_a_local_default(fake_env):
    assert load_settings(fake_env).ollama_url == "http://localhost:11434"
    fake_env["OLLAMA_URL"] = "http://ollama:11434"
    assert load_settings(fake_env).ollama_url == "http://ollama:11434"


def test_langsmith_settings(fake_env):
    settings = load_settings(fake_env)
    assert settings.langsmith_api_key == ""
    assert settings.langsmith_project == "codegraph"
    fake_env["LANGSMITH_API_KEY"] = "lsv2_pt_secret-key-123"
    fake_env["LANGSMITH_PROJECT"] = "other"
    settings = load_settings(fake_env)
    assert settings.langsmith_project == "other"
    assert "lsv2_pt_secret-key-123" not in repr(settings)


def test_llm_context_defaults_to_16k(fake_env):
    assert load_settings(fake_env).llm_context == 16384
    fake_env["LLM_CONTEXT"] = "8192"
    assert load_settings(fake_env).llm_context == 8192


def test_write_token_and_approval_secret_are_read_and_hidden(fake_env):
    fake_env["GITHUB_WRITE_TOKEN"] = "github_pat_write-secret"
    fake_env["APPROVAL_SECRET"] = "approval-secret-" + "x" * 32
    settings = load_settings(fake_env)
    assert settings.github_write_token == "github_pat_write-secret"
    assert settings.approval_secret.startswith("approval-secret-")
    assert "write-secret" not in repr(settings)
    assert "approval-secret-" not in repr(settings)
