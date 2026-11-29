\echo '=== 1. PublicCatalog STRPOS(CONCAT_WS(...)) Full-Scan Search ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT p.id, p.created_at
FROM products p
JOIN brands b ON b.id = p.brand_id
JOIN categories c ON c.id = p.category_id
WHERE p.is_active = true
  AND c.is_active = true
  AND EXISTS (
      SELECT 1 FROM product_variants v
      WHERE v.product_id = p.id
        AND v.is_active = true
        AND STRPOS(LOWER(CONCAT_WS(' ', p.name, p.cpu, p.gpu, b.name, c.name, v.ram, v.rom)), LOWER('rtx')) > 0
  )
ORDER BY p.created_at DESC, p.id DESC
LIMIT 24;

\echo '=== 2. PublicCatalog order=rating Correlated Subquery ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT p.id
FROM products p
JOIN categories c ON c.id = p.category_id
WHERE p.is_active = true
  AND c.is_active = true
  AND EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = p.id AND v.is_active = true)
ORDER BY COALESCE((SELECT AVG(r.rating) FROM reviews r WHERE r.product_id = p.id), 0) DESC, p.created_at DESC, p.id DESC
LIMIT 24;

\echo '=== 3. Discovery pg_trgm word_similarity ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT p.id
FROM products p
JOIN brands b ON b.id = p.brand_id
JOIN categories c ON c.id = p.category_id
WHERE p.is_active = true
  AND EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = p.id AND v.is_active = true)
  AND (
    lower(p.name) LIKE lower('thinkpad') || '%'
    OR lower(p.name) LIKE '%' || lower('thinkpad') || '%'
    OR word_similarity(lower('thinkpad'), lower(p.name)) >= 0.4
  )
ORDER BY
  CASE WHEN lower(p.name) LIKE lower('thinkpad') || '%' THEN 0
       WHEN lower(p.name) LIKE '%' || lower('thinkpad') || '%' THEN 1 ELSE 2 END,
  word_similarity(lower('thinkpad'), lower(p.name)) DESC,
  p.id DESC
LIMIT 8;

\echo '=== 4. SmartFit 500-SKU Eligible Variant Scan ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT pv.id, p.id, b.name, c.name, pv.price, pv.discount_price, pv.stock_quantity, pv.ram, pv.rom
FROM product_variants pv
JOIN products p ON p.id = pv.product_id
JOIN brands b ON b.id = p.brand_id
JOIN categories c ON c.id = p.category_id
WHERE pv.is_active = true
  AND p.is_active = true
  AND pv.stock_quantity > 0
  AND COALESCE(pv.discount_price, pv.price) <= 35000000
ORDER BY COALESCE(pv.discount_price, pv.price) ASC, pv.id ASC
LIMIT 500;

\echo '=== 5. Coupon perUserLimit Active Usage Count ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*)
FROM orders o
WHERE o.coupon_id = (SELECT id FROM coupons WHERE code = 'PERFPERUSER1' LIMIT 1)
  AND o.user_id = (SELECT id FROM users WHERE username = 'perf_user_001' LIMIT 1)
  AND o.status <> 'CANCELLED';

\echo '=== 6. Orders by User Paginated ==='
EXPLAIN (ANALYZE, BUFFERS)
SELECT o.id
FROM orders o
WHERE o.user_id = (SELECT id FROM users WHERE username = 'perf_user_001' LIMIT 1)
ORDER BY o.created_at DESC
LIMIT 10;
