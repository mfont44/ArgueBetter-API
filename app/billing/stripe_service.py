from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

import stripe
from stripe import SignatureVerificationError

from app.config import settings

stripe.api_key = settings.stripe_secret_key

BillingInterval = Literal["month", "year"]


def price_id_for_interval(interval: BillingInterval) -> str:
    if interval == "month":
        return settings.stripe_price_premium_monthly
    return settings.stripe_price_premium_yearly


def map_price_to_interval(price_id: str) -> BillingInterval | None:
    if price_id == settings.stripe_price_premium_monthly:
        return "month"
    if price_id == settings.stripe_price_premium_yearly:
        return "year"
    return None


def get_or_create_customer(profile: dict[str, Any], user_id: str) -> str:
    existing = profile.get("stripe_customer_id")
    if existing:
        return existing

    customer = stripe.Customer.create(
        email=profile.get("email"),
        metadata={"supabase_user_id": user_id},
    )
    return customer.id


def create_checkout_session(
    customer_id: str,
    price_id: str,
    user_id: str,
) -> stripe.checkout.Session:
    base = settings.frontend_url.rstrip("/")
    return stripe.checkout.Session.create(
        mode="subscription",
        customer=customer_id,
        client_reference_id=user_id,
        line_items=[{"price": price_id, "quantity": 1}],
        metadata={"supabase_user_id": user_id},
        subscription_data={"metadata": {"supabase_user_id": user_id}},
        success_url=f"{base}/pricing?checkout=success",
        cancel_url=f"{base}/pricing?checkout=cancelled",
    )


def create_portal_session(customer_id: str) -> stripe.billing_portal.Session:
    base = settings.frontend_url.rstrip("/")
    return stripe.billing_portal.Session.create(
        customer=customer_id,
        return_url=f"{base}/profile",
    )


def retrieve_subscription(subscription_id: str) -> stripe.Subscription:
    return stripe.Subscription.retrieve(subscription_id)


def construct_webhook_event(payload: bytes, sig_header: str | None) -> stripe.Event:
    if not sig_header:
        raise SignatureVerificationError("Missing Stripe-Signature header", sig_header)
    return stripe.Webhook.construct_event(
        payload,
        sig_header,
        settings.stripe_webhook_secret,
    )


def subscription_interval(subscription: stripe.Subscription) -> BillingInterval | None:
    items = subscription.get("items", {}).get("data", [])
    if not items:
        return None
    price = items[0].get("price") or {}
    recurring = price.get("recurring") or {}
    interval = recurring.get("interval")
    if interval == "month":
        return "month"
    if interval == "year":
        return "year"
    price_id = price.get("id")
    if price_id:
        return map_price_to_interval(price_id)
    return None


def period_end_iso(subscription: stripe.Subscription) -> str | None:
    ts = subscription.get("current_period_end")
    if not ts:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
