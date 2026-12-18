"""Add trace ledgers and an effective operation projection without changing old writes."""

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE public.trace_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            event_no uuid NOT NULL UNIQUE,
            occurred_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            request_no uuid,
            actor_type text NOT NULL CHECK (actor_type IN ('staff','customer','system','external','unknown')),
            actor_id bigint CHECK (actor_id > 0),
            session_hash bytea CHECK (octet_length(session_hash) = 32),
            network_hash bytea CHECK (octet_length(network_hash) = 32),
            device_hash bytea CHECK (octet_length(device_hash) = 32),
            credential_hash bytea CHECK (octet_length(credential_hash) = 32),
            device_context_status text NOT NULL DEFAULT 'not_applicable'
                CHECK (device_context_status IN ('captured','unavailable','not_applicable')),
            action text NOT NULL CHECK (action ~ '^[a-z][a-z0-9_.]{0,127}$'),
            result text NOT NULL CHECK (result IN ('in_progress','applied','rejected','failed','blocked','abandoned')),
            result_code text CHECK (result_code ~ '^[a-z][a-z0-9_.]{0,127}$'),
            source text NOT NULL CHECK (source IN ('admin_user','system','external','unknown')),
            operation_no text UNIQUE,
            batch_no text,
            reason_code text CHECK (reason_code ~ '^[a-z][a-z0-9_.]{0,127}$'),
            caused_by_event_id bigint REFERENCES public.trace_events(id) ON DELETE RESTRICT,
            CHECK (
                (device_context_status = 'captured' AND actor_type = 'staff'
                    AND actor_id IS NOT NULL AND session_hash IS NOT NULL)
                OR (device_context_status IN ('unavailable','not_applicable')
                    AND session_hash IS NULL AND network_hash IS NULL
                    AND device_hash IS NULL AND credential_hash IS NULL)
            )
        );
        CREATE INDEX ix_trace_event_time ON public.trace_events (occurred_at DESC, id DESC);
        CREATE INDEX ix_trace_event_actor ON public.trace_events (actor_type, actor_id, occurred_at DESC, id DESC);
        CREATE INDEX ix_trace_event_batch ON public.trace_events (batch_no) WHERE batch_no IS NOT NULL;
        CREATE INDEX ix_trace_event_request ON public.trace_events (request_no) WHERE request_no IS NOT NULL;

        CREATE TABLE public.trace_event_objects (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            event_id bigint NOT NULL REFERENCES public.trace_events(id) ON DELETE RESTRICT,
            object_type text NOT NULL CHECK (object_type ~ '^[a-z][a-z0-9_]{0,63}$'),
            object_id text NOT NULL CHECK (length(object_id) BETWEEN 1 AND 128),
            relation text NOT NULL CHECK (relation IN ('direct','reference','global')),
            field_name text CHECK (field_name ~ '^[a-z][a-z0-9_]{0,127}$'),
            change_history_id bigint REFERENCES public.change_history(id) ON DELETE RESTRICT,
            UNIQUE NULLS NOT DISTINCT (event_id, object_type, object_id, relation, field_name, change_history_id)
        );
        CREATE INDEX ix_trace_object_lookup ON public.trace_event_objects (object_type, object_id, event_id);
        CREATE INDEX ix_trace_object_history ON public.trace_event_objects (change_history_id) WHERE change_history_id IS NOT NULL;

        CREATE TABLE public.trace_event_documents (
            event_id bigint NOT NULL REFERENCES public.trace_events(id) ON DELETE RESTRICT,
            document_type text NOT NULL CHECK (document_type ~ '^[a-z][a-z0-9_]{0,63}$'),
            document_ref text NOT NULL CHECK (length(document_ref) BETWEEN 1 AND 128),
            PRIMARY KEY (event_id, document_type, document_ref)
        );
        CREATE INDEX ix_trace_document_lookup ON public.trace_event_documents (document_type, document_ref, event_id);

        CREATE TABLE public.operation_reversals (
            original_operation_no text PRIMARY KEY REFERENCES public.operations(operation_no) ON DELETE RESTRICT,
            undo_operation_no text NOT NULL REFERENCES public.operations(operation_no) ON DELETE RESTRICT
                DEFERRABLE INITIALLY DEFERRED,
            occurred_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            external_impacts jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(external_impacts) = 'array'),
            CHECK (original_operation_no <> undo_operation_no)
        );
        CREATE INDEX ix_operation_reversal_undo ON public.operation_reversals (undo_operation_no);

        CREATE VIEW public.operation_effective AS
          SELECT o.id, o.created_at,
            CASE WHEN r.original_operation_no IS NOT NULL AND o.status <> 'undone'
                THEN r.occurred_at ELSE o.updated_at END AS updated_at,
            CASE WHEN r.original_operation_no IS NOT NULL AND o.status <> 'undone'
                THEN o.version + 1 ELSE o.version END AS version,
            o.operation_no, o.batch_no, o.actor_type, o.actor_id, o.type, o.before_snapshot,
            CASE WHEN r.original_operation_no IS NOT NULL AND o.status <> 'undone'
                THEN COALESCE(o.external_impacts, '[]'::jsonb) || r.external_impacts
                ELSE o.external_impacts END AS external_impacts,
            CASE WHEN r.original_operation_no IS NOT NULL THEN 'undone' ELSE o.status END AS status
          FROM public.operations o
          LEFT JOIN public.operation_reversals r ON r.original_operation_no = o.operation_no;

        -- Device/session digests stay out of the general administration projection.
        CREATE VIEW public.admin_trace_events AS
          SELECT id, event_no, occurred_at, request_no, actor_type, actor_id, device_context_status,
                 action, result, result_code, source, operation_no, batch_no, reason_code, caused_by_event_id
          FROM public.trace_events;

        CREATE TRIGGER trace_events_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON public.trace_events
          FOR EACH STATEMENT EXECUTE FUNCTION public.reject_ledger_change();
        CREATE TRIGGER trace_event_objects_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON public.trace_event_objects
          FOR EACH STATEMENT EXECUTE FUNCTION public.reject_ledger_change();
        CREATE TRIGGER trace_event_documents_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON public.trace_event_documents
          FOR EACH STATEMENT EXECUTE FUNCTION public.reject_ledger_change();
        CREATE TRIGGER operation_reversals_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON public.operation_reversals
          FOR EACH STATEMENT EXECUTE FUNCTION public.reject_ledger_change();

        GRANT INSERT ON public.trace_events, public.trace_event_objects, public.trace_event_documents
          TO role_admin, role_worker, role_intake;
        GRANT SELECT (id) ON public.trace_events TO role_admin, role_worker, role_intake;
        GRANT SELECT (id) ON public.change_history TO role_admin, role_worker, role_intake;
        GRANT USAGE ON SEQUENCE public.trace_events_id_seq, public.trace_event_objects_id_seq
          TO role_admin, role_worker, role_intake;
        GRANT SELECT ON public.admin_trace_events, public.trace_event_objects, public.trace_event_documents TO role_admin;
        GRANT SELECT ON public.operation_effective TO role_admin, role_worker;
        GRANT INSERT ON public.operation_reversals TO role_admin;
    """)


def downgrade():
    # Deleting immutable audit records is not a routine schema downgrade.
    raise RuntimeError(
        "Trace schema rollback requires an approved compatible release or system snapshot"
    )
