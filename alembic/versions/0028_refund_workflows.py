"""Connect approved cancellations and after-sales decisions to refund requests."""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE orders ADD COLUMN paid_cancel_pending boolean NOT NULL DEFAULT false;
        ALTER TABLE aftersales ADD COLUMN deferred_recovery jsonb;
        ALTER TABLE shopify_refund_requests
            DROP CONSTRAINT shopify_refund_requests_amount_minor_check,
            DROP CONSTRAINT shopify_refund_requests_state_check,
            ADD COLUMN purpose text NOT NULL DEFAULT 'refund' CHECK (purpose IN ('refund','cancel','aftersale')),
            ADD COLUMN case_id bigint REFERENCES aftersales(id),
            ADD COLUMN staff_id bigint REFERENCES staff(id),
            ADD COLUMN unit_no integer CHECK (unit_no>0),
            ADD COLUMN variant_gid text,
            ADD CHECK (amount_minor>0 OR (amount_minor=0 AND purpose='cancel')),
            ADD CHECK ((purpose='aftersale') = (case_id IS NOT NULL AND staff_id IS NOT NULL)),
            ADD CHECK ((unit_no IS NULL) = (variant_gid IS NULL)),
            ADD CHECK (state IN ('queued','sending','pending','succeeded','review','closing','close_wait','closed'));
        DROP INDEX shopify_refunds_due;
        CREATE INDEX shopify_refunds_due ON shopify_refund_requests(shop,not_before,id)
            WHERE state IN ('queued','sending','pending','closing','close_wait');
        GRANT SELECT (id,order_id,operation_key,shop,remote_order_id,amount_minor,line_id,state,
                      purpose,case_id,staff_id,unit_no,variant_gid),
              INSERT (id,order_id,operation_key,shop,remote_order_id,amount_minor,paid_minor,
                      refunded_before_minor,line_id,purpose,case_id,staff_id,unit_no,variant_gid)
            ON shopify_refund_requests TO role_storefront,role_admin;
        GRANT SELECT (shop) ON shopify_checkout_drafts TO role_admin;
        GRANT EXECUTE ON FUNCTION public.release_local_packing(bigint) TO role_worker;
        GRANT INSERT ON aftersale_events TO role_worker;
        GRANT UPDATE (status,updated_at,version) ON piece_cards TO role_worker;
        GRANT UPDATE (deleted_at,deleted_by,updated_at,version) ON piece_photos TO role_worker;
        GRANT INSERT (batch_id,location,quantity), UPDATE (quantity,updated_at,version)
            ON material_stock TO role_worker;
    """)


def downgrade():
    raise RuntimeError(
        "Refund workflow records require a database snapshot to roll back"
    )
