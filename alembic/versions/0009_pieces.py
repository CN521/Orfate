"""Configurable piece sequences and narrow intake access to photograph eligible pieces."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        GRANT INSERT ON piece_number_counters TO role_admin;
        INSERT INTO settings(setting_key,value,modified_at)
        VALUES ('pieces.numbering',jsonb_build_object('prefix','OF','by_product',false,'start_at',1),now())
        ON CONFLICT(setting_key) DO NOTHING;
        CREATE INDEX ix_piece_photo_piece ON piece_photos(piece_id,id DESC) WHERE deleted_at IS NULL;

        CREATE FUNCTION intake_piece_targets(ticket bytea, candidates text[])
        RETURNS TABLE(piece_no text, piece_id bigint, piece_version bigint)
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
            SELECT p.piece_no,p.id,p.version FROM public.pieces p
            WHERE p.piece_no=ANY(candidates) AND p.status='allocated' AND p.deleted_at IS NULL
              AND (SELECT public.intake_actor(ticket)) IS NOT NULL
            ORDER BY p.id FOR SHARE OF p
        $$;
        CREATE FUNCTION intake_add_piece_photo(
            ticket bytea, batch_key text, file_key text, target bigint, media_id bigint, captured timestamptz
        ) RETURNS bigint
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
            INSERT INTO public.piece_photos(piece_id,file_id,taken_at)
            SELECT p.id,m.id,captured
            FROM public.intake_batches b JOIN public.intake_files f USING (batch_no)
            JOIN public.media_files m ON m.id=media_id AND m.object_path=f.object_path
                AND m.checksum=f.checksum AND m.type='piece_photo' AND m.visibility='private'
                AND m.record_type='piece' AND m.record_id=target AND m.deleted_at IS NULL
            JOIN public.pieces p ON p.id=target AND p.status='allocated' AND p.deleted_at IS NULL
            WHERE b.batch_no=batch_key AND f.file_no=file_key AND b.kind='piece_photo'
              AND b.staff_id=(SELECT public.intake_actor(ticket)) AND b.result IS NULL
            FOR SHARE OF p
            RETURNING id
        $$;
        REVOKE ALL ON FUNCTION intake_piece_targets(bytea,text[]) FROM PUBLIC;
        REVOKE ALL ON FUNCTION intake_add_piece_photo(bytea,text,text,bigint,bigint,timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION intake_piece_targets(bytea,text[]) TO role_intake;
        GRANT EXECUTE ON FUNCTION intake_add_piece_photo(bytea,text,text,bigint,bigint,timestamptz) TO role_intake;
        REVOKE INSERT ON piece_photos FROM role_intake;
    """)


def downgrade():
    raise RuntimeError(
        "Piece numbering rollback requires an approved database snapshot"
    )
