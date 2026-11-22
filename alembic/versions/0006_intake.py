"""Add expiring intake credentials and private batch staging."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE intake_tokens (
            digest bytea PRIMARY KEY, staff_id bigint NOT NULL REFERENCES staff(id),
            staff_version bigint NOT NULL, expires_at timestamptz NOT NULL
        );
        CREATE INDEX ix_intake_tokens_staff ON intake_tokens(staff_id);
        CREATE FUNCTION intake_actor(ticket bytea) RETURNS bigint
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
            SELECT s.id FROM public.intake_tokens t JOIN public.staff s ON s.id=t.staff_id
            WHERE t.digest=ticket AND t.expires_at>clock_timestamp()
              AND s.version=t.staff_version AND s.status='active' AND s.deleted_at IS NULL
              AND (s.level='super_admin' OR EXISTS (
                SELECT 1 FROM public.staff_permissions p WHERE p.staff_id=s.id
                AND p.permission_key='intake.submit' AND p.deleted_at IS NULL
                AND p.effective_at<=clock_timestamp()
              )) FOR SHARE OF s
        $$;
        REVOKE ALL ON FUNCTION intake_actor(bytea) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION intake_actor(bytea) TO role_intake;
        GRANT SELECT, INSERT, DELETE ON intake_tokens TO role_admin;
        CREATE TABLE intake_batches (
            batch_no text PRIMARY KEY, staff_id bigint NOT NULL REFERENCES staff(id),
            kind text NOT NULL CHECK (kind IN ('color','component','piece_photo')),
            version integer NOT NULL DEFAULT 1, entries jsonb NOT NULL DEFAULT '[]',
            preview_digest text, result jsonb, created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE intake_files (
            batch_no text NOT NULL REFERENCES intake_batches(batch_no),
            file_no text NOT NULL, checksum text NOT NULL, object_path text NOT NULL,
            PRIMARY KEY(batch_no, file_no)
        );
        GRANT SELECT, INSERT, UPDATE ON intake_batches TO role_intake;
        GRANT SELECT, INSERT ON intake_files TO role_intake;
        CREATE TABLE material_batch_color_links (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            version bigint NOT NULL DEFAULT 1,
            material_batch_id bigint NOT NULL UNIQUE REFERENCES material_batches(id),
            swatch_id bigint NOT NULL REFERENCES swatches(id),
            samples_xyz jsonb NOT NULL
        );
        GRANT SELECT, INSERT ON material_batch_color_links TO role_intake;
        GRANT SELECT ON material_batch_color_links TO role_admin;
        GRANT USAGE ON SEQUENCE material_batch_color_links_id_seq TO role_intake;
        CREATE FUNCTION intake_color_target(candidate bigint) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.material_batches b JOIN public.purchase_receipts r ON r.material_batch_id=b.id
                WHERE b.id=candidate AND b.deleted_at IS NULL AND b.swatch_id IS NULL AND r.color_status='measure'
                AND NOT EXISTS (SELECT 1 FROM public.material_batch_color_links l WHERE l.material_batch_id=b.id)
            )
        $$;
        REVOKE ALL ON FUNCTION intake_color_target(bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION intake_color_target(bigint) TO role_intake;
        GRANT SELECT ON swatches, tags, tag_versions, components, materials, media_files TO role_intake;
        GRANT INSERT ON media_files, change_history, operations TO role_intake;
        GRANT USAGE ON SEQUENCE media_files_id_seq, change_history_id_seq, operations_id_seq TO role_intake;
    """)


def downgrade():
    raise RuntimeError("Intake rollback requires an approved database snapshot")
