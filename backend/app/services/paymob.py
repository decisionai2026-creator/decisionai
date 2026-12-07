"""Paymob online payments (Egypt): card, mobile wallet and Fawry/Aman kiosk through Paymob's hosted checkout.

Flow (Paymob Intention API):
1. The server creates an *intention* for an invoice (amount in piastres, the invoice number as special_reference).
2. The browser goes to Paymob's Unified Checkout page; Decisionai never sees card numbers.
3. Paymob reports the result twice, both signed with HMAC-SHA512 over 20 fixed fields:
   - the Transaction Processed callback (server to server, POST JSON) to /api/billing/paymob/callback, and
   - the Transaction Response redirect (the customer's browser, GET query) to /api/billing/paymob/return.
   Either one, once its signature is valid, marks the invoice paid. The redirect matters when the app runs on a
   laptop, where Paymob's servers cannot reach the callback URL.
Test and live mode use the same URLs; the keys decide which (test keys start with *_test_).
"""
from __future__ import annotations

import hashlib
import hmac as hmaclib
import logging

import httpx

from ..config import settings

log = logging.getLogger(__name__)

# The order Paymob signs them in (developers.paymob.com > Webhook callbacks and HMAC > HMAC Transaction Callback)
HMAC_KEYS = ["amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction", "id", "integration_id",
             "is_3d_secure", "is_auth", "is_capture", "is_refunded", "is_standalone_payment", "is_voided", "order", "owner",
             "pending", "source_data.pan", "source_data.sub_type", "source_data.type", "success"]


class PaymobError(Exception):
    pass


def enabled() -> bool:
    return bool(settings.paymob_secret_key and settings.paymob_public_key and settings.paymob_hmac_secret
                and settings.paymob_integration_ids)


def test_mode() -> bool:
    return "_test_" in settings.paymob_secret_key or "_test_" in settings.paymob_public_key


def _text(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return "" if v is None else str(v)


def processed_fields(obj: dict) -> dict:
    """Flatten a Transaction Processed callback's `obj` to the 20 signed fields."""
    src = obj.get("source_data") or {}
    order = obj.get("order")
    return {"amount_cents": obj.get("amount_cents"), "created_at": obj.get("created_at"), "currency": obj.get("currency"),
            "error_occured": obj.get("error_occured"), "has_parent_transaction": obj.get("has_parent_transaction"),
            "id": obj.get("id"), "integration_id": obj.get("integration_id"), "is_3d_secure": obj.get("is_3d_secure"),
            "is_auth": obj.get("is_auth"), "is_capture": obj.get("is_capture"), "is_refunded": obj.get("is_refunded"),
            "is_standalone_payment": obj.get("is_standalone_payment"), "is_voided": obj.get("is_voided"),
            "order": order.get("id") if isinstance(order, dict) else order, "owner": obj.get("owner"),
            "pending": obj.get("pending"), "source_data.pan": src.get("pan"), "source_data.sub_type": src.get("sub_type"),
            "source_data.type": src.get("type"), "success": obj.get("success")}


def signature(fields: dict) -> str:
    message = "".join(_text(fields.get(k)) for k in HMAC_KEYS)
    return hmaclib.new(settings.paymob_hmac_secret.encode(), message.encode(), hashlib.sha512).hexdigest()


def valid(fields: dict, received: str) -> bool:
    return bool(received) and bool(settings.paymob_hmac_secret) and hmaclib.compare_digest(signature(fields), received.lower())


def create_checkout(*, amount_egp: float, reference: str, item: str, first_name: str, last_name: str, email: str,
                    phone: str) -> dict:
    """Create an intention and return {"checkout_url", "intention_id"}. Raises PaymobError with a friendly message."""
    if not enabled():
        raise PaymobError("Online payment is not set up on this server.")
    cents = int(round(amount_egp * 100))
    body = {
        "amount": cents, "currency": "EGP",
        "payment_methods": [int(i) for i in settings.paymob_integration_ids],
        "items": [{"name": item[:50], "amount": cents, "description": item[:255], "quantity": 1}],
        "billing_data": {"first_name": first_name or "Decisionai", "last_name": last_name or "Customer", "email": email,
                         "phone_number": phone or "+201000000000", "apartment": "NA", "floor": "NA", "street": "NA",
                         "building": "NA", "city": "Cairo", "state": "Cairo", "country": "EG"},
        "special_reference": reference,
        "notification_url": f"{settings.public_api_url}/api/billing/paymob/callback",
        "redirection_url": f"{settings.public_api_url}/api/billing/paymob/return",
    }
    try:
        r = httpx.post(f"{settings.paymob_base_url}/v1/intention/", json=body, timeout=30,
                       headers={"Authorization": f"Token {settings.paymob_secret_key}", "Content-Type": "application/json"})
    except httpx.HTTPError as e:
        log.warning("paymob unreachable: %s", e)
        raise PaymobError("Paymob could not be reached. Try again in a minute, or pay by InstaPay below.") from e
    if r.status_code >= 400:
        log.warning("paymob intention refused: %s %s", r.status_code, r.text[:300])
        raise PaymobError("Paymob refused the payment request. Check the Paymob keys and integration IDs in the server settings.")
    data = r.json()
    secret = data.get("client_secret")
    if not secret:
        raise PaymobError("Paymob did not return a checkout link.")
    url = f"{settings.paymob_base_url}/unifiedcheckout/?publicKey={settings.paymob_public_key}&clientSecret={secret}"
    return {"checkout_url": url, "intention_id": str(data.get("id", ""))}
