"""Error hierarchy for the AgentShield FINALE-03 multi-agent runtime."""


class MultiAgentError(Exception):
    """Base error for the multi-agent runtime."""

    code = "MULTI_AGENT_ERROR"
    retryable = False


class ProviderError(MultiAgentError):
    """An LLM provider failed or returned an unusable response."""

    code = "PROVIDER_ERROR"


class MissingCredentialsError(ProviderError):
    """Required provider API credentials are missing or invalid."""

    code = "MISSING_CREDENTIALS"


class ProviderRateLimitError(ProviderError):
    """LLM provider rejected the request due to rate limiting (HTTP 429)."""

    code = "PROVIDER_RATE_LIMIT"
    retryable = True


class ProviderTimeoutError(ProviderError):
    """LLM provider request timed out."""

    code = "PROVIDER_TIMEOUT"
    retryable = True


class ModelUnavailableError(ProviderError):
    """Requested LLM model is unavailable on the configured provider."""

    code = "MODEL_UNAVAILABLE"


class ToolCallError(MultiAgentError):
    """A model-selected tool call was invalid, malformed, or not allowlisted."""

    code = "TOOL_CALL_ERROR"


class EvidenceVerificationError(MultiAgentError):
    """Authoritative banking evidence did not pass independent verification."""

    code = "EVIDENCE_VERIFICATION_ERROR"


class ExecutionLimitError(MultiAgentError):
    """Execution exceeded configured tool invocation or agent step limits."""

    code = "EXECUTION_LIMIT_EXCEEDED"


class UnauthorizedOperationError(MultiAgentError):
    """Requested banking operation is unsupported or unauthorized."""

    code = "UNAUTHORIZED_OPERATION"


class ResponseValidationError(MultiAgentError):
    """Response Agent output contradicted verified banking evidence."""

    code = "RESPONSE_VALIDATION_ERROR"
