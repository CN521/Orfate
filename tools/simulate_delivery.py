"""Send a signed sample shipment update to the loopback-only Orfate preview."""

import argparse
import re

from tools.simulate_order_payment import send_event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fulfillment_id")
    parser.add_argument("--port", type=int, default=8182)
    parser.add_argument(
        "--status", choices=("in_transit", "delivered"), default="delivered"
    )
    args = parser.parse_args()
    identity = args.fulfillment_id.removeprefix("gid://shopify/Fulfillment/")
    if not re.fullmatch(r"[1-9][0-9]{0,23}", identity):
        parser.error("Provide the local Shopify fulfillment ID from the packing view.")
    send_event(
        parser,
        args.port,
        "fulfillments/update",
        {"id": int(identity), "shipment_status": args.status},
    )
    print("Local shipment update queued.")


if __name__ == "__main__":
    main()
