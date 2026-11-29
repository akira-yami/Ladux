# Lộ Trình Tối Ưu Hóa Hệ Thống Ladux (`OPTIMIZATION_ROADMAP.md`)

Lộ trình sắp xếp ưu tiên theo **Tác động lớn / Chi phí thấp trước (`P0` → `P1` → `P2` → `P3`)**. Mỗi hạng mục đều gắn với bằng chứng thực nghiệm đã đo và tiêu chí kiểm chứng lại sau khi sửa. *(Lưu ý: Các đoạn cấu hình/SQL/code dưới đây là giải pháp đề xuất cho giai đoạn kế tiếp; chưa chỉnh sửa source code ứng dụng trong giai đoạn baseline này).*

---

## Giai đoạn P0 — Blocker Bắt Buộc Trước Khi Lên Production (1–2 ngày)

### P0-1. Sửa lỗi `HTTP 500` trên `GET /api/v1/admin/users`
- **Vấn đề hiện tại:** API quản trị danh sách user lỗi hoàn toàn (`HTTP 500`).
- **Bằng chứng phát hiện:** [`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log) (`status: 500`), [`phase_a_app_logs.txt`](performance/results/raw/phase_a_app_logs.txt) (`HibernateException` over collection fetch pagination).
- **Nguyên nhân gốc rễ:** Query kết hợp `@EntityGraph` fetch collection (`roles`) với `Pageable` trong khi `hibernate.query.fail_on_pagination_over_collection_fetch=true`.
- **Giải pháp đề xuất:** Thực hiện 2 bước chuẩn JPA: (1) query `Page<Long> ids = userRepository.findAllIds(pageable)` chỉ lấy ID theo trang; (2) query `findAllWithDetailsByIdIn(ids)` nạp roles/customer bằng `IN` rồi dựng lại `PageImpl`.
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Rất thấp (~1 giờ dev + unit test).
- **Lợi ích kỳ vọng:** Loại bỏ hoàn toàn `HTTP 500`, giữ `LIMIT/OFFSET` chính xác ở DB thay vì kéo toàn bảng vào JVM heap.
- **Cách kiểm chứng sau khi tối ưu:** Thêm `@WebMvcTest`/`@DataJpaTest` cho `admin/users` và chạy lại `00-rate-limit-and-probes.js` xác nhận `admin_users_pagination.status == 200` + dữ liệu trả về đúng `size=10`.

### P0-2. Xử lý `RefreshTokenReuseException` (`HTTP 500` → `401`) & Đồng bộ hóa Refresh đồng thời
- **Vấn đề hiện tại:** Tái sử dụng refresh token (đơn luồng lẫn đa luồng) trả `HTTP 500` hàng loạt (`9/10` request ở concurrency test).
- **Bằng chứng phát hiện:** [`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log) (`second_reuse_status: 500`), [`concurrency_app_logs.txt`](performance/results/raw/concurrency_app_logs.txt) (`RefreshTokenServiceImpl.java:96` → `GlobalExceptionHandler`).
- **Nguyên nhân gốc rễ:** `GlobalExceptionHandler` chưa có `@ExceptionHandler(RefreshTokenReuseException.class)`; đồng thời SPA nếu có 2 request hết hạn cùng gọi `/auth/refresh` sẽ tạo race condition coi token hợp lệ thứ 2 là reuse attack.
- **Giải pháp đề xuất:**
  1. Bổ sung handler cho `RefreshTokenReuseException` trả `HTTP 401` (`TOKEN_REUSE_DETECTED`), xóa cookie refresh và chỉ log mức `WARN` (không stacktrace 500).
  2. Trên frontend (`apiClient`), dùng **single-flight promise lock** để gom nhiều 401 đồng thời thành 1 lời gọi `/auth/refresh` duy nhất; phía backend cân nhắc grace-window rất ngắn (1–2s) hoặc giữ response idempotent nếu token mới vừa sinh trong family.
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Thấp (~2–3 giờ).
- **Lợi ích kỳ vọng:** Chấm dứt `HTTP 500` trong log production và tránh đá nhầm user đang mở nhiều tab/request đồng thời.
- **Cách kiểm chứng sau khi tối ưu:** Chạy `00-rate-limit-and-probes.js` (`second_reuse_status == 401`) và `07-concurrency-integrity.js` (`refresh_reuse_race`: `0` HTTP `5xx`).

### P0-3. Vá lỗi mất cờ `isDefault` khi cập nhật địa chỉ (`PUT /api/v1/user-addresses/{id}`)
- **Vấn đề hiện tại:** Cập nhật chính địa chỉ mặc định với `isDefault: true` khiến user mất sạch địa chỉ mặc định trong DB.
- **Bằng chứng phát hiện:** [`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log) (`put_status: 200`, `put_returned_isDefault: true`, ngay sau đó `default_count_after_update: 0`).
- **Nguyên nhân gốc rễ:** `@Modifying` query reset `is_default = false` trước đó thiếu `clearAutomatically = true` (hoặc thứ tự flush Hibernate ghi đè `address` đã nạp trong persistence context).
- **Giải pháp đề xuất:** Thêm `@Modifying(clearAutomatically = true, flushAutomatically = true)` vào query clear default trong `UserAddressRepository`, nạp lại entity hoặc cập nhật trực tiếp theo thứ tự flush rõ ràng.
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Rất thấp (~30 phút).
- **Lợi ích kỳ vọng:** Bảo toàn tính toàn vẹn địa chỉ mặc định khi checkout.
- **Cách kiểm chứng sau khi tối ưu:** Viết integration test JUnit + chạy `00-rate-limit-and-probes.js` xác nhận `default_count_after_update == 1`.

### P0-4. Kẹp trần `Pageable` ở `NotificationController` & Mở quyền `POST /api/v1/contact`
- **Vấn đề hiện tại:** `/api/v1/notifications?size=5000` bỏ qua trần `50` của `WebConfig`; `POST /api/v1/contact` trả `401` cho khách ẩn danh.
- **Bằng chứng phát hiện:** Source `NotificationController` dùng `PageRequest.of(page, size)` trực tiếp (kiểm tra thủ công sau fix seed trả `200` `size=5000`); [`phase_a_probes_console.log`](performance/results/raw/phase_a_probes_console.log) (`anonymous_contact.status: 401`).
- **Nguyên nhân gốc rễ:** Controller tự tạo `PageRequest` không kẹp `Math.min(Math.max(size, 1), 50)`; `SecurityConfig` chưa `permitAll()` cho `POST /api/v1/contact`.
- **Giải pháp đề xuất:** Inject `Pageable` trực tiếp qua Spring MVC hoặc kẹp `size` max `50`; thêm `HttpMethod.POST, "/api/v1/contact"` vào whitelist (kèm Bucket4j rate-limit riêng theo IP để chống spam).
- **Mức độ ảnh hưởng:** `High`
- **Chi phí & độ phức tạp:** Rất thấp (~30 phút).
- **Lợi ích kỳ vọng:** Bịt lỗ hổng DoS ép dump hàng nghìn bản ghi/request và khôi phục chức năng liên hệ cho khách vãng lai.
- **Cách kiểm chứng sau khi tối ưu:** `00-rate-limit-and-probes.js` kiểm tra `notifications?size=5000` trả `size <= 50` và `anonymous_contact.status == 200`/`201`.

### P0-5. Bật `gzip` trên `frontend/nginx.conf` & Tách lỗi `401` Anonymous `/auth/refresh`
- **Vấn đề hiện tại:** Nginx phục vụ thô `498 KB` JS + `164 KB` CSS không nén; mỗi lượt mở trang đều bắn 1 HTTP `401`.
- **Bằng chứng phát hiện:** [`frontend_headers.txt`](performance/results/raw/frontend_headers.txt) (không có `Content-Encoding`), [`lighthouse_summary.json`](performance/results/raw/lighthouse_summary.json) (Desktop Transfer `1.143 KB`, Mobile Home LCP `7.417 ms`, tất cả 24 lượt đều ghi nhận `/auth/refresh -> 401`).
- **Nguyên nhân gốc rễ:** `frontend/nginx.conf` thiếu block `gzip on;`; `StorefrontProvider` vô điều kiện gọi `refresh()` dù chưa từng có marker phiên đăng nhập ở client.
- **Giải pháp đề xuất:**
  - Bật `gzip on; gzip_vary on; gzip_min_length 1024; gzip_comp_level 6; gzip_types text/plain text/css application/javascript application/json image/svg+xml application/xml;` trong [`frontend/nginx.conf`](frontend/nginx.conf).
  - Dùng flag nhẹ (vd `localStorage`/`sessionStorage` hint `ladux_has_session`) trước khi gọi `/auth/refresh` khi khởi tạo app, hoặc backend trả `204 No Content` / frontend bỏ qua silent check nếu khách chưa từng login.
- **Mức độ ảnh hưởng:** `High`
- **Chi phí & độ phức tạp:** Rất thấp (~1–2 giờ).
- **Lợi ích kỳ vọng:** Giảm lượng tải JS+CSS qua mạng từ **`662 KB` → ~`181 KB` gzip** (`-72%` kích thước wire, theo đo thực tế tại [`frontend_bundle_sizes.json`](performance/results/raw/frontend_bundle_sizes.json)), cải thiện mạnh FCP/LCP Mobile và xóa sạch `401` console error trên Lighthouse (`Best Practices` → `100`).
- **Cách kiểm chứng sau khi tối ưu:** Chạy `check_frontend_headers_and_orders_plan.py` (xác nhận `Content-Encoding: gzip`) và chạy lại `run-lighthouse.mjs` (xác nhận `failed_requests == []` và kiểm tra mức tăng Mobile Perf Score).

### P0-6. Hoàn thiện 18 cấu hình `.env.production` & Bảo mật Caddy API + Healthcheck Prod
- **Vấn đề hiện tại:** `node scripts/preflight.mjs --skip-docker` fail với `18` lỗi; khối API trên Caddy thiếu security headers/giới hạn body; `/actuator/health` trả `503` nếu SMTP gián đoạn.
- **Bằng chứng phát hiện:** Output `preflight.mjs`, [`backend/caddy/Caddyfile`](backend/caddy/Caddyfile), [`monitoring_security_check.json`](performance/results/raw/monitoring_security_check.json).
- **Nguyên nhân gốc rễ:** Thiếu biến miền thật, HTTPS callbacks, CAPTCHA secret thật; `Caddyfile` chỉ gán security headers ở block Web; Docker/LB healthcheck trỏ `/actuator/health` thay vì `/actuator/health/readiness`.
- **Giải pháp đề xuất:** Điền đủ 18 biến production thật, bổ sung header bảo mật (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `CSP`, `request_body { max_size 10MB }`) vào block `LADUX_API_DOMAIN`, cấu hình healthcheck dùng `/actuator/health/readiness` (hoặc tắt `management.health.mail.enabled=false`).
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Thấp (~1–2 giờ ops).
- **Lợi ích kỳ vọng:** Đạt `exit 0` preflight, chặn payload quá khổ & clickjacking API, không bị false-down khi mail server bảo trì.
- **Cách kiểm chứng sau khi tối ưu:** `node scripts/preflight.mjs` pass `0` lỗi; `curl -I /api/v1/...` kiểm tra header Caddy; `curl /actuator/health/readiness` trả `200 UP`.

---

## Giai đoạn P1 — Giải Phóng Bottleneck 3×–5× Hiệu Năng (3–5 ngày)

### P1-1. Thêm Index PostgreSQL cho `orders` & Viết lại Search/Rating dùng GIN/Denormalized
- **Vấn đề hiện tại:** `orders WHERE user_id=? ORDER BY id DESC` đốt `68,76M` buffer hits; search dùng `STRPOS(CONCAT_WS)` và `word_similarity` chạy `Seq Scan` (`idx_products_name_lower_trgm = 0` lần quét); `order=rating` chạy `SubPlan` `201` loops; `countActiveUsesByUser` mất `19,08 ms`.
- **Bằng chứng phát hiện:** [`snapshot_soak_end.json`](performance/results/raw/snapshot_soak_end.json), [`explain_plans.txt`](performance/results/raw/explain_plans.txt), [`explain_orders_id_desc.txt`](performance/results/raw/explain_orders_id_desc.txt), [`orders_indexes_and_unused_check.txt`](performance/results/raw/orders_indexes_and_unused_check.txt).
- **Nguyên nhân gốc rễ:** Thiếu composite index `(user_id, id DESC)` và `(user_id, coupon_id)` trên `orders`; hàm SQL `STRPOS(CONCAT_WS(...))` không sargable; thiếu cột tổng hợp rating.
- **Giải pháp đề xuất:**
  1. Tạo Flyway migration mới:
     ```sql
     CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_orders_user_id_desc ON orders (user_id, id DESC);
     CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_orders_user_coupon ON orders (user_id, coupon_id) WHERE status <> 'CANCELLED';
     ```
  2. Chuẩn hóa search sang `tsvector` hoặc cột `search_text` kèm `GIN (search_text gin_trgm_ops)` dùng toán tử `ILIKE '%kw%'` / `%` (sargable thay vì `STRPOS`).
  3. Thêm cột `avg_rating` và `review_count` trên bảng `products` (cập nhật khi review thay đổi) để loại bỏ `SubPlan 1`.
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Trung bình (~1–2 ngày gồm Flyway migration + test repository).
- **Lợi ích kỳ vọng:** Giảm >95% shared buffer hits cho `/orders/user` (từ ~`1.136` blocks xuống ~`4–12` blocks/call), chuyển `catalog_search` và `discovery` sang Index Scan, đưa p95 ở 50 VUs xuống mục tiêu `< 100 ms`.
- **Cách kiểm chứng sau khi tối ưu:** Chạy `EXPLAIN (ANALYZE, BUFFERS)` xác nhận `Index Scan using idx_orders_user_id_desc` + `Bitmap Index Scan` cho search; chạy `02-api-baseline.js` ở 50 VUs so sánh trực tiếp với bảng baseline cũ (`302,48 ms` & `214,50 ms`).

### P1-2. Loại bỏ 300k DB Query từ `JwtAuthenticationFilter`
- **Vấn đề hiện tại:** `MyUserDetailsServiceImpl` đọc Postgres ở mọi API đã đăng nhập (`300.820` calls, `48,50s` tổng CPU DB trong phiên đo).
- **Bằng chứng phát hiện:** [`snapshot_soak_end.json`](performance/results/raw/snapshot_soak_end.json) (query #4 theo tổng thời gian).
- **Nguyên nhân gốc rễ:** `JwtAuthenticationFilter` parse token nhiều lần và gọi `loadUserByUsername()` mỗi request; `User.customer` là EAGER `@OneToOne` kéo theo bảng `customers` và `user_roles`.
- **Giải pháp đề xuất:** Nhúng `roles`, `userId`, `tokenVersion` vào JWT claims khi cấp access token; cache trạng thái `user:auth:{id}` (`isActive`, `tokenVersion`, `roles`) trên Redis (TTL ngắn `60–120s`, evict khi đổi mật khẩu/khóa user/logout all) và tạo `UserPrincipal` nhẹ trực tiếp trong filter không chạm JPA `Customer`.
- **Mức độ ảnh hưởng:** `Critical`
- **Chi phí & độ phức tạp:** Trung bình (~1 ngày).
- **Lợi ích kỳ vọng:** Cắt bỏ ~`35–45%` số lượt chiếm kết nối `HikariCP`, giảm mạnh contention ở pool 15 kết nối.
- **Cách kiểm chứng sau khi tối ưu:** Chạy lại `03-load-levels.js` (`100` & `200` VUs) và kiểm tra `pg_stat_statements` xác nhận query `users/customers/user_roles` biến mất khỏi Top 10.

### P1-3. Bật Redis Cache cho Storefront Catalog / Discovery / SmartFit & Sửa Lịch Evict 60s
- **Vấn đề hiện tại:** `catalog_search`, `discovery`, `smartfit`, `catalog_list` chưa cache; trong khi cron `expirePendingOrders()` chạy mỗi `60s` dùng `@CacheEvict(allEntries = true)` xóa sạch cache dù không có đơn nào hết hạn.
- **Bằng chứng phát hiện:** [`endpoint_baseline_table.csv`](performance/results/raw/endpoint_baseline_table.csv) (`facets`/`brands` cached ~`60–72 ms` vs uncached `175–302 ms`), [`snapshot_soak_end.json`](performance/results/raw/snapshot_soak_end.json).
- **Nguyên nhân gốc rễ:** Thiếu `@Cacheable` trên trang đầu catalog/discovery/smartfit và lạm dụng `allEntries = true` toàn cục ở cron + service admin.
- **Giải pháp đề xuất:** Cache các truy vấn đọc phổ biến với TTL `60–300s` theo key chuẩn hóa (`page`, `size`, `brand`, `category`, `sort`); chỉ evict cache khi `expirePendingOrders()` thực sự chuyển trạng thái ít nhất `1` đơn (và chỉ evict cache sản phẩm bị ảnh hưởng thay vì `allEntries = true`); đặt command timeout `2s` trên Redis Lettuce client.
- **Mức độ ảnh hưởng:** `High`
- **Chi phí & độ phức tạp:** Trung bình (~1 ngày).
- **Lợi ích kỳ vọng:** Đưa thông lượng đọc catalog lên vùng `1.000+ RPS`, giảm tỷ lệ giữ Hikari connection xuống đáng kể.
- **Cách kiểm chứng sau khi tối ưu:** Chạy `03-load-levels.js` ở `200` VUs xác nhận `p95 < 500 ms` và `throughput` không bị tụt so với `100` VUs.

### P1-4. Tinh chỉnh Kích thước Pool `HikariCP` + Dọn Asset Tĩnh & Lazy-Load Frontend
- **Vấn đề hiện tại:** `HikariCP=15` là cổ chai trong single-node; `frontend/dist` nặng `14,09 MB` (`10,48 MB` `uploads/`, `1,81 MB` favicon) và Home Mobile `CLS = 0,2957` (Desktop `0,3330`).
- **Bằng chứng phát hiện:** [`frontend_bundle_sizes.json`](performance/results/raw/frontend_bundle_sizes.json), [`lighthouse_summary.json`](performance/results/raw/lighthouse_summary.json), [`prometheus_stress_spike_timeseries.csv`](performance/results/raw/prometheus_stress_spike_timeseries.csv).
- **Nguyên nhân gốc rễ:** Pool DB cố định `15` trong khi nhiều query chưa cache; ảnh banner PNG dung lượng ~`2 MB`/ảnh đóng thẳng vào `public/uploads/`; `AIChatbot` + `react-markdown` + `AdminApp` bundle lớn; banner không khóa aspect-ratio CSS (`CLS`).
- **Giải pháp đề xuất:**
  1. Sau khi cắt query thừa (`P1-1..P1-3`), nâng `DB_POOL_SIZE` lên mức phù hợp với DB CPU (vd `25–30` với PG `max_connections=100` khi single-node) và đo lại điểm bão hòa.
  2. Chuyển ảnh trong `public/uploads/` thành **WebP/AVIF kích thước tối ưu (<150 KB/ảnh)** hoặc đưa lên S3/CDN; xóa `favicon.png` `906 KB` (giữ icon chuẩn `16–48px`/`SVG`).
  3. Dùng `React.lazy()` cho `AIChatbot` và kiểm tra `manualChunks` trong [`frontend/vite.config.ts`](frontend/vite.config.ts) tách `vendor-react`, `vendor-markdown`, `vendor-charts`.
  4. Cố định `aspect-ratio` / `min-height` cho hero banner & skeleton card trên Home/Catalog/SmartFit để kéo **`CLS < 0,1`**.
- **Mức độ ảnh hưởng:** `High`
- **Chi phí & độ phức tạp:** Trung bình (~1–2 ngày).
- **Lợi ích kỳ vọng:** Nâng Mobile Lighthouse từ `50–69` lên mục tiêu `>= 85`, đưa `CLS < 0,05` và giảm kích thước `dist` từ `14,1 MB` xuống `< 2 MB`.
- **Cách kiểm chứng sau khi tối ưu:** Chạy `measure_dist.py` (`dist < 2,5 MB`) và `run-lighthouse.mjs` (Mobile Home `Perf >= 85`, `CLS < 0,1`, `LCP < 2.500 ms`).

---

## Giai đoạn P2 — Độ Tin Cậy Nâng Cao & Dọn Nợ Kiến Trúc (1–2 tuần)

### P2-1. Tách Async Sending SMTP khỏi Transaction Đăng nhập & Sửa N+1 `ProductMapper`
- **Vấn đề hiện tại:** Gửi mail cảnh báo/OTP đồng bộ trong luồng login (`MailConnectException` thấy ở log); `ProductMapper` nạp collection `reviews` gây N+1 khi miss cache.
- **Bằng chứng phát hiện:** [`phase_a_app_logs.txt`](performance/results/raw/phase_a_app_logs.txt) (stacktrace `JavaMailSenderImpl.doSend` trong HTTP thread) & phân tích source `ProductMapper`/`LoginService`.
- **Nguyên nhân gốc rễ:** Gọi `mailSender.send()` đồng bộ trong request HTTP; mapping entity sang DTO chạm lazy collection `reviews`.
- **Giải pháp đề xuất:** Đưa gửi email qua `@Async` bounded `ThreadPoolTaskExecutor` + `TransactionSynchronizationManager.registerSynchronization(afterCommit)` (hoặc outbox table); dùng query DTO projection/batch rating cho `ProductMapper` giống `P1-1`.
- **Mức độ ảnh hưởng:** `Medium`
- **Chi phí & độ phức tạp:** Trung bình (~1–2 ngày).
- **Lợi ích kỳ vọng:** Login latency miễn nhiễm với độ trễ/sự cố SMTP server ngoài.
- **Cách kiểm chứng sau khi tối ưu:** Tắt SMTP server khi chạy benchmark login → latency login không tăng và không văng `MailConnectException` trên HTTP thread.

### P2-2. Vá 3 Điểm Consistency Chậm (Coupon Update, Loyalty Level, OAuth2 Cart)
- **Vấn đề hiện tại:** `CouponServiceImpl.updateCoupon()` ghi đè entity có nguy cơ mất biến đếm `usedCount`; `LoyaltyEventListener` không nâng hạng `Customer.level`; `GoogleOAuth2UserServiceImpl` không tạo `Cart`.
- **Bằng chứng phát hiện:** Phân tích source code (*Predicted — chưa kiểm chứng bằng tải riêng*).
- **Nguyên nhân gốc rễ:** Thiếu cập nhật trường chọn lọc và thiếu logic đồng bộ vòng đời user/loyalty.
- **Giải pháp đề xuất:** Chặn ghi đè `usedCount` trong `updateCoupon()`, bổ sung tính toán `level` trong `LoyaltyEventListener`, tạo `Cart` khi đăng ký qua Google OAuth2.
- **Mức độ ảnh hưởng:** `Medium`
- **Chi phí & độ phức tạp:** Thấp (~0,5–1 ngày).
- **Lợi ích kỳ vọng:** Tránh sai lệch dữ liệu đơn hàng, hạng thành viên và giỏ hàng Google user.
- **Cách kiểm chứng sau khi tối ưu:** Thêm JUnit integration test cho từng case.

### P2-3. Mở rộng CI Test Coverage (`@WebMvcTest` + Concurrency Regression) & Xóa Dead Code/Index
- **Vấn đề hiện tại:** Thiếu `@WebMvcTest` slice cho 28 controller; `0` test cho `procurement` & `notification`; `6+` index thừa (`idx_scan=0`); Kotlin `2.3.10` không dùng trong `pom.xml`.
- **Bằng chứng phát hiện:** [`orders_indexes_and_unused_check.txt`](performance/results/raw/orders_indexes_and_unused_check.txt), [`backend/pom.xml`](backend/pom.xml), báo cáo test coverage.
- **Nguyên nhân gốc rễ:** Quá trình phát triển tập trung test unit service mà bỏ qua HTTP controller slice và cleanup schema/dependency.
- **Giải pháp đề xuất:** Đưa `00-rate-limit-and-probes.js` & `07-concurrency-integrity.js` vào pipeline kiểm thử staging; gỡ Kotlin plugin thừa và 48 dependency/UI shim thừa ở frontend; giữ hoặc dọn các index thực sự trùng lặp (`V10`).
- **Mức độ ảnh hưởng:** `Low–Medium`
- **Chi phí & độ phức tạp:** Trung bình (~2–3 ngày).
- **Lợi ích kỳ vọng:** Giảm thời gian build CI/Docker, phát hiện sớm `500`/`401` regression trước merge.
- **Cách kiểm chứng sau khi tối ưu:** `mvn test`, `npm run check`, `k6 run k6/00-rate-limit-and-probes.js`.

---

## Giai đoạn P3 — Mở Rộng Hạ Tầng & Observability Production (Khi Vượt Mốc 1 Node)

### P3-1. Đưa Prometheus + Grafana + Alerting + Read Replica / Multi-Instance vào Production
- **Vấn đề hiện tại:** `docker-compose.prod.yml` là single-node không có giám sát thời gian thực hay cảnh báo.
- **Bằng chứng phát hiện:** [`backend/docker-compose.prod.yml`](backend/docker-compose.prod.yml) vs bộ monitoring trong [`performance/monitoring/`](performance/monitoring/).
- **Nguyên nhân gốc rễ:** Hạ tầng prod tối giản, chưa tách monitoring profile.
- **Giải pháp đề xuất:** Đóng gói cấu hình [`performance/monitoring/`](performance/monitoring/) thành compose profile `--profile observability` cho production, thiết lập cảnh báo khi `hikaricp_connections_pending > 5` quá `30s`, `http_5xx_rate > 0,5%`, hoặc JVM Heap > `85%`. Khi tải tăng gấp 10× thực sự, chạy tối thiểu `2` instance `app` sau Caddy load balancer + PgBouncer/Read Replica cho catalog.
- **Mức độ ảnh hưởng:** `High` (khi scale dài hạn)
- **Chi phí & độ phức tạp:** Trung bình–Cao (~3–5 ngày + chi phí hạ tầng).
- **Lợi ích kỳ vọng:** Loại bỏ SPOF, nhìn thấy sớm điểm nghẽn trước khi người dùng báo lỗi.
- **Cách kiểm chứng sau khi tối ưu:** Chạy `04-stress-and-breakpoint.js` với 2 replica `app` + đã áp dụng `P1` và xác nhận alert Grafana kích hoạt đúng ngưỡng.
