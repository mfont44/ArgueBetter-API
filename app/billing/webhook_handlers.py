from __future__ import annotations

import logging
from typing import Any

import stripe

from app.billing import stripe_service
from app.billing_constants import PREMIUM_SESSIONS_PER_PERIOD
from app.db import get_profile, insert_payment, update_profile

logger = logging.getLogger(__name__)


def resolve_user_id(obj: dict[str, Any]) -> str | None:
    metadata = obj.get("metadata") or {}
    user_id = metadata.get("supabase_user_id")
    if user_id:
        return str(user_id)
    ref = obj.get("client_reference_id")
    if ref:
        return str(ref)
    return None


async def activate_premium(
    user_id: str,
    subscription: stripe.Subscription,
    customer_id: str | None,
    interval: str | None,
) -> None:
    fields: dict[str, Any] = {
        "plan": "premium",
        "credits": PREMIUM_SESSIONS_PER_PERIOD,
        "stripe_subscription_id": subscription.id,
        "subscription_status": subscription.status,
        "current_period_end": stripe_service.period_end_iso(subscription),
    }
    if customer_id:
        fields["stripe_customer_id"] = customer_id
    if interval:
        fields["billing_interval"] = interval
    elif sub_interval := stripe_service.subscription_interval(subscription):
        fields["billing_interval"] = sub_interval

    await update_profile(user_id, fields)
    logger.info(
        "Activated premium for user %s subscription %s credits=%s",
        user_id,
        subscription.id,
        PREMIUM_SESSIONS_PER_PERIOD,
    )


async def downgrade_to_free(user_id: str) -> None:
    await update_profile(
        user_id,
        {
            "plan": "free",
            "credits": 0,
            "subscription_status": "canceled",
            "stripe_subscription_id": None,
            "billing_interval": None,
            "current_period_end": None,
        },
    )
    logger.info("Downgraded user %s to free with 0 credits", user_id)


async def sync_subscription_fields(
    user_id: str,
    subscription: stripe.Subscription,
) -> None:
    interval = stripe_service.subscription_interval(subscription)
    fields: dict[str, Any] = {
        "subscription_status": subscription.status,
        "current_period_end": stripe_service.period_end_iso(subscription),
        "stripe_subscription_id": subscription.id,
    }
    if interval:
        fields["billing_interval"] = interval
    if subscription.status == "active":
        fields["plan"] = "premium"
    await update_profile(user_id, fields)
    logger.info(
        "Synced subscription for user %s status=%s",
        user_id,
        subscription.status,
    )


async def record_payment(
    user_id: str,
    *,
    payment_type: str,
    amount: int | None = None,
    stripe_session_id: str | None = None,
    stripe_invoice_id: str | None = None,
) -> bool:
    row: dict[str, Any] = {
        "user_id": user_id,
        "type": payment_type,
    }
    if amount is not None:
        row["amount"] = amount
    if stripe_session_id:
        row["stripe_session_id"] = stripe_session_id
    if stripe_invoice_id:
        row["stripe_invoice_id"] = stripe_invoice_id

    _, already_exists = await insert_payment(row)
    if already_exists:
        logger.info(
            "Payment already recorded for user %s type=%s",
            user_id,
            payment_type,
        )
        return False
    return True


async def handle_checkout_session_completed(event: stripe.Event) -> None:
    session = event.data.object
    if session.get("mode") != "subscription":
        return
    payment_status = session.get("payment_status")
    if payment_status and payment_status != "paid":
        logger.info(
            "Skipping checkout.session.completed with payment_status=%s",
            payment_status,
        )
        return

    user_id = resolve_user_id(session)
    if not user_id:
        logger.warning("checkout.session.completed: could not resolve user_id")
        return

    subscription_id = session.get("subscription")
    if not subscription_id:
        logger.warning("checkout.session.completed: missing subscription id")
        return

    subscription = stripe_service.retrieve_subscription(str(subscription_id))
    customer_id = session.get("customer")
    interval = None
    if session.get("metadata", {}).get("interval"):
        interval = session["metadata"]["interval"]
    else:
        interval = stripe_service.subscription_interval(subscription)

    await activate_premium(
        user_id,
        subscription,
        str(customer_id) if customer_id else None,
        interval,
    )

    amount = session.get("amount_total")
    await record_payment(
        user_id,
        payment_type="subscription_checkout",
        amount=amount,
        stripe_session_id=session.get("id"),
    )


async def handle_invoice_paid(event: stripe.Event) -> None:
    invoice = event.data.object
    billing_reason = invoice.get("billing_reason")
    if billing_reason != "subscription_cycle":
        logger.info(
            "Skipping invoice.paid billing_reason=%s",
            billing_reason,
        )
        return

    user_id = resolve_user_id(invoice)
    if not user_id and invoice.get("subscription"):
        sub = stripe_service.retrieve_subscription(str(invoice["subscription"]))
        user_id = resolve_user_id(sub)
    if not user_id:
        logger.warning("invoice.paid: could not resolve user_id")
        return

    subscription_id = invoice.get("subscription")
    period_end = None
    interval = None
    if subscription_id:
        sub = stripe_service.retrieve_subscription(str(subscription_id))
        period_end = stripe_service.period_end_iso(sub)
        interval = stripe_service.subscription_interval(sub)

    fields: dict[str, Any] = {
        "plan": "premium",
        "credits": PREMIUM_SESSIONS_PER_PERIOD,
    }
    if period_end:
        fields["current_period_end"] = period_end
    if interval:
        fields["billing_interval"] = interval
    if subscription_id:
        fields["stripe_subscription_id"] = str(subscription_id)
        fields["subscription_status"] = "active"

    await update_profile(user_id, fields)
    logger.info(
        "Renewal for user %s credits reset to %s",
        user_id,
        PREMIUM_SESSIONS_PER_PERIOD,
    )

    inserted = await record_payment(
        user_id,
        payment_type="subscription_renewal",
        amount=invoice.get("amount_paid"),
        stripe_invoice_id=invoice.get("id"),
    )
    if not inserted:
        return


async def handle_subscription_updated(event: stripe.Event) -> None:
    subscription = event.data.object
    user_id = resolve_user_id(subscription)
    if not user_id:
        customer_id = subscription.get("customer")
        if customer_id:
            logger.warning(
                "subscription.updated: no user in metadata for customer %s",
                customer_id,
            )
        return

    await sync_subscription_fields(user_id, subscription)


async def handle_subscription_deleted(event: stripe.Event) -> None:
    subscription = event.data.object
    user_id = resolve_user_id(subscription)
    if not user_id:
        logger.warning("subscription.deleted: could not resolve user_id")
        return
    await downgrade_to_free(user_id)


async def dispatch_webhook_event(event: stripe.Event) -> None:
    event_type = event.type
    logger.info("Processing Stripe webhook event %s", event_type)

    if event_type == "checkout.session.completed":
        await handle_checkout_session_completed(event)
    elif event_type == "invoice.paid":
        await handle_invoice_paid(event)
    elif event_type == "customer.subscription.updated":
        await handle_subscription_updated(event)
    elif event_type == "customer.subscription.deleted":
        await handle_subscription_deleted(event)
    else:
        logger.info("Unhandled Stripe event type: %s", event_type)
