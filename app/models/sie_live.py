"""Live SIE implementation.

Thin wrapper over ``sie_sdk.SIEClient``. Its only jobs are normalisation,
bounded retries, and converting numpy arrays into plain lists so that everything
above this boundary deals in JSON-compatible data.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from typing import Any

from sie_sdk import SIEClient
from sie_sdk.client.errors import (
    ProvisioningError,
    RequestError,
    ServerError,
    SIEConnectionError,
)

from app.config.providers import LayerMode
from app.config.settings import Settings
from app.models.errors import ProviderUnavailable
from app.tools.redaction import redact_text

logger = logging.getLogger(__name__)

_RETRYABLE = (ServerError, ProvisioningError, SIEConnectionError)

# The fixture corpus records the short extractor name, so the default stays
# short. The live catalogue publishes the owner-qualified id only; resolving the
# alias here keeps fixtures stable and live mode working.
_MODEL_ALIASES = {
    "gliner2-large-v1": "fastino/gliner2-large-v1",
}


def resolve_model(model: str) -> str:
    """Map a logical model name to the id the live catalogue expects."""
    return _MODEL_ALIASES.get(model, model)


class LiveSIE:
    mode = LayerMode.LIVE

    def __init__(self, settings: Settings):
        if not settings.sie_api_key.strip():
            raise ProviderUnavailable("SIE_API_KEY is required for the live SIE provider")
        self._settings = settings
        self._client = SIEClient(
            base_url=settings.sie_base_url,
            api_key=settings.sie_api_key,
            timeout_s=settings.sie_timeout_s,
        )
        self._closed = False

    # -- internals --------------------------------------------------------
    def _call(self, fn, *args, **kwargs):
        attempts = 0
        last: Exception | None = None
        while attempts <= 2:
            try:
                return fn(*args, **kwargs)
            except _RETRYABLE as exc:  # transient: retry with backoff
                last = exc
                attempts += 1
                if attempts > 2:
                    break
                delay = 0.5 * (2 ** (attempts - 1))
                logger.warning("SIE transient error (%s), retrying in %.1fs", type(exc).__name__, delay)
                time.sleep(delay)
            except RequestError as exc:  # permanent: do not retry
                raise ProviderUnavailable(f"SIE rejected the request: {exc.code}") from exc
        raise ProviderUnavailable(f"SIE unavailable after retries: {last}") from last

    @staticmethod
    def _as_list(result: Any) -> list[dict[str, Any]]:
        if result is None:
            return []
        if isinstance(result, Mapping):
            entries: Sequence[Any] = [result]
        elif isinstance(result, list):
            entries = result
        else:
            raise ProviderUnavailable(f"unexpected SIE result type: {type(result)!r}")

        normalised: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise ProviderUnavailable(
                    f"unexpected SIE result item type: {type(entry)!r}"
                )
            normalised.append(dict(entry))
        return normalised

    # -- port -------------------------------------------------------------
    def extract(
        self,
        model: str,
        items: Sequence[dict[str, Any]],
        *,
        labels: list[str] | None = None,
        output_schema: dict[str, Any] | None = None,
        instruction: str | None = None,
    ) -> list[dict[str, Any]]:
        result = self._call(
            self._client.extract,
            resolve_model(model),
            list(items),
            labels=labels,
            output_schema=output_schema,
            instruction=instruction,
        )
        return self._as_list(result)

    def encode(self, model: str, items: Sequence[dict[str, Any]]) -> list[list[float]]:
        if not items:
            return []
        result = self._call(self._client.encode, resolve_model(model), list(items))
        vectors: list[list[float]] = []
        for item in self._as_list(result):
            dense = item.get("dense")
            if dense is None:
                raise ProviderUnavailable(f"model {model} returned no dense vector")
            vectors.append([float(x) for x in dense])
        return vectors

    def score(
        self,
        model: str,
        query: dict[str, Any],
        items: Sequence[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not items:
            return []
        result = self._call(self._client.score, resolve_model(model), query=query, items=list(items))
        if result is None:
            return []
        if isinstance(result, Mapping):
            payload = dict(result)
        elif isinstance(result, list):
            if not result:
                return []
            first = result[0]
            if not isinstance(first, Mapping):
                raise ProviderUnavailable(
                    f"unexpected SIE score result item type: {type(first)!r}"
                )
            payload = dict(first)
        else:
            raise ProviderUnavailable(f"unexpected SIE score result type: {type(result)!r}")

        scores = payload.get("scores")
        if scores is None:
            return []
        if not isinstance(scores, list):
            raise ProviderUnavailable(
                f"unexpected SIE scores container type: {type(scores)!r}"
            )
        normalised: list[dict[str, Any]] = []
        for entry in scores:
            if not isinstance(entry, Mapping):
                raise ProviderUnavailable(
                    f"unexpected SIE score entry type: {type(entry)!r}"
                )
            normalised.append(dict(entry))
        return normalised

    def redact(self, text: str) -> dict[str, Any]:
        """Deterministic local redaction.

        SIE's ``pii-redact`` model is not wired here on purpose: its request and
        response contract has not been verified against a live deployment, and
        guessing it would be worse than not calling it. The local pass is the
        guarantee; a model pass can be added once its contract is confirmed.
        """
        outcome = redact_text(text)
        payload = outcome.as_dict()
        payload["provider"] = "local-regex"
        return payload

    def health(self) -> dict[str, Any]:
        try:
            models = self._call(self._client.list_models)
            names = [m.get("name", "") for m in models] if isinstance(models, list) else []
            return {"ok": True, "mode": "live", "models": names}
        except Exception as exc:  # noqa: BLE001 - health must never raise
            return {"ok": False, "mode": "live", "detail": str(exc)}

    def close(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._closed = True
        try:
            self._client.close()
        except Exception:  # noqa: BLE001
            pass
