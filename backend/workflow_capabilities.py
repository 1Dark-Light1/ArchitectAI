from dataclasses import dataclass
from time import monotonic
from typing import Any
from urllib.parse import urlsplit, urlunsplit


MODEL_CONTEXT_KEYS = (
    "context_window",
    "max_context_tokens",
    "model_max_length",
    "model_context_length",
)
SERVER_CONTEXT_KEYS = (
    "context_length",
    "max_model_len",
)
INPUT_LIMIT_KEYS = (
    "max_input_tokens",
    "input_token_limit",
    "context_input_limit",
)
OUTPUT_LIMIT_KEYS = (
    "max_output_tokens",
    "output_token_limit",
)

# Official OpenAI model limits. Metadata discovery may not expose these fields,
# so documented limits are used as a safe fallback for known model IDs.
KNOWN_MODEL_LIMITS: dict[str, dict[str, int]] = {
    "gpt-6-luna": {
        "model_context_limit": 1_050_000,
        "provider_output_limit": 128_000,
    },
}


@dataclass(frozen=True)
class ModelCapabilities:
    provider: str
    model_identifier: str
    model_context_limit: int | None = None
    server_context_limit: int | None = None
    provider_input_limit: int | None = None
    provider_output_limit: int | None = None


class CapabilityCache:
    def __init__(self, ttl_seconds: float = 300.0) -> None:
        self._cache: dict[tuple[str, str], ModelCapabilities] = {}
        self._cached_at: dict[tuple[str, str], float] = {}
        self.ttl_seconds = max(0.0, ttl_seconds)

    def get(
        self,
        provider_identity: str,
        model_identifier: str,
    ) -> ModelCapabilities | None:
        key = (provider_identity, model_identifier)
        capabilities = self._cache.get(key)
        cached_at = self._cached_at.get(key)
        if capabilities is None or cached_at is None:
            return None
        if self.ttl_seconds == 0 or monotonic() - cached_at >= self.ttl_seconds:
            self._cache.pop(key, None)
            self._cached_at.pop(key, None)
            return None
        return capabilities

    def set(self, capabilities: ModelCapabilities) -> None:
        key = (capabilities.provider, capabilities.model_identifier)
        self._cache[key] = capabilities
        self._cached_at[key] = monotonic()

    def clear(self) -> None:
        self._cache.clear()
        self._cached_at.clear()


CAPABILITY_CACHE = CapabilityCache()


def _positive_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    for attr in ("model_dump", "dict", "to_dict"):
        method = getattr(value, attr, None)
        if callable(method):
            try:
                dumped = method()
                if isinstance(dumped, dict):
                    return dumped
            except (TypeError, ValueError):
                pass
    try:
        return vars(value)
    except TypeError:
        return {}


def _find_limit(mapping: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        found = _positive_int(mapping.get(key))
        if found is not None:
            return found
    for key, value in mapping.items():
        if isinstance(value, dict):
            found = _find_limit(value, keys)
            if found is not None:
                return found
    return None


def provider_identity(client: Any) -> str:
    base_url = getattr(client, "base_url", None)
    if base_url is not None:
        raw = str(base_url).strip()
        try:
            parsed = urlsplit(raw)
            if parsed.scheme and parsed.netloc:
                path = parsed.path.rstrip("/")
                normalized = urlunsplit(
                    (
                        parsed.scheme.lower(),
                        parsed.netloc.lower(),
                        path,
                        parsed.query,
                        "",
                    )
                )
                return normalized
        except ValueError:
            pass
        return raw.rstrip("/")
    return client.__class__.__module__ + "." + client.__class__.__name__


def discover_model_capabilities(
    client: Any,
    model_identifier: str,
    *,
    timeout_seconds: float = 2.0,
    cache_ttl_seconds: float = 300.0,
) -> ModelCapabilities:
    if cache_ttl_seconds < 0:
        raise ValueError("Capability cache TTL must be non-negative.")
    CAPABILITY_CACHE.ttl_seconds = cache_ttl_seconds
    provider = provider_identity(client)
    cached = CAPABILITY_CACHE.get(provider, model_identifier)
    if cached is not None:
        return cached

    model_metadata: dict[str, Any] = {}
    models = getattr(client, "models", None)
    list_models = getattr(models, "list", None)
    if callable(list_models):
        try:
            response = list_models(timeout=timeout_seconds)
            data = getattr(response, "data", None)
            if data is None and isinstance(response, dict):
                data = response.get("data")
            for item in data or []:
                item_mapping = _mapping(item)
                item_id = item_mapping.get("id") or getattr(item, "id", None)
                if item_id == model_identifier:
                    model_metadata = item_mapping
                    break
        except Exception:
            model_metadata = {}

    known_limits = KNOWN_MODEL_LIMITS.get(model_identifier, {})
    model_context = _find_limit(model_metadata, MODEL_CONTEXT_KEYS)
    server_context = _find_limit(model_metadata, SERVER_CONTEXT_KEYS)
    provider_input = _find_limit(model_metadata, INPUT_LIMIT_KEYS)
    provider_output = _find_limit(model_metadata, OUTPUT_LIMIT_KEYS)

    # Never exceed the documented limit when discovery returns a conflicting value.
    known_context = known_limits.get("model_context_limit")
    known_output = known_limits.get("provider_output_limit")
    if known_context is not None:
        model_context = min(model_context, known_context) if model_context else known_context
    if known_output is not None:
        provider_output = min(provider_output, known_output) if provider_output else known_output

    capabilities = ModelCapabilities(
        provider=provider,
        model_identifier=model_identifier,
        model_context_limit=model_context,
        server_context_limit=server_context,
        provider_input_limit=provider_input,
        provider_output_limit=provider_output,
    )
    CAPABILITY_CACHE.set(capabilities)
    return capabilities
