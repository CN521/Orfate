"""Send a signed sample payment to the loopback-only Orfate preview."""

import argparse
import base64
import hmac
import json
import os
import re
from secrets import randbelow
from uuid import uuid4

import httpx

PREVIEW_SHOP = "orfate-preview.myshopify.com"


def send_event(parser, port, topic, fields):
    secret = os.environ.get("ORFATE_SHOPIFY_WEBHOOK_SECRET")
    if not secret or os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN") != PREVIEW_SHOP:
        parser.error("Set a local webhook secret and use the Orfate preview shop.")
    if not 1 <= port <= 65535:
        parser.error("Provide a valid loopback port.")
    body = json.dumps(fields).encode()
    delivery = uuid4().hex
    headers = {
        "X-Shopify-Hmac-Sha256": base64.b64encode(
            hmac.digest(secret.encode(), body, "sha256")
        ).decode(),
        "X-Shopify-Shop-Domain": PREVIEW_SHOP,
        "X-Shopify-Topic": topic,
        "X-Shopify-WebHook-Id": delivery,
        "X-Shopify-Event-Id": delivery,
        "Content-Type": "application/json",
    }
    with httpx.Client(trust_env=False, timeout=5) as client:
        reply = client.post(
            f"http://127.0.0.1:{port}/webhooks/shopify", content=body, headers=headers
        )
    if reply.status_code != 200:
        parser.exit(1, f"Local webhook returned HTTP {reply.status_code}.\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order_no")
    parser.add_argument("--port", type=int, default=8182)
    args = parser.parse_args()
    if not re.fullmatch(r"OF-[A-F0-9]{32}", args.order_no):
        parser.error("Provide a valid preview order number.")
    send_event(
        parser,
        args.port,
        "orders/paid",
        {
            "id": 10**17 + randbelow(9 * 10**17),
            "tags": args.order_no,
            "financial_status": "paid",
        },
    )
    print(
        "Local payment accepted for processing. Refresh the order after the worker finishes."
    )


if __name__ == "__main__":
    main()
