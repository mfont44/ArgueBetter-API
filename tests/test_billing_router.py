from unittest.mock import AsyncMock, MagicMock, patch

from stripe import SignatureVerificationError


@patch("app.routers.billing.update_profile", new_callable=AsyncMock)
@patch("app.routers.billing.stripe_service.create_checkout_session")
@patch("app.routers.billing.stripe_service.get_or_create_customer", return_value="cus_new")
@patch("app.routers.billing.get_profile", new_callable=AsyncMock)
def test_checkout_monthly_returns_url(
    mock_get_profile,
    mock_create_customer,
    mock_checkout,
    mock_update_profile,
    client,
    auth_headers,
):
    mock_get_profile.return_value = {
        "id": "user-123",
        "email": "test@example.com",
        "stripe_customer_id": None,
    }
    mock_checkout.return_value = MagicMock(url="https://checkout.stripe.com/test")

    resp = client.post(
        "/billing/checkout",
        json={"interval": "month"},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    assert resp.json() == {"url": "https://checkout.stripe.com/test"}
    mock_create_customer.assert_called_once()
    mock_checkout.assert_called_once()
    mock_update_profile.assert_awaited_once()


@patch("app.routers.billing.stripe_service.create_checkout_session")
@patch("app.routers.billing.stripe_service.get_or_create_customer", return_value="cus_existing")
@patch("app.routers.billing.get_profile", new_callable=AsyncMock)
def test_checkout_yearly_returns_url(
    mock_get_profile,
    mock_create_customer,
    mock_checkout,
    client,
    auth_headers,
):
    mock_get_profile.return_value = {
        "id": "user-123",
        "email": "test@example.com",
        "stripe_customer_id": "cus_existing",
    }
    mock_checkout.return_value = MagicMock(url="https://checkout.stripe.com/yearly")

    resp = client.post(
        "/billing/checkout",
        json={"interval": "year"},
        headers=auth_headers,
    )

    assert resp.status_code == 200
    assert resp.json()["url"] == "https://checkout.stripe.com/yearly"


def test_checkout_requires_auth():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as unauth_client:
        resp = unauth_client.post("/billing/checkout", json={"interval": "month"})
    assert resp.status_code == 401


@patch("app.routers.billing.get_profile", new_callable=AsyncMock)
def test_portal_without_stripe_customer_returns_400(
    mock_get_profile,
    client,
    auth_headers,
):
    mock_get_profile.return_value = {
        "id": "user-123",
        "stripe_customer_id": None,
    }

    resp = client.post("/billing/portal", headers=auth_headers)

    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "no_stripe_customer"


@patch("app.routers.billing.stripe_service.create_portal_session")
@patch("app.routers.billing.get_profile", new_callable=AsyncMock)
def test_portal_with_customer_returns_url(
    mock_get_profile,
    mock_portal,
    client,
    auth_headers,
):
    mock_get_profile.return_value = {
        "id": "user-123",
        "stripe_customer_id": "cus_123",
    }
    mock_portal.return_value = MagicMock(url="https://billing.stripe.com/portal")

    resp = client.post("/billing/portal", headers=auth_headers)

    assert resp.status_code == 200
    assert resp.json() == {"url": "https://billing.stripe.com/portal"}


@patch(
    "app.routers.billing.stripe_service.construct_webhook_event",
    side_effect=SignatureVerificationError("bad sig", "sig"),
)
def test_webhook_invalid_signature_returns_400(mock_construct, client):
    resp = client.post(
        "/billing/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "bad"},
    )

    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "invalid_signature"
    mock_construct.assert_called_once()


@patch("app.routers.billing.webhook_handlers.dispatch_webhook_event", new_callable=AsyncMock)
@patch("app.routers.billing.stripe_service.construct_webhook_event")
def test_webhook_dispatches_event(mock_construct, mock_dispatch, client):
    event = MagicMock()
    event.type = "checkout.session.completed"
    mock_construct.return_value = event

    resp = client.post(
        "/billing/webhook",
        content=b'{"id":"evt_1"}',
        headers={"Stripe-Signature": "valid"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"received": True}
    mock_dispatch.assert_awaited_once_with(event)
