from datetime import timedelta
from uuid import UUID, uuid4

from app.algorithms.engine_adapter import ELEMENTS
from app.core.errors import ApiError
from app.storefront import readings_store as readings

RETENTION = timedelta(days=30)
ADDRESS_LIMIT = 5
PROFILE_LIMIT = readings.PROFILE_LIMIT


def active_profile(connection, customer, profile_id):
    row = readings.get_profile(connection, customer, profile_id)
    if row["source"] != "local":
        raise ApiError("not_found")
    return row


def profile_views(connection, crypto, customer, now, profile_id=None):
    rows = connection.execute(
        """
        SELECT p.id,p.profile_no,p.is_self,p.remark,p.subject_name,p.relation_tag,p.birth_md,
            p.reminder_birthday,p.reminder_change,g.public_id AS group_public_id,
            c.display_name,r.public_id,r.result_enc,r.tiers_display,r.valid_until
        FROM profiles p JOIN customers c ON c.id=p.owner_customer_id
        LEFT JOIN profile_groups g ON g.id=p.group_id AND g.customer_id=p.owner_customer_id AND g.deleted_at IS NULL
        LEFT JOIN LATERAL (
            SELECT public_id,result_enc,tiers_display,valid_until FROM readings
            WHERE profile_id=p.id AND is_current ORDER BY computed_at DESC,id DESC LIMIT 1
        ) r ON true
        WHERE p.owner_customer_id=%s AND p.source='local' AND p.deleted_at IS NULL
          AND (%s::text IS NULL OR p.profile_no=%s)
        ORDER BY p.is_self DESC,p.id
        """,
        (customer, profile_id, profile_id),
    )
    profiles = []
    for row in rows:
        reading = None
        if row["is_self"] and row["public_id"]:
            reading = readings.view(crypto, row)["reading"]
        profile = {
            "id": row["profile_no"],
            "self": row["is_self"],
            "name": row["display_name"]
            if row["is_self"]
            else row["remark"] or row["subject_name"] or "Saved profile",
            "remark": row["remark"],
            "subject_name": row["subject_name"],
            "relation_tag": row["relation_tag"],
            "group_id": str(row["group_public_id"]) if row["group_public_id"] else None,
            "birthday": row["birth_md"] if not row["is_self"] else None,
            "reminder_birthday": row["reminder_birthday"],
            "reminder_change": row["reminder_change"],
            "reading_id": str(row["public_id"]) if row["public_id"] else None,
            "tiers": {
                element: row["tiers_display"][element]
                for element in ELEMENTS
                if element in (row["tiers_display"] or {})
            },
            "current_until": row["valid_until"].isoformat()
            if row["valid_until"] and row["valid_until"] > now
            else None,
            "recalc_remaining": readings.attempts_left(connection, row, now),
        }
        if reading:
            profile["chart"] = reading["chart"]
            profile["lifetime"] = reading["natal_demand"]
            current = reading["current_demand"]
            profile["current"] = (
                current["composition"] if current and profile["current_until"] else None
            )
        profiles.append(profile)
    return profiles


def recycle_bin(connection, customer, now):
    rows = connection.execute(
        """
        SELECT profile_no,COALESCE(remark,subject_name,'Saved profile') AS name,deleted_at
        FROM profiles
        WHERE owner_customer_id=%s AND source='local' AND NOT is_self
          AND deleted_at>%s AND purged_at IS NULL
        ORDER BY deleted_at DESC,id DESC
        """,
        (customer, now - RETENTION),
    )
    return [
        {
            "id": row["profile_no"],
            "name": row["name"],
            "restore_until": (row["deleted_at"] + RETENTION).isoformat(),
        }
        for row in rows
    ]


def restore_profile(connection, customer, profile_id, now):
    count = connection.execute(
        "SELECT count(*) AS total FROM profiles WHERE owner_customer_id=%s AND deleted_at IS NULL",
        (customer,),
    ).fetchone()["total"]
    row = connection.execute(
        """
        SELECT id FROM profiles WHERE owner_customer_id=%s AND profile_no=%s
          AND source='local' AND NOT is_self AND purged_at IS NULL AND deleted_at>%s
        FOR UPDATE
        """,
        (customer, profile_id, now - RETENTION),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    if count >= PROFILE_LIMIT:
        raise ApiError("profile_limit_reached")
    connection.execute(
        "UPDATE profiles SET deleted_at=NULL,deleted_by=NULL,updated_at=%s,version=version+1 WHERE id=%s",
        (now, row["id"]),
    )


def groups(connection, customer):
    return connection.execute(
        """
        SELECT id,public_id,name,sort_order FROM profile_groups
        WHERE customer_id=%s AND deleted_at IS NULL ORDER BY sort_order,id
        """,
        (customer,),
    ).fetchall()


def group_view(row):
    return {
        "id": str(row["public_id"]),
        "name": row["name"],
        "sort_order": row["sort_order"],
    }


def owned_group(connection, customer, group_id):
    row = connection.execute(
        """
        SELECT id,public_id,name,sort_order FROM profile_groups
        WHERE customer_id=%s AND public_id=%s AND deleted_at IS NULL FOR UPDATE
        """,
        (customer, group_id),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def unique_group(entries, name, group_id=None):
    if any(
        row["name"].casefold() == name.casefold() and row["id"] != group_id
        for row in entries
    ):
        raise ApiError("group_name_taken")


def insert_group(connection, customer, name):
    entries = groups(connection, customer)
    unique_group(entries, name)
    position = max((row["sort_order"] for row in entries), default=-1) + 1
    return connection.execute(
        """
        INSERT INTO profile_groups(customer_id,name,sort_order) VALUES (%s,%s,%s)
        RETURNING id,public_id,name,sort_order
        """,
        (customer, name, position),
    ).fetchone()


def move_group(connection, customer, group, name, index, now):
    entries = groups(connection, customer)
    unique_group(entries, name, group["id"])
    if index is None:
        ordered = entries
    else:
        ordered = [row for row in entries if row["id"] != group["id"]]
        ordered.insert(index, group)
    for position, row in enumerate(ordered):
        updated_name = name if row["id"] == group["id"] else row["name"]
        if position != row["sort_order"] or updated_name != row["name"]:
            connection.execute(
                "UPDATE profile_groups SET name=%s,sort_order=%s,updated_at=%s,version=version+1 WHERE id=%s",
                (updated_name, position, now, row["id"]),
            )
        if row["id"] == group["id"]:
            result = group_view(row | {"name": updated_name, "sort_order": position})
    return result


def addresses(connection, profile):
    return connection.execute(
        """
        SELECT id,public_id,address_enc,is_default FROM addresses
        WHERE profile_id=%s AND deleted_at IS NULL ORDER BY is_default DESC,id
        """,
        (profile,),
    ).fetchall()


def address_view(crypto, row):
    payload = crypto.decrypt(
        "address", "addresses", "address_enc", row["public_id"], row["address_enc"]
    )
    return {"id": str(row["public_id"]), "is_default": row["is_default"], **payload}


def owned_address(connection, profile, address_id):
    row = connection.execute(
        """
        SELECT id,public_id,address_enc,is_default FROM addresses
        WHERE profile_id=%s AND public_id=%s AND deleted_at IS NULL FOR UPDATE
        """,
        (profile, address_id),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def set_default(connection, profile_id, address_id, now):
    connection.execute(
        """
        UPDATE addresses SET is_default=false,updated_at=%s,version=version+1
        WHERE profile_id=%s AND deleted_at IS NULL AND is_default AND id<>%s
        """,
        (now, profile_id, address_id),
    )
    connection.execute(
        "UPDATE addresses SET is_default=true,updated_at=%s,version=version+1 WHERE id=%s AND NOT is_default",
        (now, address_id),
    )


def persist_address(
    connection, crypto, profile, value, now, address_id: UUID | None = None
):
    payload = value.model_dump()
    row = None
    if address_id:
        row = owned_address(connection, profile, address_id)
    else:
        existing = addresses(connection, profile)
        if len(existing) >= ADDRESS_LIMIT:
            raise ApiError("address_limit_reached")
        address_id = uuid4()
    encrypted = crypto.encrypt(
        "address", "addresses", "address_enc", address_id, payload
    )
    if row is not None:
        row["address_enc"] = encrypted
        connection.execute(
            """
            UPDATE addresses SET address_enc=%s,city=%s,state=%s,country=%s,updated_at=%s,version=version+1
            WHERE id=%s
            """,
            (encrypted, value.city, value.state, value.country, now, row["id"]),
        )
    else:
        row = connection.execute(
            """
            INSERT INTO addresses(public_id,profile_id,address_enc,city,state,country,is_default)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id,public_id,address_enc,is_default
            """,
            (
                address_id,
                profile,
                encrypted,
                value.city,
                value.state,
                value.country,
                not any(entry["is_default"] for entry in existing),
            ),
        ).fetchone()
    return address_view(crypto, row)


def remove_address(connection, profile, row, actor, now):
    connection.execute(
        """
        UPDATE addresses SET deleted_at=%s,deleted_by=%s,is_default=false,updated_at=%s,version=version+1
        WHERE id=%s
        """,
        (now, actor, now, row["id"]),
    )
    if row["is_default"]:
        remaining = addresses(connection, profile)
        if remaining:
            set_default(connection, profile, remaining[0]["id"], now)
