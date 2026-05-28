from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.billing import webhook_handlers
from app.billing_constants import PREMIUM_SESSIONS_PER_PERIOD


def _subscription(
    sub_id: str = "sub_123",
    status: str = "active",
    user_id: str = "user-123",
    interval: str = "month",
):
    return {
        "id": sub_id,
        "status": status,
        "customer": "cus_123",
        "current_period_end": 1_700_000_000,
        "metadata": {"supabase_user_id": user_id},
        "items": {
            "data": [
                {
                    "price": {
                        "id": "price_monthly_test",
                        "recurring": {"interval": interval},
                    }
                }
            ]
        },
    }


def _event(event_type: str, obj: dict):
    event = MagicMock()
    event.type = event_type
    event.data.object = obj
    return event


@pytest.mark.asyncio
@patch("app.billing.webhook_handlers.record_payment", new_callable=AsyncMock)
@patch("app.billing.webhook_handlers.activate_premium", new_callable=AsyncMock)
@patch("app.billing.webhook_handlers.stripe_service.retrieve_subscription")
async def test_checkout_session_completed_activates_premium(
    mock_retrieve_sub,
    mock_activate,
    mock_record,
):
    mock_retrieve_sub.return_value = _subscription()
    session = {
        "mode": "subscription",
        "payment_status": "paid",
        "subscription": "sub_123",
        "customer": "cus_123",
        "client_reference_id": "user-123",
        "id": "cs_123",
        "amount_total": 1299,
        "metadata": {"supabase_user_id": "user-123"},
    }

    await webhook_handlers.handle_checkout_session_completed(
        _event("checkout.session.completed", session)
    )

    mock_activate.assert_awaited_once()
    mock_record.assert_awaited_once()


@pytest.mark.asyncio
@patch("app.billing.webhook_handlers.record_payment", new_callable=AsyncMock, return_value=True)
@patch("app.billing.webhook_handlers.update_profile", new_callable=AsyncMock)
async def test_invoice_paid_renewal_resets_credits(mock_update, mock_record):
    invoice = {
        "billing_reason": "subscription_cycle",
        "subscription": "sub_123",
        "id": "in_123",
        "amount_paid": 1299,
        "metadata": {"supabase_user_id": "user-123"},
    }

    with patch(
        "app.billing.webhook_handlers.stripe_service.retrieve_subscription",
        return_value=_subscription(),
    ):
        await webhook_handlers.handle_invoice_paid(_event("invoice.paid", invoice))

    mock_update.assert_awaited_once()
    fields = mock_update.await_args.args[1]
    assert fields["credits"] == PREMIUM_SESSIONS_PER_PERIOD
    assert fields["plan"] == "premium"


@pytest.mark.asyncio
@patch("app.billing.webhook_handlers.update_profile", new_callable=AsyncMock)
async def test_invoice_paid_subscription_create_skipped(mock_update):
    invoice = {
        "billing_reason": "subscription_create",
        "subscription": "sub_123",
        "id": "in_123",
        "metadata": {"supabase_user_id": "user-123"},
    }

    await webhook_handlers.handle_invoice_paid(_event("invoice.paid", invoice))

    mock_update.assert_not_awaited()


@pytest.mark.asyncio
@patch("app.billing.webhook_handlers.downgrade_to_free", new_callable=AsyncMock)
async def test_subscription_deleted_downgrades(mock_downgrade):
    sub = _subscription(status="canceled")

    await webhook_handlers.handle_subscription_deleted(
        _event("customer.subscription.deleted", sub)
    )

    mock_downgrade.assert_awaited_once_with("user-123")


def test_resolve_user_id_from_metadata():
    assert webhook_handlers.resolve_user_id(
        {"metadata": {"supabase_user_id": "abc"}}
    ) == "abc"


def test_resolve_user_id_from_client_reference():
    assert webhook_handlers.resolve_user_id({"client_reference_id": "abc"}) == "abc"
