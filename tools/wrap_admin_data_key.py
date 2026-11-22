import argparse
import base64
import json
from uuid import uuid4

from app.admin.runtime import KmsMaster
from app.core.crypto import WrappedKey


def main():
    parser = argparse.ArgumentParser(
        description="Generate a KMS-wrapped administrative data key"
    )
    parser.add_argument("key_arn")
    parser.add_argument(
        "--purpose",
        choices=(
            "data:snapshot",
            "data:supplier_contact",
            "data:shopify_mirror",
            "hash",
        ),
        default="data:snapshot",
    )
    args = parser.parse_args()
    key = WrappedKey.generate(KmsMaster(args.key_arn), uuid4(), args.purpose)
    wrapped = base64.b64encode(key.ciphertext).decode()
    if args.purpose == "hash":
        print(json.dumps({"id": key.key_id.hex, "ciphertext": wrapped}))
        return
    print(
        json.dumps(
            {
                "active": key.key_id.hex,
                "keys": {key.key_id.hex: wrapped},
            }
        )
    )


if __name__ == "__main__":
    main()
