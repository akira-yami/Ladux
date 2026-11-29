-- V63: Hot-path indexes & denormalized product rating stats for performance optimization.

-- 1) Orders by user paginated (eliminates backward PK scan on orders_pkey)
CREATE INDEX IF NOT EXISTS idx_orders_user_id_desc
    ON orders (user_id, id DESC);

-- 2) Per-user coupon active usage check (eliminates filtering hundreds of user orders)
CREATE INDEX IF NOT EXISTS idx_orders_user_coupon_active
    ON orders (user_id, coupon_id)
    WHERE status <> 'CANCELLED';

-- 3) Denormalized rating stats on products (eliminates correlated SubPlan on order=rating)
ALTER TABLE products
    ADD COLUMN IF NOT EXISTS avg_rating DOUBLE PRECISION NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS review_count BIGINT NOT NULL DEFAULT 0;

UPDATE products p
SET avg_rating = COALESCE(r.avg_r, 0),
    review_count = COALESCE(r.cnt, 0)
FROM (
    SELECT product_id, AVG(rating)::double precision AS avg_r, COUNT(*) AS cnt
    FROM reviews
    GROUP BY product_id
) r
WHERE p.id = r.product_id;

CREATE INDEX IF NOT EXISTS idx_products_active_rating
    ON products (avg_rating DESC, id DESC)
    WHERE is_active = true;

-- 4) Sargable GIN trigram index across searchable product attributes (name, cpu, gpu)
CREATE INDEX IF NOT EXISTS idx_products_search_trgm
    ON products USING gin (
        lower(COALESCE(name, '') || ' ' || COALESCE(cpu, '') || ' ' || COALESCE(gpu, '')) gin_trgm_ops
    );
