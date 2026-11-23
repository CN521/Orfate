from datetime import timedelta

from app.core.errors import ApiError


def once(connection, crypto, scope, key, route, values, now, action):
    receipt = f"{scope.hex()}:{key}"
    fingerprint = crypto.digest("reading_request", [route, values])
    connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (receipt,)
    )
    connection.execute(
        "DELETE FROM reading_requests WHERE scope=%s AND expires_at<=%s", (scope, now)
    )
    saved = connection.execute(
        "SELECT fingerprint,response_enc FROM reading_requests WHERE scope=%s AND request_key=%s",
        (scope, key),
    ).fetchone()
    if saved:
        if saved["fingerprint"] != fingerprint:
            raise ApiError("idempotency_conflict")
        return crypto.decrypt(
            "receipt",
            "reading_requests",
            "response_enc",
            receipt,
            saved["response_enc"],
        ), True
    result = action()
    encoded = crypto.encrypt(
        "receipt", "reading_requests", "response_enc", receipt, result
    )
    connection.execute(
        "INSERT INTO reading_requests VALUES (%s,%s,%s,%s,%s)",
        (scope, key, fingerprint, encoded, now + timedelta(hours=24)),
    )
    return result, False
