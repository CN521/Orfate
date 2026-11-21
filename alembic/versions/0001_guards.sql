-- Volume 4, section 3.4. Privileged application paths still hit these guards.
CREATE FUNCTION reject_ledger_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' is append-only', ERRCODE = '55000';
END;
$$;

CREATE TRIGGER change_history_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON change_history
FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_change();

CREATE TRIGGER stock_movements_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON stock_movements
FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_change();

CREATE TRIGGER points_ledger_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON points_ledger
FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_change();

CREATE TRIGGER access_log_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON access_log
FOR EACH STATEMENT EXECUTE FUNCTION reject_ledger_change();

-- Volume 4, section 3.3. Archive a swatch without changing its measured data.
CREATE FUNCTION protect_swatch_values() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (to_jsonb(NEW) - ARRAY['deleted_at', 'deleted_by', 'updated_at', 'version'])
        IS DISTINCT FROM
       (to_jsonb(OLD) - ARRAY['deleted_at', 'deleted_by', 'updated_at', 'version'])
       OR (NEW.deleted_at, NEW.deleted_by) IS NOT DISTINCT FROM (OLD.deleted_at, OLD.deleted_by)
       OR (NEW.deleted_at IS NULL) <> (NEW.deleted_by IS NULL)
       OR NEW.version <> OLD.version + 1 THEN
        RAISE EXCEPTION 'Swatch data are immutable; only archive or restore is allowed'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER swatch_values_immutable
BEFORE UPDATE ON swatches
FOR EACH ROW EXECUTE FUNCTION protect_swatch_values();
