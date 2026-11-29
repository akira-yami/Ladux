"""
Collects comprehensive Prometheus, Docker, Host, PostgreSQL, and Redis telemetry snapshots.
Usage:
  python collect_snapshot.py --label baseline_50vu
  python collect_snapshot.py --soak-poll --duration 600 --interval 15 --out results/raw/soak_timeseries.csv
"""
import argparse
import csv
import datetime
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "results", "raw")
PROM_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:19090")
PG_CONTAINER = os.environ.get("LADUX_PG_CONTAINER", "ladux-perf-postgres-1")
REDIS_CONTAINER = os.environ.get("LADUX_REDIS_CONTAINER", "ladux-perf-redis-1")
PG_USER = os.environ.get("PERF_DB_USER", "ladux_perf")


def prom_query(expr: str):
    url = f"{PROM_URL}/api/v1/query?query={urllib.parse.quote(expr)}"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") != "success":
            return None
        res = data["data"]["result"]
        if not res:
            return None
        if len(res) == 1:
            return float(res[0]["value"][1])
        return [{"metric": r["metric"], "value": float(r["value"][1])} for r in res]
    except Exception:
        return None


def docker_stats():
    out = subprocess.getoutput('docker stats --no-stream --format "{{json .}}"')
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
            if "ladux-perf" in obj.get("Name", ""):
                rows.append(obj)
        except json.JSONDecodeError:
            pass
    return rows


def psql_json(sql: str):
    wrapped = f"SELECT COALESCE(json_agg(t), '[]'::json)::text FROM ({sql}) t;"
    proc = subprocess.run(
        ["docker", "exec", "-i", PG_CONTAINER, "psql", "-U", PG_USER, "-d", "ladux", "-t", "-A"],
        input=wrapped,
        text=True,
        capture_output=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        return {"error": proc.stderr.strip()}
    txt = proc.stdout.strip()
    try:
        return json.loads(txt) if txt else []
    except json.JSONDecodeError:
        return {"raw": txt}


def redis_info():
    out = subprocess.getoutput(f"docker exec {REDIS_CONTAINER} redis-cli INFO")
    wanted = {}
    for line in out.splitlines():
        if ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            if k in {
                "used_memory",
                "used_memory_human",
                "used_memory_peak_human",
                "maxmemory",
                "connected_clients",
                "total_commands_processed",
                "keyspace_hits",
                "keyspace_misses",
                "evicted_keys",
                "expired_keys",
                "db0",
            }:
                wanted[k] = v.strip()
    hits = int(wanted.get("keyspace_hits", 0))
    misses = int(wanted.get("keyspace_misses", 0))
    wanted["hit_ratio"] = round(hits / (hits + misses), 4) if (hits + misses) > 0 else None
    wanted["total_keys"] = subprocess.getoutput(f"docker exec {REDIS_CONTAINER} redis-cli DBSIZE").strip()
    return wanted


def take_snapshot(label: str):
    os.makedirs(RAW_DIR, exist_ok=True)
    mem = psutil.virtual_memory()
    prom_metrics = {
        "jvm_heap_used_mb": (prom_query('sum(jvm_memory_used_bytes{area="heap"})') or 0) / (1024 * 1024),
        "jvm_heap_max_mb": (prom_query('sum(jvm_memory_max_bytes{area="heap"})') or 0) / (1024 * 1024),
        "jvm_nonheap_used_mb": (prom_query('sum(jvm_memory_used_bytes{area="nonheap"})') or 0) / (1024 * 1024),
        "jvm_gc_pause_count_total": prom_query("sum(jvm_gc_pause_seconds_count)"),
        "jvm_gc_pause_sum_seconds": prom_query("sum(jvm_gc_pause_seconds_sum)"),
        "jvm_threads_live": prom_query("jvm_threads_live_threads"),
        "tomcat_threads_busy": prom_query("tomcat_threads_busy_threads"),
        "tomcat_threads_current": prom_query("tomcat_threads_current_threads"),
        "tomcat_threads_max": prom_query("tomcat_threads_config_max_threads"),
        "process_cpu_usage": prom_query("process_cpu_usage"),
        "system_cpu_usage": prom_query("system_cpu_usage"),
        "hikaricp_active": prom_query("hikaricp_connections_active"),
        "hikaricp_idle": prom_query("hikaricp_connections_idle"),
        "hikaricp_pending": prom_query("hikaricp_connections_pending"),
        "hikaricp_max": prom_query("hikaricp_connections_max"),
        "hikaricp_acquire_max_s": prom_query("hikaricp_connections_acquire_seconds_max"),
        "http_rps_30s": prom_query('sum(rate(http_server_requests_seconds_count{uri!~"/actuator.*"}[30s]))'),
        "http_p95_30s": prom_query('histogram_quantile(0.95, sum(rate(http_server_requests_seconds_bucket{uri!~"/actuator.*"}[30s])) by (le))'),
        "http_active_count": prom_query("sum(http_server_requests_active_seconds_active_count)"),
        "pg_connections": prom_query('sum(pg_stat_activity_count{datname="ladux"})'),
        "pg_deadlocks": prom_query('sum(pg_stat_database_deadlocks{datname="ladux"})'),
    }

    pg_db = psql_json("""
        SELECT datname, numbackends, xact_commit, xact_rollback, blks_read, blks_hit,
               ROUND(CASE WHEN (blks_hit + blks_read) > 0 THEN blks_hit::numeric / (blks_hit + blks_read) ELSE 1 END, 4) AS buffer_hit_ratio,
               tup_returned, tup_fetched, tup_inserted, tup_updated, tup_deleted,
               deadlocks, temp_files, temp_bytes
        FROM pg_stat_database WHERE datname = 'ladux'
    """)

    pg_top_queries = psql_json("""
        SELECT LEFT(query, 240) AS query, calls,
               ROUND(total_exec_time::numeric, 2) AS total_ms,
               ROUND(mean_exec_time::numeric, 3) AS mean_ms,
               ROUND(max_exec_time::numeric, 2) AS max_ms,
               rows, shared_blks_hit, shared_blks_read
        FROM pg_stat_statements
        WHERE query NOT LIKE '%pg_stat_%'
        ORDER BY total_exec_time DESC
        LIMIT 25
    """)

    pg_tables = psql_json("""
        SELECT relname, seq_scan, seq_tup_read, idx_scan, idx_tup_fetch, n_live_tup, n_dead_tup
        FROM pg_stat_user_tables
        ORDER BY seq_scan DESC
        LIMIT 25
    """)

    pg_indexes = psql_json("""
        SELECT relname, indexrelname, idx_scan, idx_tup_read, idx_tup_fetch,
               pg_size_pretty(pg_relation_size(indexrelid)) AS idx_size
        FROM pg_stat_user_indexes
        ORDER BY idx_scan DESC
        LIMIT 40
    """)

    snap = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "label": label,
        "host": {
            "cpu_percent": psutil.cpu_percent(interval=0.5),
            "ram_used_gib": round((mem.total - mem.available) / (1024**3), 2),
            "ram_percent": mem.percent,
        },
        "prometheus": prom_metrics,
        "docker_containers": docker_stats(),
        "redis": redis_info(),
        "postgres": {
            "database": pg_db,
            "top_queries": pg_top_queries,
            "tables": pg_tables,
            "indexes": pg_indexes,
        },
    }

    out_path = os.path.join(RAW_DIR, f"snapshot_{label}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=2)
    print(f"Saved snapshot -> {out_path}")
    return snap


def soak_poll(duration_s: int, interval_s: int, out_path: str):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fields = [
        "elapsed_s", "timestamp", "host_ram_pct", "host_cpu_pct",
        "jvm_heap_used_mb", "jvm_heap_max_mb", "jvm_nonheap_mb",
        "gc_pause_count", "gc_pause_sum_s", "process_cpu", "system_cpu",
        "tomcat_busy", "tomcat_current", "hikari_active", "hikari_pending",
        "http_rps_30s", "http_p95_30s", "redis_used_mb", "redis_hit_ratio", "redis_evicted_keys"
    ]
    start = time.time()
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        while True:
            elapsed = round(time.time() - start, 1)
            mem = psutil.virtual_memory()
            rinfo = redis_info()
            row = {
                "elapsed_s": elapsed,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "host_ram_pct": mem.percent,
                "host_cpu_pct": psutil.cpu_percent(interval=None),
                "jvm_heap_used_mb": round((prom_query('sum(jvm_memory_used_bytes{area="heap"})') or 0) / (1024 * 1024), 2),
                "jvm_heap_max_mb": round((prom_query('sum(jvm_memory_max_bytes{area="heap"})') or 0) / (1024 * 1024), 2),
                "jvm_nonheap_mb": round((prom_query('sum(jvm_memory_used_bytes{area="nonheap"})') or 0) / (1024 * 1024), 2),
                "gc_pause_count": prom_query("sum(jvm_gc_pause_seconds_count)") or 0,
                "gc_pause_sum_s": round(prom_query("sum(jvm_gc_pause_seconds_sum)") or 0, 4),
                "process_cpu": round((prom_query("process_cpu_usage") or 0) * 100, 2),
                "system_cpu": round((prom_query("system_cpu_usage") or 0) * 100, 2),
                "tomcat_busy": prom_query("tomcat_threads_busy_threads") or 0,
                "tomcat_current": prom_query("tomcat_threads_current_threads") or 0,
                "hikari_active": prom_query("hikaricp_connections_active") or 0,
                "hikari_pending": prom_query("hikaricp_connections_pending") or 0,
                "http_rps_30s": round(prom_query('sum(rate(http_server_requests_seconds_count{uri!~"/actuator.*"}[30s]))') or 0, 2),
                "http_p95_30s": round((prom_query('histogram_quantile(0.95, sum(rate(http_server_requests_seconds_bucket{uri!~"/actuator.*"}[30s])) by (le))') or 0) * 1000, 2),
                "redis_used_mb": round(int(rinfo.get("used_memory", 0)) / (1024 * 1024), 2),
                "redis_hit_ratio": rinfo.get("hit_ratio"),
                "redis_evicted_keys": int(rinfo.get("evicted_keys", 0)),
            }
            w.writerow(row)
            f.flush()
            if elapsed >= duration_s:
                break
            time.sleep(interval_s)
    print(f"Soak telemetry saved -> {out_path}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--label", default="manual")
    p.add_argument("--soak-poll", action="store_true")
    p.add_argument("--duration", type=int, default=600)
    p.add_argument("--interval", type=int, default=15)
    p.add_argument("--out", default=os.path.join(RAW_DIR, "soak_timeseries.csv"))
    args = p.parse_args()
    if args.soak_poll:
        soak_poll(args.duration, args.interval, args.out)
    else:
        take_snapshot(args.label)
