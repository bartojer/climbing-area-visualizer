"""Small resilient OpenBeta GraphQL client used by build-time tools."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


DEFAULT_ENDPOINT = "https://api.openbeta.io/graphql"


@dataclass(frozen=True)
class GraphQLClient:
    endpoint: str = DEFAULT_ENDPOINT
    timeout_seconds: int = 120
    retries: int = 3

    def request(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        body = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "openbeta-offline-map-builder/1",
            },
            method="POST",
        )

        for attempt in range(self.retries):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if payload.get("errors"):
                    messages = "; ".join(
                        error.get("message", str(error)) for error in payload["errors"]
                    )
                    raise RuntimeError(f"OpenBeta GraphQL error: {messages}")
                return payload.get("data", {})
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries - 1:
                    raise RuntimeError(f"OpenBeta GraphQL request failed: {exc}") from exc
                time.sleep(2**attempt)
        raise AssertionError("unreachable")
