import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "results" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


def fetch_headers(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "Accept-Encoding": "gzip, deflate, br",
            "User-Agent": "LaduxPerfCheck/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read()
        lines = [f"URL: {url}", f"Status: {resp.status}", f"TransferredBytes: {len(body)}"]
        for k, v in resp.headers.items():
            lines.append(f"{k}: {v}")
        return "\n".join(lines), body


def check_frontend_headers() -> None:
    html_info, html_bytes = fetch_headers("http://localhost:5173/")
    html_text = html_bytes.decode("utf-8", errors="replace")

    js_match = re.search(r'(?:/assets/index-[^"\'\s>]+\.js)', html_text)
    css_match = re.search(r'(?:/assets/index-[^"\'\s>]+\.css)', html_text)

    sections = ["=== INDEX HTML ===", html_info]
    for label, match in [("MAIN JS BUNDLE", js_match), ("MAIN CSS BUNDLE", css_match)]:
        sections.append(f"\n=== {label} ===")
        if not match:
            sections.append("NOT_FOUND_IN_HTML")
            continue
        asset_url = f"http://localhost:5173{match.group(0)}"
        info, _ = fetch_headers(asset_url)
        sections.append(info)

    out_path = RAW_DIR / "frontend_headers.txt"
    out_path.write_text("\n".join(sections) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")


def run_psql(sql: str) -> str:
    res = subprocess.run(
        [
            "docker",
            "exec",
            "ladux-perf-postgres-1",
            "psql",
            "-U",
            "ladux_perf",
            "-d",
            "ladux",
            "-X",
            "-P",
            "pager=off",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return res.stdout


def check_orders_plan_and_indexes() -> None:
    explain_sql = (
        "EXPLAIN (ANALYZE, BUFFERS) "
        "SELECT o.id FROM orders o "
        "WHERE o.user_id = (SELECT id FROM users WHERE username = 'perf_user_001' LIMIT 1) "
        "ORDER BY o.id DESC LIMIT 10;"
    )
    explain_full_sql = (
        "EXPLAIN (ANALYZE, BUFFERS) "
        "SELECT * FROM orders o "
        "WHERE o.user_id = (SELECT id FROM users WHERE username = 'perf_user_001' LIMIT 1) "
        "ORDER BY o.id DESC LIMIT 10;"
    )
    plan1 = run_psql(explain_sql)
    plan2 = run_psql(explain_full_sql)
    out_plan = RAW_DIR / "explain_orders_id_desc.txt"
    out_plan.write_text(
        f"=== QUERY 1: ID ONLY ===\n{plan1}\n=== QUERY 2: SELECT * ===\n{plan2}\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_plan}")

    idx_sql = (
        "SELECT schemaname, tablename, indexname, indexdef "
        "FROM pg_indexes WHERE schemaname = 'public' AND tablename IN ('orders', 'users', 'products', 'product_variants', 'coupons', 'notifications', 'reviews') "
        "ORDER BY tablename, indexname;"
    )
    stat_idx_sql = (
        "SELECT relname AS table_name, indexrelname AS index_name, idx_scan, idx_tup_read, idx_tup_fetch "
        "FROM pg_stat_user_indexes "
        "WHERE schemaname = 'public' "
        "ORDER BY idx_scan ASC, relname, indexrelname;"
    )
    stat_tbl_sql = (
        "SELECT relname, seq_scan, seq_tup_read, idx_scan, idx_tup_fetch, n_live_tup, n_dead_tup, heap_blks_read, heap_blks_hit "
        "FROM pg_stat_user_tables JOIN pg_statio_user_tables USING (relid, schemaname, relname) "
        "WHERE schemaname = 'public' ORDER BY seq_tup_read DESC LIMIT 20;"
    )
    out_idx = RAW_DIR / "orders_indexes_and_unused_check.txt"
    out_idx.write_text(
        "=== PG_INDEXES ===\n"
        + run_psql(idx_sql)
        + "\n=== PG_STAT_USER_INDEXES (ASC BY idx_scan) ===\n"
        + run_psql(stat_idx_sql)
        + "\n=== PG_STAT_USER_TABLES + IO ===\n"
        + run_psql(stat_tbl_sql),
        encoding="utf-8",
    )
    print(f"Wrote {out_idx}")


if __name__ == "__main__":
    check_frontend_headers()
    check_orders_plan_and_indexes()
