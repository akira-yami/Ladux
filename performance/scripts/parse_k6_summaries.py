"""
Extracts exact summary metrics from all k6 handleSummary JSON outputs into CSV/JSON tables.
"""
import csv
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "results", "raw")


def mval(metrics, name, key):
    m = metrics.get(name, {})
    vals = m.get("values", {})
    return vals.get(key)


def summarize_load():
    files = [
        ("1_vu", "load_1vu.json"),
        ("10_vu_run1", "load_10vu_run1.json"),
        ("10_vu_run2", "load_10vu_run2.json"),
        ("50_vu_run1", "load_50vu_run1.json"),
        ("50_vu_run2", "load_50vu_run2.json"),
        ("100_vu", "load_100vu.json"),
        ("200_vu", "load_200vu.json"),
        ("stress_breakpoint", "stress_breakpoint_summary.json"),
        ("recovery_10vu", "recovery_after_stress.json"),
        ("spike_250vu", "spike_summary.json"),
        ("soak_50vu_10m", "soak_summary.json"),
        ("smoke_2vu", "smoke_summary.json"),
    ]
    rows = []
    for label, fname in files:
        fp = os.path.join(RAW, fname)
        if not os.path.exists(fp):
            continue
        d = json.load(open(fp, encoding="utf-8"))
        m = d.get("metrics", {})
        dur_ms = (d.get("state", {}).get("testRunDurationMs") or 0)
        reqs = mval(m, "http_reqs", "count") or 0
        rps = mval(m, "http_reqs", "rate") or 0
        err_rate = mval(m, "http_req_failed", "rate")
        flow_rate = mval(m, "business_flow_success", "rate")
        rows.append({
            "label": label,
            "file": fname,
            "duration_s": round(dur_ms / 1000, 1),
            "vus_max": mval(m, "vus_max", "max"),
            "http_reqs": reqs,
            "rps": round(rps, 2),
            "err_rate_pct": round((err_rate or 0) * 100, 3),
            "success_rate_pct": round((1 - (err_rate or 0)) * 100, 3),
            "business_flow_success_pct": round(flow_rate * 100, 2) if flow_rate is not None else None,
            "avg_ms": round(mval(m, "http_req_duration", "avg") or 0, 2),
            "min_ms": round(mval(m, "http_req_duration", "min") or 0, 2),
            "med_ms": round(mval(m, "http_req_duration", "med") or 0, 2),
            "p90_ms": round(mval(m, "http_req_duration", "p(90)") or 0, 2),
            "p95_ms": round(mval(m, "http_req_duration", "p(95)") or 0, 2),
            "p99_ms": round(mval(m, "http_req_duration", "p(99)") or 0, 2) if mval(m, "http_req_duration", "p(99)") is not None else None,
            "max_ms": round(mval(m, "http_req_duration", "max") or 0, 2),
            "checkout_p95_ms": round(mval(m, "checkout_duration_ms", "p(95)") or mval(m, "checkout_duration", "p(95)") or 0, 2),
            "status_2xx": mval(m, "http_status_2xx", "count"),
            "status_4xx": mval(m, "http_status_4xx", "count"),
            "status_429": mval(m, "http_status_429", "count"),
            "status_5xx": mval(m, "http_status_5xx", "count"),
            "timeouts": mval(m, "timeout_count", "count"),
        })
    if rows:
        out_csv = os.path.join(RAW, "load_summary_table.csv")
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"Wrote {out_csv} ({len(rows)} rows)")

    # Per-endpoint baseline extraction
    ep_rows = []
    for v in (1, 10, 50):
        fp = os.path.join(RAW, f"baseline_{v}vu.json")
        if not os.path.exists(fp):
            continue
        d = json.load(open(fp, encoding="utf-8"))
        m = d.get("metrics", {})
        for k, val in m.items():
            if k.startswith("ep_") and k != "ep_error_rate":
                vs = val.get("values", {})
                ep_rows.append({
                    "vus": v,
                    "endpoint": k.replace("ep_", ""),
                    "avg_ms": round(vs.get("avg") or 0, 2),
                    "med_ms": round(vs.get("med") or 0, 2),
                    "p90_ms": round(vs.get("p(90)") or 0, 2),
                    "p95_ms": round(vs.get("p(95)") or 0, 2),
                    "p99_ms": round(vs.get("p(99)") or 0, 2) if vs.get("p(99)") is not None else None,
                    "max_ms": round(vs.get("max") or 0, 2),
                })
    if ep_rows:
        out_ep = os.path.join(RAW, "endpoint_baseline_table.csv")
        with open(out_ep, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(ep_rows[0].keys()))
            w.writeheader()
            w.writerows(ep_rows)
        print(f"Wrote {out_ep} ({len(ep_rows)} rows)")


if __name__ == "__main__":
    summarize_load()
