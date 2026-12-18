import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cache
from urllib.parse import urlsplit

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.rows import dict_row
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, parse_cbor
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AttestationFormat,
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from app.core.errors import ApiError
from app.core.trace import append_event, authenticate_context

PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
SESSION_COOKIE = "__Host-orfate-admin"
DEVICE_COOKIE = "__Host-orfate-admin-device"
SECURITY_ALERTS = (
    "login_failures",
    "new_device",
    "unfamiliar_location",
    "sensitive_birth_view",
    "sensitive_customer_delete",
)
CHALLENGE_TTL = timedelta(minutes=5)
REAUTH_TTL = timedelta(minutes=5)
ABSOLUTE_SESSION = timedelta(hours=8)
IDLE_SESSION = timedelta(minutes=30)


@dataclass(frozen=True)
class AuthConfig:
    database_url: str = field(repr=False)
    origin: str
    mfa_key: bytes = field(repr=False)
    hardware_roots: tuple[bytes, ...] = field(default=(), repr=False)

    def __post_init__(self):
        url = urlsplit(self.origin)
        if (
            not url.hostname
            or url.username is not None
            or url.path
            or url.query
            or url.fragment
            or (
                url.scheme != "https"
                and (url.scheme != "http" or url.hostname != "localhost")
            )
            or len(self.mfa_key) != 32
        ):
            raise ValueError("Invalid administration origin or MFA storage key")

    @property
    def rp_id(self):
        return urlsplit(self.origin).hostname


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@cache
def _dummy_password():
    return PASSWORDS.hash(secrets.token_urlsafe(32))


def _password_matches(stored: str, supplied: str) -> bool:
    try:
        return PASSWORDS.verify(stored, supplied)
    except (VerificationError, ValueError):
        return False


def _totp(secret: bytes, step: int) -> str:
    digest = hmac.digest(secret, step.to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 15
    code = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


class AdminAuth:
    def __init__(self, config: AuthConfig, *, clock=lambda: datetime.now(UTC)):
        self.config = config
        self.clock = clock

    def connect(self):
        return psycopg.connect(
            self.config.database_url, row_factory=dict_row, connect_timeout=5
        )

    def _encrypt_totp(self, staff_id: int, value: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + AESGCM(self.config.mfa_key).encrypt(
            nonce, value, f"totp:{staff_id}".encode()
        )

    def _decrypt_totp(self, staff_id: int, value: bytes) -> bytes:
        return AESGCM(self.config.mfa_key).decrypt(
            value[:12], value[12:], f"totp:{staff_id}".encode()
        )

    def setup_password(self, account: str, password: str) -> bool:
        hashed = PASSWORDS.hash(password)
        with self.connect() as connection:
            return (
                connection.execute(
                    """
                INSERT INTO admin_credentials (staff_id, password_hash)
                SELECT id, %s FROM staff WHERE account = %s AND status = 'active' AND deleted_at IS NULL
                ON CONFLICT (staff_id) DO NOTHING
                """,
                    (hashed, account),
                ).rowcount
                == 1
            )

    @staticmethod
    def _alert(connection, kind: str, message: str, severity: str = "important"):
        connection.execute(
            "INSERT INTO alerts (type, severity, content, status) VALUES (%s, %s, %s, 'open')",
            (kind, severity, message),
        )

    def _failed(self, connection, staff_id, now):
        row = connection.execute(
            "UPDATE admin_credentials SET failures = failures + 1 WHERE staff_id = %s RETURNING failures",
            (staff_id,),
        ).fetchone()
        if row["failures"] == 5:
            self._alert(
                connection,
                "login_failures",
                f"Staff account {staff_id} reached five failed sign-in attempts.",
                "urgent",
            )
        if row["failures"] >= 5:
            connection.execute(
                "UPDATE admin_credentials SET locked_until = %s WHERE staff_id = %s",
                (now + timedelta(minutes=1), staff_id),
            )
        return row["failures"]

    def _passkeys(self, connection, staff_id):
        return connection.execute(
            "SELECT credential_id FROM admin_passkeys WHERE staff_id = %s ORDER BY created_at",
            (staff_id,),
        ).fetchall()

    def _challenge(self, connection, user, now, session_hash=None, preferred=None):
        staff_id = user["id"]
        token = secrets.token_urlsafe(32)
        known = self._passkeys(connection, staff_id)
        if user["level"] == "super_admin" or known:
            selected = "webauthn"
        elif user["totp_enc"] is not None:
            selected = "totp"
        else:
            selected = user["second_factor_method"] or preferred or "totp"
        response = {"challenge": token, "method": selected}
        webauthn_challenge = None
        pending = None
        if selected == "webauthn":
            if known:
                options = generate_authentication_options(
                    rp_id=self.config.rp_id,
                    allow_credentials=[
                        PublicKeyCredentialDescriptor(id=row["credential_id"])
                        for row in known
                    ],
                    user_verification=UserVerificationRequirement.REQUIRED,
                )
            elif session_hash is None:
                options = generate_registration_options(
                    rp_id=self.config.rp_id,
                    rp_name="Orfate",
                    user_id=staff_id.to_bytes(8, "big"),
                    user_name=user["account"],
                    attestation=AttestationConveyancePreference.DIRECT
                    if user["level"] == "super_admin" and self.config.hardware_roots
                    else AttestationConveyancePreference.NONE,
                    authenticator_selection=AuthenticatorSelectionCriteria(
                        user_verification=UserVerificationRequirement.REQUIRED
                    ),
                )
                response["method"] = "register_webauthn"
            else:
                raise ApiError("login_required")
            webauthn_challenge = options.challenge
            response["options"] = json.loads(options_to_json(options))
        elif selected == "totp":
            if user["totp_enc"] is None:
                if session_hash is not None:
                    raise ApiError("login_required")
                raw = os.urandom(20)
                pending = self._encrypt_totp(staff_id, raw)
                response["method"] = "register_totp"
                response["setup_key"] = base64.b32encode(raw).decode("ascii")
        else:
            raise ApiError("login_required")
        connection.execute(
            """
            DELETE FROM admin_challenges WHERE token_hash IN (
                SELECT token_hash FROM admin_challenges WHERE staff_id = %s AND expires_at <= %s
                FOR UPDATE SKIP LOCKED
            )
            """,
            (staff_id, now),
        )
        connection.execute(
            """
            INSERT INTO admin_challenges
                (token_hash, staff_id, staff_version, session_hash, method, webauthn_challenge, totp_pending_enc, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                _hash(token),
                staff_id,
                user["version"],
                session_hash,
                response["method"],
                webauthn_challenge,
                pending,
                now + CHALLENGE_TTL,
            ),
        )
        return response

    def sign_in(self, account, password, preferred=None):
        now = self.clock()
        with self.connect() as connection:
            user = connection.execute(
                """
                SELECT s.id, s.account, s.level, s.version, s.second_factor_method,
                       c.password_hash, c.totp_enc, c.locked_until
                FROM staff s JOIN admin_credentials c ON c.staff_id = s.id
                WHERE s.account = %s AND s.status = 'active' AND s.deleted_at IS NULL
                FOR UPDATE OF c
                """,
                (account,),
            ).fetchone()
            if user is None:
                _password_matches(_dummy_password(), password)
                append_event(
                    connection,
                    "unknown",
                    None,
                    "auth.login",
                    result="rejected",
                    source="unknown",
                    deduplicate=True,
                )
                return None
            if user["locked_until"] and user["locked_until"] > now:
                _password_matches(user["password_hash"], password)
                append_event(
                    connection,
                    "staff",
                    user["id"],
                    "auth.login",
                    result="blocked",
                    source="unknown",
                    deduplicate=True,
                )
                return None
            if not _password_matches(user["password_hash"], password):
                self._failed(connection, user["id"], now)
                append_event(
                    connection,
                    "staff",
                    user["id"],
                    "auth.login",
                    result="rejected",
                    source="unknown",
                    deduplicate=True,
                )
                return None
            result = self._challenge(connection, user, now, preferred=preferred)
            append_event(
                connection,
                "staff",
                user["id"],
                "auth.login",
                result="in_progress",
                source="admin_user",
            )
            return result

    def _session(self, connection, raw, now):
        if not raw or len(raw) != 43:
            return None
        return connection.execute(
            """
            UPDATE admin_sessions AS a SET last_seen_at = %s
            FROM staff s
            WHERE a.token_hash = %s AND a.staff_id = s.id AND a.staff_version = s.version
              AND s.status = 'active' AND s.deleted_at IS NULL
              AND a.authenticated_at > %s AND a.last_seen_at > %s
            RETURNING s.id, s.account, s.level, s.version, s.second_factor_method, a.token_hash
            """,
            (now, _hash(raw), now - ABSOLUTE_SESSION, now - IDLE_SESSION),
        ).fetchone()

    def session(self, raw, *, touch=True):
        with self.connect() as connection:
            now = self.clock()
            if touch:
                return self._session(connection, raw, now)
            if not raw or len(raw) != 43:
                return None
            return connection.execute(
                """
                SELECT s.id, s.account, s.level FROM admin_sessions a JOIN staff s ON s.id=a.staff_id
                WHERE a.token_hash=%s AND a.staff_version=s.version AND s.status='active'
                  AND s.deleted_at IS NULL AND a.authenticated_at>%s AND a.last_seen_at>%s
                """,
                (_hash(raw), now - ABSOLUTE_SESSION, now - IDLE_SESSION),
            ).fetchone()

    def start_reauth(self, raw):
        now = self.clock()
        with self.connect() as connection:
            user = self._session(connection, raw, now)
            if user is None:
                return None
            user["totp_enc"] = connection.execute(
                "SELECT totp_enc FROM admin_credentials WHERE staff_id = %s",
                (user["id"],),
            ).fetchone()["totp_enc"]
            result = self._challenge(connection, user, now, user["token_hash"])
            append_event(
                connection,
                "staff",
                user["id"],
                "auth.reauth",
                result="in_progress",
                source="admin_user",
            )
            return result

    def _verify_totp(self, connection, row, proof, now):
        code = proof.get("code")
        if (
            not isinstance(code, str)
            or len(code) != 6
            or not code.isascii()
            or not code.isdecimal()
        ):
            return False
        pending = row["method"] == "register_totp"
        if pending and (
            row["totp_enc"] is not None or self._passkeys(connection, row["staff_id"])
        ):
            return False
        encrypted = row["totp_pending_enc"] if pending else row["totp_enc"]
        if encrypted is None:
            return False
        seed = self._decrypt_totp(row["staff_id"], encrypted)
        current = int(now.timestamp()) // 30
        last = row["last_totp_step"] or -1
        for step in (current, current - 1, current + 1):
            if step > last and hmac.compare_digest(code, _totp(seed, step)):
                connection.execute(
                    "UPDATE admin_credentials SET last_totp_step = %s, totp_enc = %s WHERE staff_id = %s",
                    (step, encrypted, row["staff_id"]),
                )
                return True
        return False

    def _verify_passkey(self, connection, row, proof):
        checks = {
            "expected_challenge": row["webauthn_challenge"],
            "expected_rp_id": self.config.rp_id,
            "expected_origin": self.config.origin,
            "require_user_verification": True,
        }
        try:
            if row["method"] == "register_webauthn":
                if self._passkeys(connection, row["staff_id"]):
                    return None
                roots = self.config.hardware_roots
                result = verify_registration_response(credential=proof, **checks)
                hardware = False
                if (
                    roots
                    and result.fmt == AttestationFormat.PACKED
                    and result.credential_device_type
                    == CredentialDeviceType.SINGLE_DEVICE
                ):
                    statement = parse_cbor(result.attestation_object)["attStmt"]
                    if statement.get("x5c"):
                        verify_registration_response(
                            credential=proof,
                            **checks,
                            pem_root_certs_bytes_by_fmt={
                                AttestationFormat.PACKED: list(roots)
                            },
                        )
                        hardware = True
                inserted = connection.execute(
                    """
                    INSERT INTO admin_passkeys (credential_id, staff_id, public_key, sign_count, attested_hardware)
                    VALUES (%s, %s, %s, %s, %s) ON CONFLICT (credential_id) DO NOTHING
                    """,
                    (
                        result.credential_id,
                        row["staff_id"],
                        result.credential_public_key,
                        result.sign_count,
                        hardware,
                    ),
                ).rowcount
                return hardware if inserted == 1 else None
            credential_id = base64url_to_bytes(proof["id"])
            key = connection.execute(
                """
                SELECT public_key, sign_count, attested_hardware FROM admin_passkeys
                WHERE credential_id = %s AND staff_id = %s FOR UPDATE
                """,
                (credential_id, row["staff_id"]),
            ).fetchone()
            if key is None:
                return None
            result = verify_authentication_response(
                credential=proof,
                credential_public_key=key["public_key"],
                credential_current_sign_count=key["sign_count"],
                **checks,
            )
        except (WebAuthnException, ValueError, KeyError, TypeError):
            return None
        connection.execute(
            "UPDATE admin_passkeys SET sign_count = %s WHERE credential_id = %s",
            (result.new_sign_count, credential_id),
        )
        return (
            key["attested_hardware"]
            and result.credential_device_type == CredentialDeviceType.SINGLE_DEVICE
        )

    def _remember_device(self, connection, staff_id, device, address, now):
        if not device or len(device) != 43:
            device = secrets.token_urlsafe(32)
        try:
            ip = ipaddress.ip_address(address)
            network = str(
                ipaddress.ip_network((ip, 24 if ip.version == 4 else 64), strict=False)
            )
        except ValueError:
            network = "unknown"
        mask = hmac.digest(self.config.mfa_key, b"orfate:network-hash", "sha256")
        network_hash = hmac.digest(mask, network.encode(), "sha256")
        device_hash = _hash(device)
        known = connection.execute(
            """
            SELECT bool_or(device_hash = %s) AS device, bool_or(network_hash = %s) AS network
            FROM admin_devices WHERE staff_id = %s
            """,
            (device_hash, network_hash, staff_id),
        ).fetchone()
        if not known["device"]:
            self._alert(
                connection,
                "new_device",
                f"Staff account {staff_id} signed in on a new device.",
            )
        if network != "unknown" and not known["network"]:
            self._alert(
                connection,
                "unfamiliar_location",
                f"Staff account {staff_id} signed in from an unfamiliar network.",
            )
        connection.execute(
            """
            INSERT INTO admin_devices (staff_id, device_hash, network_hash, last_seen_at)
            VALUES (%s,%s,%s,%s)
            ON CONFLICT (staff_id, device_hash, network_hash) DO UPDATE SET last_seen_at=excluded.last_seen_at
            """,
            (staff_id, device_hash, network_hash, now),
        )
        return device

    def verify(self, token, proof, raw_session, device, address):
        now = self.clock()
        with self.connect() as connection:
            origin = connection.execute(
                "SELECT session_hash FROM admin_challenges WHERE token_hash=%s AND expires_at>%s",
                (_hash(token), now),
            ).fetchone()
            if origin is None:
                append_event(
                    connection,
                    "unknown",
                    None,
                    "auth.verify",
                    result="rejected",
                    source="unknown",
                    deduplicate=True,
                )
                return None
            if origin["session_hash"] is not None:
                session = self._session(connection, raw_session, now)
                if session is None or session["token_hash"] != origin["session_hash"]:
                    return None
            row = connection.execute(
                """
                SELECT ch.*, s.level, c.totp_enc, c.last_totp_step, c.locked_until
                FROM admin_challenges ch JOIN staff s ON s.id=ch.staff_id
                JOIN admin_credentials c ON c.staff_id=ch.staff_id
                WHERE ch.token_hash=%s AND ch.expires_at>%s AND ch.staff_version=s.version
                  AND s.status='active' AND s.deleted_at IS NULL
                FOR UPDATE OF ch, c
                """,
                (_hash(token), now),
            ).fetchone()
            if row is None or (row["locked_until"] and row["locked_until"] > now):
                return None
            hardware = False
            if row["method"].endswith("totp"):
                verified = row["level"] != "super_admin" and self._verify_totp(
                    connection, row, proof, now
                )
            elif (
                row["method"] == "register_webauthn"
                and row["totp_enc"] is not None
                and row["level"] != "super_admin"
            ):
                verified = False
            else:
                hardware_proof = self._verify_passkey(connection, row, proof)
                verified = hardware_proof is not None
                hardware = hardware_proof is True
            if not verified:
                append_event(
                    connection,
                    "staff",
                    row["staff_id"],
                    "auth.verify",
                    result="rejected",
                    source="unknown",
                    deduplicate=True,
                )
                if self._failed(connection, row["staff_id"], now) >= 5:
                    connection.execute(
                        "DELETE FROM admin_challenges WHERE token_hash=%s",
                        (_hash(token),),
                    )
                return None
            connection.execute(
                "DELETE FROM admin_challenges WHERE token_hash=%s", (_hash(token),)
            )
            connection.execute(
                "UPDATE admin_credentials SET failures=0, locked_until=NULL WHERE staff_id=%s",
                (row["staff_id"],),
            )
            raw = secrets.token_urlsafe(32)
            credential = (
                base64url_to_bytes(proof["id"])
                if row["method"].endswith("webauthn")
                else None
            )
            if row["session_hash"] is not None:
                connection.execute(
                    "UPDATE admin_sessions SET reauth_hash=%s, reauth_until=%s, reauth_hardware=%s WHERE token_hash=%s",
                    (_hash(raw), now + REAUTH_TTL, hardware, row["session_hash"]),
                )
                authenticate_context(
                    row["staff_id"],
                    self.config.mfa_key,
                    row["session_hash"],
                    device,
                    address,
                    credential,
                )
                append_event(
                    connection,
                    "staff",
                    row["staff_id"],
                    "auth.reauth",
                    source="admin_user",
                )
                return {"reauthentication": raw}
            remembered = self._remember_device(
                connection, row["staff_id"], device, address, now
            )
            connection.execute(
                """
                INSERT INTO admin_sessions (token_hash, staff_id, staff_version, authenticated_at, last_seen_at)
                VALUES (%s,%s,%s,%s,%s)
                """,
                (_hash(raw), row["staff_id"], row["staff_version"], now, now),
            )
            authenticate_context(
                row["staff_id"],
                self.config.mfa_key,
                _hash(raw),
                remembered,
                address,
                credential,
            )
            append_event(
                connection, "staff", row["staff_id"], "auth.login", source="admin_user"
            )
            return {"session": raw, "device": remembered}

    def consume_reauth(self, session, raw, *, hardware=False):
        if len(raw) != 43:
            return False
        now = self.clock()
        with self.connect() as connection:
            accepted = (
                connection.execute(
                    """
                UPDATE admin_sessions a SET reauth_hash=NULL, reauth_until=NULL, reauth_hardware=false
                FROM staff s
                WHERE a.token_hash=%s AND a.reauth_hash=%s AND a.reauth_until>%s
                  AND a.staff_id=s.id AND a.staff_version=s.version AND s.status='active'
                  AND s.deleted_at IS NULL AND a.authenticated_at>%s AND a.last_seen_at>%s
                  AND (NOT %s OR a.reauth_hardware)
                """,
                    (
                        session["token_hash"],
                        _hash(raw),
                        now,
                        now - ABSOLUTE_SESSION,
                        now - IDLE_SESSION,
                        hardware,
                    ),
                ).rowcount
                == 1
            )
            append_event(
                connection,
                "staff",
                session["id"],
                "auth.reauth.consume",
                result="applied" if accepted else "rejected",
                source="admin_user",
                deduplicate=not accepted,
            )
            return accepted

    def sign_out(self, raw):
        if raw:
            with self.connect() as connection:
                user = self._session(connection, raw, self.clock())
                connection.execute(
                    "DELETE FROM admin_sessions WHERE token_hash=%s", (_hash(raw),)
                )
                if user:
                    append_event(
                        connection,
                        "staff",
                        user["id"],
                        "auth.logout",
                        source="admin_user",
                    )


@cache
def get_auth() -> AdminAuth:
    try:
        roots = json.loads(os.environ.get("ORFATE_ADMIN_HARDWARE_ROOTS", "[]"))
        if not isinstance(roots, list) or any(
            not isinstance(root, str) for root in roots
        ):
            raise ValueError("Invalid hardware attestation roots")
        return AdminAuth(
            AuthConfig(
                os.environ["ORFATE_ADMIN_DATABASE_URL"],
                os.environ["ORFATE_ADMIN_ORIGIN"],
                base64.b64decode(os.environ["ORFATE_ADMIN_MFA_KEY"], validate=True),
                tuple(root.encode("ascii") for root in roots),
            )
        )
    except (KeyError, ValueError) as error:
        raise ApiError("service_paused") from error
