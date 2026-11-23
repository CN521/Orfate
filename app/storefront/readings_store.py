import hmac
from datetime import timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.algorithms.public_projection import public_reading
from app.algorithms.reference import ENGINE_VERSION
from app.core.errors import ApiError
from app.core.random_codes import format_code, generate_code, normalize_code, valid_code
from app.reading_ai.workflow import prepare
from app.storefront.accounts import lock_customer

MONTHLY_LIMIT = 3
PROFILE_LIMIT = 10


def owner(connection, shopify_id):
    if not shopify_id:
        raise ApiError("login_required")
    row = lock_customer(connection, shopify_id)
    if not (row["onboarded_at"] and row["display_name"] and row["handle"]):
        raise ApiError("profile_incomplete")
    return row["id"]


def view(crypto, row, **metadata):
    result = crypto.decrypt(
        "reading", "readings", "result_enc", row["public_id"], row["result_enc"]
    )
    return {
        "reading_id": str(row["public_id"]),
        "reading": public_reading(result),
        **metadata,
    }


def accessible_reading(connection, crypto, public_id, shopify_id, code, now):
    row = connection.execute(
        """
        SELECT r.id, r.public_id, r.result_enc, p.profile_no,
               c.id IS NOT NULL AS owns_local_profile, g.claim_status, g.expires_at,
               g.reading_no_hash, g.deleted_at AS guest_deleted
        FROM readings r
        LEFT JOIN profiles p ON p.id=r.profile_id
        LEFT JOIN customers c ON c.id=p.owner_customer_id AND c.shopify_customer_id=%s
            AND c.status='active' AND c.deleted_at IS NULL AND c.onboarded_at IS NOT NULL
            AND c.handle IS NOT NULL AND c.display_name IS NOT NULL
            AND p.deleted_at IS NULL AND p.source='local'
        LEFT JOIN guest_readings g ON g.reading_id=r.id
        WHERE r.public_id=%s
    """,
        (shopify_id, public_id),
    ).fetchone()
    if row and row["owns_local_profile"]:
        return row
    digest = guest_digest(crypto, code)
    if (
        row
        and row["profile_no"] is None
        and row["claim_status"] == "unclaimed"
        and row["guest_deleted"] is None
        and row["expires_at"] > now
        and digest is not None
        and hmac.compare_digest(row["reading_no_hash"], digest)
    ):
        return row
    raise ApiError("not_found")


def reading_view(connection, crypto, public_id, shopify_id, code, now):
    row = accessible_reading(connection, crypto, public_id, shopify_id, code, now)
    if row["profile_no"]:
        return view(crypto, row, profile_id=row["profile_no"])
    return view(crypto, row, guest_expires_at=row["expires_at"].isoformat())


def guest_digest(crypto, value):
    code = normalize_code(value or "")
    return crypto.digest("guest_code", code) if valid_code(code, 16) else None


def get_profile(connection, customer, profile_no):
    row = connection.execute(
        """
        SELECT p.*, b.birth_enc, b.birth_fingerprint
        FROM profiles p LEFT JOIN births b ON b.profile_id=p.id
        WHERE p.owner_customer_id=%s AND p.profile_no=%s AND p.deleted_at IS NULL
        FOR UPDATE OF p
    """,
        (customer, profile_no),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return row


def candidates(connection, crypto, customer, submission):
    birth = submission.birth
    if submission.subject == "self":
        return connection.execute(
            """
            SELECT p.profile_no FROM profiles p
            WHERE p.owner_customer_id=%s AND p.is_self AND p.deleted_at IS NULL
            ORDER BY p.id
        """,
            (customer,),
        ).fetchall()
    rows = connection.execute(
        """
        SELECT p.id, p.profile_no, b.birth_enc
        FROM profiles p JOIN births b ON b.profile_id=p.id
        WHERE p.owner_customer_id=%s AND NOT p.is_self AND p.deleted_at IS NULL
          AND COALESCE(p.subject_name,p.remark)=%s AND p.birth_md=%s AND p.source='local'
        ORDER BY p.id
    """,
        (customer, submission.name, month_day(birth)),
    ).fetchall()
    result = []
    for row in rows:
        stored = decrypt_birth(crypto, row)["birth"]
        if (stored["year"], stored["month"], stored["day"]) == (
            birth.year,
            birth.month,
            birth.day,
        ):
            result.append({"profile_no": row["profile_no"]})
    return result


def month_day(birth):
    return f"{birth.month:02}{birth.day:02}"


def birth_record(submission, engine_input):
    return {"birth": submission.birth.model_dump(), "resolved": engine_input}


def create_profile(connection, customer, submission):
    count = connection.execute(
        "SELECT count(*) AS total FROM profiles WHERE owner_customer_id=%s AND deleted_at IS NULL",
        (customer,),
    ).fetchone()["total"]
    if count >= PROFILE_LIMIT:
        raise ApiError("profile_limit_reached")
    return connection.execute(
        """
        INSERT INTO profiles
            (profile_no, owner_customer_id, is_self, remark, subject_name, relation_tag, source,
             reminder_birthday, reminder_change, birth_md)
        VALUES (%s,%s,%s,%s,%s,%s,'local',false,false,%s)
        RETURNING id,profile_no
    """,
        (
            f"pr_{uuid4().hex}",
            customer,
            submission.subject == "self",
            submission.name if submission.subject == "other" else None,
            submission.name if submission.subject == "other" else None,
            submission.relation if submission.subject == "other" else None,
            month_day(submission.birth),
        ),
    ).fetchone()


def decrypt_birth(crypto, row):
    return crypto.decrypt("birth", "births", "birth_enc", row["id"], row["birth_enc"])


def store_birth(connection, crypto, profile, submission, engine_input, now):
    payload = birth_record(submission, engine_input)
    encrypted = crypto.encrypt("birth", "births", "birth_enc", profile["id"], payload)
    fingerprint = crypto.digest("birth_fingerprint", payload)
    connection.execute(
        """
        INSERT INTO births (profile_id,birth_enc,birth_fingerprint) VALUES (%s,%s,%s)
        ON CONFLICT (profile_id) DO UPDATE SET
            birth_enc=EXCLUDED.birth_enc,birth_fingerprint=EXCLUDED.birth_fingerprint,
            updated_at=%s,version=births.version+1
    """,
        (profile["id"], encrypted, fingerprint, now),
    )


def require_local(profile):
    if profile["source"] != "local" or profile["linked_share_id"] is not None:
        raise ApiError("profile_linked")


def current_reading(connection, crypto, profile, **metadata):
    row = connection.execute(
        """
        SELECT public_id,result_enc FROM readings WHERE profile_id=%s AND is_current
        ORDER BY computed_at DESC, id DESC LIMIT 1
    """,
        (profile["id"],),
    ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return view(crypto, row, profile_id=profile["profile_no"], **metadata)


def attempts_left(connection, profile, now):
    row = connection.execute(
        """
        SELECT count FROM recalc_counters WHERE profile_id=%s AND month=%s AND deleted_at IS NULL
    """,
        (profile["id"], now.date().replace(day=1)),
    ).fetchone()
    return max(0, MONTHLY_LIMIT - (row["count"] if row else 0))


def take_attempt(connection, profile, now):
    if not attempts_left(connection, profile, now):
        raise ApiError("recalc_limit_reached")
    connection.execute(
        """
        INSERT INTO recalc_counters (profile_id,month,count) VALUES (%s,%s,1)
        ON CONFLICT (profile_id,month) DO UPDATE SET
            count=CASE WHEN recalc_counters.deleted_at IS NULL THEN recalc_counters.count+1 ELSE 1 END,
            updated_at=%s,version=recalc_counters.version+1,deleted_at=NULL,deleted_by=NULL
    """,
        (profile["id"], now.date().replace(day=1), now),
    )


def retire_reading(connection, profile, now):
    connection.execute(
        """
        UPDATE readings SET is_current=false, updated_at=%s, version=version+1
        WHERE profile_id=%s AND is_current
    """,
        (now, profile["id"]),
    )


def store_reading(connection, crypto, result, profile, now, *, for_self):
    public_id = uuid4()
    current = result["current_demand"]
    encrypted = crypto.encrypt("reading", "readings", "result_enc", public_id, result)
    row = connection.execute(
        """
        INSERT INTO readings (
            public_id,reading_no,profile_id,engine_version,computed_at,when_utc,result_enc,mode,
            no_recommendation,tiers_exclusion,tiers_display,natal_demand,current_demand,valid_until,is_current
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)
        RETURNING id,public_id,result_enc
    """,
        (
            public_id,
            str(public_id) if profile else None,
            profile["id"] if profile else None,
            ENGINE_VERSION,
            now,
            now,
            encrypted,
            result["mode"],
            result["no_recommendation"],
            Jsonb(result["judgement"]["tiers_exclusion"]),
            Jsonb(result["judgement"]["tiers_display"]),
            Jsonb(result["natal_demand"]),
            Jsonb(current["composition"]) if current else None,
            current["valid_until"] if current else None,
        ),
    ).fetchone()
    prepare(connection, crypto, row, result, for_self=for_self)
    return row


def register_guest(connection, crypto, row, submission, engine_input, now):
    expires = now + timedelta(days=60)
    encrypted = crypto.encrypt(
        "birth",
        "guest_readings",
        "birth_enc",
        row["public_id"],
        {
            "submission": submission.model_dump(
                exclude={"duplicate_action", "profile_id"}
            ),
            "resolved": engine_input,
        },
    )
    for _ in range(4):
        code = generate_code(16)
        record = connection.execute(
            """
            INSERT INTO guest_readings
                (reading_no_hash,reading_id,expires_at,claim_status,birth_enc)
            VALUES (%s,%s,%s,'unclaimed',%s)
            ON CONFLICT (reading_no_hash) DO NOTHING RETURNING id
        """,
            (crypto.digest("guest_code", code), row["id"], expires, encrypted),
        ).fetchone()
        if record is not None:
            return view(
                crypto,
                row,
                guest_code=format_code(code),
                guest_expires_at=expires.isoformat(),
            )
    raise ApiError("service_paused")
