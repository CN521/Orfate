"""Track packing picks, issued physical cards and the resulting shipment."""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE shipments
            ADD COLUMN local_packing boolean NOT NULL DEFAULT false,
            ADD COLUMN shopify_fulfillment_id text UNIQUE,
            ADD COLUMN packing_evidence_expires_at timestamptz;
        CREATE UNIQUE INDEX local_order_shipment ON shipments(order_id)
            WHERE local_packing AND deleted_at IS NULL;
        CREATE TABLE shipment_picks (
            order_item_id bigint PRIMARY KEY REFERENCES order_items(id),
            shipment_id bigint NOT NULL REFERENCES shipments(id),
            piece_id bigint NOT NULL UNIQUE REFERENCES pieces(id),
            picked_at timestamptz NOT NULL DEFAULT now(),
            picked_by bigint NOT NULL REFERENCES staff(id)
        );
        CREATE INDEX shipment_picks_shipment ON shipment_picks(shipment_id);
        CREATE TABLE issued_piece_codes (
            code_hash bytea PRIMARY KEY CHECK (octet_length(code_hash)=32),
            issued_at timestamptz NOT NULL DEFAULT now(),
            issued_by bigint NOT NULL REFERENCES staff(id)
        );
        GRANT SELECT, INSERT, DELETE ON shipment_picks TO role_admin;
        GRANT SELECT, INSERT ON issued_piece_codes TO role_admin;

        CREATE FUNCTION public.release_local_packing(order_pk bigint)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE packing_pk bigint;
        BEGIN
            SELECT s.id INTO packing_pk FROM public.orders o JOIN public.shipments s ON s.order_id=o.id
              WHERE o.id=order_pk AND o.status='paid' AND o.local_checkout AND o.deleted_at IS NULL
                 AND s.local_packing AND s.shipped_at IS NULL AND s.deleted_at IS NULL FOR UPDATE OF o,s;
            IF packing_pk IS NULL THEN RETURN; END IF;

            PERFORM p.id FROM public.pieces p JOIN public.shipment_picks x ON x.piece_id=p.id
              WHERE x.shipment_id=packing_pk ORDER BY p.id FOR UPDATE OF p;
            WITH voided AS (
                UPDATE public.piece_cards c SET status='revoked',version=c.version+1,updated_at=now()
                FROM public.shipment_picks x
                WHERE x.shipment_id=packing_pk AND c.shipment_id=packing_pk
                  AND c.piece_id=x.piece_id AND c.status='active' AND c.deleted_at IS NULL
                RETURNING c.id,c.piece_id
            ), released AS (
                UPDATE public.pieces p SET status='allocated',current_card_id=NULL,updated_at=now(),version=p.version+1
                FROM voided v WHERE p.id=v.piece_id AND p.current_card_id=v.id AND p.status='card_bound'
                RETURNING p.id
            )
            INSERT INTO public.change_history(occurred_at,actor_type,table_name,record_id,field_name,
                                              old_value,new_value,reason,operation_no)
            SELECT now(),'system','pieces',id,'status',to_jsonb('card_bound'::text),to_jsonb('allocated'::text),
                   'Unshipped order cancelled',gen_random_uuid()::text FROM released;
            DELETE FROM public.shipment_picks WHERE shipment_id=packing_pk;
            UPDATE public.shipments SET deleted_at=now(),updated_at=now(),version=version+1 WHERE id=packing_pk;
        END
        $$;
        REVOKE ALL ON FUNCTION public.release_local_packing(bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.release_local_packing(bigint) TO role_storefront;
    """)


def downgrade():
    raise RuntimeError(
        "Reverting shipment and card history requires a database snapshot"
    )
