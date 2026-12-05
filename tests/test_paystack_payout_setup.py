import json

import httpx
import pytest

from app.domain.payments.paystack import PaystackProvider


@pytest.mark.asyncio
async def test_paystack_balance_returns_minor_units():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/balance"
        assert request.headers["Authorization"] == "Bearer sk_test_example"
        return httpx.Response(200, json={
            "status": True,
            "data": [{"currency": "NGN", "balance": 123456}],
        })

    provider = PaystackProvider(
        "sk_test_example", transport=httpx.MockTransport(handler)
    )
    assert await provider.get_balances() == [
        {"currency": "NGN", "balance_minor": 123456}
    ]


@pytest.mark.asyncio
async def test_paystack_resolves_account_before_creating_recipient():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/bank":
            return httpx.Response(200, json={
                "status": True,
                "data": [{"name": "Zenith Bank", "code": "057"}],
            })
        if request.url.path == "/bank/resolve":
            assert request.url.params["account_number"] == "1000000001"
            assert request.url.params["bank_code"] == "057"
            return httpx.Response(200, json={
                "status": True,
                "data": {"account_name": "TEST ACCOUNT HOLDER"},
            })
        if request.url.path == "/transferrecipient":
            body = json.loads(request.content)
            assert body["name"] == "TEST ACCOUNT HOLDER"
            return httpx.Response(200, json={
                "status": True,
                "data": {
                    "recipient_code": "RCP_test123",
                    "details": {
                        "account_name": "TEST ACCOUNT HOLDER",
                        "bank_name": "Zenith Bank",
                        "account_number": "1000000001",
                    },
                },
            })
        raise AssertionError(request.url.path)

    provider = PaystackProvider(
        "sk_test_example", transport=httpx.MockTransport(handler)
    )
    recipient = await provider.create_transfer_recipient(
        name="TEST ACCOUNT HOLDER",
        account_number="1000000001",
        bank_name="Zenith Bank",
    )
    assert recipient["recipient_code"] == "RCP_test123"
    assert calls == ["/bank", "/bank/resolve", "/transferrecipient"]


@pytest.mark.asyncio
async def test_paystack_rejects_bank_account_name_mismatch():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/bank":
            return httpx.Response(200, json={
                "status": True,
                "data": [{"name": "Zenith Bank", "code": "057"}],
            })
        if request.url.path == "/bank/resolve":
            return httpx.Response(200, json={
                "status": True,
                "data": {"account_name": "VERIFIED HOLDER"},
            })
        raise AssertionError("Recipient must not be created for a name mismatch.")

    provider = PaystackProvider(
        "sk_test_example", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ValueError, match="does not match"):
        await provider.create_transfer_recipient(
            name="SOMEONE ELSE",
            account_number="1000000001",
            bank_name="Zenith Bank",
        )



@pytest.mark.asyncio
async def test_paystack_transfer_uses_minor_units_and_validates_response():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/transfer"
        body = json.loads(request.content)
        assert body["amount"] == 125000
        assert body["recipient"] == "RCP_test123"
        assert body["reference"] == "tutova-payout-test-001"
        assert body["currency"] == "NGN"
        return httpx.Response(200, json={
            "status": True,
            "data": {
                "reference": "tutova-payout-test-001",
                "amount": 125000,
                "currency": "NGN",
                "status": "otp",
                "transfer_code": "TRF_test123",
            },
        })

    provider = PaystackProvider(
        "sk_test_example", transport=httpx.MockTransport(handler)
    )
    payout = await provider.initiate_payout(
        reference="tutova-payout-test-001",
        amount_minor=125000,
        currency="NGN",
        destination_token="RCP_test123",
    )
    assert payout.amount_minor == 125000
    assert payout.currency == "NGN"
    assert payout.status == "OTP"
    assert payout.transfer_code == "TRF_test123"


@pytest.mark.asyncio
async def test_paystack_transfer_rejects_mismatched_amount():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "status": True,
            "data": {
                "reference": "tutova-payout-test-002",
                "amount": 100000,
                "currency": "NGN",
                "status": "otp",
                "transfer_code": "TRF_test123",
            },
        })

    provider = PaystackProvider(
        "sk_test_example", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(Exception, match="did not match"):
        await provider.initiate_payout(
            reference="tutova-payout-test-002",
            amount_minor=125000,
            currency="NGN",
            destination_token="RCP_test123",
        )
