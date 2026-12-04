"""
BrandForge AI — Unit Tests for BaseAgent Architecture.

Verifies:
- BaseAgent initialization and lazy client resolution.
- Asynchronous execution with mocked AsyncOpenAI client.
- Handling of valid JSON and markdown-fenced JSON responses.
- Handling of invalid JSON and schema mismatch errors.
- Provider exception shielding.
- Missing configuration / credentials handling for both NVIDIA NIM and OpenRouter.
- Proper endpoint mapping for NVIDIA NIM (https://integrate.api.nvidia.com/v1).
- Zero network calls to LLM providers during test execution.
"""

import json
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import BaseModel

from app.agents.base import (
    AgentConfigurationError,
    AgentOutputValidationError,
    AgentProviderError,
    BaseAgent,
)
from app.schemas.brand import MarketResearchOutput


class SimpleTestSchema(BaseModel):
    message: str
    score: int


def _make_mock_async_completion(content: str):
    """Create a mock completion response matching AsyncOpenAI chat completion."""
    mock_message = MagicMock()
    mock_message.content = content

    mock_choice = MagicMock()
    mock_choice.message = mock_message

    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    return mock_completion


@pytest.mark.asyncio
class TestBaseAgentExecution:
    async def test_successful_execution_with_valid_json(self):
        expected_data = {"message": "Brand strategy ready", "score": 9}
        mock_response = _make_mock_async_completion(json.dumps(expected_data))

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="You are a test agent.",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
            client=mock_client,
        )

        result = await agent.execute("Generate strategy")

        assert isinstance(result, SimpleTestSchema)
        assert result.message == "Brand strategy ready"
        assert result.score == 9
        mock_client.chat.completions.create.assert_awaited_once()

    async def test_successful_execution_with_markdown_fences(self):
        fenced_payload = (
            "```json\n"
            '{\n  "message": "Fenced JSON response",\n  "score": 10\n}\n'
            "```"
        )
        mock_response = _make_mock_async_completion(fenced_payload)

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="You are a test agent.",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
            client=mock_client,
        )

        result = await agent.execute("Analyze")
        assert result.message == "Fenced JSON response"
        assert result.score == 10

    async def test_invalid_json_raises_output_validation_error(self):
        mock_response = _make_mock_async_completion("This is plain text, not JSON.")

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
            client=mock_client,
        )

        with pytest.raises(AgentOutputValidationError) as exc_info:
            await agent.execute("Prompt")
        assert "non-JSON output" in str(exc_info.value)

    async def test_schema_mismatch_raises_output_validation_error(self):
        # Missing required 'score' field
        mock_response = _make_mock_async_completion(json.dumps({"message": "Hello"}))

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
            client=mock_client,
        )

        with pytest.raises(AgentOutputValidationError) as exc_info:
            await agent.execute("Prompt")
        assert "did not conform to schema" in str(exc_info.value)

    async def test_provider_error_raises_agent_provider_error(self):
        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            side_effect=RuntimeError("Simulated upstream timeout")
        )

        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
            client=mock_client,
        )

        with pytest.raises(AgentProviderError) as exc_info:
            await agent.execute("Prompt")
        assert "encountered an error from the AI provider" in str(exc_info.value)
        # Ensure simulated error detail doesn't leak in the public error string
        assert "Simulated upstream timeout" not in str(exc_info.value)


class TestBaseAgentConfiguration:
    def test_missing_api_key_raises_configuration_error(self):
        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
        )

        env_without_keys = {
            k: v for k, v in os.environ.items()
            if k not in ("NVIDIA_API_KEY", "OPENROUTER_API_KEY")
        }
        with patch.dict(os.environ, env_without_keys, clear=True):
            with pytest.raises(AgentConfigurationError) as exc_info:
                agent.get_client()
            assert "requires NVIDIA_API_KEY" in str(exc_info.value)

    def test_missing_model_raises_configuration_error(self):
        agent = BaseAgent(
            name="Test Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model=None,
        )

        env_without_models = {
            k: v for k, v in os.environ.items()
            if k not in ("NVIDIA_MODEL", "OPENROUTER_MODEL")
        }
        with patch.dict(os.environ, env_without_models, clear=True):
            with pytest.raises(AgentConfigurationError) as exc_info:
                agent.get_model()
            assert "requires a model identifier" in str(exc_info.value)

    def test_nvidia_nim_client_configuration(self):
        """Verify client initializes with NVIDIA NIM endpoint when NVIDIA_API_KEY is set."""
        agent = BaseAgent(
            name="NVIDIA Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model="nvidia/nemotron-4-340b-instruct",
        )

        with patch.dict(
            os.environ,
            {
                "NVIDIA_API_KEY": "nvapi-testkey-12345",
                "NVIDIA_BASE_URL": "https://integrate.api.nvidia.com/v1",
            },
            clear=True,
        ):
            client = agent.get_client()
            assert str(client.base_url).startswith("https://integrate.api.nvidia.com/v1")
            assert client.api_key == "nvapi-testkey-12345"

    def test_nvidia_model_resolution(self):
        """Verify get_model resolves NVIDIA_MODEL from environment."""
        agent = BaseAgent(
            name="NVIDIA Specialist",
            system_prompt="Test",
            output_schema=SimpleTestSchema,
            model=None,
        )

        with patch.dict(
            os.environ,
            {"NVIDIA_MODEL": "nvidia/nemotron-4-340b-instruct"},
            clear=True,
        ):
            assert agent.get_model() == "nvidia/nemotron-4-340b-instruct"

    def test_no_network_call_on_init(self):
        """Instantiating BaseAgent must never attempt network access or client connections."""
        agent = BaseAgent(
            name="Cold Start Agent",
            system_prompt="Lazy init",
            output_schema=MarketResearchOutput,
        )
        assert agent.name == "Cold Start Agent"
        assert agent._client is None
