-- Orfate server manual, volume 4, sections 3.2 and 3.3.

CREATE TABLE customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    orfate_customer_id text NOT NULL UNIQUE,
    shopify_customer_id text UNIQUE,
    email_hash bytea UNIQUE,
    email_enc bytea,
    phone_hash bytea UNIQUE,
    phone_enc bytea,
    display_name text,
    handle text UNIQUE,
    lang text NOT NULL DEFAULT 'en',
    onboarded_at timestamptz,
    last_login_at timestamptz,
    status text NOT NULL
);

CREATE TABLE customer_name_changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    customer_id bigint NOT NULL REFERENCES customers(id),
    field text NOT NULL,
    old_value text,
    new_value text,
    changed_at timestamptz NOT NULL
);

CREATE TABLE account_changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    type text NOT NULL,
    status text NOT NULL,
    verification_progress jsonb,
    withdrawal_token_hash bytea UNIQUE,
    effective_at timestamptz,
    cooldown_until timestamptz
);

CREATE TABLE preferences (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL UNIQUE REFERENCES customers(id),
    notifications jsonb,
    palette text,
    appearance text,
    view text
);

CREATE TABLE consents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    customer_id bigint NOT NULL REFERENCES customers(id),
    channel text,
    type text NOT NULL,
    granted boolean NOT NULL,
    recorded_at timestamptz NOT NULL,
    source text,
    text_version text
);

CREATE TABLE profile_groups (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    name text NOT NULL,
    sort_order integer NOT NULL
);

CREATE TABLE profiles (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    profile_no text NOT NULL UNIQUE,
    owner_customer_id bigint NOT NULL REFERENCES customers(id),
    is_self boolean NOT NULL,
    remark text,
    relation_tag text,
    group_id bigint REFERENCES profile_groups(id) ON DELETE SET NULL,
    source text NOT NULL CHECK (source IN ('local', 'shared', 'linked')),
    linked_share_id bigint,
    reminder_birthday boolean NOT NULL,
    reminder_change boolean NOT NULL,
    birth_md char(4)
);

CREATE TABLE births (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    profile_id bigint NOT NULL UNIQUE REFERENCES profiles(id),
    birth_enc bytea NOT NULL,
    birth_fingerprint bytea NOT NULL
);

CREATE TABLE readings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    reading_no text UNIQUE,
    profile_id bigint REFERENCES profiles(id),
    engine_version text NOT NULL,
    computed_at timestamptz NOT NULL,
    when_utc timestamptz NOT NULL,
    result_enc bytea NOT NULL,
    mode text NOT NULL,
    no_recommendation boolean NOT NULL,
    tiers_exclusion jsonb,
    tiers_display jsonb,
    natal_demand jsonb,
    current_demand jsonb,
    valid_until timestamptz,
    is_current boolean NOT NULL,
    CHECK (profile_id IS NOT NULL OR reading_no IS NULL)
);

CREATE TABLE reading_texts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    reading_id bigint NOT NULL REFERENCES readings(id),
    lang text NOT NULL DEFAULT 'en',
    body text,
    status text NOT NULL,
    model text,
    prompt_version text,
    generated_at timestamptz,
    UNIQUE (reading_id, lang)
);

CREATE TABLE guest_readings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    reading_no_hash bytea NOT NULL UNIQUE,
    reading_id bigint NOT NULL REFERENCES readings(id),
    expires_at timestamptz NOT NULL,
    claim_status text NOT NULL,
    claimed_profile_id bigint REFERENCES profiles(id)
);

CREATE TABLE recalc_counters (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    profile_id bigint NOT NULL REFERENCES profiles(id),
    month date NOT NULL,
    count integer NOT NULL CHECK (count >= 0),
    UNIQUE (profile_id, month)
);

CREATE TABLE shares (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    profile_id bigint NOT NULL REFERENCES profiles(id),
    recipient_customer_id bigint NOT NULL REFERENCES customers(id),
    status text NOT NULL,
    visibility jsonb NOT NULL,
    sync_version bigint NOT NULL
);

CREATE TABLE share_settings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL UNIQUE REFERENCES customers(id),
    allow_handle boolean NOT NULL,
    allow_email boolean NOT NULL,
    default_visibility jsonb NOT NULL
);

CREATE TABLE share_codes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    code_hash bytea NOT NULL UNIQUE,
    expiry_type text NOT NULL,
    expires_at timestamptz,
    max_uses integer,
    used_count integer NOT NULL DEFAULT 0,
    status text NOT NULL
);

CREATE TABLE addresses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    profile_id bigint NOT NULL REFERENCES profiles(id),
    address_enc bytea NOT NULL,
    city text,
    country text,
    state text,
    is_default boolean NOT NULL
);

CREATE TABLE categories (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    name text NOT NULL,
    preset_id bigint,
    shopify_category_id text
);

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    product_code text NOT NULL UNIQUE,
    shopify_product_id text UNIQUE,
    category_id bigint REFERENCES categories(id),
    attributeless boolean NOT NULL,
    published boolean NOT NULL,
    composition_id bigint,
    display_cache jsonb
);

CREATE TABLE variants (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    sku text NOT NULL UNIQUE,
    product_id bigint NOT NULL REFERENCES products(id),
    shopify_variant_id text UNIQUE,
    inventory_item_id text UNIQUE,
    price_minor bigint NOT NULL,
    currency char(3) NOT NULL,
    available_quantity integer
);

CREATE TABLE product_compositions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    product_id bigint NOT NULL REFERENCES products(id),
    wood numeric(5,2) NOT NULL,
    fire numeric(5,2) NOT NULL,
    earth numeric(5,2) NOT NULL,
    metal numeric(5,2) NOT NULL,
    water numeric(5,2) NOT NULL,
    untruncated jsonb,
    structure jsonb NOT NULL,
    references_version jsonb,
    preset_id bigint,
    preset_version_id bigint,
    share_basis text,
    code_version text NOT NULL,
    computed_at timestamptz NOT NULL,
    computed_by bigint
);

CREATE TABLE merch_rules (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    dimension text NOT NULL,
    weight numeric NOT NULL,
    starts_at timestamptz,
    ends_at timestamptz,
    status text NOT NULL
);

CREATE TABLE swatches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    swatch_no text NOT NULL UNIQUE,
    samples_xyz jsonb NOT NULL,
    input_levels jsonb,
    composition jsonb NOT NULL,
    audit jsonb,
    source_file_path text,
    created_by bigint
);

CREATE TABLE tags (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    dimension text NOT NULL,
    name text NOT NULL,
    current_version_id bigint,
    UNIQUE (dimension, name)
);

CREATE TABLE tag_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    tag_id bigint NOT NULL REFERENCES tags(id),
    revision integer NOT NULL,
    wood numeric(5,2) NOT NULL,
    fire numeric(5,2) NOT NULL,
    earth numeric(5,2) NOT NULL,
    metal numeric(5,2) NOT NULL,
    water numeric(5,2) NOT NULL,
    rationale text,
    UNIQUE (tag_id, revision)
);

CREATE TABLE components (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    component_no text NOT NULL UNIQUE,
    name text NOT NULL,
    dimension_refs jsonb NOT NULL,
    description text,
    photo_files jsonb,
    disabled boolean NOT NULL DEFAULT false
);

CREATE TABLE materials (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    component_id bigint NOT NULL REFERENCES components(id),
    specification jsonb NOT NULL,
    unit text NOT NULL,
    warning_quantity numeric
);

CREATE TABLE material_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    material_id bigint NOT NULL REFERENCES materials(id),
    supplier_id bigint,
    purchase_order_id bigint,
    unit_cost_minor bigint,
    currency char(3),
    received_on date,
    quantity numeric NOT NULL,
    swatch_id bigint REFERENCES swatches(id),
    spot_check jsonb,
    CHECK ((unit_cost_minor IS NULL) = (currency IS NULL))
);

CREATE TABLE material_stock (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    batch_id bigint NOT NULL REFERENCES material_batches(id),
    location text NOT NULL CHECK (location IN ('production', 'sample')),
    quantity numeric NOT NULL,
    UNIQUE (batch_id, location)
);

CREATE TABLE material_reservations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    custom_order_id bigint NOT NULL,
    material_id bigint NOT NULL REFERENCES materials(id),
    quantity numeric NOT NULL CHECK (quantity > 0),
    status text NOT NULL,
    expires_at timestamptz
);

CREATE TABLE presets (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    name text NOT NULL,
    current_version_id bigint
);

CREATE TABLE preset_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    preset_id bigint NOT NULL REFERENCES presets(id),
    revision integer NOT NULL,
    slots jsonb NOT NULL,
    UNIQUE (preset_id, revision)
);

CREATE TABLE suppliers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    name text NOT NULL,
    contact_enc bytea,
    location text,
    lead_time_days integer,
    minimum_order_quantity numeric,
    payment_method text,
    quality_notes text
);

CREATE TABLE purchase_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    purchase_order_no text NOT NULL UNIQUE,
    supplier_id bigint REFERENCES suppliers(id),
    status text NOT NULL,
    expected_on date
);

CREATE TABLE purchase_order_lines (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    purchase_order_id bigint NOT NULL REFERENCES purchase_orders(id),
    material_id bigint REFERENCES materials(id),
    variant_id bigint REFERENCES variants(id),
    quantity numeric NOT NULL CHECK (quantity > 0),
    unit_price_minor bigint NOT NULL,
    currency char(3) NOT NULL,
    expected_on date,
    CHECK (num_nonnulls(material_id, variant_id) = 1)
);

CREATE TABLE product_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    batch_no text NOT NULL UNIQUE,
    product_id bigint NOT NULL REFERENCES products(id),
    variant_id bigint REFERENCES variants(id),
    quantity integer NOT NULL CHECK (quantity >= 0),
    production_cost_minor bigint,
    currency char(3),
    stocked_at timestamptz NOT NULL,
    CHECK ((production_cost_minor IS NULL) = (currency IS NULL))
);

CREATE TABLE stock_movements (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    variant_id bigint REFERENCES variants(id),
    material_batch_id bigint REFERENCES material_batches(id),
    location text,
    quantity_delta numeric NOT NULL CHECK (quantity_delta <> 0),
    reason text NOT NULL,
    reference_type text,
    reference_id bigint,
    shopify_sync_status text,
    CHECK (num_nonnulls(variant_id, material_batch_id) = 1)
);

CREATE TABLE carts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint REFERENCES customers(id),
    anonymous_token_hash bytea UNIQUE,
    CHECK (num_nonnulls(customer_id, anonymous_token_hash) = 1)
);

CREATE TABLE cart_items (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    cart_id bigint NOT NULL REFERENCES carts(id),
    variant_id bigint NOT NULL REFERENCES variants(id),
    quantity integer NOT NULL CHECK (quantity > 0),
    for_profile_id bigint REFERENCES profiles(id),
    added_at timestamptz NOT NULL
);

CREATE TABLE wishlists (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    product_id bigint NOT NULL REFERENCES products(id),
    for_profile_id bigint REFERENCES profiles(id)
);

CREATE TABLE orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_no text NOT NULL UNIQUE,
    group_no text NOT NULL,
    customer_id bigint REFERENCES customers(id),
    type text NOT NULL CHECK (type IN ('normal', 'custom')),
    status text NOT NULL,
    status_times jsonb,
    subtotal_minor bigint NOT NULL,
    shipping_minor bigint NOT NULL,
    discount_minor bigint NOT NULL,
    tax_minor bigint NOT NULL,
    total_minor bigint NOT NULL,
    currency char(3) NOT NULL,
    shopify_draft_order_id text,
    shopify_order_id text,
    payment_due_at timestamptz,
    checkout_email_hash bytea,
    shipping_address_enc bytea
);

CREATE TABLE order_items (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_id bigint NOT NULL REFERENCES orders(id),
    variant_id bigint REFERENCES variants(id),
    for_profile_id bigint REFERENCES profiles(id),
    piece_id bigint,
    is_gift boolean NOT NULL,
    shopify_line_id text
);

CREATE TABLE order_addons (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_item_id bigint NOT NULL REFERENCES order_items(id),
    addon_service_id bigint NOT NULL,
    form_values_enc bytea,
    price_minor bigint NOT NULL,
    currency char(3) NOT NULL
);

CREATE TABLE addon_services (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    name text NOT NULL,
    lang text NOT NULL DEFAULT 'en',
    price_minor bigint NOT NULL,
    currency char(3) NOT NULL,
    scope jsonb,
    exclusions jsonb,
    dependencies jsonb,
    form_fields jsonb,
    enabled boolean NOT NULL
);

CREATE TABLE gift_notices (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_item_id bigint NOT NULL REFERENCES order_items(id),
    recipient_customer_id bigint REFERENCES customers(id),
    recipient_email_enc bytea,
    display_fields jsonb,
    send_at timestamptz,
    status text NOT NULL,
    send_log jsonb
);

CREATE TABLE ecards (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_item_id bigint NOT NULL REFERENCES order_items(id),
    recipient_customer_id bigint REFERENCES customers(id),
    recipient_email_enc bytea,
    display_fields jsonb,
    send_at timestamptz,
    status text NOT NULL,
    send_log jsonb
);

CREATE TABLE shipments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    order_id bigint NOT NULL REFERENCES orders(id),
    tracking_no text,
    carrier text,
    shipped_at timestamptz,
    delivered_at timestamptz,
    delivery_confirmation_method text,
    packing_evidence_ref text
);

CREATE TABLE cancel_counters (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    month date NOT NULL,
    count integer NOT NULL CHECK (count >= 0),
    UNIQUE (customer_id, month)
);

CREATE TABLE custom_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    custom_order_no text NOT NULL UNIQUE,
    profile_id bigint NOT NULL REFERENCES profiles(id),
    reading_id bigint NOT NULL REFERENCES readings(id),
    basis jsonb NOT NULL,
    category_id bigint REFERENCES categories(id),
    preferences jsonb,
    engraving text,
    status text NOT NULL,
    revision_count integer NOT NULL DEFAULT 0,
    quote_expires_at timestamptz
);

CREATE TABLE custom_designs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    custom_order_id bigint NOT NULL REFERENCES custom_orders(id),
    design_snapshot jsonb NOT NULL,
    wood numeric(5,2) NOT NULL,
    fire numeric(5,2) NOT NULL,
    earth numeric(5,2) NOT NULL,
    metal numeric(5,2) NOT NULL,
    water numeric(5,2) NOT NULL,
    evaluation jsonb NOT NULL,
    pass_line jsonb NOT NULL,
    sample_images jsonb,
    quote_minor bigint,
    currency char(3),
    CHECK ((quote_minor IS NULL) = (currency IS NULL))
);

CREATE TABLE pieces (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    piece_no text NOT NULL UNIQUE,
    product_id bigint NOT NULL REFERENCES products(id),
    product_batch_id bigint NOT NULL REFERENCES product_batches(id),
    status text NOT NULL,
    current_card_id bigint
);

CREATE TABLE piece_cards (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    piece_id bigint NOT NULL REFERENCES pieces(id),
    code_hash bytea NOT NULL UNIQUE,
    code_enc bytea NOT NULL,
    status text NOT NULL,
    bound_at timestamptz NOT NULL,
    bound_by bigint
);

CREATE TABLE holdings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    piece_id bigint NOT NULL REFERENCES pieces(id),
    owner_customer_id bigint NOT NULL REFERENCES customers(id),
    source text NOT NULL,
    giver_note text,
    started_at timestamptz NOT NULL,
    ended_at timestamptz,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);

CREATE TABLE piece_photos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    piece_id bigint NOT NULL REFERENCES pieces(id),
    shipment_id bigint REFERENCES shipments(id),
    file_id bigint NOT NULL,
    taken_at timestamptz NOT NULL
);

CREATE TABLE aftersales (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    aftersale_no text NOT NULL UNIQUE,
    order_item_id bigint NOT NULL REFERENCES order_items(id),
    type text NOT NULL,
    reason text,
    status text NOT NULL,
    inspection_result jsonb,
    disposition text,
    resolution_ref text,
    attachments jsonb
);

CREATE TABLE promo_rules (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    rule_config jsonb NOT NULL,
    public_settings jsonb,
    status text NOT NULL,
    built_in boolean NOT NULL,
    budget_minor bigint,
    used_minor bigint,
    currency char(3),
    CHECK ((budget_minor IS NULL AND used_minor IS NULL) OR currency IS NOT NULL)
);

CREATE TABLE promo_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    rule_id bigint NOT NULL REFERENCES promo_rules(id),
    executed_at timestamptz NOT NULL,
    audience_count integer,
    issued_content jsonb,
    shopify_discount_id text,
    result jsonb
);

CREATE TABLE coupons (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    customer_id bigint NOT NULL REFERENCES customers(id),
    rule_id bigint REFERENCES promo_rules(id),
    code text,
    bundle_item jsonb,
    expires_at timestamptz,
    status text NOT NULL
);

CREATE TABLE points_ledger (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    customer_id bigint NOT NULL REFERENCES customers(id),
    points_delta bigint NOT NULL CHECK (points_delta <> 0),
    reason text NOT NULL,
    order_id bigint REFERENCES orders(id),
    expires_at timestamptz
);

CREATE TABLE outreach_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    customer_id bigint NOT NULL REFERENCES customers(id),
    category text NOT NULL,
    channel text NOT NULL,
    trigger text,
    status text NOT NULL,
    recorded_at timestamptz NOT NULL
);

CREATE TABLE holiday_calendar (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    country text NOT NULL,
    state text,
    name text NOT NULL,
    holiday_on date NOT NULL
);

CREATE TABLE staff (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    account text NOT NULL UNIQUE,
    level text NOT NULL,
    supervisor_id bigint REFERENCES staff(id),
    department text,
    second_factor_method text,
    status text NOT NULL,
    frozen_by bigint REFERENCES staff(id),
    frozen_reason text
);

CREATE TABLE staff_permissions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    staff_id bigint NOT NULL REFERENCES staff(id),
    permission_key text NOT NULL,
    granted_by bigint REFERENCES staff(id),
    approved_by bigint REFERENCES staff(id),
    effective_at timestamptz NOT NULL
);

CREATE TABLE approval_rules (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    operation_key text NOT NULL,
    conditions jsonb NOT NULL,
    approval_method text NOT NULL,
    reviewer_role text,
    requirements jsonb,
    cooldown_minutes integer NOT NULL CHECK (cooldown_minutes >= 0),
    priority integer NOT NULL,
    status text NOT NULL
);

CREATE TABLE approvals (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    operation_key text NOT NULL,
    applicant_id bigint NOT NULL REFERENCES staff(id),
    target_type text NOT NULL,
    target_id bigint,
    details jsonb,
    impacts jsonb,
    reason text,
    rule_id bigint REFERENCES approval_rules(id),
    status text NOT NULL,
    reviewer_id bigint REFERENCES staff(id),
    scheduled_for timestamptz,
    executed_at timestamptz,
    expedited_by bigint REFERENCES staff(id),
    expedite_reason text,
    cancelled_by bigint REFERENCES staff(id),
    cancel_reason text,
    target_version bigint
);

CREATE TABLE change_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    occurred_at timestamptz NOT NULL,
    actor_type text NOT NULL,
    actor_id bigint,
    table_name text NOT NULL,
    record_id bigint NOT NULL,
    field_name text NOT NULL,
    old_value jsonb,
    new_value jsonb,
    reason text,
    operation_no text NOT NULL,
    batch_no text
);

CREATE TABLE operations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    operation_no text NOT NULL UNIQUE,
    batch_no text,
    actor_type text NOT NULL,
    actor_id bigint,
    type text NOT NULL,
    before_snapshot jsonb,
    external_impacts jsonb,
    status text NOT NULL
);

CREATE TABLE access_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    staff_id bigint REFERENCES staff(id),
    customer_id bigint REFERENCES customers(id),
    accessed_at timestamptz NOT NULL,
    action text NOT NULL,
    object_ref text
);

CREATE TABLE settings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    setting_key text NOT NULL UNIQUE,
    value jsonb,
    modified_by bigint REFERENCES staff(id),
    modified_at timestamptz NOT NULL
);

CREATE TABLE alerts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    type text NOT NULL,
    severity text NOT NULL,
    content text NOT NULL,
    status text NOT NULL,
    handled_by bigint REFERENCES staff(id)
);

CREATE TABLE webhook_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    event_id text NOT NULL UNIQUE,
    topic text NOT NULL,
    received_at timestamptz NOT NULL,
    status text NOT NULL,
    retry_count integer NOT NULL DEFAULT 0 CHECK (retry_count >= 0)
);

CREATE TABLE media_files (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at timestamptz,
    deleted_by bigint,
    object_path text NOT NULL UNIQUE,
    type text NOT NULL,
    record_type text,
    record_id bigint,
    visibility text NOT NULL,
    retain_until timestamptz,
    checksum text NOT NULL
);

CREATE TABLE shopify_mirror_products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_variants (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_images (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_customers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload_enc bytea NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload_enc bytea NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_returns (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload_enc bytea NOT NULL,
    fetched_at timestamptz NOT NULL
);

CREATE TABLE shopify_mirror_consents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    shopify_id text NOT NULL UNIQUE,
    payload_enc bytea NOT NULL,
    fetched_at timestamptz NOT NULL
);

-- Foreign keys to tables created later in the revision.

ALTER TABLE profiles ADD CONSTRAINT fk_profiles_linked_share_id
    FOREIGN KEY (linked_share_id) REFERENCES shares(id);

ALTER TABLE categories ADD CONSTRAINT fk_categories_preset_id
    FOREIGN KEY (preset_id) REFERENCES presets(id);

ALTER TABLE products ADD CONSTRAINT fk_products_composition_id
    FOREIGN KEY (composition_id) REFERENCES product_compositions(id);

ALTER TABLE product_compositions ADD CONSTRAINT fk_product_compositions_preset_id
    FOREIGN KEY (preset_id) REFERENCES presets(id);

ALTER TABLE product_compositions ADD CONSTRAINT fk_product_compositions_preset_version_id
    FOREIGN KEY (preset_version_id) REFERENCES preset_versions(id);

ALTER TABLE product_compositions ADD CONSTRAINT fk_product_compositions_computed_by
    FOREIGN KEY (computed_by) REFERENCES staff(id);

ALTER TABLE swatches ADD CONSTRAINT fk_swatches_created_by
    FOREIGN KEY (created_by) REFERENCES staff(id);

ALTER TABLE tags ADD CONSTRAINT fk_tags_current_version_id
    FOREIGN KEY (current_version_id) REFERENCES tag_versions(id);

ALTER TABLE material_batches ADD CONSTRAINT fk_material_batches_supplier_id
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id);

ALTER TABLE material_batches ADD CONSTRAINT fk_material_batches_purchase_order_id
    FOREIGN KEY (purchase_order_id) REFERENCES purchase_orders(id);

ALTER TABLE material_reservations ADD CONSTRAINT fk_material_reservations_custom_order_id
    FOREIGN KEY (custom_order_id) REFERENCES custom_orders(id);

ALTER TABLE presets ADD CONSTRAINT fk_presets_current_version_id
    FOREIGN KEY (current_version_id) REFERENCES preset_versions(id);

ALTER TABLE order_items ADD CONSTRAINT fk_order_items_piece_id
    FOREIGN KEY (piece_id) REFERENCES pieces(id);

ALTER TABLE order_addons ADD CONSTRAINT fk_order_addons_addon_service_id
    FOREIGN KEY (addon_service_id) REFERENCES addon_services(id);

ALTER TABLE pieces ADD CONSTRAINT fk_pieces_current_card_id
    FOREIGN KEY (current_card_id) REFERENCES piece_cards(id);

ALTER TABLE piece_cards ADD CONSTRAINT fk_piece_cards_bound_by
    FOREIGN KEY (bound_by) REFERENCES staff(id);

ALTER TABLE piece_photos ADD CONSTRAINT fk_piece_photos_file_id
    FOREIGN KEY (file_id) REFERENCES media_files(id);

-- Lookups by parent or external identifier.

CREATE INDEX ix_customer_name_changes_customer_id ON customer_name_changes (customer_id);

CREATE INDEX ix_account_changes_customer_id ON account_changes (customer_id);

CREATE INDEX ix_consents_customer_id ON consents (customer_id);

CREATE INDEX ix_profile_groups_customer_id ON profile_groups (customer_id);

CREATE INDEX ix_profiles_owner_customer_id ON profiles (owner_customer_id);

CREATE INDEX ix_profiles_group_id ON profiles (group_id);

CREATE INDEX ix_profiles_linked_share_id ON profiles (linked_share_id);

CREATE INDEX ix_readings_profile_id ON readings (profile_id);

CREATE INDEX ix_reading_texts_reading_id ON reading_texts (reading_id);

CREATE INDEX ix_guest_readings_reading_id ON guest_readings (reading_id);

CREATE INDEX ix_guest_readings_claimed_profile_id ON guest_readings (claimed_profile_id);

CREATE INDEX ix_recalc_counters_profile_id ON recalc_counters (profile_id);

CREATE INDEX ix_shares_profile_id ON shares (profile_id);

CREATE INDEX ix_shares_recipient_customer_id ON shares (recipient_customer_id);

CREATE INDEX ix_share_codes_customer_id ON share_codes (customer_id);

CREATE INDEX ix_addresses_profile_id ON addresses (profile_id);

CREATE INDEX ix_categories_preset_id ON categories (preset_id);

CREATE INDEX ix_products_category_id ON products (category_id);

CREATE INDEX ix_products_composition_id ON products (composition_id);

CREATE INDEX ix_variants_product_id ON variants (product_id);

CREATE INDEX ix_product_compositions_product_id ON product_compositions (product_id);

CREATE INDEX ix_product_compositions_preset_id ON product_compositions (preset_id);

CREATE INDEX ix_product_compositions_preset_version_id ON product_compositions (preset_version_id);

CREATE INDEX ix_product_compositions_computed_by ON product_compositions (computed_by);

CREATE INDEX ix_swatches_created_by ON swatches (created_by);

CREATE INDEX ix_tags_current_version_id ON tags (current_version_id);

CREATE INDEX ix_tag_versions_tag_id ON tag_versions (tag_id);

CREATE INDEX ix_materials_component_id ON materials (component_id);

CREATE INDEX ix_material_batches_material_id ON material_batches (material_id);

CREATE INDEX ix_material_batches_supplier_id ON material_batches (supplier_id);

CREATE INDEX ix_material_batches_purchase_order_id ON material_batches (purchase_order_id);

CREATE INDEX ix_material_batches_swatch_id ON material_batches (swatch_id);

CREATE INDEX ix_material_stock_batch_id ON material_stock (batch_id);

CREATE INDEX ix_material_reservations_custom_order_id ON material_reservations (custom_order_id);

CREATE INDEX ix_material_reservations_material_id ON material_reservations (material_id);

CREATE INDEX ix_presets_current_version_id ON presets (current_version_id);

CREATE INDEX ix_preset_versions_preset_id ON preset_versions (preset_id);

CREATE INDEX ix_purchase_orders_supplier_id ON purchase_orders (supplier_id);

CREATE INDEX ix_purchase_order_lines_purchase_order_id ON purchase_order_lines (purchase_order_id);

CREATE INDEX ix_purchase_order_lines_material_id ON purchase_order_lines (material_id);

CREATE INDEX ix_purchase_order_lines_variant_id ON purchase_order_lines (variant_id);

CREATE INDEX ix_product_batches_product_id ON product_batches (product_id);

CREATE INDEX ix_product_batches_variant_id ON product_batches (variant_id);

CREATE INDEX ix_stock_movements_variant_id ON stock_movements (variant_id);

CREATE INDEX ix_stock_movements_material_batch_id ON stock_movements (material_batch_id);

CREATE INDEX ix_carts_customer_id ON carts (customer_id);

CREATE INDEX ix_cart_items_cart_id ON cart_items (cart_id);

CREATE INDEX ix_cart_items_variant_id ON cart_items (variant_id);

CREATE INDEX ix_cart_items_for_profile_id ON cart_items (for_profile_id);

CREATE INDEX ix_wishlists_customer_id ON wishlists (customer_id);

CREATE INDEX ix_wishlists_product_id ON wishlists (product_id);

CREATE INDEX ix_wishlists_for_profile_id ON wishlists (for_profile_id);

CREATE INDEX ix_orders_customer_id ON orders (customer_id);

CREATE INDEX ix_order_items_order_id ON order_items (order_id);

CREATE INDEX ix_order_items_variant_id ON order_items (variant_id);

CREATE INDEX ix_order_items_for_profile_id ON order_items (for_profile_id);

CREATE INDEX ix_order_items_piece_id ON order_items (piece_id);

CREATE INDEX ix_order_addons_order_item_id ON order_addons (order_item_id);

CREATE INDEX ix_order_addons_addon_service_id ON order_addons (addon_service_id);

CREATE INDEX ix_gift_notices_order_item_id ON gift_notices (order_item_id);

CREATE INDEX ix_gift_notices_recipient_customer_id ON gift_notices (recipient_customer_id);

CREATE INDEX ix_ecards_order_item_id ON ecards (order_item_id);

CREATE INDEX ix_ecards_recipient_customer_id ON ecards (recipient_customer_id);

CREATE INDEX ix_shipments_order_id ON shipments (order_id);

CREATE INDEX ix_cancel_counters_customer_id ON cancel_counters (customer_id);

CREATE INDEX ix_custom_orders_profile_id ON custom_orders (profile_id);

CREATE INDEX ix_custom_orders_reading_id ON custom_orders (reading_id);

CREATE INDEX ix_custom_orders_category_id ON custom_orders (category_id);

CREATE INDEX ix_custom_designs_custom_order_id ON custom_designs (custom_order_id);

CREATE INDEX ix_pieces_product_id ON pieces (product_id);

CREATE INDEX ix_pieces_product_batch_id ON pieces (product_batch_id);

CREATE INDEX ix_pieces_current_card_id ON pieces (current_card_id);

CREATE INDEX ix_piece_cards_piece_id ON piece_cards (piece_id);

CREATE INDEX ix_piece_cards_bound_by ON piece_cards (bound_by);

CREATE INDEX ix_holdings_piece_id ON holdings (piece_id);

CREATE INDEX ix_holdings_owner_customer_id ON holdings (owner_customer_id);

CREATE INDEX ix_piece_photos_piece_id ON piece_photos (piece_id);

CREATE INDEX ix_piece_photos_shipment_id ON piece_photos (shipment_id);

CREATE INDEX ix_piece_photos_file_id ON piece_photos (file_id);

CREATE INDEX ix_aftersales_order_item_id ON aftersales (order_item_id);

CREATE INDEX ix_promo_runs_rule_id ON promo_runs (rule_id);

CREATE INDEX ix_coupons_customer_id ON coupons (customer_id);

CREATE INDEX ix_coupons_rule_id ON coupons (rule_id);

CREATE INDEX ix_points_ledger_customer_id ON points_ledger (customer_id);

CREATE INDEX ix_points_ledger_order_id ON points_ledger (order_id);

CREATE INDEX ix_outreach_log_customer_id ON outreach_log (customer_id);

CREATE INDEX ix_staff_supervisor_id ON staff (supervisor_id);

CREATE INDEX ix_staff_frozen_by ON staff (frozen_by);

CREATE INDEX ix_staff_permissions_staff_id ON staff_permissions (staff_id);

CREATE INDEX ix_staff_permissions_granted_by ON staff_permissions (granted_by);

CREATE INDEX ix_staff_permissions_approved_by ON staff_permissions (approved_by);

CREATE INDEX ix_approvals_applicant_id ON approvals (applicant_id);

CREATE INDEX ix_approvals_rule_id ON approvals (rule_id);

CREATE INDEX ix_approvals_reviewer_id ON approvals (reviewer_id);

CREATE INDEX ix_approvals_expedited_by ON approvals (expedited_by);

CREATE INDEX ix_approvals_cancelled_by ON approvals (cancelled_by);

CREATE INDEX ix_access_log_staff_id ON access_log (staff_id);

CREATE INDEX ix_access_log_customer_id ON access_log (customer_id);

CREATE INDEX ix_settings_modified_by ON settings (modified_by);

CREATE INDEX ix_alerts_handled_by ON alerts (handled_by);

CREATE UNIQUE INDEX uq_holdings_active_piece
    ON holdings (piece_id) WHERE ended_at IS NULL;

CREATE INDEX ix_orders_group_no ON orders (group_no);

CREATE INDEX ix_orders_shopify_order_id ON orders (shopify_order_id);

CREATE INDEX ix_orders_shopify_draft_order_id ON orders (shopify_draft_order_id);

CREATE INDEX ix_change_history_record ON change_history (table_name, record_id, occurred_at);

CREATE INDEX ix_change_history_operation ON change_history (operation_no);
