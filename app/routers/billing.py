import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from stripe import SignatureVerificationError

from app.auth import get_current_user_id
from app.billing import stripe_service, webhook_handlers
from app.db import get_profile, update_profile
from app.models import BillingStatusResponse, BillingUrlResponse, CheckoutRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])


@router.post("/checkout", response_model=BillingUrlResponse)
async def create_checkout(
    body: CheckoutRequest,
    user_id: str = Depends(get_current_user_id),
):
    profile = await get_profile(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "profile_not_found", "message": "User profile not found"},
        )

    price_id = stripe_service.price_id_for_interval(body.interval)
    customer_id = stripe_service.get_or_create_customer(profile, user_id)

    if not profile.get("stripe_customer_id"):
        await update_profile(user_id, {"stripe_customer_id": customer_id})

    session = stripe_service.create_checkout_session(
        customer_id,
        price_id,
        user_id,
    )
    if not session.url:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "checkout_failed",
                "message": "Stripe did not return a checkout URL",
            },
        )
    return BillingUrlResponse(url=session.url)


@router.get("/checkout", response_model=BillingUrlResponse)
async def create_checkout_get(
    interval: str = Query("month"),
    user_id: str = Depends(get_current_user_id),
):
    # Compatibility alias: if some frontend code calls this as GET, still work.
    if interval not in ("month", "year"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_interval", "message": "interval must be 'month' or 'year'"},
        )

    profile = await get_profile(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "profile_not_found", "message": "User profile not found"},
        )

    price_id = stripe_service.price_id_for_interval(interval)  # type: ignore[arg-type]
    customer_id = stripe_service.get_or_create_customer(profile, user_id)

    if not profile.get("stripe_customer_id"):
        await update_profile(user_id, {"stripe_customer_id": customer_id})

    session = stripe_service.create_checkout_session(customer_id, price_id, user_id)
    if not session.url:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "checkout_failed", "message": "Stripe did not return a checkout URL"},
        )
    return BillingUrlResponse(url=session.url)


@router.post("/portal", response_model=BillingUrlResponse)
async def create_portal(user_id: str = Depends(get_current_user_id)):
    profile = await get_profile(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "profile_not_found", "message": "User profile not found"},
        )

    customer_id = profile.get("stripe_customer_id")
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "no_stripe_customer",
                "message": "No Stripe customer found. Subscribe to Premium first.",
            },
        )

    portal = stripe_service.create_portal_session(customer_id)
    if not portal.url:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "portal_failed",
                "message": "Stripe did not return a portal URL",
            },
        )
    return BillingUrlResponse(url=portal.url)


@router.get("/status", response_model=BillingStatusResponse)
async def get_billing_status(user_id: str = Depends(get_current_user_id)):
    profile = await get_profile(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "profile_not_found", "message": "User profile not found"},
        )

    return BillingStatusResponse(
        plan=profile.get("plan"),
        credits=profile.get("credits"),
        subscription_status=profile.get("subscription_status"),
        billing_interval=profile.get("billing_interval"),
        current_period_end=profile.get("current_period_end"),
    )


@router.post("/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("Stripe-Signature")

    try:
        event = stripe_service.construct_webhook_event(payload, sig_header)
    except SignatureVerificationError as exc:
        logger.warning("Invalid Stripe webhook signature: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_signature", "message": "Invalid webhook signature"},
        ) from exc
    except ValueError as exc:
        logger.warning("Invalid Stripe webhook payload: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_payload", "message": "Invalid webhook payload"},
        ) from exc

    await webhook_handlers.dispatch_webhook_event(event)
    return {"received": True}
