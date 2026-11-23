import psycopg
import pytest
import test_reading_workflow as workflow
from psycopg.conninfo import make_conninfo

from tools.seed_catalog_preview import seed

readings = workflow.readings
ADD = {"product_code": "DEMO-STONE", "variant_id": "101"}


@pytest.fixture
def commerce(readings, database, monkeypatch):
    monkeypatch.setenv("ORFATE_STOREFRONT_BAG_ENABLED", "true")
    seed(make_conninfo(database, user="postgres"))
    return readings


def snapshot(reply):
    assert reply.status_code == 200, reply.json()
    return reply.json()


def test_guest_bag_merges_once_and_isolated_from_other_accounts(commerce, database):
    customer = workflow.onboard(commerce)
    stranger = workflow.onboard(commerce)
    own = snapshot(
        commerce("/readings", customer=customer, values={"birth": workflow.BIRTH})
    )
    profile = own["profile_id"]
    bag_token = snapshot(commerce("/cart/session", method="POST"))["token"]
    other_token = snapshot(commerce("/cart/session", method="POST"))["token"]
    assert bag_token != other_token
    assert commerce("/cart", values=ADD).json()["error"]["code"] == "cart_token_invalid"
    invalid_signature = bag_token[:-1] + ("0" if bag_token[-1] != "0" else "1")
    assert commerce("/cart", cart_token=invalid_signature).status_code == 409
    original = snapshot(
        commerce(
            "/cart", values=ADD | {"quantity": 2}, cart_token=bag_token, key="add-two"
        )
    )
    assert original["count"] == 2 and not original["authenticated"]
    assert original["items"][0]["profile_id"] is None
    first_id = original["items"][0]["id"]
    assert (
        commerce(
            "/cart", method="DELETE", values={"id": first_id}, cart_token=other_token
        ).status_code
        == 404
    )
    assert (
        commerce(
            "/cart", values=ADD | {"profile_id": profile}, cart_token=other_token
        ).status_code
        == 401
    )
    assert snapshot(commerce("/cart", values=ADD, cart_token=other_token))["count"] == 1
    assert (
        snapshot(
            commerce(
                "/cart",
                values=ADD | {"quantity": 2},
                cart_token=bag_token,
                key="add-two",
            )
        )["count"]
        == 2
    )
    assert (
        commerce("/cart", values=ADD, cart_token=bag_token, key="add-two").status_code
        == 409
    )
    assert (
        commerce(
            "/cart", values=ADD | {"variant_id": "201"}, cart_token=bag_token
        ).status_code
        == 404
    )

    snapshot(commerce("/cart", values=ADD, customer=customer))
    snapshot(commerce("/cart", values=ADD | {"profile_id": profile}, customer=customer))
    merged = snapshot(commerce("/cart", customer=customer, cart_token=bag_token))
    assert merged["authenticated"] and merged["count"] == 4
    assert {line["profile_id"]: line["quantity"] for line in merged["items"]} == {
        None: 3,
        profile: 1,
    }
    assert merged["totals"] == [{"currency": "USD", "amount_minor": 35200}]
    assert (
        snapshot(commerce("/cart", customer=customer, cart_token=bag_token)) == merged
    )
    assert commerce("/cart", cart_token=bag_token).status_code == 409
    assert (
        snapshot(commerce("/cart", customer=stranger, cart_token=bag_token))["count"]
        == 0
    )

    generic = next(item for item in merged["items"] if item["profile_id"] is None)
    change = {"id": generic["id"], "profile_id": profile, "move_quantity": 1}
    split = snapshot(
        commerce("/cart", method="PATCH", values=change, customer=customer)
    )
    assert {line["profile_id"]: line["quantity"] for line in split["items"]} == {
        None: 2,
        profile: 2,
    }
    assert (
        commerce("/cart", method="PATCH", values=change, customer=stranger).status_code
        == 404
    )
    edited = snapshot(
        commerce(
            "/cart",
            method="PATCH",
            values={"id": generic["id"], "quantity": 3},
            customer=customer,
        )
    )
    assert edited["count"] == 5
    deleted = snapshot(
        commerce(
            "/cart", method="DELETE", values={"id": generic["id"]}, customer=customer
        )
    )
    assert deleted["count"] == 2
    with psycopg.connect(database, user="postgres") as db:
        stock = db.execute(
            "SELECT available_quantity FROM variants WHERE shopify_variant_id='gid://shopify/ProductVariant/101'"
        ).fetchone()[0]
        assert stock == 5


def test_wishlist_supports_independent_recipient_labels_and_owned_entries(commerce):
    customer = workflow.onboard(commerce)
    stranger = workflow.onboard(commerce)
    peer = snapshot(
        commerce(
            "/readings",
            customer=customer,
            values={
                "birth": workflow.BIRTH,
                "subject": "other",
                "name": "Test Friend",
                "authorized": True,
            },
        )
    )["profile_id"]
    body = {"product_code": ADD["product_code"], "profile_id": None, "saved": True}
    assert commerce("/wishlist").status_code == 401
    assert snapshot(
        commerce("/wishlist", method="PUT", values=body, customer=customer)
    )["saved"]
    assert snapshot(
        commerce(
            "/wishlist",
            method="PUT",
            values=body | {"profile_id": peer},
            customer=customer,
        )
    )["saved"]
    assert (
        commerce(
            "/wishlist",
            method="PUT",
            values=body | {"profile_id": peer},
            customer=stranger,
        ).status_code
        == 404
    )
    status = snapshot(
        commerce(
            "/wishlist/status",
            customer=customer,
            product_code=ADD["product_code"],
            profile_id=peer,
        )
    )
    assert status == {"saved": True}
    wishes = snapshot(commerce("/wishlist", customer=customer))
    assert {item["profile_id"] for item in wishes["items"]} == {None, peer}
    assert (
        "birth" not in str(wishes) and wishes["recipients"][0]["name"] == "Test Friend"
    )
    unmarked = next(item for item in wishes["items"] if item["profile_id"] is None)
    change = {"id": unmarked["id"], "profile_id": peer}
    assert (
        commerce(
            "/wishlist", method="PATCH", values=change, customer=stranger
        ).status_code
        == 404
    )
    combined = snapshot(
        commerce("/wishlist", method="PATCH", values=change, customer=customer)
    )
    assert len(combined["items"]) == 1 and combined["items"][0]["profile_id"] == peer
    left = snapshot(
        commerce(
            "/wishlist",
            method="DELETE",
            values={"id": combined["items"][0]["id"]},
            customer=customer,
        )
    )
    assert left["items"] == []


def test_expired_anonymous_bag_is_removed_by_worker(commerce, database):
    token = snapshot(commerce("/cart/session", method="POST"))["token"]
    marker = snapshot(commerce("/cart", values=ADD, cart_token=token))["items"][0]["id"]
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            """
            UPDATE carts SET anonymous_expires_at=now()-interval '1 day'
            WHERE id=(SELECT cart_id FROM cart_items WHERE public_id=%s)
            """,
            (marker,),
        )
    assert commerce("/cart", cart_token=token).status_code == 409
    with psycopg.connect(database, user="role_worker") as db:
        db.execute("SELECT purge_expired_anonymous_bags()")
    with psycopg.connect(database, user="postgres") as db:
        assert (
            db.execute(
                "SELECT 1 FROM cart_items WHERE public_id=%s", (marker,)
            ).fetchone()
            is None
        )
