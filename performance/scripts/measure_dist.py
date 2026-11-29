import gzip
import json
import os

dist = r"c:\Users\ADMIN\OneDrive\Desktop\Ladux\frontend\dist"
items = []
for root, _, files in os.walk(dist):
    for f in files:
        fp = os.path.join(root, f)
        raw = os.path.getsize(fp)
        gz = None
        if f.endswith((".js", ".css", ".html", ".svg", ".txt", ".xml")):
            with open(fp, "rb") as fh:
                gz = len(gzip.compress(fh.read()))
        items.append({
            "path": os.path.relpath(fp, dist).replace(os.sep, "/"),
            "raw_bytes": raw,
            "raw_kb": round(raw / 1024, 2),
            "gzip_bytes": gz,
            "gzip_kb": round(gz / 1024, 2) if gz is not None else None,
        })

items.sort(key=lambda x: x["raw_bytes"], reverse=True)
summary = {
    "total_files": len(items),
    "total_raw_kb": round(sum(x["raw_bytes"] for x in items) / 1024, 2),
    "assets_js_raw_kb": round(sum(x["raw_bytes"] for x in items if x["path"].startswith("assets/") and x["path"].endswith(".js")) / 1024, 2),
    "assets_js_gzip_kb": round(sum((x["gzip_bytes"] or 0) for x in items if x["path"].startswith("assets/") and x["path"].endswith(".js")) / 1024, 2),
    "assets_css_raw_kb": round(sum(x["raw_bytes"] for x in items if x["path"].startswith("assets/") and x["path"].endswith(".css")) / 1024, 2),
    "assets_css_gzip_kb": round(sum((x["gzip_bytes"] or 0) for x in items if x["path"].startswith("assets/") and x["path"].endswith(".css")) / 1024, 2),
    "public_uploads_raw_kb": round(sum(x["raw_bytes"] for x in items if x["path"].startswith("uploads/")) / 1024, 2),
    "top_25": items[:25],
}

out = r"c:\Users\ADMIN\OneDrive\Desktop\Ladux\performance\results\raw\frontend_bundle_sizes.json"
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as fh:
    json.dump(summary, fh, indent=2)
print(json.dumps({k: v for k, v in summary.items() if k != "top_25"}, indent=2))
for x in items[:15]:
    print(f"{x['path']}: {x['raw_kb']} KB (gz: {x['gzip_kb']})")
