"""Klaviyo request shapes and a local transport that persists encrypted, inspectable receipts."""

from app.outreach import consents

METRIC = "Orfate Element Changes"


def profile_payload(contact, email, granted):
    return {
        "data": {
            "type": "profile",
            "attributes": {
                "email": email,
                "external_id": contact["orfate_customer_id"],
                "first_name": contact["display_name"],
                "locale": contact["lang"],
                "properties": {"orfate_email_subscribed": granted},
            },
        }
    }


def event_payload(provider_id, event_key, properties, now):
    return {
        "data": {
            "type": "event",
            "attributes": {
                "unique_id": event_key,
                "time": now.isoformat(),
                "metric": {"data": {"type": "metric", "attributes": {"name": METRIC}}},
                "profile": {"data": {"type": "profile", "id": provider_id}},
                "properties": properties,
            },
        }
    }


class LocalKlaviyo:
    def sync(self, db, crypto, contact, now):
        owner = contact["customer_id"]
        address = crypto.decrypt(
            "outreach", "outreach_contacts", "email_enc", owner, contact["email_enc"]
        )
        consent = consents.latest(db, owner)
        granted = bool(consent and consent["granted"])
        profile = profile_payload(contact, address, granted)
        db.execute(
            "UPDATE outreach_contacts SET profile_enc=%s,synced_at=%s WHERE customer_id=%s AND generation=%s",
            (
                crypto.encrypt(
                    "outreach", "outreach_contacts", "profile_enc", owner, profile
                ),
                now,
                owner,
                contact["generation"],
            ),
        )

    def send(self, db, crypto, owner, provider_id, event_key, properties, now):
        payload = event_payload(provider_id, event_key, properties, now)
        db.execute(
            """
            INSERT INTO outreach_log(customer_id,category,channel,trigger,status,recorded_at,event_key,provider_payload_enc)
            VALUES (%s,'element_changes','email','current_demand_window','sent',%s,%s,%s)
            ON CONFLICT(event_key) DO NOTHING
            """,
            (
                owner,
                now,
                event_key,
                crypto.encrypt(
                    "outreach",
                    "outreach_log",
                    "provider_payload_enc",
                    event_key,
                    payload,
                ),
            ),
        )
