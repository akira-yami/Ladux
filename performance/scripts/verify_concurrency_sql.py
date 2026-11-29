"""
Verifies post-test PostgreSQL data invariants after 07-concurrency-integrity.js.
"""
import json
import os
import subprocess

PG_CONTAINER = os.environ.get("LADUX_PG_CONTAINER", "ladux-perf-postgres-1")
PG_USER = os.environ.get("PERF_DB_USER", "ladux_perf")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "results", "raw", "concurrency_db_invariants.json")


def query_json(sql: str):
    wrapped = f"SELECT row_to_json(t)::text FROM ({sql}) t;"
    proc = subprocess.run(
        ["docker", "exec", "-i", PG_CONTAINER, "psql", "-U", PG_USER, "-d", "ladux", "-t", "-A"],
        input=wrapped,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout.strip())


if __name__ == "__main__":
    invariants = query_json("""
    SELECT
      (SELECT stock_quantity FROM product_variants WHERE sku = 'PERF-CONTENTION-SKU-01') AS contention_sku_stock,
      (SELECT COUNT(*) FROM order_items oi JOIN orders o ON o.id = oi.order_id
        WHERE oi.product_variant_id = (SELECT id FROM product_variants WHERE sku = 'PERF-CONTENTION-SKU-01')
          AND o.status <> 'CANCELLED') AS contention_active_orders,
      (SELECT COUNT(*) FROM stock_movements
        WHERE product_variant_id = (SELECT id FROM product_variants WHERE sku = 'PERF-CONTENTION-SKU-01')
          AND movement_type = 'SALE_OUT') AS contention_sale_out_rows,
      (SELECT used_count FROM coupons WHERE code = 'PERFCOUPON10') AS coupon10_used_count,
      (SELECT COUNT(*) FROM orders o JOIN coupons c ON c.id = o.coupon_id
        WHERE c.code = 'PERFCOUPON10' AND o.status <> 'CANCELLED') AS coupon10_active_orders,
      (SELECT used_count FROM coupons WHERE code = 'PERFPERUSER1') AS peruser1_used_count,
      (SELECT COUNT(*) FROM orders o JOIN coupons c ON c.id = o.coupon_id
        WHERE c.code = 'PERFPERUSER1' AND o.status <> 'CANCELLED') AS peruser1_active_orders,
      (SELECT stock_quantity FROM product_variants WHERE sku = 'PERF-CANCEL-SKU-01') AS cancel_sku_stock,
      (SELECT COUNT(*) FROM stock_movements
        WHERE product_variant_id = (SELECT id FROM product_variants WHERE sku = 'PERF-CANCEL-SKU-01')) AS cancel_sku_movements,
      (SELECT deadlocks FROM pg_stat_database WHERE datname = 'ladux') AS pg_deadlocks_total,
      (SELECT COUNT(*) FROM product_variants WHERE stock_quantity < 0) AS negative_stock_rows
    """)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(invariants, f, indent=2)
    print(json.dumps(invariants, indent=2))
