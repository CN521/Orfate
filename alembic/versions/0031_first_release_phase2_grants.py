"""Grant points_ledger read access, add historical backfill index, and add customer deletion function."""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        GRANT SELECT ON TABLE public.points_ledger
            TO role_storefront, role_admin, role_worker, role_readonly;

        CREATE UNIQUE INDEX uq_points_ledger_historical_backfill
            ON public.points_ledger (order_id)
            WHERE order_id IS NOT NULL AND reason = 'historical_backfill';

        CREATE FUNCTION public.delete_customer_account(
            target_customer_id bigint,
            actor_kind text,
            actor_staff_id bigint,
            deletion_reason text
        ) RETURNS integer
            LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
        AS $$
        DECLARE
            cust record;
            retained_orders integer := 0;
        BEGIN
            SELECT id, orfate_customer_id, status, deleted_at
            INTO cust
            FROM public.customers
            WHERE id = target_customer_id
            FOR UPDATE;

            IF NOT FOUND OR cust.deleted_at IS NOT NULL OR cust.status = 'deleted' THEN
                RETURN -1;
            END IF;

            -- Detach foreign keys pointing to shares or profiles of this customer.
            UPDATE public.profiles
               SET linked_share_id = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE linked_share_id IN (
                 SELECT s.id FROM public.shares s
                 WHERE s.recipient_customer_id = target_customer_id
                    OR s.profile_id IN (
                        SELECT p.id FROM public.profiles p
                        WHERE p.owner_customer_id = target_customer_id
                    )
             );

            DELETE FROM public.shares
             WHERE recipient_customer_id = target_customer_id
                OR profile_id IN (
                    SELECT p.id FROM public.profiles p
                    WHERE p.owner_customer_id = target_customer_id
                );

            DELETE FROM public.share_codes WHERE customer_id = target_customer_id;
            DELETE FROM public.share_settings WHERE customer_id = target_customer_id;

            DELETE FROM public.element_reminders
             WHERE customer_id = target_customer_id
                OR profile_id IN (
                    SELECT p.id FROM public.profiles p
                    WHERE p.owner_customer_id = target_customer_id
                );
            DELETE FROM public.outreach_contacts WHERE customer_id = target_customer_id;
            UPDATE public.outreach_log
               SET provider_payload_enc = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE customer_id = target_customer_id;

            DELETE FROM public.addresses
             WHERE profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );
            DELETE FROM public.births
             WHERE profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );
            DELETE FROM public.recalc_counters
             WHERE profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );

            DELETE FROM public.guest_readings g
             WHERE g.claimed_profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             )
                OR EXISTS (
                    SELECT 1 FROM public.readings r
                    JOIN public.profiles p ON p.id = r.profile_id
                    WHERE r.id = g.reading_id AND p.owner_customer_id = target_customer_id
                );

            DELETE FROM public.reading_texts t
             USING public.readings r, public.profiles p
             WHERE t.reading_id = r.id
               AND r.profile_id = p.id
               AND p.owner_customer_id = target_customer_id;

            DELETE FROM public.readings r
             WHERE r.profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             )
               AND NOT EXISTS (
                   SELECT 1 FROM public.custom_orders co WHERE co.reading_id = r.id
               );

            UPDATE public.readings r
               SET result_enc = ''::bytea,
                   reading_no = NULL,
                   is_current = false,
                   tiers_exclusion = NULL,
                   tiers_display = NULL,
                   natal_demand = NULL,
                   current_demand = NULL,
                   valid_until = NULL,
                   no_recommendation = true,
                   updated_at = CURRENT_TIMESTAMP,
                   version = r.version + 1
             WHERE r.profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );

            DELETE FROM public.cart_items
             WHERE cart_id IN (SELECT id FROM public.carts WHERE customer_id = target_customer_id)
                OR for_profile_id IN (
                    SELECT p.id FROM public.profiles p
                    WHERE p.owner_customer_id = target_customer_id
                );
            DELETE FROM public.carts WHERE customer_id = target_customer_id;
            DELETE FROM public.wishlists
             WHERE customer_id = target_customer_id
                OR for_profile_id IN (
                    SELECT p.id FROM public.profiles p
                    WHERE p.owner_customer_id = target_customer_id
                );
            DELETE FROM public.storefront_restock_requests WHERE customer_id = target_customer_id;
            DELETE FROM public.preferences WHERE customer_id = target_customer_id;
            DELETE FROM public.consents WHERE customer_id = target_customer_id;
            DELETE FROM public.account_changes WHERE customer_id = target_customer_id;
            DELETE FROM public.customer_name_changes WHERE customer_id = target_customer_id;
            DELETE FROM public.customer_profile_requests WHERE customer_id = target_customer_id;
            DELETE FROM public.cancel_counters WHERE customer_id = target_customer_id;

            UPDATE public.order_items
               SET for_profile_id = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE for_profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );

            UPDATE public.holdings
               SET giver_profile_id = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE giver_profile_id IN (
                 SELECT p.id FROM public.profiles p
                 WHERE p.owner_customer_id = target_customer_id
             );

            UPDATE public.holdings
               SET ended_at = COALESCE(ended_at, CURRENT_TIMESTAMP),
                   giver_note = NULL,
                   giver_note_enc = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE owner_customer_id = target_customer_id;

            UPDATE public.gift_notices
               SET recipient_customer_id = NULL,
                   recipient_email_enc = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE recipient_customer_id = target_customer_id;

            UPDATE public.ecards
               SET recipient_customer_id = NULL,
                   recipient_email_enc = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE recipient_customer_id = target_customer_id;

            DELETE FROM public.profiles p
             WHERE p.owner_customer_id = target_customer_id
               AND NOT EXISTS (SELECT 1 FROM public.custom_orders co WHERE co.profile_id = p.id)
               AND NOT EXISTS (SELECT 1 FROM public.readings r WHERE r.profile_id = p.id);

            UPDATE public.profiles
               SET remark = NULL,
                   subject_name = NULL,
                   relation_tag = NULL,
                   birth_md = NULL,
                   group_id = NULL,
                   reminder_birthday = false,
                   reminder_change = false,
                   deleted_at = COALESCE(deleted_at, CURRENT_TIMESTAMP),
                   purged_at = CURRENT_TIMESTAMP,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE owner_customer_id = target_customer_id;

            DELETE FROM public.profile_groups WHERE customer_id = target_customer_id;

            UPDATE public.coupons
               SET status = 'revoked',
                   deleted_at = COALESCE(deleted_at, CURRENT_TIMESTAMP),
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE customer_id = target_customer_id;

            -- Retain financial order facts for statutory/tax compliance, stripping all PII.
            UPDATE public.checkout_quotes
               SET details_enc = NULL
             WHERE order_id IN (
                 SELECT id FROM public.orders WHERE customer_id = target_customer_id
             );

            UPDATE public.orders
               SET checkout_email_hash = NULL,
                   checkout_email_enc = NULL,
                   shipping_address_enc = NULL,
                   payment_url_enc = NULL,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE customer_id = target_customer_id;
            GET DIAGNOSTICS retained_orders = ROW_COUNT;

            UPDATE public.customers
               SET shopify_customer_id = NULL,
                   email_hash = NULL,
                   email_enc = NULL,
                   phone_hash = NULL,
                   phone_enc = NULL,
                   display_name = NULL,
                   handle = NULL,
                   status = 'deleted',
                   deleted_at = CURRENT_TIMESTAMP,
                   deleted_by = actor_staff_id,
                   updated_at = CURRENT_TIMESTAMP,
                   version = version + 1
             WHERE id = target_customer_id;

            INSERT INTO public.access_log (staff_id, customer_id, accessed_at, action, object_ref)
            VALUES (
                actor_staff_id,
                target_customer_id,
                CURRENT_TIMESTAMP,
                CASE WHEN actor_kind = 'staff' THEN 'admin.customer.delete' ELSE 'customer.self.delete' END,
                cust.orfate_customer_id
            );

            RETURN retained_orders;
        END
        $$;

        REVOKE ALL ON FUNCTION public.delete_customer_account(bigint, text, bigint, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.delete_customer_account(bigint, text, bigint, text)
            TO role_storefront, role_admin;
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION IF EXISTS public.delete_customer_account(bigint, text, bigint, text);
        DROP INDEX IF EXISTS public.uq_points_ledger_historical_backfill;
        REVOKE SELECT ON TABLE public.points_ledger
            FROM role_storefront, role_admin, role_worker, role_readonly;
    """)
