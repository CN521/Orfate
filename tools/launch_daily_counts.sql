\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout = '15s';
WITH bounds AS (
    SELECT :'window_start'::timestamptz AS first,
           :'window_end'::timestamptz AS last
), ai AS (
    SELECT
        count(*) FILTER (WHERE outcome = 'ready') AS ready,
        count(*) FILTER (WHERE outcome = 'failed') AS failed,
        count(*) FILTER (WHERE outcome = 'timeout') AS timed_out,
        count(*) FILTER (WHERE outcome NOT IN ('ready', 'failed', 'timeout')) AS in_progress
    FROM public.ai_call_logs CROSS JOIN bounds
    WHERE purpose = 'reading' AND started_at >= first AND started_at < last
)
SELECT json_build_object(
    'application_alerts', (
        SELECT count(*) FROM public.alerts CROSS JOIN bounds
        WHERE created_at >= first AND created_at < last
    ),
    'shopify_drift_opened', (
        SELECT count(*) FROM public.shopify_drift CROSS JOIN bounds
        WHERE opened_at >= first AND opened_at < last
    ),
    'shopify_sync_completed', (
        SELECT count(*) FROM public.shopify_sync_runs CROSS JOIN bounds
        WHERE finished_at >= first AND finished_at < last
    ),
    'ai_ready', ready,
    'ai_failed', failed,
    'ai_timed_out', timed_out,
    'ai_in_progress', in_progress
) FROM ai;
COMMIT;
