import base64
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.services import daraja


def test_env_file_path_is_relative_to_backend_not_working_directory() -> None:
    assert Settings.model_config["env_file"] == Path(__file__).resolve().parents[1] / ".env"


def _sandbox_settings(
    monkeypatch: pytest.MonkeyPatch,
    **overrides: str | int,
) -> Settings:
    values = {
        "MPESA_BASE_URL": "https://sandbox.safaricom.co.ke",
        "MPESA_CONSUMER_KEY": "consumer-key",
        "MPESA_CONSUMER_SECRET": "consumer-secret",
        "MPESA_SHORTCODE": "174379",
        "MPESA_PASSKEY": "sandbox-passkey",
        "MPESA_CALLBACK_URL": "https://example.test/api/experts/payments/daraja/callback/",
        "MPESA_TRANSACTION_TYPE": "CustomerPayBillOnline",
        "EXPERT_VERIFICATION_FEE_KES": 10,
    }
    values.update(overrides)
    for key, value in values.items():
        monkeypatch.setenv(key, str(value))
    return Settings(_env_file=None)


def test_mpesa_environment_names_configure_daraja(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(daraja, "settings", _sandbox_settings(monkeypatch))

    assert daraja.is_daraja_configured()
    assert daraja.settings.daraja_consumer_key == SecretStr("consumer-key")
    assert daraja.settings.daraja_callback_url.endswith("/callback/")


def test_rejects_non_safaricom_api_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        daraja,
        "settings",
        _sandbox_settings(monkeypatch, MPESA_BASE_URL="https://example.test"),
    )

    assert not daraja.is_daraja_configured()


@pytest.mark.anyio
async def test_stk_push_uses_sandbox_credentials_and_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(daraja, "settings", _sandbox_settings(monkeypatch))
    calls = []

    class FakeResponse:
        def __init__(self, data: dict[str, str]) -> None:
            self.data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return self.data

    class FakeClient:
        def __init__(self, *, timeout: int) -> None:
            assert timeout == 20

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, *, params, auth):
            calls.append(("get", url, params, auth))
            return FakeResponse({"access_token": "sandbox-token"})

        async def post(self, url, *, headers, json):
            calls.append(("post", url, headers, json))
            return FakeResponse(
                {
                    "ResponseCode": "0",
                    "CheckoutRequestID": "ws_CO_test",
                    "MerchantRequestID": "merchant_test",
                    "CustomerMessage": "Approve the request.",
                }
            )

    monkeypatch.setattr(daraja.httpx, "AsyncClient", FakeClient)
    result = await daraja.initiate_stk_push("0712345678", 10, 7)

    assert result == {
        "checkout_request_id": "ws_CO_test",
        "merchant_request_id": "merchant_test",
        "customer_message": "Approve the request.",
    }
    assert calls[0] == (
        "get",
        "https://sandbox.safaricom.co.ke/oauth/v1/generate",
        {"grant_type": "client_credentials"},
        ("consumer-key", "consumer-secret"),
    )
    _, url, headers, payload = calls[1]
    timestamp = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")
    expected_password = base64.b64encode(
        f"174379sandbox-passkey{timestamp}".encode()
    ).decode()
    assert url == "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest"
    assert headers == {"Authorization": "Bearer sandbox-token"}
    assert payload["BusinessShortCode"] == "174379"
    assert payload["Password"] == expected_password
    assert payload["Timestamp"] == timestamp
    assert payload["TransactionType"] == "CustomerPayBillOnline"
    assert payload["Amount"] == 10
    assert payload["PartyA"] == "254712345678"
    assert payload["CallBackURL"].startswith("https://")
    assert re.fullmatch(r"IN47", payload["AccountReference"])
