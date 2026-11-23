"""Keep storefront address and profile retention scoped to the owning account."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE profile_groups ADD COLUMN public_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid();
        ALTER TABLE addresses ADD COLUMN public_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid();
        ALTER TABLE profiles ADD COLUMN purged_at timestamptz;
        ALTER TABLE profiles ADD COLUMN subject_name text;
        ALTER TABLE preferences ADD COLUMN grouped boolean;
        UPDATE profiles SET subject_name=remark WHERE NOT is_self AND source='local';

        WITH duplicates AS (
            SELECT id,row_number() OVER (PARTITION BY profile_id ORDER BY id) AS position
            FROM addresses WHERE is_default AND deleted_at IS NULL
        )
        UPDATE addresses a SET is_default=false FROM duplicates d
        WHERE a.id=d.id AND d.position>1;

        CREATE UNIQUE INDEX storefront_address_default
        ON addresses(profile_id) WHERE is_default AND deleted_at IS NULL;
        CREATE INDEX storefront_profile_retention
        ON profiles(deleted_at) WHERE deleted_at IS NOT NULL AND purged_at IS NULL;
        CREATE INDEX storefront_address_retention
        ON addresses(deleted_at) WHERE deleted_at IS NOT NULL;

        CREATE FUNCTION purge_expired_profiles() RETURNS void
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$
        DECLARE expired record;
        BEGIN
            DELETE FROM public.addresses
                WHERE deleted_at <= CURRENT_TIMESTAMP - interval '30 days';
            DELETE FROM public.profile_groups
                WHERE deleted_at <= CURRENT_TIMESTAMP - interval '30 days';
            FOR expired IN
                SELECT id FROM public.profiles
                WHERE NOT is_self AND source='local' AND purged_at IS NULL
                  AND deleted_at <= CURRENT_TIMESTAMP - interval '30 days'
                ORDER BY deleted_at,id FOR UPDATE SKIP LOCKED
            LOOP
                DELETE FROM public.addresses WHERE profile_id=expired.id;
                DELETE FROM public.births WHERE profile_id=expired.id;
                DELETE FROM public.recalc_counters WHERE profile_id=expired.id;
                DELETE FROM public.guest_readings g WHERE g.claimed_profile_id=expired.id
                    OR EXISTS (SELECT 1 FROM public.readings r WHERE r.id=g.reading_id AND r.profile_id=expired.id);
                DELETE FROM public.reading_texts t USING public.readings r
                    WHERE r.id=t.reading_id AND r.profile_id=expired.id;
                DELETE FROM public.readings r WHERE r.profile_id=expired.id
                    AND NOT EXISTS (SELECT 1 FROM public.custom_orders o WHERE o.reading_id=r.id);
                UPDATE public.readings SET result_enc=''::bytea,reading_no=NULL,is_current=false,
                       tiers_exclusion=NULL,tiers_display=NULL,natal_demand=NULL,current_demand=NULL,
                       valid_until=NULL,no_recommendation=true
                    WHERE profile_id=expired.id;
                UPDATE public.cart_items SET for_profile_id=NULL,deleted_at=COALESCE(deleted_at,CURRENT_TIMESTAMP)
                    WHERE for_profile_id=expired.id;
                DELETE FROM public.wishlists WHERE for_profile_id=expired.id;
                UPDATE public.order_items SET for_profile_id=NULL WHERE for_profile_id=expired.id;
                UPDATE public.shares SET status='revoked',visibility='{}',deleted_at=COALESCE(deleted_at,CURRENT_TIMESTAMP)
                    WHERE profile_id=expired.id;
                DELETE FROM public.profiles p WHERE p.id=expired.id
                    AND NOT EXISTS (SELECT 1 FROM public.custom_orders o WHERE o.profile_id=p.id)
                    AND NOT EXISTS (SELECT 1 FROM public.readings r WHERE r.profile_id=p.id)
                    AND NOT EXISTS (SELECT 1 FROM public.shares s WHERE s.profile_id=p.id);
                UPDATE public.profiles SET remark=NULL, subject_name=NULL, relation_tag=NULL, birth_md=NULL,group_id=NULL,
                       reminder_birthday=false,reminder_change=false,purged_at=CURRENT_TIMESTAMP
                    WHERE id=expired.id;
            END LOOP;
        END
        $$;
        REVOKE ALL ON FUNCTION purge_expired_profiles() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_expired_profiles() TO role_worker
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION purge_expired_profiles();
        DROP INDEX storefront_address_retention,storefront_profile_retention,storefront_address_default;
        ALTER TABLE profiles DROP COLUMN purged_at, DROP COLUMN subject_name;
        ALTER TABLE preferences DROP COLUMN grouped;
        ALTER TABLE addresses DROP COLUMN public_id;
        ALTER TABLE profile_groups DROP COLUMN public_id
    """)
