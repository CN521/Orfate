CREATE VIEW public.preflight_catalog AS
WITH composition AS (
    SELECT p.product_code,p.attributeless,c.id,
        c.wood,c.fire,c.earth,c.metal,c.water,
        GREATEST(c.wood,c.fire,c.earth,c.metal,c.water) AS largest,
        LEAST(c.wood,c.fire,c.earth,c.metal,c.water)>=0
            AND c.wood+c.fire+c.earth+c.metal+c.water=100 AS valid
    FROM public.products p LEFT JOIN public.product_compositions c
        ON c.id=p.composition_id AND c.product_id=p.id
    WHERE p.published AND p.deleted_at IS NULL
)
SELECT product_code,attributeless,
    CASE WHEN attributeless THEN id IS NULL ELSE id IS NOT NULL AND valid END AS composition_ok,
    CASE WHEN valid AND NOT attributeless AND
         num_nonnulls(NULLIF(wood,largest),NULLIF(fire,largest),NULLIF(earth,largest),
                      NULLIF(metal,largest),NULLIF(water,largest))=4
    THEN CASE largest WHEN wood THEN 'wood' WHEN fire THEN 'fire' WHEN earth THEN 'earth'
        WHEN metal THEN 'metal' WHEN water THEN 'water' END END AS dominant
FROM composition;

CREATE VIEW public.preflight_pieces AS
SELECT p.piece_no,p.deleted_at IS NULL AS active,
    b.id IS NOT NULL AND b.product_id=p.product_id AND b.deleted_at IS NULL
        AND v.id IS NOT NULL AND v.product_id=p.product_id AND v.deleted_at IS NULL AS batch_ok,
    substring(p.piece_no FROM '^([A-Z][A-Z0-9]{0,15}(?:-[0-9]{1,19})?)-[0-9]{1,15}$') AS series,
    substring(p.piece_no FROM '^[A-Z][A-Z0-9]{0,15}(?:-[0-9]{1,19})?-([0-9]{1,15})$')::bigint AS number
FROM public.pieces p LEFT JOIN public.product_batches b ON b.id=p.product_batch_id
LEFT JOIN public.variants v ON v.id=b.variant_id;

CREATE VIEW public.preflight_piece_series AS
WITH counted AS (
    SELECT series,count(*) AS quantity,min(number) AS first,max(number) AS last,
        count(DISTINCT number) AS unique_numbers
    FROM public.preflight_pieces WHERE number IS NOT NULL GROUP BY series
), counters AS (
    SELECT CASE WHEN scope='global' THEN 'OF'
                WHEN split_part(scope,':',2)='global' THEN split_part(scope,':',1)
                WHEN split_part(scope,':',2)='product' THEN split_part(scope,':',1)||'-'||split_part(scope,':',3)
           END AS series,next_number
    FROM public.piece_number_counters
)
SELECT COALESCE(n.series,c.series) AS series, COALESCE(n.quantity,0) AS quantity,n.first,n.last,n.unique_numbers,
       c.next_number
FROM counted n FULL JOIN counters c ON n.series=c.series;

CREATE VIEW public.preflight_settings AS
SELECT setting_key,
    CASE setting_key
    WHEN 'emergency_stop' THEN jsonb_typeof(value)='boolean' AND value='false'
    WHEN 'pieces.numbering' THEN value='{"prefix": "OF", "by_product": false, "start_at": 1}'::jsonb
    END AS matches_initial,
    CASE WHEN setting_key='pieces.numbering' AND jsonb_typeof(value)='object'
         AND value->>'prefix' ~ '^[A-Z][A-Z0-9]{0,15}$'
         AND value->>'start_at' ~ '^[1-9][0-9]{0,14}$'
         AND jsonb_typeof(value->'by_product')='boolean'
    THEN jsonb_build_object('prefix',value->>'prefix','start_at',(value->>'start_at')::bigint,
                            'by_product',value->'by_product') END AS numbering
FROM public.settings WHERE deleted_at IS NULL AND setting_key IN ('emergency_stop','pieces.numbering');

CREATE VIEW public.preflight_approvals AS
WITH baseline(check_name,operation,conditions) AS (
    VALUES ('bulk_delete','data.bulk_delete','{}'::jsonb),
           ('bulk_price_count','price.bulk_update','{"min_count": 21}'::jsonb),
           ('bulk_price_change','price.bulk_update','{"above_change_pct": 30}'::jsonb),
           ('task_disable','task.disable','{}'::jsonb),
           ('algorithm_update','settings.algorithm','{}'::jsonb),
           ('emergency_release','emergency_stop.release','{}'::jsonb)
)
SELECT b.check_name,
    count(r.id) FILTER (WHERE r.conditions=b.conditions AND r.approval_method='role'
        AND r.reviewer_role='super_admin'
        AND r.requirements @> '{"reason_required": true, "reauth_required": true}'::jsonb) = 1 AS matches,
    count(r.id) AS active_rules
FROM baseline b LEFT JOIN public.approval_rules r
    ON r.operation_key=b.operation AND r.status='active' AND r.deleted_at IS NULL
GROUP BY b.check_name,b.conditions;

CREATE VIEW public.preflight_backups AS
SELECT setting_key,
    CASE WHEN value->>'status' IN ('ok','failed') THEN value->>'status' END AS status,
    CASE WHEN value->>'last_success_at' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(\+00:00|Z)$'
         THEN value->>'last_success_at' END AS last_success_at
FROM public.settings WHERE deleted_at IS NULL AND setting_key IN ('backup_status','media_backup_status');

CREATE VIEW public.preflight_order_retention AS
WITH units AS (
    SELECT order_id,count(*) AS quantity,count(unit_price_minor) AS priced,
           count(paid_minor) AS paid,sum(paid_minor) AS paid_total,
           bool_or(is_gift AND for_profile_id IS NULL) AS missing_recipient
    FROM public.order_items WHERE deleted_at IS NULL GROUP BY order_id
), checks AS (
    SELECT o.order_no, array_remove(ARRAY[
        CASE WHEN o.customer_id IS NULL AND o.checkout_email_hash IS NULL THEN 'guest_checkout_email' END,
        CASE WHEN o.subtotal_minor<0 OR o.shipping_minor<0 OR o.tax_minor<0 OR o.discount_minor<0
               OR o.total_minor<>o.subtotal_minor+o.shipping_minor+o.tax_minor-o.discount_minor THEN 'totals' END,
        CASE WHEN u.quantity IS NULL OR u.priced<>u.quantity THEN 'line_prices' END,
        CASE WHEN u.missing_recipient THEN 'gift_recipient' END,
        CASE WHEN o.status IN ('paid','in_production','finished_pending_confirm','shipped','in_transit','delivered')
               AND o.paid_at IS NULL THEN 'payment_time' END,
        CASE WHEN o.paid_at IS NOT NULL AND (o.shopify_order_id IS NULL OR u.paid IS DISTINCT FROM u.quantity
               OR u.paid_total IS DISTINCT FROM o.subtotal_minor-o.discount_minor) THEN 'paid_lines' END,
        CASE WHEN o.status='cancelled' AND (o.cancelled_at IS NULL OR o.cancellation_reason IS NULL)
               THEN 'cancellation' END,
        CASE WHEN o.status='cancelled' AND o.paid_at IS NOT NULL AND
               (o.refund_at IS NULL OR o.refund_reference IS NULL) THEN 'refund' END,
        CASE WHEN o.refund_minor>o.total_minor OR (o.refund_minor>0 AND
               (o.refund_at IS NULL OR o.refund_reference IS NULL)) THEN 'refund_amount' END
    ], NULL) AS missing
    FROM public.orders o LEFT JOIN units u ON u.order_id=o.id WHERE o.deleted_at IS NULL
)
SELECT order_no,missing FROM checks WHERE cardinality(missing)>0 ORDER BY order_no;

GRANT SELECT ON public.preflight_catalog,public.preflight_pieces,public.preflight_piece_series,
    public.preflight_settings,public.preflight_approvals,public.preflight_backups,
    public.preflight_order_retention TO role_readonly;
GRANT SELECT ON public.preflight_order_retention TO role_worker;
