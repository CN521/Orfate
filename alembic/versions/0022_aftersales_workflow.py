"""Persist local after-sales decisions, customer notices and private evidence."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE aftersales
            ADD COLUMN local_case boolean NOT NULL DEFAULT false,
            ADD COLUMN reason_enc bytea,
            ADD COLUMN decision_note_enc bytea,
            ADD COLUMN inspection_note_enc bytea,
            ADD COLUMN return_carrier text,
            ADD COLUMN return_tracking text,
            ADD COLUMN outbound_carrier text,
            ADD COLUMN outbound_tracking text,
            ADD COLUMN reviewed_by bigint REFERENCES staff(id),
            ADD COLUMN review_flag boolean NOT NULL DEFAULT false,
            ADD COLUMN replacement_order_id bigint UNIQUE REFERENCES orders(id),
            ADD COLUMN refund_minor bigint NOT NULL DEFAULT 0 CHECK (refund_minor>=0),
            ADD COLUMN issue_resolution text;
        CREATE UNIQUE INDEX local_open_aftersale ON aftersales(order_item_id)
            WHERE local_case AND deleted_at IS NULL AND status NOT IN ('rejected','complete');
        CREATE TABLE aftersale_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES aftersales(id),
            state text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (case_id,state)
        );
        CREATE TABLE aftersale_evidence (
            id uuid PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES aftersales(id),
            mime text NOT NULL CHECK (mime IN ('image/jpeg','video/mp4')),
            content bytea NOT NULL,
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX aftersale_evidence_case ON aftersale_evidence(case_id);
        CREATE INDEX aftersale_evidence_expiry ON aftersale_evidence(expires_at);
        GRANT SELECT,INSERT ON aftersale_events,aftersale_evidence TO role_storefront;
        GRANT SELECT,INSERT ON aftersale_events TO role_admin;
        GRANT SELECT ON aftersale_evidence TO role_admin;
        GRANT DELETE ON aftersale_evidence TO role_worker;
        GRANT SELECT (expires_at) ON aftersale_evidence TO role_worker;

        CREATE FUNCTION public.flag_aftersale_review(case_pk bigint, threshold int)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            WITH target AS (
                SELECT a.aftersale_no,o.customer_id FROM public.aftersales a
                JOIN public.order_items i ON i.id=a.order_item_id JOIN public.orders o ON o.id=i.order_id
                WHERE a.id=case_pk AND a.local_case AND a.status='submitted' AND a.deleted_at IS NULL
            ), count_cases AS (
                SELECT t.aftersale_no,count(a.id) AS total FROM target t
                JOIN public.orders o ON o.customer_id=t.customer_id
                JOIN public.order_items i ON i.order_id=o.id
                JOIN public.aftersales a ON a.order_item_id=i.id AND a.local_case AND a.deleted_at IS NULL
                WHERE a.created_at>=now()-interval '90 days' GROUP BY t.aftersale_no
            ), new_alert AS (
                INSERT INTO public.alerts(type,severity,content,status)
                SELECT 'aftersale_frequency','important','Review frequent after-sales requests: '||aftersale_no,'open'
                FROM count_cases WHERE total=threshold+1
            )
            SELECT EXISTS (SELECT 1 FROM count_cases WHERE total>threshold)
        $$;
        REVOKE ALL ON FUNCTION public.flag_aftersale_review(bigint,int) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.flag_aftersale_review(bigint,int) TO role_storefront;
    """)


def downgrade():
    raise RuntimeError("After-sales and refund history requires a database snapshot")
