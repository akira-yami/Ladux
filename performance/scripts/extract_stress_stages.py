"""
Queries Prometheus query_range for the last 30 minutes to extract per-stage metrics
(VUs, RPS, p95, p99, Hikari active/pending, Process CPU, JVM Heap) during stress & spike.
"""
import csv
import json
import os
import time
import urllib.parse
import urllib.request

PROM_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:19090")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_CSV = os.path.join(ROOT, "results", "raw", "prometheus_stress_spike_timeseries.csv")


def query_range(expr: str, start_ts: float, end_ts: float, step_s: int = 10):
    params = urllib.parse.urlencode({
        "query": expr,
        "start": f"{start_ts:.0f}",
        "end": f"{end_ts:.0f}",
        "step": f"{step_s}s",
    })
    url = f"{PROM_URL}/api/v1/query_range?{params}"
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    res = data.get("data", {}).get("result", [])
    if not res:
        return {}
    return {int(float(ts)): float(val) for ts, val in res[0]["values"] if val not in ("NaN", "+Inf", "-Inf")}


if __name__ == "__main__":
    end_ts = time.time()
    start_ts = end_ts - 1800  # last 30 minutes
    series = {
        "k6_vus": query_range("k6_vus", start_ts, end_ts, 10),
        "rps": query_range('sum(rate(http_server_requests_seconds_count{uri!~"/actuator.*"}[15s]))', start_ts, end_ts, 10),
        "p95_ms": query_range('1000 * histogram_quantile(0.95, sum(rate(http_server_requests_seconds_bucket{uri!~"/actuator.*"}[15s])) by (le))', start_ts, end_ts, 10),
        "p99_ms": query_range('1000 * histogram_quantile(0.99, sum(rate(http_server_requests_seconds_bucket{uri!~"/actuator.*"}[15s])) by (le))', start_ts, end_ts, 10),
        "hikari_active": query_range("hikaricp_connections_active", start_ts, end_ts, 10),
        "hikari_pending": query_range("hikaricp_connections_pending", start_ts, end_ts, 10),
        "process_cpu_pct": query_range("100 * process_cpu_usage", start_ts, end_ts, 10),
        "heap_mb": query_range('sum(jvm_memory_used_bytes{area="heap"}) / 1048576', start_ts, end_ts, 10),
    }
    all_ts = sorted(set().union(*[s.keys() for s in series.values()]))
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["ts"] + list(series.keys()))
        w.writeheader()
        for ts in all_ts:
            row = {"ts": ts}
            for k, s in series.items():
                v = s.get(ts)
                row[k] = round(v, 2) if v is not None else ""
            w.writerow(row)
    print(f"Wrote {OUT_CSV} ({len(all_ts)} points)")
