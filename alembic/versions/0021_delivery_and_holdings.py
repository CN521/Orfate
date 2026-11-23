"""Track delivery confirmations, holding photographs and private claim notifications."""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE webhook_events ADD COLUMN fulfillment_status text;
        ALTER TABLE holdings
            ADD COLUMN shipment_id bigint REFERENCES shipments(id),
            ADD COLUMN giver_note_enc bytea,
            ADD COLUMN giver_profile_id bigint REFERENCES profiles(id);
        ALTER TABLE order_items ADD COLUMN buyer_gift_hidden_at timestamptz;
        CREATE INDEX local_delivery_deadlines ON shipments(shipped_at,id)
            WHERE local_packing AND shipped_at IS NOT NULL AND delivered_at IS NULL AND deleted_at IS NULL;
        CREATE TABLE holding_claim_notices (
            holding_id bigint PRIMARY KEY REFERENCES holdings(id),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT ON holding_claim_notices TO role_storefront;

        CREATE FUNCTION public.lock_holding_piece(piece_pk bigint)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.pieces WHERE id=piece_pk AND deleted_at IS NULL
                  AND status IN ('sold','held','released') FOR UPDATE
            )
        $$;
        CREATE FUNCTION public.sync_holding_piece(piece_pk bigint, customer_pk bigint)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE previous text;
                next_status text;
        BEGIN
            SELECT status INTO previous FROM public.pieces WHERE id=piece_pk AND deleted_at IS NULL FOR UPDATE;
            IF previous IS NULL OR previous NOT IN ('sold','held','released') THEN RETURN; END IF;
            next_status := CASE
                WHEN EXISTS (SELECT 1 FROM public.holdings h
                             WHERE h.piece_id=piece_pk AND h.ended_at IS NULL AND h.deleted_at IS NULL) THEN 'held'
                WHEN previous='held' THEN 'released' ELSE previous END;
            IF previous=next_status THEN RETURN; END IF;
            UPDATE public.pieces SET status=next_status,updated_at=now(),version=version+1 WHERE id=piece_pk;
            INSERT INTO public.change_history(occurred_at,actor_type,actor_id,table_name,record_id,field_name,
                                              old_value,new_value,reason,operation_no)
            VALUES (now(),CASE WHEN customer_pk IS NULL THEN 'system' ELSE 'customer' END,customer_pk,
                    'pieces',piece_pk,'status',to_jsonb(previous),to_jsonb(next_status),
                    'Holding changed',gen_random_uuid()::text);
        END
        $$;
        CREATE FUNCTION public.notify_holding_conflict(holding_pk bigint)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            WITH notice AS (
                INSERT INTO public.holding_claim_notices(holding_id)
                SELECT id FROM public.holdings WHERE id=holding_pk AND ended_at IS NULL AND deleted_at IS NULL
                ON CONFLICT DO NOTHING RETURNING holding_id
            )
            INSERT INTO public.alerts(type,severity,content,status)
            SELECT 'piece_claim_conflict','important',
                   'A registered piece had another claim attempt: ' || p.piece_no,'open'
            FROM notice n JOIN public.holdings h ON h.id=n.holding_id
            JOIN public.pieces p ON p.id=h.piece_id
        $$;
        CREATE FUNCTION public.buyer_order_card(customer_pk bigint, order_pk bigint, item_pk bigint)
        RETURNS TABLE(piece_id bigint,card_id bigint,shipment_id bigint,piece_no text,code_hash bytea,code_enc bytea)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            SELECT p.id,c.id,s.id,p.piece_no,c.code_hash,c.code_enc
            FROM public.orders o JOIN public.order_items i ON i.order_id=o.id
            JOIN public.pieces p ON p.id=i.piece_id
            JOIN public.piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
            JOIN public.shipments s ON s.id=c.shipment_id AND s.order_id=o.id
            WHERE o.id=order_pk AND i.id=item_pk AND o.customer_id=customer_pk AND o.status='delivered'
              AND o.local_checkout AND o.deleted_at IS NULL AND i.deleted_at IS NULL AND NOT i.is_gift
              AND p.deleted_at IS NULL AND p.status IN ('sold','held','released')
              AND c.status='active' AND c.deleted_at IS NULL AND s.local_packing
              AND s.delivered_at IS NOT NULL AND s.deleted_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM public.holdings h
                              WHERE h.piece_id=p.id AND h.owner_customer_id<>customer_pk
                                AND (h.shipment_id=s.id OR h.ended_at IS NULL))
        $$;
        REVOKE ALL ON FUNCTION public.lock_holding_piece(bigint),
            public.sync_holding_piece(bigint,bigint), public.notify_holding_conflict(bigint),
            public.buyer_order_card(bigint,bigint,bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.lock_holding_piece(bigint),
            public.sync_holding_piece(bigint,bigint) TO role_storefront,role_worker;
        GRANT EXECUTE ON FUNCTION public.notify_holding_conflict(bigint),
            public.buyer_order_card(bigint,bigint,bigint) TO role_storefront;
    """)


def downgrade():
    raise RuntimeError("Delivery and holding history requires a database snapshot")
