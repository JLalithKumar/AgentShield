class AgentRuntimeError(Exception):
    """Base runtime error."""


class UnsupportedAgentVersion(AgentRuntimeError):
    """Requested version is not supported."""


class ProviderUnavailableError(AgentRuntimeError):
    """Configured LLM provider is unreachable, misconfigured, or offline."""


class ProviderRateLimitError(AgentRuntimeError):
    """LLM provider rate limit exceeded after bounded retries."""


class ProviderToolCallError(AgentRuntimeError):
    """LLM emitted malformed, unauthorized, or unparseable tool calls."""


class OllamaConnectionError(ProviderUnavailableError):
    """Ollama server cannot be reached."""


class OllamaModelError(AgentRuntimeError):
    """Ollama reports a model/API error."""


class OllamaResponseError(AgentRuntimeError):
    """Ollama returned an invalid response."""
