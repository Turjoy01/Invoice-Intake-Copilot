from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings
from .verification.partners import Partner


@dataclass(frozen=True)
class RegistrationOutcome:
    ok: bool
    data: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    status_code: int = 200


class AccountingClient:
    def __init__(self, settings: Settings):
        self.base_url = settings.accounting_url.rstrip("/")
        self.headers = {"X-API-Key": settings.accounting_api_key}

    def _client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, headers=self.headers, timeout=10.0)

    def is_healthy(self) -> bool:
        try:
            with self._client() as client:
                r = client.get("/health")
                return r.status_code == 200 and r.json().get("success") is True
        except httpx.HTTPError:
            return False

    def partners(self) -> list[Partner]:
        with self._client() as client:
            r = client.get("/partners")
            r.raise_for_status()
            return [Partner.from_api(item) for item in r.json()["data"]["partners"]]

    def tax_codes(self) -> list[dict[str, Any]]:
        with self._client() as client:
            r = client.get("/tax-codes")
            r.raise_for_status()
            return r.json()["data"]["tax_codes"]

    def ledger(self) -> list[dict[str, Any]]:
        with self._client() as client:
            r = client.get("/invoices")
            r.raise_for_status()
            return r.json()["data"]["invoices"]

    def register(self, payload: dict[str, Any]) -> RegistrationOutcome:
        with self._client() as client:
            r = client.post("/invoices", json=payload)
            body = r.json()
            if r.status_code == 201 and body.get("success"):
                return RegistrationOutcome(ok=True, data=body["data"], status_code=201)
            return RegistrationOutcome(ok=False, error=body.get("error"), status_code=r.status_code)

    def reset(self) -> int:
        with self._client() as client:
            r = client.delete("/invoices")
            r.raise_for_status()
            return r.json()["data"]["removed"]
