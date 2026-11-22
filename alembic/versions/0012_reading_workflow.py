"""Add a public reading locator, encrypted guest inputs, and request receipts."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE readings
        ADD COLUMN public_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid();
        ALTER TABLE guest_readings ADD COLUMN birth_enc bytea;
        CREATE TABLE reading_requests (
            scope bytea NOT NULL,
            request_key varchar(128) NOT NULL,
            fingerprint bytea NOT NULL,
            response_enc bytea NOT NULL,
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (scope, request_key)
        );
        CREATE INDEX ix_reading_requests_expiry ON reading_requests (expires_at);
        GRANT SELECT, INSERT, DELETE ON reading_requests TO role_storefront;
        CREATE INDEX ix_readings_current_profile ON readings (profile_id)
            WHERE is_current AND profile_id IS NOT NULL;
        CREATE INDEX ix_guest_readings_expiry ON guest_readings (expires_at)
            WHERE claim_status = 'unclaimed';
        CREATE FUNCTION purge_expired_readings() RETURNS void
            LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
        AS $$
        DECLARE expired RECORD;
        BEGIN
            DELETE FROM public.reading_requests WHERE expires_at <= CURRENT_TIMESTAMP;
            FOR expired IN
                SELECT id, reading_id FROM public.guest_readings
                WHERE claim_status='unclaimed' AND expires_at <= CURRENT_TIMESTAMP
                ORDER BY expires_at FOR UPDATE SKIP LOCKED
            LOOP
                DELETE FROM public.guest_readings WHERE id=expired.id;
                DELETE FROM public.reading_texts WHERE reading_id=expired.reading_id;
                DELETE FROM public.readings
                    WHERE id=expired.reading_id AND profile_id IS NULL;
            END LOOP;
        END
        $$;
        REVOKE ALL ON FUNCTION purge_expired_readings() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_expired_readings() TO role_worker
    """)


def downgrade():
    raise RuntimeError(
        "Reading workflow rollback requires an approved database snapshot"
    )
