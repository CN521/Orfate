-- Grant only named tables or columns. Future tables require their own migration grants.
REVOKE ALL ON TABLE alembic_version FROM PUBLIC;

GRANT SELECT, INSERT, UPDATE ON TABLE
    customers, customer_name_changes, account_changes, preferences, consents,
    profile_groups, profiles, births, readings, reading_texts, guest_readings,
    recalc_counters, shares, share_settings, share_codes, addresses,
    carts, cart_items, wishlists, orders, order_items, order_addons,
    gift_notices, ecards, cancel_counters, custom_orders, holdings, aftersales, webhook_events
TO role_storefront;

GRANT SELECT ON TABLE
    products, variants, categories, product_compositions, merch_rules,
    shopify_mirror_products, shopify_mirror_variants, shopify_mirror_images,
    addon_services, shipments, custom_designs, pieces, piece_cards, piece_photos,
    coupons, media_files
TO role_storefront;

GRANT SELECT (id, public_settings, status) ON promo_rules TO role_storefront;
GRANT INSERT ON TABLE change_history, access_log, operations TO role_storefront;

GRANT SELECT, INSERT, UPDATE ON TABLE
    customers, customer_name_changes, account_changes, preferences, consents,
    profile_groups, profiles, births, readings, reading_texts, guest_readings,
    recalc_counters, shares, share_settings, share_codes, addresses,
    products, variants, categories, product_compositions, merch_rules,
    swatches, tags, tag_versions, components, materials, material_batches, material_stock,
    material_reservations, presets, preset_versions, suppliers, purchase_orders,
    purchase_order_lines, product_batches, carts, cart_items, wishlists, orders, order_items,
    order_addons, addon_services, gift_notices, ecards, shipments, cancel_counters,
    custom_orders, custom_designs, pieces, piece_cards, holdings, piece_photos, aftersales,
    promo_rules, promo_runs, coupons, outreach_log, holiday_calendar,
    staff, staff_permissions, approval_rules, approvals, operations, settings, alerts,
    webhook_events, media_files
TO role_admin;

GRANT SELECT ON TABLE
    shopify_mirror_products, shopify_mirror_variants, shopify_mirror_images,
    shopify_mirror_customers, shopify_mirror_orders, shopify_mirror_returns, shopify_mirror_consents
TO role_admin;

GRANT INSERT ON TABLE change_history, stock_movements, points_ledger, access_log
TO role_admin, role_worker;

GRANT INSERT ON TABLE swatches, components, materials, piece_photos TO role_intake;

GRANT SELECT ON TABLE
    categories, addon_services, holiday_calendar, staff_permissions, approval_rules,
    swatches, tags, tag_versions, components, materials, material_batches,
    material_stock, material_reservations, presets, preset_versions, suppliers,
    purchase_orders, purchase_order_lines, product_batches, custom_orders, custom_designs,
    order_addons, carts, cart_items, wishlists, cancel_counters, piece_cards, piece_photos,
    recalc_counters, share_settings
TO role_worker;

GRANT SELECT, INSERT, UPDATE ON TABLE
    customers, account_changes, consents, preferences, profiles, profile_groups,
    shares, share_codes, addresses, births, readings, reading_texts, guest_readings,
    products, variants, product_compositions, merch_rules, orders, order_items, shipments,
    gift_notices, ecards, pieces, holdings, aftersales, promo_rules, promo_runs, coupons,
    outreach_log, approvals, operations, settings, alerts, webhook_events, media_files,
    shopify_mirror_products, shopify_mirror_variants, shopify_mirror_images,
    shopify_mirror_customers, shopify_mirror_orders, shopify_mirror_returns, shopify_mirror_consents
TO role_worker;

GRANT SELECT ON TABLE categories, merch_rules, holiday_calendar TO role_readonly;
GRANT SELECT (id, product_code, category_id, attributeless, published, created_at)
    ON products TO role_readonly;
GRANT SELECT (id, product_id, sku, price_minor, currency, available_quantity)
    ON variants TO role_readonly;
GRANT SELECT (id, type, status, subtotal_minor, shipping_minor, discount_minor,
              tax_minor, total_minor, currency, created_at)
    ON orders TO role_readonly;
GRANT SELECT (id, order_id, variant_id, is_gift, created_at) ON order_items TO role_readonly;
