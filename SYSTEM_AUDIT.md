# Đánh Giá Toàn Diện Chất Lượng Hệ Thống (`SYSTEM_AUDIT.md`)

**Dự án:** Ladux E-commerce & SmartFit Laptop Platform  
**Tổng điểm:** **`61,33 / 100`** (`NO-GO` đối với Production trước khi xử lý các blocker P0)  
**Dữ liệu chấm điểm:** [`performance/results/raw/system_audit_scores.json`](performance/results/raw/system_audit_scores.json)  
**Biểu đồ tổng hợp:** ![Audit Scores](performance/results/charts/07-system-audit-scores.png)

---

## 1. Thang điểm & Tiêu chí công khai (Rubric)

Mỗi phương diện được chấm trên thang **`0 – 10`** theo chuẩn hệ thống chuẩn bị đưa vào production thực tế (không cộng điểm hình thức chỉ vì dùng nhiều công nghệ):
- **`8,5 – 10,0`:** Đạt chuẩn production khắt khe, đã kiểm chứng chịu tải/lỗi/bảo mật, không có lỗ hổng chặn phát hành.
- **`7,0 – 8,4`:** Nền tảng kỹ thuật vững, đảm bảo tính đúng đắn cốt lõi, chỉ còn nợ kỹ thuật mức Medium/Low.
- **`5,5 – 6,9`:** Hoạt động tốt trong kịch bản dev/demo và tải thấp, nhưng còn bottleneck rõ rệt, thiếu kiểm chứng hoặc lỗi cấu hình/runtime cản trở production.
- **`< 5,5`:** Chưa đạt ngưỡng an toàn để triển khai thực tế (`blocker` nghiêm trọng hoặc thiếu kiểm soát vận hành).

| # | Phương diện | Trọng số | Điểm (/10) | Điểm quy đổi | Tóm tắt căn cứ |
|---:|---|---:|---:|---:|---|
| 1 | Software Architecture | 8% | 6,5 | 5,20 | Modular monolith rõ ràng, có outbox/ShedLock/Redis, nhưng tầng Web filter & catalog còn phụ thuộc DB nóng |
| 2 | Code Quality | 6% | 6,0 | 3,60 | Validation/DTO ổn, nhưng dính bug `500` ở `admin/users`, `refresh reuse`, mất `isDefault`, nhiều dead code/deps |
| 3 | Maintainability | 6% | 6,2 | 3,72 | 62 Flyway migrations & TS check sạch, nhưng lệch config dev/prod và có migration ordering/type mismatch |
| 4 | Scalability | 8% | 5,5 | 4,40 | Stateless JWT + Redis + ShedLock tốt, nhưng nghẽn cổ chai `Hikari(15)` khiến plateau ~`570–615 RPS` |
| 5 | Performance | 10% | 5,6 | 5,60 | `p95=50,6 ms` ở 50 VUs, nhưng `746,5 ms` ở 200 VUs, Mobile Home Lighthouse `50/100`, thiếu Nginx gzip |
| 6 | Reliability | 8% | 6,2 | 4,96 | `0%` HTTP 5xx ở Load/Stress/Spike/Soak & hồi phục tốt, nhưng 2 API dính `500`, Lettuce thiếu command timeout |
| 7 | Availability | 6% | 5,5 | 3,30 | Có liveness/readiness & graceful shutdown, nhưng single-node + `/actuator/health` `503` khi SMTP down |
| 8 | Security | 10% | 6,4 | 6,40 | Bucket4j, HMAC SHA-512, Actuator auth tốt; vướng `size=5000`, `"admin"` hardcode, thiếu CSP & header Caddy API |
| 9 | Database Design | 8% | 6,2 | 4,96 | Schema chuẩn hóa tốt + `pg_trgm`, nhưng thiếu index `orders(user_id, id DESC)` gây `68,76M` block hits |
| 10 | Data Consistency | 7% | 7,4 | 5,18 | Bất biến kho/coupon/IPN/cancel đạt `100%`; trừ điểm lỗi mất `isDefault` địa chỉ & lost-update tiềm ẩn khi admin sửa coupon |
| 11 | Concurrency Handling | 7% | 7,6 | 5,32 | `0` deadlock ở AB-BA 30 VUs (`FOR NO KEY UPDATE`), khóa bi quan chính xác; trừ điểm `9/10` 500 ở refresh reuse |
| 12 | Testing Coverage | 5% | 5,8 | 2,90 | `227` BE tests + `57` FE tests + `13` script tests pass, nhưng thiếu `@WebMvcTest`, 0 test ở 2 module, thiếu concurrency test gốc |
| 13 | Observability | 4% | 5,5 | 2,20 | Actuator + Micrometer chuẩn, nhưng `docker-compose.prod.yml` không kèm Prometheus/Grafana/Alerting/Tracing |
| 14 | Deployment & DevOps | 4% | 5,6 | 2,24 | Dockerfile non-root + `ExitOnOutOfMemoryError` + preflight hay, nhưng `.env.production` fail 18 lỗi & Nginx thiếu gzip |
| 15 | Production Readiness | 3% | 4,5 | 1,35 | Không đủ điều kiện go-live ngay vì 18 lỗi preflight, 2 HTTP 500, DoS `size=5000`, `401` ở `/contact` |
| | **TỔNG CỘNG** | **100%** | — | **`61,33`** | **VERDICT: `NO-GO`** |

---

## 2. Đánh giá chi tiết 15 phương diện

### 2.1 Software Architecture (`6,5 / 10` — 8%)
- **Điểm mạnh:** Backend Spring Boot `4.0.9` tổ chức module theo domain (`catalog`, `identity`, `order`, `payment`, `marketing`, `notification`, `inventory`, `procurement`, `discovery`, `smartfit`, `shared`) khá sạch; bật `spring.jpa.open-in-view=false`; tách luồng thanh toán VNPay kèm `VNPaySettlementService` + `ShedLock` `7.7.0` tránh chạy trùng khi scale nhiều instance; có pattern outbox/reconciliation cho refund/webhook.
- **Hạn chế:** `JwtAuthenticationFilter` thực hiện parse token nhiều lần và truy vấn DB `UserDetails` cho mọi request có auth (`300.820` queries trong phiên benchmark); nhiều API storefront nóng chưa qua tầng cache phân tán; tác vụ `LoginService` còn gọi gửi email SMTP đồng bộ và mở transaction `REQUIRES_NEW` ngay trong luồng đăng nhập ([`phase_a_app_logs.txt`](performance/results/raw/phase_a_app_logs.txt) cho thấy `MailConnectException` khi SMTP đóng); frontend nhúng nặng `AIChatbot` và trạng thái toàn cục trong `StorefrontProvider`.

### 2.2 Code Quality (`6,0 / 10` — 6%)
- **Điểm mạnh:** Sử dụng DTO Request/Response riêng biệt có Jakarta Bean Validation (`@Valid`, `@NotBlank`, `@Positive`), enum domain chặt chẽ (`OrderStatus`, `PaymentStatus`, `DiscountType`), cấu hình `GlobalExceptionHandler` có `requestId` MDC tracing (`RequestIdFilter`).
- **Hạn chế (đã xác minh):**
  - `RefreshTokenReuseException` bị ném ở `RefreshTokenServiceImpl:96` nhưng không có handler trong `GlobalExceptionHandler` → rơi xuống handler tổng trả **`HTTP 500`** ([`concurrency_app_logs.txt`](performance/results/raw/concurrency_app_logs.txt)).
  - `UserRepository` / `UserController` dùng `@EntityGraph` collection kết hợp `Pageable` vi phạm `fail_on_pagination_over_collection_fetch=true` → **`HTTP 500`** trên `/api/v1/admin/users`.
  - `UserAddressRepository` query `@Modifying` clear default thiếu `clearAutomatically = true`, gây stale persistence context và ghi đè mất `isDefault=true`.
  - `NotificationController` tạo `PageRequest.of(page, size)` thủ công nên bỏ qua cấu hình `max-page-size=50` của `WebConfig`.
  - `backend/pom.xml` khai báo Kotlin `2.3.10` không dùng; `frontend/package.json` tồn tại 14 dependencies không được import và 46 UI shim thừa trong `ui/*`.

### 2.3 Maintainability (`6,2 / 10` — 6%)
- **Điểm mạnh:** Hệ thống migration `Flyway` `V1..V62` bài bản; frontend pass `tsc --noEmit` + Vitest (`14` files / `57` tests) + Vite build sạch; tài liệu trong `docs/` (`PRODUCTION_AUDIT.md`, `PROJECT_STATUS.md`, `frontend-performance.md`) có lịch sử theo dõi tiến độ.
- **Hạn chế:** Có hiện tượng lệch cấu hình giữa `application-dev.properties` (TTL Redis `600s`, SMTP dummy) và `application-prod.properties` (`300s`); một số chi tiết schema tồn đọng như `ProductSupplierRepository` dùng sai kiểu ID (`Long` vs `Integer`), migration devdata `V55` bị vấn đề thứ tự chạy, `admin` username bị hardcode trong kiểm tra quyền một số chỗ.

### 2.4 Scalability (`5,5 / 10` — 8%)
- **Điểm mạnh:** Authentication stateless bằng JWT, Bucket4j & Spring Cache lưu tập trung trên Redis, scheduler có ShedLock nên về mặt lý thuyết có thể nhân bản container `app` theo chiều ngang.
- **Điểm yếu thực nghiệm:** Trên một node đơn `app (768m)` + `HikariCP(15)`, tải thông lượng đạt knee tại **`100` VUs (`411,97 RPS`)**, bắt đầu suy thoái ở **`200` VUs (`352,16 RPS`, `p95 = 746,47 ms`)**, và bị khóa trần ở **`~570–615 RPS`** dù tăng lên tới `1.000` VUs. Nguyên nhân không phải do hết CPU mà do **tất cả API đọc Catalog/User/Order đều tranh giành `15` kết nối Postgres**, biến DB thành điểm thắt cổ chai khi nhân bản node `app`.

### 2.5 Performance (`5,6 / 10` — 10%)
- **Backend:** Rất nhanh dưới tải vừa (`<= 50` VUs: `p95 = 50,59–70,41 ms`), nhưng tụt dốc mạnh trên `100` VUs (`p95 = 236,93 ms` → `200` VUs `746,47 ms` → `Stress` `1.846,76 ms`, `p99 = 5.867 ms`). Bộ 4 API đọc không cache (`catalog_search` `302,5 ms`, `discovery` `270,4 ms`, `smartfit` `268,7 ms`, `orders_user` `214,5 ms`) chênh `3,5×–5×` so với API có Redis cache (`facets` `59,7 ms`, `brands` `71,8 ms`).
- **Frontend:** Lighthouse Desktop ổn (`79/93/99/91`), nhưng **Mobile kém (`50/69/73/60`)** với **Home Mobile `LCP = 7.417 ms`**, `FCP = 4.346 ms`, `CLS = 0,2957` (Desktop `0,3330`). Nguyên nhân gốc: Nginx không bật `gzip`, bundle JS/CSS truyền thô `662 KB`, tổng gói `dist` tới `14,09 MB` (`uploads` + `favicon` chiếm >87%), và mọi trang tải lần đầu đều gọi anonymous `/auth/refresh` bị `401`.

### 2.6 Reliability (`6,2 / 10` — 8%)
- **Điểm mạnh:** Trong tổng hơn **560.000 HTTP requests** của toàn chuỗi Load, Stress, Spike, Recovery và Soak 10 phút, ứng dụng đạt **`0,00%` HTTP `5xx`**, không rò rỉ memory, không deadlock DB, hồi phục tức thời về `p95 = 20,64 ms`.
- **Điểm yếu:** Ba lỗi runtime tái hiện dễ dàng trong vận hành thật (`admin/users` `500`, `auth/refresh` reuse `500`, `user-addresses` mất `isDefault`), trang `/contact` chặn khách vãng lai (`401`), và `RateLimitConfig` dùng Lettuce client standalone chưa đặt command timeout (nếu Redis treo mạng, filter có thể block thread Tomcat — *dự đoán từ code*).

### 2.7 Availability (`5,5 / 10` — 6%)
- **Điểm mạnh:** Bật đầy đủ `/actuator/health/liveness`, `/actuator/health/readiness`, `server.shutdown=graceful`.
- **Điểm yếu:** Kiến trúc triển khai `docker-compose.prod.yml` là single-instance cho cả `app`, `postgres`, `redis`, `caddy` (SPOF). Ngoài ra, kiểm thử thực nghiệm tại [`monitoring_security_check.json`](performance/results/raw/monitoring_security_check.json) ghi nhận `/actuator/health` trả **`HTTP 503`** khi SMTP không kết nối được (do mail health contributor nằm trong nhóm mặc định), nếu load balancer check `/actuator/health` thay vì `/actuator/health/readiness` sẽ đánh rớt toàn bộ service một cách oan uổng. Đồng thời cron `expirePendingOrders()` chạy mỗi `60s` thực hiện `@CacheEvict(allEntries = true)` gây "cold cache storm" mỗi phút.

### 2.8 Security (`6,4 / 10` — 10%)
- **Điểm mạnh:** Rate limiting theo IP/User với Bucket4j + Redis trả header `Retry-After` chuẩn; `/actuator/prometheus` yêu cầu quyền ADMIN (`401` khi ẩn danh); VNPay kiểm tra chữ ký HMAC SHA-512 chặt chẽ; JWT access/refresh token tách Cookie HttpOnly.
- **Lỗ hổng & rủi ro:**
  - `GET /api/v1/notifications?size=5000` cho phép ép server tải tới 5.000 bản ghi/request (rủi ro DoS bộ nhớ/DB).
  - `RefreshTokenReuseException` (tình huống nghi ngờ đánh cắp token) làm sập luồng xử lý thành `HTTP 500` thay vì thu hồi phiên gọn gàng kèm `401`/`403` và log cảnh báo có kiểm soát.
  - `Caddyfile` khối `LADUX_API_DOMAIN` thiếu security headers (`X-Frame-Options`, `X-Content-Type-Options`, `Strict-Transport-Security`, `Content-Security-Policy`) và thiếu `request_body { max_size ... }`.
  - Còn chỗ kiểm tra quyền bằng username `"admin"` cứng thay vì hoàn toàn dựa trên `ROLE_ADMIN`; `.env.production` hiện tại chưa có `CAPTCHA_SECRET` hợp lệ.

### 2.9 Database Design (`6,2 / 10` — 8%)
- **Điểm mạnh:** Mô hình quan hệ đầy đủ (`users`, `customers`, `products`, `product_variants`, `orders`, `order_items`, `payments`, `stock_movements`, `coupons`, `reviews`, `refund_attempts`, `shedlock`), khóa ngoại rõ ràng, `version` column hỗ trợ optimistic/pessimistic locking, có `pg_trgm` extension.
- **Điểm yếu:**
  - Thiếu composite index `(user_id, id DESC)` trên `orders` → gây **`68,76 triệu` shared_blks_hit** ở query phân trang đơn hàng của user.
  - Thiếu index `(user_id, coupon_id)` trên `orders` → `countActiveUsesByUser` mất **`19,08 ms`**.
  - Search & Discovery viết SQL (`STRPOS(CONCAT_WS(...))` và `word_similarity(...) >= 0.4`) không tận dụng được `idx_products_name_lower_trgm` (`0` lần dùng!).
  - Thiếu cột thống kê đánh giá (`rating_avg`, `rating_count`) trên `products` nên `order=rating` phải chạy subquery `201` lần mỗi trang.
  - Có chỉ mục trùng từ `V10` (`product_suppliers`) và loạt index `0` lần quét.

### 2.10 Data Consistency (`7,4 / 10` — 7%)
- **Điểm mạnh:** Toàn bộ 5 bài test bất biến tồn kho, coupon toàn cục, coupon theo user, VNPay IPN idempotency và hủy đơn hoàn kho đều giữ đúng tuyệt đối 100% số liệu DB.
- **Điểm trừ:** `PUT /api/v1/user-addresses/{id}` làm mất `isDefault` trong DB (đã chứng minh thực nghiệm); `CouponServiceImpl.updateCoupon()` đọc-sửa-ghi không bảo toàn `usedCount` nếu chạy cùng checkout (*dự đoán từ code*); `LoyaltyEventListener` chưa cập nhật tự động `Customer.level` (*dự đoán từ code*); luồng Google OAuth2 (`GoogleOAuth2UserServiceImpl`) tạo user mới không khởi tạo sẵn `Cart` (*dự đoán từ code*).

### 2.11 Concurrency Handling (`7,6 / 10` — 7%)
- **Điểm mạnh:** Điểm cao nhất trong toàn hệ thống. Xử lý race condition bằng khóa bi quan (`PESSIMISTIC_WRITE`) kết hợp trạng thái hợp lệ và `stock_movements` audit log chứng minh qua thực nghiệm: **0 deadlock** ở `30` VUs AB-BA (`cart` vs `orders` + `users` `FOR NO KEY UPDATE`), `0` overselling, `0` vượt trần coupon.
- **Điểm trừ:** Xoay vòng refresh token đồng thời (`10` VUs cùng gửi 1 token — rất dễ xảy ra khi 1 tab SPA gửi nhiều API bị hết hạn 401 cùng lúc!) làm 1 thread thắng `200` và **`9` thread nổ `HTTP 500`** thay vì đồng bộ hóa hoặc trả lỗi `401` sạch.

### 2.12 Testing Coverage (`5,8 / 10` — 5%)
- **Điểm mạnh:** Có `227` backend tests, `57` frontend Vitest tests (`14` files) và `13` script tests (`preflight`, `check-vnpay`) đều pass sạch.
- **Thiếu hụt:** `0` `@WebMvcTest` controller slice test (vì vậy lỗi `admin/users` 500, `contact` 401, `notifications?size=5000`, `refresh reuse` 500 lọt qua CI); `0` unit test cho 2 module `procurement` và `notification`; `ProductRepositoryTest` không chạy hiệu quả; hoàn toàn chưa có bộ k6/concurrency/Lighthouse tích hợp trước khi xây dựng suite tại `performance/`.

### 2.13 Observability (`5,5 / 10` — 4%)
- **Điểm mạnh:** Backend tích hợp `spring-boot-starter-actuator` + `micrometer-registry-prometheus` + `RequestIdFilter` đưa `requestId` vào log và response lỗi, đo được chi tiết HikariCP, JVM GC, Tomcat, HTTP percentiles (`http_server_requests_seconds_bucket`).
- **Thiếu hụt:** Trong [`backend/docker-compose.prod.yml`](backend/docker-compose.prod.yml) không có Prometheus, Grafana, Exporters, Alertmanager hay distributed tracing (OpenTelemetry). Chỉ có metric thô ở endpoint nhưng không có cơ chế thu thập/lưu trữ/cảnh báo khi lên production.

### 2.14 Deployment & DevOps (`5,6 / 10` — 4%)
- **Điểm mạnh:** `backend/Dockerfile` multi-stage build nhẹ, chạy non-root user `ladux`, cấu hình JVM container-aware `-XX:MaxRAMPercentage=65 -XX:+UseG1GC -XX:+ExitOnOutOfMemoryError`; hệ thống có sẵn `scripts/preflight.mjs` kiểm tra nghiêm ngặt cấu hình trước khi deploy.
- **Điểm yếu:** Hiện tại `.env.production` fail preflight `18` lỗi; `frontend/nginx.conf` thiếu bật `gzip` (và `gzip_types`) dù cấu hình cache header `immutable` cho `/assets/` đã đúng; `Caddyfile` cấu hình chưa cân xứng giữa web và API; chưa có pipeline CI tự động chạy perf regression hay Lighthouse gate.

### 2.15 Production Readiness (`4,5 / 10` — 3%)
- **Tổng kết:** Do tồn tại đồng thời blocker vận hành (`18` lỗi preflight), blocker tính đúng đắn & ổn định (`2` API HTTP `500`, mất `isDefault` địa chỉ, `/contact` `401`), rủi ro bảo mật/DoS (`size=5000`, refresh reuse 500) và rủi ro hiệu năng Mobile (`LCP 7,42s`, Nginx không gzip) + nút thắt `Hikari(15)` ở 200 VUs, hệ thống ở trạng thái **`NO-GO`** cho production thực tế.

---

## 3. Sổ đăng ký phát hiện hợp nhất (Consolidated Findings Register)

| STT | Phân loại | Mức độ | Xác minh | Mô tả ngắn & Bằng chứng |
|---:|---|---|---|---|
| F01 | Reliability / Code | **Critical** | Verified | `GET /api/v1/admin/users?page=0&size=10` → `HTTP 500` (`HibernateException` collection fetch pagination) |
| F02 | Security / Concurrency | **Critical** | Verified | `POST /api/v1/auth/refresh` reuse → `HTTP 500` đơn luồng & `9/10` luồng đồng thời (`RefreshTokenReuseException`) |
| F03 | Data Consistency | **Critical** | Verified | `PUT /api/v1/user-addresses/{id}` (`isDefault=true`) xóa cờ mặc định (`default_count_after_update=0`) |
| F04 | Scalability / Performance | **Critical** | Verified | `HikariCP(15)` bão hòa từ `100–200` VUs (`155` pending threads, `p95=746 ms` @ 200 VUs, plateau `~570-615 RPS`) |
| F05 | Database / Performance | **Critical** | Verified | `orders WHERE user_id=? ORDER BY id DESC` quét ngược `orders_pkey` tốn `68,76M` blocks (`83,78M` tuples) |
| F06 | DevOps / Security | **Critical** | Verified | `.env.production` fail `node scripts/preflight.mjs --skip-docker` với `18` lỗi cấu hình |
| F07 | Architecture / Performance | **High** | Verified | `MyUserDetailsServiceImpl` truy vấn DB `300.820` lần trong `JwtAuthenticationFilter` |
| F08 | Frontend / Performance | **High** | Verified | `frontend/nginx.conf` không nén `gzip`; `dist=14,09 MB`; Home Mobile Lighthouse **`50/100`** (`LCP 7,42s`, `CLS 0,333`) |
| F09 | Security / Code | **High** | Verified | `GET /api/v1/notifications?size=5000` bỏ qua `maxPageSize=50` (*controller code + check sau fix seed*) |
| F10 | Database / Performance | **High** | Verified | Search (`STRPOS`) & Discovery (`word_similarity`) bỏ qua `idx_products_name_lower_trgm` (`0` scans); `order=rating` gây `SubPlan` (`201` loops) |
| F11 | Functional / API | **High** | Verified | Anonymous `POST /api/v1/contact` trả `HTTP 401` |
| F12 | Frontend / UX | **High** | Verified | Mọi route tải ẩn danh đều kích hoạt `POST /api/v1/auth/refresh -> 401` (`lighthouse_summary.json`) |
| F13 | Security / Infra | **Medium** | Verified | `Caddyfile` thiếu security headers & `max_size` cho `LADUX_API_DOMAIN`, thiếu CSP |
| F14 | Availability / Caching | **Medium** | Predicted | `expirePendingOrders()` evict `allEntries=true` mỗi `60s`; `RateLimitConfig` Lettuce thiếu command timeout |
| F15 | Database / Performance | **Medium** | Verified | `Coupon.countActiveUsesByUser` mất `19,08 ms` do thiếu index `orders(user_id, coupon_id)` |
| F16 | Availability / Health | **Medium** | Verified | `/actuator/health` trả `503` khi SMTP offline dù `readiness` = `UP` |
| F17 | Performance / Reliability | **Medium** | Predicted | `LoginService` gửi mail đồng bộ & `ProductMapper` nạp toàn bộ `reviews` của sản phẩm |
| F18 | Data Consistency | **Medium** | Predicted | `CouponServiceImpl.updateCoupon` nguy cơ lost-update `usedCount`; `LoyaltyEventListener` không update `Customer.level`; OAuth2 thiếu khởi tạo `Cart` |
| F19 | Maintainability / Bloat | **Low** | Verified | `6+` unused DB indexes (`idx_scan=0`), Kotlin `2.3.10` thừa trong `pom.xml`, `48` deps/shims thừa ở FE, `1,81 MB` favicon trùng |
