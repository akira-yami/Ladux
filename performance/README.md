# Ladux Performance & Observability Suite

Thư mục `performance/` chứa toàn bộ hạ tầng kiểm thử hiệu năng, thu thập metric, dashboard Grafana, script sinh dữ liệu và công cụ phân tích tự động hóa cho **Ladux** — được cô lập hoàn toàn khỏi môi trường `dev` và `prod`.

---

## 1. Cấu trúc thư mục

```text
performance/
├── docker-compose.perf.yml             # Stack cô lập (ladux-perf): PG17+pg_stat_statements, Redis, Backend, Frontend, Exporters, Prometheus, Grafana
├── .env.perf-capacity                  # Cấu hình override cho Phase B (nới rate-limit qua env để đo đúng capacity/bottleneck backend)
├── .gitignore                          # Bỏ qua file tạm, giữ nguyên kết quả thô JSON/CSV/EXPLAIN & charts đã kiểm chứng
├── README.md                           # Hướng dẫn tái hiện toàn bộ quy trình kiểm thử (tài liệu này)
├── monitoring/
│   ├── prometheus/
│   │   └── prometheus.yml              # Scrape Ladux Actuator (JWT Bearer), postgres-exporter, redis-exporter
│   └── grafana/
│       ├── provisioning/
│       │   ├── datasources/prometheus.yml
│       │   └── dashboards/dashboard.yml
│       └── dashboards/
│           └── ladux-performance-overview.json
├── k6/
│   ├── lib/
│   │   ├── config.js                   # Endpoint URL, ngưỡng SLO, credentials perf_user_001..200
│   │   └── auth.js                     # Login helper, session cache, header builder
│   ├── 00-rate-limit-and-probes.js     # Phase A: kiểm chứng Bucket4j default + bug probes (admin/users 500, refresh reuse 500, address wipe, contact 401)
│   ├── 01-smoke.js                     # Smoke test (2 VUs, 30s) xác nhận toàn bộ happy path
│   ├── 02-api-baseline.js              # Baseline theo từng endpoint (1, 10, 50 VUs)
│   ├── 03-load-levels.js               # Load test nhiều bậc (1, 10, 50, 100, 200 VUs; lặp lại 10 & 50 VUs để kiểm chứng độ ổn định)
│   ├── 04-stress-and-breakpoint.js     # Stress test tăng tải 50 -> 1.000 VUs tìm knee & throughput plateau
│   ├── 04b-recovery-check.js           # Đo tốc độ hồi phục ngay sau stress (10 VUs, 60s)
│   ├── 05-spike.js                     # Spike test (10 -> 250 -> 10 VUs)
│   ├── 06-soak.js                      # Soak test 10 phút liên tục ở 50 VUs theo dõi heap/GC/Redis/DB
│   └── 07-concurrency-integrity.js     # 7 kịch bản race condition (stock, coupon global/per-user, VNPay IPN, cancel, AB-BA deadlock, refresh reuse)
├── scripts/
│   ├── init-pg-monitoring.sql          # Kích hoạt pg_stat_statements trên ladux-perf Postgres
│   ├── seed_perf_data.py               # Seed dữ liệu đại diện (200 users, 201 products, 413 variants, 1.012 reviews, 512 orders, 500 notifications)
│   ├── refresh_prometheus_jwt.py       # Lấy ADMIN JWT cho Prometheus scrape /actuator/prometheus
│   ├── collect_snapshot.py             # Chụp đồng thời host metrics + Prometheus + docker stats + PG stats + Redis INFO
│   ├── verify_concurrency_sql.py       # Kiểm chứng bất biến DB sau bài test 07-concurrency-integrity.js
│   ├── run-lighthouse.mjs              # Chạy Google Lighthouse (4 routes × 2 presets × 3 lượt) bằng Microsoft Edge headless
│   ├── measure_dist.py                 # Thống kê raw & gzip size cho toàn bộ frontend/dist/
│   ├── explain-slow-queries.sql        # Bộ 6 truy vấn EXPLAIN (ANALYZE, BUFFERS) cho Catalog/Discovery/SmartFit/Coupon/Orders
│   ├── check_frontend_headers_and_orders_plan.py # Kiểm tra header gzip/cache từ Nginx và plan `orders ORDER BY id DESC`
│   ├── parse_k6_summaries.py           # Tổng hợp k6 JSON thành load_summary_table.csv & endpoint_baseline_table.csv
│   ├── extract_stress_stages.py        # Trích xuất time-series Prometheus trong giai đoạn stress & spike
│   └── generate_charts.py              # Vẽ 7 biểu đồ PNG 2x supersampled tại results/charts/
└── results/
    ├── raw/                            # Dữ liệu thô JSON, CSV, console log, container log, EXPLAIN, Lighthouse summary
    ├── lighthouse/                     # Báo cáo chi tiết JSON & HTML cho 24 lượt Lighthouse
    └── charts/                         # 7 biểu đồ PNG trực quan (01..07)
```

---

## 2. Yêu cầu môi trường & Port mapping

### Công cụ bắt buộc
- **Docker Engine / Docker Desktop** (`docker compose` v2)
- **Grafana k6** (`k6 v2.4.0` trở lên; mặc định trên Windows tại `C:\Program Files\k6\k6.exe`)
- **Node.js `20+` & npm** (đã chạy trên Node `v24.21.0`)
- **Python `3.11+`** kèm gói: `pillow`, `psutil` (nếu thiếu `psycopg`, `seed_perf_data.py` và `verify_concurrency_sql.py` dùng `docker exec ... psql` / `python` chuẩn; `measure_dist.py` chỉ dùng stdlib)
- **Microsoft Edge / Chrome** để chạy Lighthouse

### Cô lập hoàn toàn qua port riêng (`ladux-perf`)
Để không đụng độ `compose.yaml` (`8080`, `5432`, `6379`) hoặc các container khác trên host, stack `ladux-perf` map sang các cổng:

| Service | Host Port | Container Port | Ghi chú |
|---|---:|---:|---|
| `frontend` (Nginx) | `5173` | `80` | Phục vụ bản build production của `frontend/` |
| `app` (Spring Boot) | `18080` | `8080` | `mem_limit: 768m`, `SPRING_PROFILES_ACTIVE=dev` |
| `postgres` (pgvector PG17) | `25432` | `5432` | `mem_limit: 224m`, bật `pg_stat_statements` |
| `redis` (Redis Alpine) | `16379` | `6379` | `mem_limit: 64m`, `maxmemory 48mb` |
| `prometheus` | `19090` | `9090` | `mem_limit: 160m`, scrape interval `5s` |
| `grafana` | `13000` | `3000` | `mem_limit: 144m`, dashboard `ladux-perf-overview` |
| `postgres-exporter` / `redis-exporter` | internal | `9187` / `9121` | `mem_limit: 48m` mỗi container |

> **Lưu ý WSL2**: Trên môi trường đo thực nghiệm có `.wslconfig` giới hạn `memory=2GB`, tổng `mem_limit` của cả 8 container được giữ ở `1504 MiB` để vừa khít WSL2 VM mà không kích hoạt Linux OOM Killer.

---

## 3. Quy trình tái hiện đầy đủ (Step-by-step)

### Bước 0: Kiểm tra tĩnh & Bundle Frontend
Chạy từ thư mục gốc repository:

```powershell
# Frontend typecheck + Vitest + production Vite build
cd frontend
npm run check
cd ..

# Đo kích thước raw & gzip của frontend/dist
python performance/scripts/measure_dist.py

# Kiểm tra ops preflight scripts
node --test scripts/preflight.test.mjs scripts/check-vnpay.test.mjs
```

### Bước 1: Phase A — Kiểm chứng cấu hình mặc định (Rate Limit & Bug Probes)
Khởi động stack với **rate limit mặc định** (không nạp `.env.perf-capacity`):

```powershell
docker compose -p ladux-perf -f performance/docker-compose.perf.yml up -d --build
```

Chờ `ladux-perf-app-1` và `ladux-perf-postgres-1` healthy, cấp JWT cho Prometheus và seed dữ liệu:

```powershell
python performance/scripts/refresh_prometheus_jwt.py
python performance/scripts/seed_perf_data.py
```

Chạy bài probe Phase A (dùng `cmd /c` trên PowerShell để không bị chặn stderr warning từ k6):

```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/phase_a_probes_summary.json performance/k6/00-rate-limit-and-probes.js > performance/results/raw/phase_a_probes_console.log 2>&1"
```

### Bước 2: Phase B — Nạp `.env.perf-capacity` & Chạy bộ đo hiệu năng
Khởi động lại `app` với `.env.perf-capacity` (chỉ nới rate-limit qua env để đo đúng năng lực thực của Spring Boot/Hikari/PostgreSQL/Redis; giữ nguyên `DB_POOL_SIZE=15`, Tomcat `max-threads=200`, `SPRING_CACHE_REDIS_TIME_TO_LIVE=300000`):

```powershell
docker compose -p ladux-perf --env-file performance/.env.perf-capacity -f performance/docker-compose.perf.yml up -d app prometheus grafana postgres-exporter redis-exporter frontend
python performance/scripts/refresh_prometheus_jwt.py
```

#### 2.1 Smoke & Endpoint Baseline
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/smoke_summary.json performance/k6/01-smoke.js > performance/results/raw/smoke_console.log 2>&1"

# Lặp cho PERF_TARGET_VUS = 1, 10, 50
cmd /c "set PERF_BASE_URL=http://localhost:18080&& set PERF_TARGET_VUS=50&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/baseline_50vu.json performance/k6/02-api-baseline.js"
python performance/scripts/collect_snapshot.py baseline_after_50vu
```

#### 2.2 Load Levels (1, 10×2, 50×2, 100, 200 VUs)
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& set PERF_LOAD_VUS=100&& set PERF_MEASURE_DURATION=45s&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/load_100vu.json performance/k6/03-load-levels.js"
python performance/scripts/collect_snapshot.py load_100vu
```
(Chạy tương tự với `PERF_LOAD_VUS=1`, `10`, `50`, `200`).

#### 2.3 Stress / Breakpoint & Recovery
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/stress_breakpoint_summary.json performance/k6/04-stress-and-breakpoint.js > performance/results/raw/stress_console.log 2>&1"
python performance/scripts/collect_snapshot.py stress_peak

cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/recovery_after_stress.json performance/k6/04b-recovery-check.js > performance/results/raw/recovery_console.log 2>&1"
python performance/scripts/collect_snapshot.py recovery
```

#### 2.4 Spike Test (10 → 250 → 10 VUs)
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/spike_summary.json performance/k6/05-spike.js > performance/results/raw/spike_console.log 2>&1"
python performance/scripts/collect_snapshot.py spike
```

#### 2.5 Concurrency & Data Integrity Tests
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/concurrency_summary.json performance/k6/07-concurrency-integrity.js > performance/results/raw/concurrency_console.log 2>&1"
python performance/scripts/verify_concurrency_sql.py
```

#### 2.6 Soak Test (10 phút liên tục @ 50 VUs)
```powershell
cmd /c "set PERF_BASE_URL=http://localhost:18080&& set PERF_SOAK_DURATION=10m&& set PERF_SOAK_VUS=50&& \"C:\Program Files\k6\k6.exe\" run --summary-export=performance/results/raw/soak_summary.json performance/k6/06-soak.js > performance/results/raw/soak_console.log 2>&1"
python performance/scripts/collect_snapshot.py soak_end
```

### Bước 3: DB EXPLAIN Plans, Frontend Headers & Lighthouse
```powershell
Get-Content performance/scripts/explain-slow-queries.sql | docker exec -i ladux-perf-postgres-1 psql -U ladux_perf -d ladux > performance/results/raw/explain_plans.txt
python performance/scripts/check_frontend_headers_and_orders_plan.py
node performance/scripts/run-lighthouse.mjs
```

### Bước 4: Tổng hợp CSV & Sinh 7 biểu đồ
```powershell
python performance/scripts/parse_k6_summaries.py
python performance/scripts/extract_stress_stages.py
python performance/scripts/generate_charts.py
```

### Bước 5: Dọn dẹp môi trường kiểm thử
```powershell
docker compose -p ladux-perf -f performance/docker-compose.perf.yml down
```
(Nếu muốn xóa luôn volume dữ liệu perf: thêm `-v` ở cuối câu lệnh trên.)

---

## 4. Truy cập Grafana Dashboard khi stack đang chạy
- URL Grafana: `http://localhost:13000` (tài khoản cấu hình trong `docker-compose.perf.yml`, anonymous read-only enabled cho mục đích perf local).
- Dashboard UID: `ladux-perf-overview` (`/api/dashboards/uid/ladux-perf-overview`).
- URL Prometheus: `http://localhost:19090`.
