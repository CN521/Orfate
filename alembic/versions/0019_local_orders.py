"""Retain order payment, cancellation and aggregate inventory facts."""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE orders
            ADD COLUMN local_checkout boolean NOT NULL DEFAULT false,
            ADD COLUMN paid_at timestamptz,
            ADD COLUMN cancelled_at timestamptz,
            ADD COLUMN cancellation_reason text,
            ADD COLUMN refund_minor bigint NOT NULL DEFAULT 0 CHECK (refund_minor>=0),
            ADD COLUMN refund_at timestamptz,
            ADD COLUMN refund_reference text,
            ADD COLUMN holding_answer boolean;
        ALTER TABLE order_items ADD COLUMN paid_minor bigint CHECK (paid_minor>=0);
        ALTER TABLE webhook_events ADD COLUMN order_reference text;
        UPDATE orders o SET local_checkout=true
          WHERE EXISTS (SELECT 1 FROM checkout_quotes q WHERE q.order_id=o.id);
        CREATE INDEX local_pending_order_deadline ON orders(payment_due_at,id)
          WHERE local_checkout AND status='pending_payment' AND deleted_at IS NULL;
        CREATE INDEX guest_order_checkout_email ON orders(checkout_email_hash)
          WHERE customer_id IS NULL AND deleted_at IS NULL;

        CREATE FUNCTION public.apply_local_order_stock(order_pk bigint, restock boolean)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE order_status text;
                deadline timestamptz;
        BEGIN
            SELECT o.status,o.payment_due_at INTO order_status,deadline FROM public.orders o
              WHERE id=order_pk AND local_checkout AND type='normal' AND deleted_at IS NULL FOR UPDATE;
            IF order_status IS DISTINCT FROM (CASE WHEN restock THEN 'paid' ELSE 'pending_payment' END)
                OR NOT EXISTS (SELECT 1 FROM public.checkout_reservations WHERE order_id=order_pk)
                OR EXISTS (
                    SELECT 1 FROM public.stock_movements
                    WHERE reference_type='order' AND reference_id=order_pk
                    AND reason=CASE WHEN restock THEN 'order_cancelled' ELSE 'order_paid' END
                ) THEN RETURN false;
            END IF;
            PERFORM v.id FROM public.variants v JOIN public.checkout_reservations r ON r.variant_id=v.id
              WHERE r.order_id=order_pk ORDER BY v.id FOR UPDATE OF v;
            IF NOT restock AND (deadline IS NULL OR deadline<=clock_timestamp()) THEN RETURN false; END IF;
            IF EXISTS (
                SELECT 1 FROM public.variants v JOIN public.checkout_reservations r ON r.variant_id=v.id
                WHERE r.order_id=order_pk AND
                    (v.available_quantity IS NULL OR (NOT restock AND
                      (v.deleted_at IS NOT NULL OR v.available_quantity<r.quantity)))
            ) THEN RETURN false;
            END IF;
            INSERT INTO public.stock_movements(variant_id,quantity_delta,reason,reference_type,reference_id)
              SELECT variant_id,CASE WHEN restock THEN quantity ELSE -quantity END,
                  CASE WHEN restock THEN 'order_cancelled' ELSE 'order_paid' END,'order',order_pk
              FROM public.checkout_reservations WHERE order_id=order_pk;
            UPDATE public.variants v SET updated_at=now(),version=v.version+1,
                available_quantity=v.available_quantity+CASE WHEN restock THEN r.quantity ELSE -r.quantity END
              FROM public.checkout_reservations r WHERE r.order_id=order_pk AND r.variant_id=v.id;
            RETURN true;
        END
        $$;
        REVOKE ALL ON FUNCTION public.apply_local_order_stock(bigint,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.apply_local_order_stock(bigint,boolean) TO role_worker,role_storefront;
    """)


def downgrade():
    raise RuntimeError("Recorded payments require a snapshot to roll back")
