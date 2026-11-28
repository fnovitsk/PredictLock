import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.deadlock-api.com"
DEFAULT_USER_AGENT = "predictlock-client/0.1"


@dataclass(frozen=True)
class ApiSettings:
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    user_agent: str = DEFAULT_USER_AGENT
    timeout_s: float = 600.0

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> "ApiSettings":
        return cls(
            base_url=environ.get("DEADLOCK_API_BASE_URL") or DEFAULT_BASE_URL,
            api_key=environ.get("DEADLOCK_API_KEY") or None,
        )
