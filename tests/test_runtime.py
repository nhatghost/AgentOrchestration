import pytest
from src.agent.runtime import (
    AgentRuntime,
    RuntimeState,
    ModelMode,
    UnsupportedModelModeError,
    resolve_model_mode,
    VALID_MODEL_MODES,
    DEFAULT_FALLBACK_MODE,
)


class TestModelModeValidation:
    def test_valid_chat_mode(self):
        assert resolve_model_mode("chat") == "chat"

    def test_valid_completion_mode(self):
        assert resolve_model_mode("completion") == "completion"

    def test_valid_embedding_mode(self):
        assert resolve_model_mode("embedding") == "embedding"

    def test_valid_rerank_mode(self):
        assert resolve_model_mode("rerank") == "rerank"

    def test_valid_tools_mode(self):
        assert resolve_model_mode("tools") == "tools"

    def test_all_valid_modes_are_in_set(self):
        for mode in ModelMode:
            assert mode.value in VALID_MODEL_MODES

    def test_unsupported_mode_falls_back_to_chat(self):
        result = resolve_model_mode("vision")
        assert result == DEFAULT_FALLBACK_MODE
        assert result == "chat"

    def test_empty_mode_falls_back_to_chat(self):
        result = resolve_model_mode("")
        assert result == DEFAULT_FALLBACK_MODE

    def test_case_sensitive_modes(self):
        result = resolve_model_mode("CHAT")
        assert result == DEFAULT_FALLBACK_MODE

    def test_random_string_falls_back(self):
        result = resolve_model_mode("unknown_mode_123")
        assert result == DEFAULT_FALLBACK_MODE

    def test_whitespace_mode_falls_back(self):
        result = resolve_model_mode("   ")
        assert result == DEFAULT_FALLBACK_MODE


class TestModelModeEnum:
    def test_model_mode_values(self):
        assert ModelMode.CHAT.value == "chat"
        assert ModelMode.COMPLETION.value == "completion"
        assert ModelMode.EMBEDDING.value == "embedding"
        assert ModelMode.RERANK.value == "rerank"
        assert ModelMode.TOOLS.value == "tools"

    def test_model_mode_count(self):
        assert len(ModelMode) == 5

    def test_default_fallback_is_chat(self):
        assert DEFAULT_FALLBACK_MODE == "chat"
        assert DEFAULT_FALLBACK_MODE == ModelMode.CHAT.value


class TestModuleConstants:
    def test_valid_model_modes_contains_all_modes(self):
        expected = {"chat", "completion", "embedding", "rerank", "tools"}
        assert VALID_MODEL_MODES == expected

    def test_valid_model_modes_contains_only_valid(self):
        assert "chat" in VALID_MODEL_MODES
        assert "vision" not in VALID_MODEL_MODES
        assert "unknown" not in VALID_MODEL_MODES

    def test_exception_inherits_from_exception(self):
        assert issubclass(UnsupportedModelModeError, Exception)
