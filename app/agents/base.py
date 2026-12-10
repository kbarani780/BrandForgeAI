"""
BrandForge AI — Base Agent Architecture.

Provides the foundational abstract and reusable BaseAgent class for all specialist
agents in the BrandForge AI multi-agent strategy pipeline.

Supports NVIDIA NIM (OpenAI-compatible) as primary provider, with OpenRouter compatibility.
"""

import json
import logging
import os
import re
import time
from typing import Any, Dict, Generic, Optional, Tuple, Type, TypeVar
import httpx
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_AGENT_TIMEOUT_SECONDS = 60.0

_SHARED_AGENT_CLIENTS: Dict[Tuple[str, str, float], Any] = {}


class AgentError(Exception):
    """Base exception for all agent-related failures."""
    pass


class AgentConfigurationError(AgentError):
    """Raised when required credentials or configuration are missing."""
    pass


class AgentProviderError(AgentError):
    """Raised when the underlying LLM provider fails."""
    pass


class AgentOutputValidationError(AgentError):
    """Raised when the model output cannot be validated into the expected schema."""
    pass


def _extract_json_payload(raw_text: str) -> str:
    """
    Extract a JSON payload string from LLM response text, stripping markdown fences if present.
    """
    text = raw_text.strip()
    if text.startswith("```"):
        pattern = r"^```(?:json)?\s*([\s\S]*?)\s*```$"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            text = match.group(1).strip()
    elif "```json" in text:
        pattern = r"```json\s*([\s\S]*?)\s*```"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            text = match.group(1).strip()
    return text


class BaseAgent(Generic[T]):
    """
    Foundational agent class for all BrandForge AI specialist agents.

    Features:
    - Lazy NVIDIA NIM / OpenRouter client resolution (never hits network on startup).
    - Asynchronous execution interface with automatic retry on schema mismatch.
    - Automatic JSON extraction, unwrapping, and Pydantic validation.
    - Safe error boundaries (secrets shielded from logs and exceptions).
    - Easily mocked in automated unit tests.
    """

    def __init__(
        self,
        name: str,
        system_prompt: str,
        output_schema: Type[T],
        model: Optional[str] = None,
        client: Optional[Any] = None,
    ) -> None:
        """
        Initialize the agent.

        :param name: Human-readable agent identifier (e.g. 'Market Research Agent').
        :param system_prompt: Core system prompt guiding the agent's behavior.
        :param output_schema: The expected Pydantic model for structured output validation.
        :param model: Specific LLM model identifier (falls back to NVIDIA_MODEL or OPENROUTER_MODEL).
        :param client: Optional pre-configured AsyncOpenAI client (primarily for testing).
        """
        self.name = name
        self.system_prompt = system_prompt
        self.output_schema = output_schema
        self.model = model
        self._client = client

    def get_client(self) -> Any:
        """
        Return a pooled AsyncOpenAI client configured for NVIDIA NIM (or OpenRouter)
        with configurable timeouts. Raises AgentConfigurationError if credentials are not set.
        """
        if self._client is not None:
            return self._client

        api_key = (
            os.getenv("NVIDIA_API_KEY", "").strip()
            or os.getenv("OPENROUTER_API_KEY", "").strip()
        )
        if not api_key:
            logger.warning("Agent [%s]: API key is missing (NVIDIA_API_KEY / OPENROUTER_API_KEY).", self.name)
            raise AgentConfigurationError(
                f"Agent '{self.name}' requires NVIDIA_API_KEY (or OPENROUTER_API_KEY) in the environment."
            )

        if os.getenv("NVIDIA_API_KEY", "").strip():
            base_url = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
        else:
            base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()

        raw_timeout = (
            os.getenv("AI_AGENT_TIMEOUT_SECONDS", "").strip()
            or os.getenv("AI_REQUEST_TIMEOUT_SECONDS", "").strip()
        )
        timeout_val = DEFAULT_AGENT_TIMEOUT_SECONDS
        if raw_timeout:
            try:
                timeout_val = max(5.0, float(raw_timeout))
            except ValueError:
                pass

        cache_key = (api_key, base_url, timeout_val)
        cached = _SHARED_AGENT_CLIENTS.get(cache_key)
        if cached is not None:
            return cached

        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=httpx.Timeout(timeout_val, connect=10.0),
            max_retries=1,
        )
        _SHARED_AGENT_CLIENTS[cache_key] = client
        return client

    def get_model(self) -> str:
        """
        Resolve the target model name from agent config, NVIDIA_MODEL, or OPENROUTER_MODEL.
        Raises AgentConfigurationError if not configured.
        """
        model = (
            self.model
            or os.getenv("NVIDIA_MODEL", "")
            or os.getenv("OPENROUTER_MODEL", "")
        ).strip()
        if not model:
            logger.warning("Agent [%s]: Model identifier is not configured.", self.name)
            raise AgentConfigurationError(
                f"Agent '{self.name}' requires a model identifier (set NVIDIA_MODEL or pass model)."
            )
        return model

    def build_system_message(self) -> str:
        """
        Construct the complete system message including compact JSON schema guidance.
        """
        schema_json = json.dumps(self.output_schema.model_json_schema(), separators=(",", ":"))
        required_fields = list(self.output_schema.model_fields.keys())
        guidance = (
            f"{self.system_prompt.strip()}\n\n"
            "CRITICAL INSTRUCTIONS FOR STRUCTURED OUTPUT:\n"
            "1. You must respond ONLY with a raw JSON object containing real, substantive strategy content.\n"
            f"2. Your JSON object must include all of these exact top-level keys: {required_fields}\n"
            "3. Do NOT output schema definition words like 'title', 'description', or 'type' as top-level keys.\n"
            f"4. The structure and types must conform to this schema:\n{schema_json}\n"
            "5. Do NOT include markdown commentary or explanations outside the JSON."
        )
        return guidance

    async def execute(self, prompt: str, **kwargs: Any) -> T:
        """
        Execute the agent asynchronously against the given prompt and validate the output.
        Automatically performs one self-correction retry if the model returns malformed JSON.
        """
        model = self.get_model()
        client = self.get_client()

        messages = [
            {"role": "system", "content": self.build_system_message()},
            {"role": "user", "content": prompt},
        ]

        logger.info("Agent [%s] sending async completion request (model: %s).", self.name, model)
        t_start = time.perf_counter()

        for attempt in range(2):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    **kwargs,
                )
            except AgentError:
                raise
            except Exception as exc:
                logger.error("Agent [%s] LLM provider call failed: %s", self.name, exc)
                raise AgentProviderError(
                    f"Agent '{self.name}' encountered an error from the AI provider."
                ) from exc

            try:
                raw_content = response.choices[0].message.content or ""
            except (AttributeError, IndexError) as exc:
                logger.error("Agent [%s] received empty/malformed response structure.", self.name)
                raise AgentProviderError(
                    f"Agent '{self.name}' received an invalid response structure from the AI provider."
                ) from exc

            try:
                validated = self.parse_and_validate(raw_content)
                elapsed_ms = (time.perf_counter() - t_start) * 1000.0
                logger.info("Agent [%s] completed in %.1fms (attempt %d).", self.name, elapsed_ms, attempt + 1)
                return validated
            except AgentOutputValidationError as err:
                if attempt == 0:
                    logger.warning(
                        "Agent [%s] output validation failed on attempt 1 (%s). Requesting self-correction...",
                        self.name,
                        err,
                    )
                    messages.append({"role": "assistant", "content": raw_content})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your response did not match the expected schema: {err}. "
                                f"Please regenerate ONLY a valid JSON object containing the required fields: "
                                f"{list(self.output_schema.model_fields.keys())}. "
                                "Do not include schema meta-properties. Output pure JSON."
                            ),
                        }
                    )
                else:
                    raise

    def parse_and_validate(self, raw_content: str) -> T:
        """
        Extract JSON from LLM text, handle wrappers/nesting, and validate against self.output_schema.
        """
        cleaned_json = _extract_json_payload(raw_content)

        try:
            data: Any = json.loads(cleaned_json)
        except json.JSONDecodeError as exc:
            logger.error("Agent [%s] failed to decode response as JSON: %s", self.name, exc)
            raise AgentOutputValidationError(
                f"Agent '{self.name}' produced non-JSON output."
            ) from exc

        # If model returned a list wrapping the object: [{"mission": ...}]
        if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict):
            data = data[0]

        # If model wrapped keys under a container key like 'properties', 'data', or schema name
        if isinstance(data, dict):
            schema_keys = set(self.output_schema.model_fields.keys())
            if not schema_keys.issubset(data.keys()):
                for candidate in [
                    "properties",
                    "data",
                    "result",
                    "output",
                    "response",
                    self.output_schema.__name__,
                    self.output_schema.__name__.lower(),
                ]:
                    if candidate in data and isinstance(data[candidate], dict):
                        if any(k in data[candidate] for k in schema_keys):
                            data = data[candidate]
                            break

        try:
            return self.output_schema.model_validate(data)
        except ValidationError as exc:
            logger.error("Agent [%s] output failed schema validation: %s", self.name, exc)
            raise AgentOutputValidationError(
                f"Agent '{self.name}' output did not conform to schema {self.output_schema.__name__}: {exc}"
            ) from exc
