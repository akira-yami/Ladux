"""
Idempotent performance dataset seeder & manifest generator for ladux-perf.
Requires `ladux-perf` postgres + app containers to be running and healthy.
"""
import json
import os
import subprocess
import urllib.request
import urllib.error

BASE_URL = os.environ.get("LADUX_BASE_URL", "http://localhost:18080")
PG_CONTAINER = os.environ.get("LADUX_PG_CONTAINER", "ladux-perf-postgres-1")
PG_USER = os.environ.get("PERF_DB_USER", "ladux_perf")
PG_DB = "ladux"
PERF_PASSWORD = os.environ.get("PERF_USER_PASSWORD", "PerfTest@123")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST_PATH = os.path.join(ROOT, "results", "raw", "seed-manifest.json")


def psql(sql: str) -> str:
    proc = subprocess.run(
        ["docker", "exec", "-i", PG_CONTAINER, "psql", "-U", PG_USER, "-d", PG_DB, "-v", "ON_ERROR_STOP=1", "-t", "-A"],
        input=sql,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed:\n{proc.stderr}\nSQL:\n{sql[:800]}")
    return proc.stdout.strip()


def ensure_template_user_hash() -> str:
    req = urllib.request.Request(
        f"{BASE_URL}/api/v1/auth/register",
        data=json.dumps({
            "fullName": "Perf User 001",
            "username": "perf_user_001",
            "password": PERF_PASSWORD,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            _ = resp.read()
    except urllib.error.HTTPError as e:
        if e.code not in (400, 409):
            raise
    bcrypt_hash = psql("SELECT password FROM users WHERE username = 'perf_user_001' LIMIT 1;")
    if not bcrypt_hash.startswith("$2"):
        raise RuntimeError(f"Unexpected BCrypt hash for perf_user_001: {bcrypt_hash!r}")
    # Ensure perf_user_001 has customer contact & default address
    psql("""
    UPDATE customers
    SET email = 'perf_user_001@ladux.perf.local',
        phone = '0901000001'
    WHERE user_id = (SELECT id FROM users WHERE username = 'perf_user_001')
      AND email IS NULL;
    INSERT INTO user_addresses (user_id, receiver_name, phone, street, ward, district, city, is_default)
    SELECT id, 'Perf User 001', '0901000001', '100 Duong So 1', 'Phuong 1', 'Quan 1', 'TP Ho Chi Minh', true
    FROM users u
    WHERE u.username = 'perf_user_001'
      AND NOT EXISTS (SELECT 1 FROM user_addresses ua WHERE ua.user_id = u.id);
    """)
    return bcrypt_hash


def seed_all(bcrypt_hash: str) -> None:
    sql = f"""
BEGIN;

-- 1) 200 performance customer users (perf_user_001 .. perf_user_200)
DO $$
DECLARE
    i INT;
    uid INT;
    cid_role INT;
    uname TEXT;
    uphone TEXT;
    uemail TEXT;
BEGIN
    SELECT id INTO cid_role FROM roles WHERE name = 'CUSTOMER' LIMIT 1;
    FOR i IN 2..200 LOOP
        uname := 'perf_user_' || lpad(i::text, 3, '0');
        uphone := '0901' || lpad(i::text, 6, '0');
        uemail := uname || '@ladux.perf.local';
        IF NOT EXISTS (SELECT 1 FROM users WHERE username = uname) THEN
            INSERT INTO users (username, password, is_active, token_version, auth_provider)
            VALUES (uname, '{bcrypt_hash}', true, 0, 'LOCAL')
            RETURNING id INTO uid;

            INSERT INTO user_roles (user_id, role_id) VALUES (uid, cid_role) ON CONFLICT DO NOTHING;

            INSERT INTO customers (user_id, full_name, phone, email, loyalty_points, level, total_spent)
            VALUES (uid, 'Perf Customer ' || lpad(i::text, 3, '0'), uphone, uemail, 0, 'BROWSER', 0)
            ON CONFLICT DO NOTHING;

            INSERT INTO carts (user_id) VALUES (uid) ON CONFLICT DO NOTHING;

            INSERT INTO user_addresses (user_id, receiver_name, phone, street, ward, district, city, is_default)
            VALUES (uid, 'Perf Customer ' || lpad(i::text, 3, '0'), uphone, (100 + i)::text || ' Nguyen Hue', 'Ben Nghe', 'Quan 1', 'TP Ho Chi Minh', true);
        END IF;
    END LOOP;
END $$;

-- 2) 170 additional active products + 340 active variants (total ~200 products, ~401 variants)
DO $$
DECLARE
    i INT;
    pid INT;
    b_ids INT[];
    c_ids INT[];
    col_ids INT[];
    b_id INT;
    c_id INT;
    col1 INT;
    col2 INT;
    sku_base TEXT;
    slug_base TEXT;
    p_name TEXT;
    p_price NUMERIC(15,2);
    p_disc NUMERIC(15,2);
    cpus TEXT[] := ARRAY['Intel Core i5-13420H', 'Intel Core Ultra 7 155H', 'AMD Ryzen 7 8845HS', 'Apple M3 8-Core CPU', 'Intel Core i7-13700H'];
    gpus TEXT[] := ARRAY['Intel Iris Xe Graphics', 'NVIDIA GeForce RTX 4050 6GB', 'NVIDIA GeForce RTX 4060 8GB', 'AMD Radeon 780M', 'NVIDIA GeForce RTX 4070 8GB'];
    rams TEXT[] := ARRAY['8GB', '16GB', '32GB'];
    roms TEXT[] := ARRAY['256GB SSD', '512GB SSD', '1TB SSD'];
BEGIN
    SELECT array_agg(id ORDER BY id) INTO b_ids FROM brands;
    SELECT array_agg(id ORDER BY id) INTO c_ids FROM categories WHERE is_active = true;
    SELECT array_agg(id ORDER BY id) INTO col_ids FROM colors;

    FOR i IN 1..170 LOOP
        sku_base := 'PERF-PRD-' || lpad(i::text, 4, '0');
        slug_base := 'perf-laptop-model-' || lpad(i::text, 4, '0');
        IF NOT EXISTS (SELECT 1 FROM products WHERE slug = slug_base) THEN
            b_id := b_ids[((i - 1) % array_length(b_ids, 1)) + 1];
            c_id := c_ids[((i - 1) % array_length(c_ids, 1)) + 1];
            col1 := col_ids[((i - 1) % array_length(col_ids, 1)) + 1];
            col2 := col_ids[(i % array_length(col_ids, 1)) + 1];
            p_name := CASE (i % 5)
                WHEN 0 THEN 'Laptop Gaming PerfBook Pro ' || i
                WHEN 1 THEN 'Ultrabook PerfAir Slim ' || i
                WHEN 2 THEN 'Laptop Doanh Nhan PerfThink ' || i
                WHEN 3 THEN 'Laptop Do Hoa PerfStudio ' || i
                ELSE 'Laptop Sinh Vien PerfLite ' || i
            END;
            p_price := (14000000 + ((i % 25) * 2000000))::numeric(15,2);
            p_disc := (p_price - 1500000)::numeric(15,2);

            INSERT INTO products (
                brand_id, category_id, sku, name, slug, base_price, discount_price, stock_quantity,
                description, cpu, gpu, display, battery, weight, number_of_fans, os, is_active
            ) VALUES (
                b_id, c_id, sku_base, p_name, slug_base, p_price, p_disc, 100,
                'Benchmark laptop model #' || i || ' with modern processor, NVMe SSD and IPS/OLED panel.',
                cpus[((i - 1) % 5) + 1],
                gpus[((i - 1) % 5) + 1],
                '15.6 inch FHD 144Hz IPS',
                '60 Wh',
                (1.25 + ((i % 12) * 0.1))::text || ' kg',
                (i % 2) + 1,
                'Windows 11 Home',
                true
            ) RETURNING id INTO pid;

            INSERT INTO product_images (product_id, image_url, is_primary)
            VALUES (pid, '/uploads/products/laptop-sinh-vien-lenovo-ideapad-slim-5-14.jpg', true);

            INSERT INTO product_variants (product_id, sku, color_id, ram, rom, price, discount_price, stock_quantity, is_active)
            VALUES
                (pid, sku_base || '-V1', col1, rams[((i - 1) % 3) + 1], roms[((i - 1) % 3) + 1], p_price, p_disc, 500, true),
                (pid, sku_base || '-V2', col2, rams[(i % 3) + 1], roms[(i % 3) + 1], p_price + 4000000, p_disc + 4000000, 500, true);
        END IF;
    END LOOP;
END $$;

-- 3) Dedicated concurrency & load fixture product + SKUs
DO $$
DECLARE
    pid INT;
    b_id INT;
    c_id INT;
    col_id INT;
    k INT;
    sku_code TEXT;
BEGIN
    SELECT id INTO b_id FROM brands ORDER BY id LIMIT 1;
    SELECT id INTO c_id FROM categories WHERE is_active = true ORDER BY id LIMIT 1;
    SELECT id INTO col_id FROM colors ORDER BY id LIMIT 1;

    SELECT id INTO pid FROM products WHERE slug = 'perf-benchmark-fixture-laptop' LIMIT 1;
    IF pid IS NULL THEN
        INSERT INTO products (
            brand_id, category_id, sku, name, slug, base_price, discount_price, stock_quantity,
            description, cpu, gpu, display, battery, weight, number_of_fans, os, is_active
        ) VALUES (
            b_id, c_id, 'PERF-FIXTURE-PROD', 'Laptop Ladux Perf Benchmark Edition', 'perf-benchmark-fixture-laptop',
            20000000.00, 15000000.00, 1000000,
            'Dedicated deterministic fixture product for k6 load & concurrency testing.',
            'Intel Core Ultra 7 155H', 'Intel Arc Graphics', '14.0 inch WUXGA IPS', '65 Wh', '1.35 kg', 2, 'Windows 11 Pro', true
        ) RETURNING id INTO pid;

        INSERT INTO product_images (product_id, image_url, is_primary)
        VALUES (pid, '/uploads/products/laptop-doanh-nhan-lenovo-thinkpad-x1-carbon-gen-12.jpg', true);
    END IF;

    INSERT INTO product_variants (product_id, sku, color_id, ram, rom, price, discount_price, stock_quantity, is_active)
    VALUES (pid, 'PERF-CONTENTION-SKU-01', col_id, '16GB', '512GB SSD', 15000000.00, NULL, 10, true)
    ON CONFLICT (sku) DO UPDATE SET stock_quantity = 10, is_active = true, price = 15000000.00, discount_price = NULL;

    INSERT INTO product_variants (product_id, sku, color_id, ram, rom, price, discount_price, stock_quantity, is_active)
    VALUES (pid, 'PERF-CANCEL-SKU-01', col_id, '16GB', '512GB SSD', 15000000.00, NULL, 50, true)
    ON CONFLICT (sku) DO UPDATE SET stock_quantity = 50, is_active = true, price = 15000000.00, discount_price = NULL;

    FOR k IN 1..10 LOOP
        sku_code := 'PERF-LOAD-SKU-' || lpad(k::text, 2, '0');
        INSERT INTO product_variants (product_id, sku, color_id, ram, rom, price, discount_price, stock_quantity, is_active)
        VALUES (pid, sku_code, col_id, '16GB', '512GB SSD', 20000000.00, NULL, 100000, true)
        ON CONFLICT (sku) DO UPDATE SET stock_quantity = 100000, is_active = true, price = 20000000.00, discount_price = NULL;
    END LOOP;
END $$;

-- 4) Dedicated coupons
INSERT INTO coupons (code, discount_type, discount_value, min_order_value, usage_limit, per_user_limit, used_count, expires_at, max_discount_amount)
VALUES
    ('PERFCOUPON10', 'FIXED_AMOUNT', 500000.00, 0.00, 10, 1, 0, '2027-12-31 23:59:59+00', NULL),
    ('PERFPERUSER1', 'FIXED_AMOUNT', 200000.00, 0.00, 100, 1, 0, '2027-12-31 23:59:59+00', NULL),
    ('PERFLOAD5', 'PERCENT', 5.00, 0.00, 100000, NULL, 0, '2027-12-31 23:59:59+00', 1000000.00)
ON CONFLICT (code) DO UPDATE
SET discount_type = EXCLUDED.discount_type,
    discount_value = EXCLUDED.discount_value,
    min_order_value = EXCLUDED.min_order_value,
    usage_limit = EXCLUDED.usage_limit,
    per_user_limit = EXCLUDED.per_user_limit,
    used_count = 0,
    expires_at = EXCLUDED.expires_at,
    max_discount_amount = EXCLUDED.max_discount_amount;

-- 5) 1,000 realistic reviews across products & perf users (exercises ProductMapper review-loading)
DO $$
DECLARE
    u_ids INT[];
    p_ids INT[];
    u_cnt INT;
    p_cnt INT;
    idx INT;
    uid INT;
    pid INT;
    existing_cnt INT;
BEGIN
    SELECT count(*) INTO existing_cnt FROM reviews;
    IF existing_cnt < 900 THEN
        SELECT array_agg(id ORDER BY id) INTO u_ids FROM users WHERE username LIKE 'perf_user_%';
        SELECT array_agg(id ORDER BY id) INTO p_ids FROM products WHERE is_active = true AND slug <> 'perf-benchmark-fixture-laptop';
        u_cnt := array_length(u_ids, 1);
        p_cnt := array_length(p_ids, 1);
        FOR idx IN 0..999 LOOP
            uid := u_ids[(idx % u_cnt) + 1];
            pid := p_ids[((idx / u_cnt + idx) % p_cnt) + 1];
            INSERT INTO reviews (user_id, product_id, rating, comment, created_at)
            VALUES (
                uid,
                pid,
                (idx % 5) + 1,
                'Perf benchmark review #' || idx || ': solid thermals and battery life.',
                now() - ((idx % 45) || ' days')::interval
            )
            ON CONFLICT (user_id, product_id) DO NOTHING;
        END LOOP;
    END IF;
END $$;

-- 6) 500 historical DELIVERED orders + items + payments + order_histories + 500 notifications
DO $$
DECLARE
    u_ids INT[];
    pv_rows RECORD;
    u_cnt INT;
    idx INT;
    uid INT;
    oid INT;
    vid INT;
    pid INT;
    vprice NUMERIC(15,2);
    existing_orders INT;
    existing_notifs INT;
BEGIN
    SELECT count(*) INTO existing_orders FROM orders;
    IF existing_orders < 450 THEN
        SELECT array_agg(id ORDER BY id) INTO u_ids FROM users WHERE username LIKE 'perf_user_%';
        u_cnt := array_length(u_ids, 1);
        SELECT pv.id, pv.product_id, COALESCE(pv.discount_price, pv.price) AS eff_price
        INTO pv_rows
        FROM product_variants pv
        JOIN products p ON p.id = pv.product_id
        WHERE p.slug LIKE 'perf-laptop-model-%'
        ORDER BY pv.id
        LIMIT 1;

        vid := pv_rows.id;
        pid := pv_rows.product_id;
        vprice := pv_rows.eff_price;

        FOR idx IN 1..500 LOOP
            uid := u_ids[((idx - 1) % u_cnt) + 1];
            INSERT INTO orders (
                user_id, sub_total, discount_amount, final_amount, status,
                carrier_name, shipping_receiver_name, shipping_phone, shipping_street, shipping_ward, shipping_district, shipping_city,
                shipping_fee, created_at
            ) VALUES (
                uid, vprice, 0, vprice + 30000, 'DELIVERED',
                'VNPOST', 'Perf Customer', '0901000001', '100 Nguyen Hue', 'Ben Nghe', 'Quan 1', 'TP Ho Chi Minh',
                30000, now() - ((idx % 25) || ' days')::interval
            ) RETURNING id INTO oid;

            INSERT INTO order_items (order_id, product_id, product_variant_id, quantity, price_at_purchase)
            VALUES (oid, pid, vid, 1, vprice);

            INSERT INTO order_histories (order_id, user_id, status, description, created_at)
            VALUES (oid, uid, 'DELIVERED', 'Seeded historical delivered order for benchmark', now() - ((idx % 25) || ' days')::interval);

            INSERT INTO payments (order_id, provider, amount, status, created_at)
            VALUES (oid, 'COD', vprice + 30000, 'SUCCESS', now() - ((idx % 25) || ' days')::interval);
        END LOOP;
    END IF;

    SELECT count(*) INTO existing_notifs FROM notifications;
    IF existing_notifs < 450 THEN
        SELECT array_agg(id ORDER BY id) INTO u_ids FROM users WHERE username LIKE 'perf_user_%';
        u_cnt := array_length(u_ids, 1);
        FOR idx IN 1..500 LOOP
            uid := u_ids[((idx - 1) % u_cnt) + 1];
            INSERT INTO notifications (user_id, title, message, is_read, is_deleted_by_user, type, created_at)
            VALUES (uid, 'Perf Notification #' || idx, 'Historical notification body #' || idx, (idx % 2 = 0), false, 'ORDER_STATUS', now() - (idx || ' minutes')::interval);
        END LOOP;
    END IF;
END $$;

COMMIT;

ANALYZE;
SELECT pg_stat_statements_reset();
SELECT pg_stat_reset();
"""
    psql(sql)


def export_manifest() -> dict:
    raw = psql("""
    SELECT json_build_object(
        'user_count', (SELECT count(*) FROM users WHERE username LIKE 'perf_user_%' AND is_active = true),
        'product_count', (SELECT count(*) FROM products WHERE is_active = true),
        'variant_count', (SELECT count(*) FROM product_variants WHERE is_active = true),
        'review_count', (SELECT count(*) FROM reviews),
        'order_count', (SELECT count(*) FROM orders),
        'notification_count', (SELECT count(*) FROM notifications),
        'brand_ids', (SELECT json_agg(id ORDER BY id) FROM brands),
        'category_ids', (SELECT json_agg(id ORDER BY id) FROM categories WHERE is_active = true),
        'product_ids', (SELECT json_agg(id ORDER BY id) FROM (SELECT id FROM products WHERE is_active = true AND slug <> 'perf-benchmark-fixture-laptop' ORDER BY id LIMIT 60) t),
        'fixture_product_id', (SELECT id FROM products WHERE slug = 'perf-benchmark-fixture-laptop' LIMIT 1),
        'contention_variant_id', (SELECT id FROM product_variants WHERE sku = 'PERF-CONTENTION-SKU-01' LIMIT 1),
        'cancel_variant_id', (SELECT id FROM product_variants WHERE sku = 'PERF-CANCEL-SKU-01' LIMIT 1),
        'load_variant_ids', (SELECT json_agg(id ORDER BY sku) FROM product_variants WHERE sku LIKE 'PERF-LOAD-SKU-%'),
        'perf_usernames', (SELECT json_agg(username ORDER BY username) FROM users WHERE username LIKE 'perf_user_%'),
        'coupons', json_build_object(
            'contention_10', 'PERFCOUPON10',
            'per_user_1', 'PERFPERUSER1',
            'load_5pct', 'PERFLOAD5'
        )
    )::text;
    """)
    manifest = json.loads(raw)
    os.makedirs(os.path.dirname(MANIFEST_PATH), exist_ok=True)
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


if __name__ == "__main__":
    h = ensure_template_user_hash()
    seed_all(h)
    m = export_manifest()
    print(json.dumps({
        "user_count": m["user_count"],
        "product_count": m["product_count"],
        "variant_count": m["variant_count"],
        "review_count": m["review_count"],
        "order_count": m["order_count"],
        "notification_count": m["notification_count"],
        "contention_variant_id": m["contention_variant_id"],
        "cancel_variant_id": m["cancel_variant_id"],
        "load_variant_ids": m["load_variant_ids"],
    }, indent=2))
