# Báo Cáo Đánh Giá Hiệu Năng Hệ Thống Ladux (`PERFORMANCE_REPORT.md`)

**Ngày đánh giá:** 2026-11-30  
**Phạm vi:** Toàn bộ backend Spring Boot (`4.0.9` / Java `21`), database PostgreSQL (`pg17`), Redis cache/rate-limit, frontend React/Vite/Nginx và cấu hình triển khai production của repository **Ladux**.  
**Nguyên tắc:** Không sửa đổi logic nghiệp vụ hay code ứng dụng trong quá trình đo; mọi số liệu trong báo cáo đều trích xuất trực tiếp từ dữ liệu thô dưới [`performance/results/raw/`](performance/results/raw/) và [`performance/results/lighthouse/`](performance/results/lighthouse/).

---

## 1. Tóm tắt điều hành & Trả lời 9 câu hỏi bắt buộc

### Trả lời trực tiếp 9 câu hỏi trọng tâm (`metric_ladux.txt` §9)

1. **Hệ thống hiện tại mạnh ở đâu?**
   - **Độ chính xác đồng thời ở luồng giao dịch cốt lõi (Checkout, Coupon, VNPay IPN, Cancel):** Đạt **0 deadlock** trong bài stress AB-BA `cart_checkout_abba` (`30` VUs × `15s`, `3.218` lượt thành công + `1.065` lỗi nghiệp vụ `4xx`, `0` HTTP `5xx`) nhờ chiến lược `PESSIMISTIC_WRITE` phát sinh `SELECT ... FOR NO KEY UPDATE` trên PostgreSQL 17 ([`concurrency_db_invariants.json`](performance/results/raw/concurrency_db_invariants.json), [`concurrency_pg_logs.txt`](performance/results/raw/concurrency_pg_logs.txt)).
   - **Tính bất biến dữ liệu tài chính/kho:** Tồn kho tranh chấp (`stock=10`, `50` VUs) chỉ cho phép đúng **`10`** đơn thành công và `stock=0` (`0` âm kho); coupon giới hạn toàn cục `10` chỉ khớp đúng `10/50`; coupon `per_user_limit=1` khớp đúng `1/10`; VNPay IPN race (`20` VUs) chỉ xử lý `1` `RspCode=00` và `19` `RspCode=02`; hủy đơn đồng thời (`10` VUs) chỉ hoàn kho đúng `1` lần (`cancel_sku_stock=50`, `2` bản ghi `stock_movements`).
   - **Ổn định bộ nhớ & khôi phục sau quá tải:** Trong soak test 10 phút (`50` VUs, `242.463` request, `381,76 RPS`), JVM heap dao động hình răng cưa lành mạnh **`127–323 MB`** (cuối bài `281,30 MB / 500 MB`), không rò rỉ bộ nhớ, Redis hit ratio đạt **`99,01%–99,39%`** với **`0` evicted keys**, không có container nào bị OOM (`OOMKilled=false` tại [`oom_check.txt`](performance/results/raw/oom_check.txt)). Ngay sau stress test tới `1.000` VUs, hệ thống hồi phục về **`p95 = 20,64 ms`**, `101,86 RPS` với `0%` lỗi ([`recovery_after_stress.json`](performance/results/raw/recovery_after_stress.json)).
   - **Nền tảng kiểm soát bảo mật & vận hành:** Bucket4j phân tầng rate-limit qua Redis hoạt động đúng (`smartfit`: 15/min, `search`: 60/min, `login_ip`: 5/min kèm header `Retry-After: 5`), chữ ký HMAC SHA-512 cho VNPay được xác thực chặt, có sẵn Graceful Shutdown, Actuator probes và [`scripts/preflight.mjs`](scripts/preflight.mjs) kiểm soát cấu hình production.

2. **Hệ thống hiện tại yếu ở đâu?**
   - **Nút thắt kết nối DB + thiếu cache ở tầng Catalog/Auth:** `JwtAuthenticationFilter` gọi `MyUserDetailsServiceImpl` truy vấn PostgreSQL ở mọi request xác thực (**`300.820` lượt gọi**, `3,31 triệu` block reads trong suốt phiên đo), đồng thời các API nóng như `/api/v1/products`, `/api/v1/products/discovery`, `/api/v1/smartfit/recommend` và `/api/v1/orders/user` chưa cache hiệu quả hoặc chưa có index phù hợp.
   - **Lỗi HTTP `500` & lỗi toàn vẹn đã xác minh:**
     - `GET /api/v1/admin/users?page=0&size=10` trả **`HTTP 500`** (`HibernateException` do `@EntityGraph` collection fetch + `Pageable` kết hợp `hibernate.query.fail_on_pagination_over_collection_fetch=true`).
     - `POST /api/v1/auth/refresh` khi tái sử dụng refresh token (đơn luồng lẫn `10` VUs đồng thời) trả **`HTTP 500`** trên `9/10` luồng vì `RefreshTokenReuseException` chưa được map trong `GlobalExceptionHandler` ([`concurrency_app_logs.txt`](performance/results/raw/concurrency_app_logs.txt)).
     - `PUT /api/v1/user-addresses/{id}` với `isDefault: true` trên địa chỉ mặc định hiện có trả `200` nhưng làm **mất toàn bộ cờ default (`default_count_after_update = 0`)** do query `@Modifying` thiếu `clearAutomatically = true` ([`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log)).
     - `POST /api/v1/contact` ẩn danh trả **`HTTP 401`** dù là biểu mẫu liên hệ công khai; `GET /api/v1/notifications` nhận `size=5000` không bị trần `50` như `WebConfig` vì controller tự `PageRequest.of(page, size)`.
   - **Query & Index PostgreSQL chưa tối ưu:** `orders WHERE user_id=? ORDER BY id DESC` quét ngược `orders_pkey` (**`68,76 triệu` shared_blks_hit** cho `60.532` lần gọi, đọc `83,78 triệu` tuple), search dùng `STRPOS(LOWER(CONCAT_WS(...)))` và `word_similarity >= 0.4` gây `Seq Scan` bỏ qua GIN trigram index `idx_products_name_lower_trgm` (`idx_scan = 0`).
   - **Frontend & Static delivery yếu trên Mobile:** Nginx `1.30.8` trong [`frontend/nginx.conf`](frontend/nginx.conf) chưa bật `gzip` khiến bundle JS (`497,9 KB`) và CSS (`164,5 KB`) truyền thô toàn phần; `frontend/dist/` nặng **`14.087,78 KB` (~`13,76 MB`)** chủ yếu do `10.484,61 KB` ảnh trong `public/uploads/` và `1.812 KB` cặp `favicon.ico` + `favicon.png`; Lighthouse Mobile Home chỉ đạt **`50/100`** (`LCP = 7.417 ms`, `CLS = 0,2957`).

3. **Khả năng chịu tải thực tế là bao nhiêu trong môi trường đã kiểm thử?**
   - Trong môi trường giới hạn container `ladux-app: 768 MB` (`~500 MB` JVM Heap max), `postgres: 224 MB`, WSL2 `4 vCPU / 1,93 GiB RAM`, cấu hình `HikariCP = 15`:
     - **Ngưỡng vận hành tối ưu (đạt SLO `p95 <= 500 ms` với biên an toàn):** **~`50` VUs** (`350–382 RPS` sustained, `p95 = 50,59–70,41 ms`, `p99 = 101–138 ms`, `checkout p95 = 100,20–149,00 ms`).
     - **Điểm uốn hiệu năng (Knee / Peak Effective Capacity):** **~`100` VUs** (`411,97 RPS` trung bình cả pha, đỉnh 30s Prometheus **`566,68 RPS`**, `p95 = 236,93 ms`, `p99 = 406,60 ms`, `checkout p95 = 494,06 ms`, Hikari đã chạm `14/15` và bắt đầu xếp hàng `5–20` thread).
     - **Điểm gãy SLO (SLO Saturation Point):** **`200` VUs** (`p95` nhảy lên **`746,47 ms` > `500 ms`**, `p99 = 2.722,46 ms`, throughput **tụt xuống `352,16 RPS`**, Hikari `15/15` bão hòa `100%`, hàng chờ đạt đỉnh **`136` pending threads**).
     - **Giới hạn trần tuyệt đối (Throughput Plateau):** Từ ~`286` đến `1.000` VUs, thông lượng khóa cứng ở vùng **`~570–615 RPS`** (trung bình pha stress `540,28 RPS`) trong khi `p95 = 1.846,76 ms`, `p99 = 5.867,09 ms`, `max = 27.524,14 ms`. Tỷ lệ lỗi HTTP `5xx` vẫn là **`0,00%`** nhưng trải nghiệm người dùng không còn đạt chuẩn tương tác.

4. **API và thành phần nào là bottleneck?**
   - **Thành phần bottleneck số 1:** **`HikariCP` connection pool (`maximum-pool-size=15`) bị nghẽn dây chuyền** bởi hai nguyên nhân đồng thời: (a) truy vấn xác thực UserDetails lặp lại ở mọi API auth (`300.820` lần) và (b) các endpoint đọc Catalog/Discovery/SmartFit không cache kết hợp query SQL tốn I/O (`orders_pkey` backward scan, `STRPOS`, `rating SubPlan`). Đỉnh hàng đợi Hikari chạm **`155` threads** trong Spike test (`hikari_acquire_max = 1,872 s`), trong khi Process CPU của container app chỉ mới ở mức **`57%–62%`** — nghĩa là CPU chưa cạn nhưng thread Tomcat đã bị chặn chờ DB connection.
   - **Top API chậm nhất ở 50 VUs (`baseline_50vu`):**
     1. `GET /api/v1/products/search` (`catalog_search`): `p95 = 302,48 ms` (`max = 972,80 ms`)
     2. `GET /api/v1/products/discovery` (`discovery`): `p95 = 270,40 ms` (`max = 1.089,00 ms`)
     3. `POST /api/v1/smartfit/recommend` (`smartfit`): `p95 = 268,72 ms` (`max = 475,84 ms`)
     4. `GET /api/v1/orders/user` (`orders_user`): `p95 = 214,50 ms` (`max = 562,39 ms`)
     5. `GET /api/v1/products` (`catalog_list`): `p95 = 174,97 ms`

5. **Hệ thống có đảm bảo tính đúng đắn khi nhiều người truy cập đồng thời không?**
   - **Có đối với kho hàng, coupon khi checkout, hủy đơn và VNPay IPN:** Toàn bộ 5 bài race condition thanh toán/kho đều cho kết quả chính xác `100%` ở DB ([`concurrency_db_invariants.json`](performance/results/raw/concurrency_db_invariants.json)) với `0` deadlock.
   - **Chưa hoàn toàn ở 3 điểm cần vá:** (1) tái sử dụng refresh token đồng thời nổ **`HTTP 500`** ở `9/10` request; (2) `PUT /api/v1/user-addresses/{id}` làm mất cờ default; (3) qua review source code phát hiện thêm `CouponServiceImpl.updateCoupon()` bị nguy cơ lost-update `usedCount` nếu admin sửa coupon cùng lúc user checkout, và `LoyaltyEventListener` chưa cập nhật `Customer.level` (*mức độ: dự đoán từ source code*).

6. **Hệ thống có đủ điều kiện triển khai production không?**
   - **CHƯA ĐỦ ĐIỀU KIỆN (NO-GO).** Bằng chứng cụ thể:
     - Lệnh kiểm tra production hiện hành `node scripts/preflight.mjs --skip-docker` trên `.env.production` **thất bại (`exit code 1`) với `18` lỗi cấu hình** (thiếu domain web/API, email Caddy, CAPTCHA secret/site key, còn URL sandbox VNPay, callback chưa HTTPS, lệch CORS).
     - Tồn tại **2 lỗi `HTTP 500` tái hiện 100%** (`/api/v1/admin/users`, `/api/v1/auth/refresh` reuse), **1 lỗi mất trạng thái dữ liệu** (`PUT /api/v1/user-addresses/{id}`), **1 lỗ hổng DoS phân trang** (`size=5000`), và **1 trang công khai bị chặn `401`** (`/api/v1/contact`).
     - Frontend chưa bật gzip trên Nginx và trang chủ Mobile chỉ đạt Lighthouse **`50/100`** (`LCP = 7,42 s`).

7. **Nếu số lượng người dùng tăng gấp 10 lần, thành phần nào có nguy cơ gặp vấn đề đầu tiên?**
   - Với baseline thực tế hiện tại là ~`50` VUs mượt / `~100` VUs ngưỡng bão hòa, khi tăng tải đồng thời **10×** (~`500–1.000` VUs hoạt động thực tế hoặc tương ứng ~`4.000–5.500 RPS` thô):
     1. **Đầu tiên (1–2 giây đầu): `HikariCP` pool (15 kết nối) & Tomcat HTTP Thread Pool (`200` threads)** sẽ bão hòa tức thì (ở 250 VUs đã có `155` thread xếp hàng; tới `500–1.000` VUs mọi request động phải chờ >1,8–27 giây, kích hoạt hàng loạt `SQLTransientConnectionException` khi vượt timeout 30s hoặc client timeout `504` từ Caddy/Nginx).
     2. **Thứ hai (nếu tăng dữ liệu 10× theo số user): Truy vấn DB thiếu index & full-scan** — `orders WHERE user_id=? ORDER BY id DESC` (vốn đã tốn `68,76 triệu` buffer hits ở tập `12.635` đơn cuối soak) và `STRPOS`/`word_similarity` trên `products` sẽ chuyển từ memory hit sang disk I/O bound, kéo sập thời gian giữ connection Hikari và làm sập hiệu suất toàn DB.
     3. **Thứ ba (tuyến tính theo lưu lượng anonymous/API):** `MyUserDetailsServiceImpl` (`300k+` lần đọc DB) và scheduler `expirePendingOrders()` (xóa toàn bộ Redis cache mỗi `60` giây) sẽ làm mất tác dụng cache ở lưu lượng cao; Redis đơn node (`256 MB` prod) hoặc băng thông static không nén (`1,14 MB`/lần tải đầu) cũng chịu áp lực lớn.

8. **Những cải tiến nào cần được ưu tiên?**
   - **P0 (Bắt buộc trước Production — chi phí thấp, tác động cực cao):** Vá `GlobalExceptionHandler` cho `RefreshTokenReuseException` (`401`/`403`), tách query ID rồi fetch `@EntityGraph` ở `admin/users`, thêm `clearAutomatically = true` ở `UserAddressRepository`, kẹp `Math.min(size, 50)` tại `NotificationController`, mở `permitAll` cho `POST /api/v1/contact`, bật `gzip` trong `frontend/nginx.conf`, sửa 18 lỗi preflight trong `.env.production` + security headers cho Caddy API.
   - **P1 (Giải phóng 3×–5× hiệu năng backend — chi phí thấp):** Thêm index PostgreSQL cho `orders(user_id, id DESC)` & `orders(user_id, coupon_id)`, rewrite search dùng GIN trigram (`%` / `lower(name) LIKE`) và materialized/cached rating, cache ngắn (`30–120s`) UserDetails hoặc đọc trực tiếp từ JWT + `tokenVersion` trên Redis, bật `@Cacheable` cho catalog/discovery/smartfit và bỏ `allEntries = true` ở cron 60s.
   - **P1/P2 Frontend:** Chuyển ảnh demo `public/uploads/` (`10,48 MB`) sang object storage/WebP responsive, xóa `favicon.png` thừa (`906 KB`), tách `AdminApp` & `AIChatbot` bằng `React.lazy`, tắt auto-call `/auth/refresh` khi chưa từng có phiên đăng nhập (xóa lỗi 401 console ở mọi trang).

9. **Điểm tổng thể của dự án là bao nhiêu và tại sao?**
   - **Tổng điểm: `61,33 / 100`** (chi tiết rubric 15 phương diện tại [`SYSTEM_AUDIT.md`](SYSTEM_AUDIT.md) và [`system_audit_scores.json`](performance/results/raw/system_audit_scores.json)).
   - **Lý do:** Hệ thống có điểm sáng thực sự về **Concurrency Handling (`7,6/10`)** và **Data Consistency (`7,4/10`)** ở luồng đặt hàng/tồn kho/VNPay, cùng kiến trúc module rõ ràng (`6,5/10`). Tuy nhiên điểm bị kéo xuống bởi **Production Readiness (`4,5/10`)**, **Scalability (`5,5/10`)**, **Availability (`5,5/10`)**, **Observability (`5,5/10`)** và **Performance (`5,6/10`)** do các lỗi HTTP `500` có thể tái hiện ngay, nút thắt Hikari/DB chưa cache, các chỉ số Lighthouse Mobile kém (`50/100`) và cấu hình production chưa pass preflight.

---

## 2. Môi trường kiểm thử & Tập dữ liệu đại diện

### Thông số phần cứng & Container (`environment.json`, `docker-compose.perf.yml`)
- **Host:** Windows 11 (`Windows-11-10.0.26200-SP0`), CPU `13th Gen Intel(R) Core(TM) i7-13620H` (`10` physical cores / `16` logical), RAM `15,71 GiB`.
- **Docker Engine:** `29.7.2` (WSL2 Linux VM bị giới hạn cứng qua `.wslconfig`: **`4 CPUs` / `2.068.439.040 bytes` ≈ `1,93 GiB` RAM**).
- **Giới hạn tài nguyên stack `ladux-perf` (tổng `1.504 MB`):** `app = 768 MB` (`MaxRAMPercentage=65%` → JVM Heap Max `500,0 MB`), `postgres = 224 MB`, `redis = 64 MB` (`maxmemory 48 MB`), `frontend = 48 MB`, `prometheus = 160 MB`, `grafana = 144 MB`, `postgres-exporter = 48 MB`, `redis-exporter = 48 MB`.
- **Cấu hình giữ nguyên năng lực thực:** `DB_POOL_SIZE = 15`, `DB_POOL_MIN_IDLE = 5`, Tomcat default `max-threads = 200`, `SPRING_CACHE_REDIS_TIME_TO_LIVE = 300000` (giống prod).
- **Sự khác biệt duy nhất giữa Phase A và Phase B:** Phase A chạy với rate limit mặc định; Phase B nạp [`.env.perf-capacity`](performance/.env.perf-capacity) chỉ để nới Bucket4j rate limit nhằm đo đúng năng lực xử lý thực của ứng dụng.

### Tập dữ liệu seed ([`seed-manifest.json`](performance/results/raw/seed-manifest.json))
- `200` perf customer (`perf_user_001`..`perf_user_200`), `201` sản phẩm active, `413` product variants (gồm `PERF-CONTENTION-SKU-01` stock=`10`, `PERF-CANCEL-SKU-01` stock=`50`, `PERF-LOAD-SKU-01..10` stock=`100.000`), `1.012` reviews, `512` orders nền, `500` notifications (`ORDER_STATUS`), 3 mã giảm giá (`PERFCOUPON10`, `PERFPERUSER1`, `PERFLOAD5`).

---

## 3. Kết quả kiểm thử Phase A — Rate Limit & Bug Probes

Nguồn: [`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log), [`phase_a_probes_summary.json`](performance/results/raw/phase_a_probes_summary.json), [`phase_a_app_logs.txt`](performance/results/raw/phase_a_app_logs.txt), [`monitoring_security_check.json`](performance/results/raw/monitoring_security_check.json).

| Hạng mục kiểm chứng | Kết quả quan sát thực tế | Bằng chứng |
|---|---|---|
| Rate Limit: `POST /api/v1/smartfit/recommend` (17 calls) | `15` HTTP `200` liên tiếp, từ call thứ `16` (`index 15`) trả `429` (`2` lần) | `phase_a_probes_console.log` |
| Rate Limit: `GET /api/v1/products/search` (63 calls) | `62` HTTP `200` liên tiếp, call thứ `63` (`index 62`) trả `429` (sau burst refill 1 token) | `phase_a_probes_console.log` |
| Rate Limit: `POST /api/v1/auth/login` (6 calls sau 3 login trước) | Chuỗi status `[200, 200, 200, 429, 429, 429]` kèm header **`Retry-After: 5`** | `phase_a_probes_console.log` |
| Probe 1: `GET /api/v1/admin/users?page=0&size=10` | **HTTP `500`** (`HibernateException` collection fetch join + pagination) | `phase_a_probes_console.log` |
| Probe 2: `POST /api/v1/auth/refresh` tái sử dụng token | Lần 1 `200`, lần 2 **HTTP `500`** (`RefreshTokenReuseException` unhandled) | `phase_a_probes_console.log` |
| Probe 3: `GET /api/v1/notifications?page=0&size=5000` | Ban đầu `500` do lỗi seed enum; sau khi sửa `ORDER_STATUS` trả **`200` với `size: 5000`** *(bỏ qua giới hạn `50` của `WebConfig`; đã kiểm tra source `NotificationController`)* | `NotificationController.java` + follow-up check |
| Probe 4: `PUT /api/v1/user-addresses/{id}` (`isDefault: true`) | Trả `200` (`isDefault: true`), nhưng `GET /user-addresses/default` ngay sau trả **`0` địa chỉ** | `phase_a_probes_console.log` |
| Probe 5: `POST /api/v1/contact` ẩn danh | Trả **HTTP `401`** (chặn truy cập trang liên hệ công khai) | `phase_a_probes_console.log` |
| Probe 6: Actuator Security | Unauth `/actuator/prometheus` → `401`; ADMIN JWT → **`200`**; Unauth `/actuator/health` → `503` (do dummy SMTP `127.0.0.1:1025` offline, dù `readiness` = `UP`) | `monitoring_security_check.json` |

---

## 4. Kết quả kiểm thử Phase B — Load, Baseline, Stress, Spike, Recovery & Soak

### 4.1 Bảng tổng hợp các mức tải k6 ([`load_summary_table.csv`](performance/results/raw/load_summary_table.csv))

| Kịch bản | Thời lượng (s) | Requests | RPS TB | Lỗi HTTP (%) | Flow Success (%) | Avg (ms) | Med p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Checkout p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Smoke (`2` VUs) | 31,1 | 2.356 | 75,67 | 0,00 | 100,00 | 25,64 | 21,03 | 47,77 | 59,47 | — | 278,85 | 80,54 |
| Load `1` VU | 58,1 | 583 | 10,04 | 0,00 | 100,00 | 14,26 | 10,32 | 23,21 | 32,77 | 95,21 | 235,77 | 53,38 |
| Load `10` VUs (Run 1) | 58,2 | 5.414 | 93,01 | 0,00 | 100,00 | 13,82 | 9,01 | 20,15 | 25,53 | 43,97 | 1.571,63 | 48,28 |
| Load `10` VUs (Run 2) | 58,3 | 5.609 | 96,20 | 0,00 | 100,00 | 10,81 | 8,64 | 20,02 | 25,02 | 40,60 | 125,50 | 49,20 |
| Load `50` VUs (Run 1) | 62,0 | 21.967 | 354,28 | 0,00 | 100,00 | 21,26 | 12,34 | 47,51 | 70,41 | 138,21 | 492,40 | 149,00 |
| Load `50` VUs (Run 2) | 62,3 | 21.815 | 350,43 | 0,00 | 100,00 | 21,53 | 11,46 | 38,43 | 56,48 | 112,15 | 1.761,59 | 105,55 |
| **Load `100` VUs (Knee)** | **67,7** | **27.907** | **411,97** | **0,00** | **100,00** | **79,24** | **48,01** | **175,70** | **236,93** | **406,60** | **1.976,25** | **494,06** |
| **Load `200` VUs (Saturated)** | **77,8** | **27.396** | **352,16** | **0,00** | **100,00** | **250,61** | **124,71** | **502,60** | **746,47** | **2.722,46** | **13.564,32** | **879,22** |
| Stress (`50 → 1.000` VUs) | 338,1 | 182.653 | 540,28 | 0,00 | 100,00 | 600,32 | 231,31 | 1.291,00 | 1.846,76 | 5.867,09 | 27.524,14 | 990,98 |
| Recovery (`10` VUs) | 61,4 | 6.250 | 101,86 | 0,00 | 100,00 | 9,52 | 7,95 | 16,78 | 20,64 | 32,51 | 286,17 | 32,84 |
| Spike (`10 → 250 → 10` VUs) | 173,7 | 48.908 | 281,57 | 0,00 | 100,00 | 235,26 | 87,56 | 502,16 | 722,89 | 2.641,21 | 18.039,77 | 915,92 |
| **Soak `50` VUs (10 phút)** | **635,1** | **242.463** | **381,76** | **0,00** | **100,00** | **19,16** | **12,21** | **36,45** | **50,59** | **101,13** | **3.479,86** | **100,20** |

![API Latency Percentiles](performance/results/charts/01-latency-vs-vus.png)
![Throughput vs p95 & Knee](performance/results/charts/02-throughput-errors-vs-vus.png)

### 4.2 Baseline chi tiết theo từng Endpoint ([`endpoint_baseline_table.csv`](performance/results/raw/endpoint_baseline_table.csv))

| Endpoint (`k6 tag`) | `1` VU p95 (ms) | `10` VUs p95 (ms) | `50` VUs Avg (ms) | `50` VUs p95 (ms) | `50` VUs Max (ms) | Trạng thái Cache hiện tại |
|---|---:|---:|---:|---:|---:|---|
| `catalog_search` (`/api/v1/products/search`) | 27,12 | 64,69 | 116,81 | **302,48** | 972,80 | Không cache + `STRPOS(CONCAT_WS)` |
| `discovery` (`/api/v1/products/discovery`) | 20,65 | 48,87 | 92,71 | **270,40** | 1.089,00 | Không cache + `word_similarity` |
| `smartfit` (`/api/v1/smartfit/recommend`) | 26,89 | 87,15 | 124,67 | **268,72** | 475,84 | Không cache |
| `orders_user` (`/api/v1/orders/user`) | 29,62 | 75,75 | 92,80 | **214,50** | 562,39 | Không cache + backward index scan |
| `catalog_list` (`/api/v1/products`) | 24,62 | 58,56 | 72,47 | **174,97** | 379,59 | Không cache |
| `product_detail` (`/api/v1/products/{id}`) | 13,24 | 40,28 | 55,69 | 138,87 | 289,09 | Cache partial / Review N+1 khi miss |
| `users_me` (`/api/v1/users/me`) | 14,25 | 38,82 | 53,17 | 136,71 | 239,06 | DB query trong `JwtFilter` + controller |
| `cart_get` (`/api/v1/cart`) | 13,50 | 39,36 | 50,40 | 126,54 | 243,36 | DB query |
| `brands` (`/api/v1/brands`) | 8,84 | 26,52 | 22,66 | **71,84** | 164,59 | Đã bật Redis Cache |
| `facets` (`/api/v1/products/facets`) | 9,47 | 23,77 | 20,85 | **59,74** | 172,88 | Đã bật Redis Cache |

![Per-Endpoint Baseline](performance/results/charts/03-endpoint-baseline-p95.png)

### 4.3 Độ bão hòa tài nguyên, Stress Plateau & Soak 10 phút
Dữ liệu từ [`snapshot_load_50vu.json`](performance/results/raw/snapshot_load_50vu.json), [`snapshot_load_100vu.json`](performance/results/raw/snapshot_load_100vu.json), [`snapshot_load_200vu.json`](performance/results/raw/snapshot_load_200vu.json), [`prometheus_stress_spike_timeseries.csv`](performance/results/raw/prometheus_stress_spike_timeseries.csv) và [`soak_timeseries.csv`](performance/results/raw/soak_timeseries.csv):

- **Tại sao throughput chững từ `~100–286` VUs và tụt ở `200` VUs?**
  - Ở `50` VUs: Process CPU = `45,4%`, Heap = `164,4 MB`, Hikari = `1/15` (`0` pending), Redis hit = `96,12%`.
  - Ở `100` VUs: Process CPU = `57,5%`, Heap = `271,2 MB`, Hikari chạm **`14–15/15`**, đỉnh pending = **`20` threads**, `hikari_acquire_max = 1,667 s`.
  - Ở `200` VUs: Process CPU chỉ `61,3%`, nhưng Hikari bão hòa **`15/15`**, hàng đợi nhảy vọt lên **`136` threads chờ**, `p95` nội bộ app vọt lên `1.047 ms` (Prometheus 30s) và `746,47 ms` phía k6.
  - Ở Stress (`286 → 982` VUs): Thông lượng kẹt phẳng trong dải **`509,4 – 615,6 RPS`** suốt hơn 3 phút, `p95` dao động **`2.145 – 2.632 ms`**, `p99` **`6.449 – 7.337 ms`**.
  - Ở Spike (`10 → 250` VUs đột ngột): Hàng đợi Hikari bật lên **`155` threads** (`hikari_acquire_max = 1,872 s`), `p99` đạt `6.987,5 ms` trong cửa sổ đỉnh rồi giảm xuống `p95 = 14,7–20,6 ms` chỉ sau ~`10–20` giây quay về `10` VUs.
- **Soak Test 10 phút (`50` VUs, ~`635–645s`):**
  - `242.463` request, `0%` lỗi, `100%` flow thành công, `avg = 19,16 ms`, `p95 = 50,59 ms`.
  - JVM Heap giữ chu kỳ GC ổn định **`127,4 – 322,9 MB`** (`279,76 MB` đầu → `281,30 MB` cuối), tổng GC pause tăng **`+4,70 s`** trên `645 s` (**`~0,73%` thời gian dành cho GC**).
  - Redis dùng **`2,06–2,40 MB`** RAM, hit ratio **`99,01% – 99,39%`**, **`0` evicted keys**. PostgreSQL `buffer_hit_ratio = 1,0000`, `deadlocks = 0`, `temp_files = 0`.

![Resource Saturation](performance/results/charts/04-saturation-hikari-cpu-heap.png)
![10-Minute Soak Stability](performance/results/charts/05-soak-10min-stability.png)

---

## 5. Kiểm thử Concurrency & Toàn vẹn dữ liệu (`07-concurrency-integrity.js`)

Nguồn: [`concurrency_summary.json`](performance/results/raw/concurrency_summary.json), [`concurrency_db_invariants.json`](performance/results/raw/concurrency_db_invariants.json), [`concurrency_pg_logs.txt`](performance/results/raw/concurrency_pg_logs.txt), [`concurrency_app_logs.txt`](performance/results/raw/concurrency_app_logs.txt).

| Kịch bản đồng thời | Tải / Thiết lập | Kết quả HTTP & DB thực tế | Trạng thái |
|---|---|---|---|
| **Stock Race** (`PERF-CONTENTION-SKU-01`) | `50` VUs cùng đặt SKU stock=`10` | `10` đơn tạo thành công, `40` bị từ chối hợp lệ (`0` 5xx); DB: `stock=0`, `active_orders=10`, `sale_out_rows=10`, `negative_stock_rows=0` | **ĐẠT** |
| **Global Coupon Race** (`PERFCOUPON10`) | `50` VUs cùng dùng mã `usage_limit=10` | `10` thành công, `40` bị từ chối; DB: `coupon10_used_count=10`, `coupon10_active_orders=10` | **ĐẠT** |
| **Per-User Coupon Race** (`PERFPERUSER1`) | `10` VUs cùng dùng mã `per_user_limit=1` (1 user) | `1` thành công, `9` bị từ chối; DB: `peruser1_used_count=1`, `peruser1_active_orders=1` | **ĐẠT** |
| **VNPay IPN Duplicate Callback Race** | `20` VUs bắn song song cùng IPN hợp lệ | `1` trả `RspCode=00`, `19` trả `RspCode=02` idempotent, `0` lỗi xử lý trùng | **ĐẠT** |
| **Concurrent Order Cancel Race** | `10` VUs cùng hủy 1 đơn vừa đặt | `1` hủy thành công, `9` bị từ chối; DB: `cancel_sku_stock=50`, `cancel_sku_movements=2` (1 trừ, 1 hoàn) | **ĐẠT** |
| **AB-BA Cart vs Order Deadlock Stress** | `30` VUs lặp liên tục `15s` (tổng `4.283` ops) | `3.218` OK, `1.065` lỗi nghiệp vụ `4xx`, `0` 5xx; **`pg_deadlocks_total = 0`** (Hibernate 7 PG dialect phát sinh `for no key update`, không xung đột với `FOR KEY SHARE` trên `users`) | **ĐẠT** |
| **Concurrent Refresh Token Reuse** | `10` VUs cùng gửi 1 `REFRESH_TOKEN` | `1` `200`, **`9` trả HTTP `500`** kèm stacktrace ERROR `RefreshTokenReuseException` trong `concurrency_app_logs.txt` | **LỖI (P0)** |

---

## 6. Phân tích Cơ sở dữ liệu & SQL Execution Plans

Nguồn: [`snapshot_soak_end.json`](performance/results/raw/snapshot_soak_end.json), [`explain_plans.txt`](performance/results/raw/explain_plans.txt), [`explain_orders_id_desc.txt`](performance/results/raw/explain_orders_id_desc.txt), [`orders_indexes_and_unused_check.txt`](performance/results/raw/orders_indexes_and_unused_check.txt).

1. **Quét ngược `orders_pkey` gây tiêu thụ I/O khổng lồ (`68,76M` blocks):**
   - `select o1_0.id from orders o1_0 where o1_0.user_id=$1 order by o1_0.id desc fetch first $2 rows only`: **`60.532` lần gọi**, `36.329,68 ms`, **`68.763.189` shared_blks_hit** (~`1.136` blocks/call!).
   - `explain_orders_id_desc.txt` chứng minh nguyên nhân: Bảng `orders` chỉ có `idx_orders_user_created_at(user_id, created_at DESC)`, không có `(user_id, id DESC)`, nên PostgreSQL chọn `Index Scan Backward using orders_pkey` (đọc ngược toàn bộ PK của mọi user rồi lọc `user_id`), quét **`83.776.441` index tuples** trong suốt benchmark.
2. **Xác thực lặp lại trên DB (`300.820` calls):**
   - Truy vấn join `users` + `customers` + `user_roles` (`MyUserDetailsServiceImpl`) chạy `300.820` lần (`48.495,41 ms`, `3,31 triệu` blocks) vì `JwtFilter` nạp lại từ DB ở mỗi request có Bearer token và `User.customer` là `@OneToOne` EAGER.
3. **Tìm kiếm Full-Text thủ công bỏ qua GIN trigram index (`idx_products_name_lower_trgm` = `0` lần quét):**
   - `STRPOS(LOWER(CONCAT_WS(...)), ...)` (`45.072` calls, `46,95s` + `COUNT` `45.072` calls, `65,50s`) ép PostgreSQL chạy `Seq Scan` trên `products`, `brands`, `categories`, `product_variants`.
   - Truy vấn Discovery (`word_similarity('thinkpad', lower(name)) >= 0.4`) cũng chạy `Seq Scan on products p` (`Rows Removed by Filter: 199`) do không dùng toán tử `<%` / `%` mà `pg_trgm` GIN hỗ trợ.
4. **Sắp xếp theo rating tạo `SubPlan 1` (`201` loops) & đếm coupon thiếu index:**
   - `order=rating` sinh `COALESCE((SubPlan 1), 0)` lặp `201` lần (`1.402` blocks) mỗi request vì chưa lưu denormalized `rating_avg`/`review_count`.
   - `Coupon.countActiveUsesByUser` tốn **`19,084 ms`** ở `EXPLAIN ANALYZE` vì phải scan qua `478` dòng của user trên `idx_orders_user_created_at` rồi filter `coupon_id` và `status <> 'CANCELLED'` (`477` rows bị loại) do thiếu index `orders(user_id, coupon_id)`.
5. **Chỉ mục dư thừa chưa từng được dùng (`idx_scan = 0`):** Ghi nhận trong `orders_indexes_and_unused_check.txt` gồm `idx_orders_status_created_at`, `idx_products_name_lower_trgm`, `idx_notifications_user_created_at`, `idx_notifications_created_at`, `idx_email_verification_*`, và cặp index/constraint trùng trên bảng `product_suppliers` từ migration `V10`.

---

## 7. Hiệu năng Frontend, Compression & Lighthouse

Nguồn: [`lighthouse_summary.json`](performance/results/raw/lighthouse_summary.json), [`frontend_headers.txt`](performance/results/raw/frontend_headers.txt), [`frontend_bundle_sizes.json`](performance/results/raw/frontend_bundle_sizes.json).

### 7.1 Kết quả Google Lighthouse (Median của 3 lượt chạy / route / preset trên Edge Headless)

| Route | Preset | Perf | Access | Best Practices | SEO | FCP (ms) | LCP (ms) | TBT (ms) | CLS | Transfer (KB) | Lỗi HTTP khi load |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `/` (Home) | Desktop | `79` | `100` | `96` | `66` | `802` | `1.414` | `0` | **`0,3330`** | `1.143,3` | `401` (`/auth/refresh`) |
| `/` (Home) | **Mobile** | **`50`** | `100` | `96` | `66` | `4.346` | **`7.417`** | `81` | **`0,2957`** | `1.143,3` | `401` (`/auth/refresh`) |
| `/products` | Desktop | `93` | `98` | `96` | `66` | `883` | `1.058` | `0` | **`0,1244`** | `1.105,9` | `401` (`/auth/refresh`) |
| `/products` | Mobile | **`69`** | `100` | `96` | `66` | `4.413` | `4.413` | `247` | **`0,1373`** | `1.105,9` | `401` (`/auth/refresh`) |
| `/products/1` | Desktop | `99` | `100` | `96` | `66` | `802` | `802` | `0` | `0,0004` | `1.034,5` | `401` (`/auth/refresh`) |
| `/products/1` | Mobile | `73` | `100` | `96` | `66` | `4.354` | `4.354` | `111` | `0,0000` | `1.034,5` | `401` (`/auth/refresh`) |
| `/smartfit` | Desktop | `91` | `100` | `96` | `66` | `791` | `1.311` | `0` | **`0,1341`** | `1.062,8` | `401` (`/auth/refresh`) |
| `/smartfit` | Mobile | **`60`** | `100` | `96` | `66` | `4.342` | `4.342` | `67` | **`0,2956`** | `1.062,8` | `401` (`/auth/refresh`) |

### 7.2 Nguyên nhân hiệu năng Frontend chưa đạt chuẩn Production
1. **Nginx `1.30.8` tắt nén (`frontend_headers.txt`):** Gửi `Accept-Encoding: gzip, deflate, br` nhưng server **không trả `Content-Encoding`**, đẩy nguyên **`497.957 B` (`486 KB`) JS** và **`164.471 B` (`161 KB`) CSS** thay vì ~`154 KB` + `27 KB` gzip — làm tăng trực tiếp FCP Mobile lên ~`4,35s`.
2. **Bloat tài nguyên tĩnh trong `frontend/dist/` (`frontend_bundle_sizes.json`):** Tổng `52` file nặng **`14.087,78 KB`**, trong đó `public/uploads/` chiếm **`10.484,61 KB`** (gồm `avatar_chatbot.png` `2.238 KB`, 4 banner slide mỗi ảnh `1,6–2,0 MB`), và cặp `favicon.ico` + `favicon.png` lặp lại **`906,01 KB × 2 = 1,81 MB`**.
3. **Code splitting & Anonymous `401`:** Chunk chính `index-*.js` (`485,75 KB`) ôm cả `AIChatbot` + `react-markdown`, `AdminApp` (`442,71 KB`) tách chưa triệt để, và `StorefrontProvider` gọi `POST /api/v1/auth/refresh` khi user chưa đăng nhập gây `401` ở mọi route trong tất cả 24 lượt Lighthouse.
4. **CLS cao (`0,296–0,333`) & SEO cố định `66`:** Do banner/card không giữ khung aspect-ratio/placeholder trước khi fetch API xong và thiếu meta/SEO description chuẩn trên route SPA.

![Frontend Lighthouse & Bundles](performance/results/charts/06-frontend-lighthouse-bundles.png)

---

## 8. Phân loại Bottleneck & Dự báo 10× Traffic

### Bảng phân loại vấn đề hiệu năng & kiến trúc (`Verified` vs `Predicted`)

| ID | Mức độ | Trạng thái | Vấn đề & Bằng chứng |
|---|---|---|---|
| **B1** | **Critical** | **Verified** | Bão hòa `HikariCP(15)` tại `>=100–200` VUs (`155` pending threads ở Spike, `p95=746 ms` ở 200 VUs, `p99=5,87s` ở Stress) do query auth `300.820` lần + uncached catalog/orders |
| **B2** | **Critical** | **Verified** | `GET /api/v1/admin/users` nổ `HTTP 500` (`HibernateException` `@EntityGraph` + `Pageable`) |
| **B3** | **Critical** | **Verified** | `POST /api/v1/auth/refresh` tái sử dụng token (đơn & đồng thời) nổ `HTTP 500` (`RefreshTokenReuseException` chưa xử lý) |
| **B4** | **Critical** | **Verified** | `PUT /api/v1/user-addresses/{id}` làm mất cờ mặc định trong DB (`default_count_after_update = 0`) |
| **B5** | **Critical** | **Verified** | `orders ORDER BY id DESC` quét ngược `orders_pkey` tốn **`68,76M` buffer hits** (`83,78M` index tuples) |
| **B6** | **Critical** | **Verified** | `.env.production` fail `preflight.mjs` với **`18` lỗi** (thiếu domain, HTTPS callback, CAPTCHA, URL sandbox) |
| **B7** | **High** | **Verified** | `frontend/nginx.conf` không bật `gzip` + `frontend/dist` `14,09 MB` + Mobile Home Lighthouse `50/100` (`LCP 7,42s`, `CLS 0,333`) |
| **B8** | **High** | **Verified** | `GET /api/v1/notifications?size=5000` bỏ qua `maxPageSize=50` *(xác minh code + kiểm tra sau fix seed)* |
| **B9** | **High** | **Verified** | Catalog search (`STRPOS`) & Discovery (`word_similarity`) bỏ qua GIN index (`idx_products_name_lower_trgm = 0 scans`), `order=rating` gây `SubPlan` (`201` loops) |
| **B10** | **High** | **Verified** | `POST /api/v1/contact` ẩn danh trả `HTTP 401` |
| **B11** | **Medium** | **Verified** | `Coupon.countActiveUsesByUser` mất `19,08 ms` lọc `477` rows trên `idx_orders_user_created_at` do thiếu index `(user_id, coupon_id)` |
| **B12** | **Medium** | **Predicted** | `expirePendingOrders()` chạy mỗi `60s` quét DB và kích hoạt `@CacheEvict(allEntries = true)` xóa sạch cache kể cả khi idle; `Redis` Lettuce standalone thiếu command timeout |
| **B13** | **Medium** | **Predicted** | `ProductMapper` load toàn bộ `reviews` gây N+1 / phình RAM khi số review lớn; `LoginService` gửi SMTP đồng bộ + `REQUIRES_NEW` trong giao dịch đăng nhập |
| **B14** | **Low** | **Verified** | `6`+ index có `idx_scan = 0`, Kotlin plugin thừa trong `pom.xml`, `48` dependencies/shims không dùng ở frontend |

### Mô hình suy diễn 10× Traffic (`~500–1.000` VUs hoạt động thực / `~4.000–5.500 RPS`)
- Ở lưu lượng `10×` ngưỡng mượt hiện tại (`50` VUs), điểm gãy đầu tiên là **Connection Pool (`HikariCP = 15`) → Tomcat Worker Exhaustion (`200` threads)** do tốc độ tiêu thụ kết nối vượt xa tốc độ hoàn trả (vì mỗi request auth đọc DB và mỗi request catalog không dùng cache). Hệ quả đo được từ đường cong Stress: từ `286` VUs trở lên thông lượng đi ngang ở ~`570–615 RPS`, độ trễ p99 tăng theo tuyến tính lên gần `7 giây`, và tại `10×` tải thật kèm timeout HTTP `5–10s` phía reverse proxy Caddy, tỷ lệ `504 Gateway Timeout` / `500 Connection Timeout` sẽ bùng phát trước khi CPU server kịp đạt 100%.

---

*Xem chi tiết điểm chất lượng 15 phương diện tại [SYSTEM_AUDIT.md](SYSTEM_AUDIT.md), lộ trình khắc phục tại [OPTIMIZATION_ROADMAP.md](OPTIMIZATION_ROADMAP.md), và hướng dẫn chạy lại toàn bộ benchmark tại [performance/README.md](performance/README.md).*
