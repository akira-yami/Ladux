"""
Generates 7 high-DPI PNG performance & audit charts using Pillow + numpy (2x supersampled + LANCZOS).
Reads strictly from measured raw outputs under performance/results/raw/.
"""
import csv
import json
import math
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "results", "raw")
CHARTS = os.path.join(ROOT, "results", "charts")
os.makedirs(CHARTS, exist_ok=True)

SCALE = 2
W, H = 1200 * SCALE, 700 * SCALE

# Try crisp Windows system fonts (Arial / Segoe UI / Consolas)
def load_font(size, bold=False):
    candidates = [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size * SCALE)
    return ImageFont.load_default()

F_TITLE = load_font(20, bold=True)
F_SUB = load_font(12, bold=False)
F_AXIS = load_font(11, bold=False)
F_LABEL = load_font(11, bold=True)
F_SMALL = load_font(10, bold=False)

BG = (248, 250, 252)
CARD = (255, 255, 255)
GRID = (226, 232, 240)
INK = (15, 23, 42)
MUTED = (100, 116, 139)
BLUE = (37, 99, 235)
TEAL = (13, 148, 136)
AMBER = (217, 119, 6)
RED = (220, 38, 38)
PURPLE = (124, 58, 237)
SLATE = (71, 85, 105)
GREEN = (22, 163, 74)


def new_canvas(title, subtitle):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([24 * SCALE, 20 * SCALE, W - 24 * SCALE, H - 20 * SCALE], radius=12 * SCALE, fill=CARD, outline=GRID, width=2)
    d.text((48 * SCALE, 36 * SCALE), title, font=F_TITLE, fill=INK)
    d.text((48 * SCALE, 66 * SCALE), subtitle, font=F_SUB, fill=MUTED)
    return img, d


def save_chart(img, filename):
    out = os.path.join(CHARTS, filename)
    small = img.resize((1200, 700), Image.Resampling.LANCZOS)
    small.save(out, format="PNG", optimize=True)
    print(f"Saved chart -> {out}")


def load_csv(name):
    fp = os.path.join(RAW, name)
    with open(fp, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def draw_legend(d, items, x0, y0):
    cx = x0
    for label, color in items:
        d.rectangle([cx, y0 + 3 * SCALE, cx + 14 * SCALE, y0 + 13 * SCALE], fill=color)
        d.text((cx + 20 * SCALE, y0), label, font=F_AXIS, fill=INK)
        bbox = d.textbbox((0, 0), label, font=F_AXIS)
        cx += (bbox[2] - bbox[0]) + 42 * SCALE


def chart_01_latency_vs_vus():
    rows = {r["label"]: r for r in load_csv("load_summary_table.csv")}
    pts = [
        ("1 VU", rows["1_vu"]),
        ("10 VUs (avg)", rows["10_vu_run1"]),
        ("50 VUs (avg)", rows["50_vu_run1"]),
        ("100 VUs", rows["100_vu"]),
        ("200 VUs", rows["200_vu"]),
        ("Stress (to 1000)", rows["stress_breakpoint"]),
        ("Recovery (10)", rows["recovery_10vu"]),
    ]
    # Average repeat runs for 10 & 50 cleanly
    def avg_runs(k1, k2, col):
        return (float(rows[k1][col]) + float(rows[k2][col])) / 2.0

    img, d = new_canvas(
        "API Latency Percentiles Across Load Levels (Log Scale)",
        "Measured with k6 (avg, med, p90, p95, p99) | SLO target p95 <= 500 ms",
    )
    x0, y0, x1, y1 = 100 * SCALE, 130 * SCALE, W - 60 * SCALE, H - 90 * SCALE
    # Log scale 5 ms to 10000 ms
    min_log, max_log = math.log10(5), math.log10(10000)

    def y_for(val):
        v = max(5.0, min(10000.0, float(val)))
        frac = (math.log10(v) - min_log) / (max_log - min_log)
        return y1 - frac * (y1 - y0)

    for tick in [5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000]:
        yy = y_for(tick)
        col = (254, 202, 202) if tick == 500 else GRID
        w_line = 3 if tick == 500 else 1
        d.line([(x0, yy), (x1, yy)], fill=col, width=w_line)
        d.text((38 * SCALE, yy - 8 * SCALE), f"{tick} ms", font=F_SMALL, fill=RED if tick == 500 else MUTED)
    d.text((x1 - 140 * SCALE, y_for(500) - 18 * SCALE), "SLO p95 = 500 ms", font=F_LABEL, fill=RED)

    labels = ["1 VU", "10 VUs", "50 VUs", "100 VUs", "200 VUs", "Stress (1000)", "Recovery (10)"]
    series_defs = [
        ("med_ms", "Median (p50)", TEAL),
        ("avg_ms", "Average", BLUE),
        ("p90_ms", "p90", AMBER),
        ("p95_ms", "p95", RED),
        ("p99_ms", "p99", PURPLE),
    ]
    draw_legend(d, [(lbl, col) for _, lbl, col in series_defs], 100 * SCALE, 98 * SCALE)

    xs = [x0 + i * (x1 - x0) / (len(labels) - 1) for i in range(len(labels))]
    for i, lbl in enumerate(labels):
        d.line([(xs[i], y0), (xs[i], y1)], fill=(241, 245, 249), width=1)
        bbox = d.textbbox((0, 0), lbl, font=F_LABEL)
        d.text((xs[i] - (bbox[2] - bbox[0]) / 2, y1 + 14 * SCALE), lbl, font=F_LABEL, fill=INK)

    for col_name, _, color in series_defs:
        coords = []
        for i in range(len(labels)):
            if i == 1:
                val = avg_runs("10_vu_run1", "10_vu_run2", col_name)
            elif i == 2:
                val = avg_runs("50_vu_run1", "50_vu_run2", col_name)
            else:
                val = float(pts[i][1][col_name])
            coords.append((xs[i], y_for(val), val))
        for j in range(len(coords) - 1):
            d.line([(coords[j][0], coords[j][1]), (coords[j + 1][0], coords[j + 1][1])], fill=color, width=3 * SCALE)
        for cx, cy, val in coords:
            r = 5 * SCALE
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color, outline=CARD, width=2)
            if col_name == "p95_ms":
                d.text((cx - 18 * SCALE, cy - 20 * SCALE), f"{val:.0f}", font=F_SMALL, fill=RED)

    save_chart(img, "01-latency-vs-vus.png")


def chart_02_throughput_errors_vs_vus():
    rows = {r["label"]: r for r in load_csv("load_summary_table.csv")}
    items = [
        ("1 VU", float(rows["1_vu"]["rps"]), float(rows["1_vu"]["p95_ms"])),
        ("10 VUs", (float(rows["10_vu_run1"]["rps"]) + float(rows["10_vu_run2"]["rps"])) / 2, (float(rows["10_vu_run1"]["p95_ms"]) + float(rows["10_vu_run2"]["p95_ms"])) / 2),
        ("50 VUs", (float(rows["50_vu_run1"]["rps"]) + float(rows["50_vu_run2"]["rps"])) / 2, (float(rows["50_vu_run1"]["p95_ms"]) + float(rows["50_vu_run2"]["p95_ms"])) / 2),
        ("100 VUs\n(Knee)", float(rows["100_vu"]["rps"]), float(rows["100_vu"]["p95_ms"])),
        ("200 VUs\n(Saturated)", float(rows["200_vu"]["rps"]), float(rows["200_vu"]["p95_ms"])),
        ("Stress\n(to 1000)", float(rows["stress_breakpoint"]["rps"]), float(rows["stress_breakpoint"]["p95_ms"])),
        ("Spike\n(250 VUs)", float(rows["spike_250vu"]["rps"]), float(rows["spike_250vu"]["p95_ms"])),
        ("Recovery\n(10 VUs)", float(rows["recovery_10vu"]["rps"]), float(rows["recovery_10vu"]["p95_ms"])),
    ]
    img, d = new_canvas(
        "Throughput (RPS) vs p95 Latency & Degradation Knee",
        "Note: 0.00% HTTP errors across all tests; throughput peaks/plateaus around 100 VUs due to HikariCP(15) queueing",
    )
    x0, y0, x1, y1 = 90 * SCALE, 130 * SCALE, W - 90 * SCALE, H - 95 * SCALE
    max_rps = 650.0
    max_p95 = 2000.0
    for tick in [0, 150, 300, 450, 600]:
        yy = y1 - (tick / max_rps) * (y1 - y0)
        d.line([(x0, yy), (x1, yy)], fill=GRID, width=1)
        d.text((38 * SCALE, yy - 8 * SCALE), f"{tick} rps", font=F_SMALL, fill=BLUE)
    for tick in [0, 500, 1000, 1500, 2000]:
        yy = y1 - (tick / max_p95) * (y1 - y0)
        d.text((x1 + 8 * SCALE, yy - 8 * SCALE), f"{tick} ms", font=F_SMALL, fill=RED)

    draw_legend(d, [("Avg Throughput (RPS)", BLUE), ("p95 Latency (ms)", RED)], 90 * SCALE, 98 * SCALE)
    slot_w = (x1 - x0) / len(items)
    bar_w = slot_w * 0.45
    line_pts = []
    for i, (lbl, rps, p95) in enumerate(items):
        cx = x0 + (i + 0.5) * slot_w
        bh = (rps / max_rps) * (y1 - y0)
        bx0, bx1 = cx - bar_w / 2, cx + bar_w / 2
        by0 = y1 - bh
        bar_col = TEAL if "Knee" in lbl else (AMBER if "Saturated" in lbl else BLUE)
        d.rounded_rectangle([bx0, by0, bx1, y1], radius=4 * SCALE, fill=bar_col)
        d.text((cx - 20 * SCALE, by0 - 18 * SCALE), f"{rps:.0f}", font=F_LABEL, fill=bar_col)
        py = y1 - min(p95, max_p95) / max_p95 * (y1 - y0)
        line_pts.append((cx, py, p95))
        for li, line_txt in enumerate(lbl.split("\n")):
            bbox = d.textbbox((0, 0), line_txt, font=F_SMALL)
            d.text((cx - (bbox[2] - bbox[0]) / 2, y1 + (10 + li * 15) * SCALE), line_txt, font=F_SMALL, fill=INK)

    for j in range(len(line_pts) - 1):
        d.line([(line_pts[j][0], line_pts[j][1]), (line_pts[j + 1][0], line_pts[j + 1][1])], fill=RED, width=3 * SCALE)
    for cx, py, p95 in line_pts:
        r = 5 * SCALE
        d.ellipse([cx - r, py - r, cx + r, py + r], fill=RED, outline=CARD, width=2)
        d.text((cx + 8 * SCALE, py - 14 * SCALE), f"{p95:.0f}ms", font=F_SMALL, fill=RED)

    save_chart(img, "02-throughput-errors-vs-vus.png")


def chart_03_endpoint_baseline_p95():
    rows = load_csv("endpoint_baseline_table.csv")
    by_ep = {}
    for r in rows:
        by_ep.setdefault(r["endpoint"], {})[int(r["vus"])] = float(r["p95_ms"])
    eps = sorted(by_ep.keys(), key=lambda e: by_ep[e].get(50, 0), reverse=True)

    img, d = new_canvas(
        "Per-Endpoint Baseline p95 Latency (1, 10, 50 VUs)",
        "Uncached search/discovery/SmartFit/orders dominate latency; Redis-cached facets & brands stay under 75 ms at 50 VUs",
    )
    x0, y0, x1, y1 = 190 * SCALE, 130 * SCALE, W - 60 * SCALE, H - 70 * SCALE
    max_v = 340.0
    for tick in [0, 50, 100, 150, 200, 250, 300]:
        xx = x0 + (tick / max_v) * (x1 - x0)
        d.line([(xx, y0), (xx, y1)], fill=GRID, width=1)
        d.text((xx - 14 * SCALE, y1 + 10 * SCALE), f"{tick} ms", font=F_SMALL, fill=MUTED)

    draw_legend(d, [("1 VU", TEAL), ("10 VUs", BLUE), ("50 VUs", RED)], x0, 98 * SCALE)
    row_h = (y1 - y0) / len(eps)
    bh = row_h * 0.24
    for i, ep in enumerate(eps):
        cy = y0 + (i + 0.5) * row_h
        d.text((38 * SCALE, cy - 8 * SCALE), ep, font=F_LABEL, fill=INK)
        for j, (vu, col) in enumerate([(1, TEAL), (10, BLUE), (50, RED)]):
            val = by_ep[ep].get(vu, 0)
            by = cy + (j - 1) * (bh + 2 * SCALE) - bh / 2
            bw = (val / max_v) * (x1 - x0)
            d.rectangle([x0, by, x0 + bw, by + bh], fill=col)
            if vu == 50:
                d.text((x0 + bw + 6 * SCALE, by - 2 * SCALE), f"{val:.1f} ms", font=F_SMALL, fill=RED)

    save_chart(img, "03-endpoint-baseline-p95.png")


def safe_float(val):
    if val is None or val == "":
        return None
    try:
        x = float(val)
        return None if math.isnan(x) or math.isinf(x) else x
    except (ValueError, TypeError):
        return None


def chart_04_saturation_hikari_cpu_heap():
    nice = ["50 VUs", "100 VUs", "200 VUs", "Stress Peak", "Spike 250", "Recovery 10"]
    snaps = {
        k: json.load(open(os.path.join(RAW, f"snapshot_{k}.json"), encoding="utf-8"))
        for k in ["load_50vu", "load_100vu", "load_200vu", "stress_peak", "spike", "recovery"]
    }
    ts_rows = load_csv("prometheus_stress_spike_timeseries.csv")

    def window_peaks(ts_min, ts_max):
        w = [r for r in ts_rows if ts_min <= int(r["ts"]) <= ts_max]
        return {
            "cpu": max((safe_float(r["process_cpu_pct"]) or 0.0) for r in w) if w else 0.0,
            "heap_mb": max((safe_float(r["heap_mb"]) or 0.0) for r in w) if w else 0.0,
            "hikari_active": max((safe_float(r["hikari_active"]) or 0.0) for r in w) if w else 0.0,
            "hikari_pending": max((safe_float(r["hikari_pending"]) or 0.0) for r in w) if w else 0.0,
        }

    # Exact Prometheus scrape windows from prometheus_stress_spike_timeseries.csv:
    # 50 VUs load: <=1795972975; 100 VUs load: 1795973005..1795973045; 200 VUs load: 1795973085..1795973125
    # Stress (to 1000 VUs): 1795973335..1795973655; Spike (250 VUs): 1795973755..1795973835
    stress_pk = window_peaks(1795973335, 1795973655)
    spike_pk = window_peaks(1795973755, 1795973835)
    load100_pk = window_peaks(1795973005, 1795973045)
    load200_pk = window_peaks(1795973085, 1795973125)

    stages = [
        ("50 VUs", snaps["load_50vu"]["prometheus"]["process_cpu_usage"] * 100.0, snaps["load_50vu"]["prometheus"]["jvm_heap_used_mb"] / 500.0 * 100.0, snaps["load_50vu"]["prometheus"]["hikaricp_active"] / 15.0 * 100.0, 0.0),
        ("100 VUs", snaps["load_100vu"]["prometheus"]["process_cpu_usage"] * 100.0, snaps["load_100vu"]["prometheus"]["jvm_heap_used_mb"] / 500.0 * 100.0, load100_pk["hikari_active"] / 15.0 * 100.0, load100_pk["hikari_pending"]),
        ("200 VUs", snaps["load_200vu"]["prometheus"]["process_cpu_usage"] * 100.0, snaps["load_200vu"]["prometheus"]["jvm_heap_used_mb"] / 500.0 * 100.0, load200_pk["hikari_active"] / 15.0 * 100.0, load200_pk["hikari_pending"]),
        ("Stress Peak", stress_pk["cpu"], stress_pk["heap_mb"] / 500.0 * 100.0, stress_pk["hikari_active"] / 15.0 * 100.0, stress_pk["hikari_pending"]),
        ("Spike 250", spike_pk["cpu"], spike_pk["heap_mb"] / 500.0 * 100.0, spike_pk["hikari_active"] / 15.0 * 100.0, spike_pk["hikari_pending"]),
        ("Recovery 10", snaps["recovery"]["prometheus"]["process_cpu_usage"] * 100.0, snaps["recovery"]["prometheus"]["jvm_heap_used_mb"] / 500.0 * 100.0, snaps["recovery"]["prometheus"]["hikaricp_active"] / 15.0 * 100.0, snaps["recovery"]["prometheus"]["hikaricp_pending"]),
    ]

    img, d = new_canvas(
        "Resource Saturation Across Load, Stress, Spike & Recovery",
        "HikariCP (max=15) hits 100% saturation & queues up to 155 threads while JVM Heap (max 500 MB) and CPU stay bounded",
    )
    x0, y0, x1, y1 = 80 * SCALE, 135 * SCALE, W - 70 * SCALE, H - 85 * SCALE
    draw_legend(d, [("Process CPU (%)", BLUE), ("JVM Heap (% of 500MB)", TEAL), ("Peak Hikari Active (% of 15)", AMBER), ("Peak Pending Threads (top)", RED)], 80 * SCALE, 98 * SCALE)

    for pct in [0, 25, 50, 75, 100]:
        yy = y1 - (pct / 100.0) * (y1 - y0)
        d.line([(x0, yy), (x1, yy)], fill=GRID, width=1)
        d.text((34 * SCALE, yy - 8 * SCALE), f"{pct}%", font=F_SMALL, fill=MUTED)

    slot_w = (x1 - x0) / len(stages)
    bw = slot_w * 0.2
    for i, (lbl, cpu, heap_pct, hik_pct, pend) in enumerate(stages):
        cpu = min(100.0, cpu)
        heap_pct = min(100.0, heap_pct)
        hik_pct = min(100.0, hik_pct)
        cx = x0 + (i + 0.5) * slot_w
        for j, (val, col) in enumerate([(cpu, BLUE), (heap_pct, TEAL), (hik_pct, AMBER)]):
            bx = cx + (j - 1.5) * (bw + 3 * SCALE)
            bh = (val / 100.0) * (y1 - y0)
            d.rectangle([bx, y1 - bh, bx + bw, y1], fill=col)
            d.text((bx, y1 - bh - 15 * SCALE), f"{val:.0f}%", font=F_SMALL, fill=col)
        d.text((cx - 32 * SCALE, y0 - 18 * SCALE), f"Pend:{pend:.0f}", font=F_LABEL, fill=RED if pend > 0 else TEAL)
        bbox = d.textbbox((0, 0), lbl, font=F_LABEL)
        d.text((cx - (bbox[2] - bbox[0]) / 2, y1 + 12 * SCALE), lbl, font=F_LABEL, fill=INK)

    save_chart(img, "04-saturation-hikari-cpu-heap.png")


def chart_05_soak_stability():
    rows = load_csv("soak_timeseries.csv")
    img, d = new_canvas(
        "10-Minute Soak Test Stability (50 VUs Sustained)",
        "Tracks JVM Heap (GC sawtooth), API p95 Latency, Throughput (RPS), and Redis Cache Hit Ratio over ~645s",
    )
    panels = [
        ("JVM Heap Used (MB) & Process CPU (%)", 120 * SCALE, 280 * SCALE),
        ("API p95 Latency (ms) & Throughput (RPS)", 305 * SCALE, 465 * SCALE),
        ("Redis Cache Hit Ratio (%)", 490 * SCALE, 635 * SCALE),
    ]
    x0, x1 = 90 * SCALE, W - 70 * SCALE
    xs = [safe_float(r["elapsed_s"]) or 0.0 for r in rows]
    max_x = max(xs) if xs else 600.0

    def x_for(t):
        return x0 + (t / max_x) * (x1 - x0)

    def plot_series(vals, ymin, ymax, py0, py1, color):
        pts = []
        for t, v in zip(xs, vals):
            if v is None:
                continue
            frac = max(0.0, min(1.0, (v - ymin) / max(1e-6, ymax - ymin)))
            pts.append((x_for(t), py1 - frac * (py1 - py0)))
        for j in range(len(pts) - 1):
            d.line([pts[j], pts[j + 1]], fill=color, width=2 * SCALE)

    for title, py0, py1 in panels:
        d.rectangle([x0, py0, x1, py1], outline=GRID, width=2)
        d.text((x0 + 8 * SCALE, py0 + 4 * SCALE), title, font=F_LABEL, fill=INK)

    heaps = [safe_float(r["jvm_heap_used_mb"]) for r in rows]
    cpus = [safe_float(r["process_cpu"]) for r in rows]
    valid_heaps = [v for v in heaps if v is not None]
    valid_cpus = [v for v in cpus if v is not None]
    plot_series(heaps, 0, 500, panels[0][1] + 22 * SCALE, panels[0][2] - 8 * SCALE, BLUE)
    plot_series([v * 5.0 if v is not None else None for v in cpus], 0, 500, panels[0][1] + 22 * SCALE, panels[0][2] - 8 * SCALE, AMBER)
    d.text((x1 - 310 * SCALE, panels[0][1] + 4 * SCALE), f"Heap: {min(valid_heaps):.0f}-{max(valid_heaps):.0f} MB | Avg CPU: {sum(valid_cpus)/len(valid_cpus):.1f}%", font=F_SMALL, fill=BLUE)

    p95s = [safe_float(r["http_p95_30s"]) for r in rows]
    rpss = [safe_float(r["http_rps_30s"]) for r in rows]
    valid_p95 = sorted([v for v in p95s if v is not None])
    valid_rps = [v for v in rpss if v is not None]
    p2_max = max(120.0, max(valid_p95) * 1.15)
    plot_series(p95s, 0, p2_max, panels[1][1] + 22 * SCALE, panels[1][2] - 8 * SCALE, RED)
    plot_series([v * (p2_max / 600.0) if v is not None else None for v in rpss], 0, p2_max, panels[1][1] + 22 * SCALE, panels[1][2] - 8 * SCALE, TEAL)
    d.text((x1 - 330 * SCALE, panels[1][1] + 4 * SCALE), f"p95: med {valid_p95[len(valid_p95)//2]:.1f}ms, max {max(valid_p95):.1f}ms | Mean RPS {sum(valid_rps)/len(valid_rps):.0f}", font=F_SMALL, fill=RED)

    hits = [v * 100.0 if v is not None else None for v in (safe_float(r["redis_hit_ratio"]) for r in rows)]
    valid_hits = [v for v in hits if v is not None]
    plot_series(hits, 98.0, 100.0, panels[2][1] + 22 * SCALE, panels[2][2] - 8 * SCALE, GREEN)
    d.text((x1 - 240 * SCALE, panels[2][1] + 4 * SCALE), f"Redis Hit: {min(valid_hits):.2f}% - {max(valid_hits):.2f}%", font=F_SMALL, fill=GREEN)

    for sec in range(0, int(max_x) + 1, 120):
        xx = x_for(sec)
        d.text((xx - 12 * SCALE, 645 * SCALE), f"{sec}s", font=F_SMALL, fill=MUTED)

    save_chart(img, "05-soak-10min-stability.png")


def chart_06_frontend_lighthouse_bundles():
    lh = json.load(open(os.path.join(RAW, "lighthouse_summary.json"), encoding="utf-8"))["results"]
    bun = json.load(open(os.path.join(RAW, "frontend_bundle_sizes.json"), encoding="utf-8"))

    img, d = new_canvas(
        "Frontend Lighthouse Scores (Edge Headless) & Bundle Composition",
        "Median of 3 runs per route/preset | Uncompressed Nginx static serving & 10.5 MB unused public/uploads assets",
    )
    # Left: Lighthouse Performance & Best Practices scores
    lx0, ly0, lx1, ly1 = 70 * SCALE, 140 * SCALE, 620 * SCALE, 610 * SCALE
    d.text((lx0, 106 * SCALE), "Lighthouse Performance (Blue) & Best Practices (Teal)", font=F_LABEL, fill=INK)
    for sc in [0, 25, 50, 75, 100]:
        yy = ly1 - (sc / 100.0) * (ly1 - ly0)
        d.line([(lx0, yy), (lx1, yy)], fill=GRID, width=1)
        d.text((lx0 - 34 * SCALE, yy - 8 * SCALE), str(sc), font=F_SMALL, fill=MUTED)

    slot = (lx1 - lx0) / len(lh)
    bw = slot * 0.34
    for i, r in enumerate(lh):
        cx = lx0 + (i + 0.5) * slot
        med = r["median"]
        for j, (key, col) in enumerate([("performance_score", BLUE), ("best_practices_score", TEAL)]):
            val = med[key]
            bh = (val / 100.0) * (ly1 - ly0)
            bx = cx + (j - 1) * (bw + 2 * SCALE)
            d.rectangle([bx, ly1 - bh, bx + bw, ly1], fill=col)
            d.text((bx, ly1 - bh - 15 * SCALE), str(val), font=F_SMALL, fill=col)
        short_route = {"home": "Home", "products": "Catalog", "product_detail": "Detail", "smartfit": "SmartFit"}.get(r["route"], r["route"][:7])
        lbl = f"{short_route}\n{r['preset'][:4]}"
        for li, ln in enumerate(lbl.split("\n")):
            d.text((cx - 18 * SCALE, ly1 + (8 + li * 13) * SCALE), ln, font=F_SMALL, fill=INK)

    # Right: Top bundle / dist assets (log or KB bars)
    rx0, ry0, rx1, ry1 = 680 * SCALE, 140 * SCALE, W - 50 * SCALE, 610 * SCALE
    d.text((rx0, 106 * SCALE), "Top frontend/dist Assets (KB Raw)", font=F_LABEL, fill=INK)
    top_items = bun["top_25"][:11]
    max_kb = max(x["raw_kb"] for x in top_items)
    rh = (ry1 - ry0) / len(top_items)
    for i, item in enumerate(top_items):
        cy = ry0 + (i + 0.5) * rh
        name = item["path"].split("/")[-1][:24]
        kb = item["raw_kb"]
        bar_len = (kb / max_kb) * (rx1 - rx0 - 155 * SCALE)
        col = AMBER if item["path"].startswith(("uploads/", "favicon")) else BLUE
        d.text((rx0, cy - 15 * SCALE), name, font=F_SMALL, fill=INK)
        d.rectangle([rx0, cy + 2 * SCALE, rx0 + bar_len, cy + 14 * SCALE], fill=col)
        d.text((rx0 + bar_len + 6 * SCALE, cy - 1 * SCALE), f"{kb:.0f} KB", font=F_SMALL, fill=col)

    save_chart(img, "06-frontend-lighthouse-bundles.png")


def chart_07_system_audit_scores():
    audit_fp = os.path.join(RAW, "system_audit_scores.json")
    data = json.load(open(audit_fp, encoding="utf-8"))
    dims = data["dimensions"]
    total = data["total_score_100"]

    img, d = new_canvas(
        f"Overall System Quality Audit Score: {total:.1f} / 100",
        "15-Dimension Weighted Production Readiness Assessment (Evidence-Based Rubric)",
    )
    x0, y0, x1, y1 = 270 * SCALE, 125 * SCALE, W - 90 * SCALE, H - 55 * SCALE
    for tick in [0, 2, 4, 6, 8, 10]:
        xx = x0 + (tick / 10.0) * (x1 - x0)
        d.line([(xx, y0), (xx, y1)], fill=GRID, width=1)
        d.text((xx - 6 * SCALE, y1 + 8 * SCALE), str(tick), font=F_SMALL, fill=MUTED)

    rh = (y1 - y0) / len(dims)
    for i, dim in enumerate(dims):
        cy = y0 + (i + 0.5) * rh
        sc = float(dim["score"])
        wt = dim["weight_pct"]
        col = GREEN if sc >= 7.5 else (AMBER if sc >= 5.5 else RED)
        d.text((38 * SCALE, cy - 8 * SCALE), f"{dim['name']} ({wt}%)", font=F_LABEL, fill=INK)
        bw = (sc / 10.0) * (x1 - x0)
        d.rounded_rectangle([x0, cy - 9 * SCALE, x0 + bw, cy + 9 * SCALE], radius=3 * SCALE, fill=col)
        d.text((x0 + bw + 8 * SCALE, cy - 8 * SCALE), f"{sc:.1f}/10", font=F_LABEL, fill=col)

    save_chart(img, "07-system-audit-scores.png")


if __name__ == "__main__":
    chart_01_latency_vs_vus()
    chart_02_throughput_errors_vs_vus()
    chart_03_endpoint_baseline_p95()
    chart_04_saturation_hikari_cpu_heap()
    chart_05_soak_stability()
    chart_06_frontend_lighthouse_bundles()
    if os.path.exists(os.path.join(RAW, "system_audit_scores.json")):
        chart_07_system_audit_scores()
