# Kế hoạch cải thiện kiến trúc Ladux

## 1. Vấn đề

Phần lõi nghiệp vụ đã đúng. Các vấn đề còn lại:

- Ảnh avatar của người dùng đang nằm trong git.
- Quyền admin chỉ được kiểm tra ở một lớp.
- Ranh giới module chưa có gì kiểm tra.
- Event chạy đồng bộ: lỗi cộng điểm loyalty làm rollback việc giao đơn.
- Cache bị xóa toàn bộ mỗi 60 giây.
- Frontend chia server state ra ba nơi, có component trên 1500 dòng và không có ErrorBoundary.
- Hạ tầng chưa pin image, backup chưa được lên lịch, CI không build image.

## 2. Yêu cầu

1. Thứ tự ưu tiên: an toàn dữ liệu, rồi kiến trúc, rồi vận hành.
2. Backend tách module ở mức nhẹ: ArchUnit kiểm tra ranh giới, đóng băng vi phạm hiện có, sửa các điểm nóng. Không dùng Spring Modulith, không dùng ports/adapters.
3. Tách controller public và admin, sửa frontend theo đường dẫn mới, thêm rule ArchUnit cho đường dẫn admin.
4. Xóa cache có chọn lọc, giữ nguyên các cache hiện có.
5. Frontend tổ chức lại sâu: cấu trúc `features/`, TanStack Query, tách các component lớn.
6. Xóa avatar khỏi lịch sử git là task riêng, chỉ chạy sau khi được xác nhận.
7. Sau mỗi task, `mvn clean verify` và `npm run check` vẫn xanh.

## 3. Bối cảnh hiện tại

- `OrderStateMachineImpl.expirePendingOrders` xóa toàn bộ `orders`, `products`, `coupons` mỗi 60 giây. `OrderServiceImpl.createOrder` xóa 6 cache bằng `allEntries`.
- Phụ thuộc chéo giữa các module (chỉ tính điểm nóng):
  - `OrderServiceImpl`, `OrderStateMachineImpl` dùng `UserRepository` và `NotificationRepository`.
  - `ReviewServiceImpl` dùng `OrderRepository`.
  - `RefundWorkflowService` dùng `CustomerRepository`.
  - `BootstrapAdminService` dùng `CartRepository`.
  - Inventory và procurement dùng `ProductVariantRepository`.
- Trang admin ở frontend gọi `GET /brands` (đường dẫn public) để đọc, và `/admin/color` (số ít) cho màu sắc.
- `uploads/` chứa cả ảnh seed (product, brand, category, banner) mà demo cần, lẫn `uploads/avatar/<uuid>.*` của người dùng.

## 4. Giải pháp

```mermaid
flowchart TB
  subgraph P0["Giai đoạn 0: An toàn dữ liệu"]
    T1[T1 Dọn repo] --> T2[T2 Xóa avatar khỏi lịch sử ⚠️ cần xác nhận]
  end
  subgraph P1["Giai đoạn 1: Bảo mật và kiến trúc backend"]
    T3[T3 Tách admin controller] --> T4[T4 ArchUnit + đóng băng]
    T4 --> T5[T5 API giữa module] --> T6[T6 Event sau commit]
    T6 --> T7[T7 Xóa cache có chọn lọc] --> T8[T8 Dọn build/config]
  end
  subgraph P2["Giai đoạn 2: Frontend"]
    T9[T9 ESLint + ErrorBoundary] --> T10[T10 Query layer] --> T11[T11 Bỏ server state khỏi Zustand]
    T11 --> T12[T12 features/] --> T13[T13 Tách god components]
  end
  subgraph P3["Giai đoạn 3: Vận hành"]
    T14[T14 Docker/compose] --> T15[T15 Backup] --> T16[T16 CI] --> T17[T17 Tài liệu]
  end
  P0 --> P1 --> P2 --> P3
```

Hướng phụ thuộc giữa các module sau T5: gọi nhau qua service hoặc API công khai, chỉ truyền ID hoặc DTO. Notification và loyalty nhận event sau commit.

```mermaid
flowchart LR
  ordering -->|InventoryService, CouponRedemptionService, PaymentAttemptService| inventory & promotion & payment
  ordering -->|UserLookup| identity
  catalog -->|PurchaseVerification| ordering
  ordering -. OrderDeliveredEvent / OrderStatusChangedEvent .-> customer & notification
```

## 5. Các task

### Giai đoạn 0: An toàn dữ liệu

#### T1. Dọn repo, ngừng theo dõi dữ liệu runtime

**Mục tiêu:** git không còn theo dõi ảnh người dùng hay file build; clone mới vẫn chạy demo đủ ảnh.

**Cách làm**
- `.gitignore`: thêm `uploads/avatar/*` và `!uploads/avatar/default_avatar*.jpg`. Các thư mục ảnh seed vẫn được theo dõi.
- `git rm -r --cached` cho: `uploads/avatar/<uuid>.*`, `output/`, `frontend/build-log.txt`, `package.json` và `package-lock.json` ở root (sau khi kiểm tra root không dùng zustand), `frontend/pnpm-workspace.yaml`, và khối `pnpm` trong `frontend/package.json`.
- `compose.yaml`: đổi `name: backend` thành `name: ladux` chỉ khi được đồng ý (đổi tên làm mất liên kết với volume hiện có). Mặc định giữ nguyên.
- Repo `.git` lồng trong `backend/`: sao lưu ra `../ladux-backend-git-backup`, hỏi trước khi xóa.
- CI: ghi file dependency JSON vào `$RUNNER_TEMP` thay vì `output/`.

**Kiểm chứng**
- `git ls-files uploads/avatar` chỉ còn ảnh mặc định.
- Clone mới vào thư mục tạm, `docker compose up --wait`, storefront hiển thị đủ ảnh sản phẩm.
- Upload thử một avatar thì `git status` sạch. CI xanh.

#### T2. Xóa avatar khỏi lịch sử git ⚠️

> **Bắt buộc dừng lại để chờ xác nhận trước khi chạy.**

**Mục tiêu:** các commit cũ trên GitHub không còn chứa ảnh avatar.

**Cách làm**
1. Kiểm tra repo có fork không; đóng hoặc merge các PR đang mở.
2. Sao lưu `git clone --mirror` ra ngoài thư mục OneDrive.
3. Trên một bản mirror clone mới, chạy `git-filter-repo --sensitive-data-removal --invert-paths --path-glob 'uploads/avatar/*'` (cần bản 2.47 trở lên), giữ lại avatar mặc định.
4. Đếm số PR bị ảnh hưởng qua `.git/filter-repo/changed-refs`.
5. Tạm tắt branch protection, chạy `git push --force --mirror`, rồi bật lại.
6. Gửi ticket cho GitHub Support kèm "First Changed Commit" để xóa cache view.
7. Clone lại các bản local.

**Kiểm chứng**
- `git log --all -- 'uploads/avatar/*'` chỉ còn avatar mặc định; CI trên lịch sử mới vẫn xanh.
- Trên GitHub, tìm theo SHA cũ của một avatar thì không còn thấy file.

### Giai đoạn 1: Bảo mật và kiến trúc backend

#### T3. Tách controller public và admin, kiểm tra quyền ở cả hai lớp

**Mục tiêu:** mọi thao tác admin nằm dưới `/api/v1/admin/**`, để cả rule URL lẫn `@PreAuthorize` đều có hiệu lực.

**Cách làm**
- Brand, Category, Color, Product image: tách thành `XxxController` (chỉ GET public) và `AdminXxxController` (`/api/v1/admin/xxx`).
- Đổi `/admin/color` thành `/admin/colors`. Với `/brands/search`, `/name/{name}`, `/slug/{slug}`: kiểm tra từng endpoint xem storefront có dùng không, nếu chỉ admin dùng thì chuyển sang admin.
- Chuyển `ChatbotController` `/index-product`, `/index-all` sang `AdminChatbotController` `/api/v1/admin/chatbot/**`.
- `ColorService` trả về `ColorResponse`; controller thôi map entity.
- Sửa `frontend/src/admin/api/adminApi.ts` và `services/colorService.ts` theo đường dẫn mới.
- Thêm rule ArchUnit:
  - Class có `@PreAuthorize("hasRole('ADMIN')")` ở method hoặc class thì `@RequestMapping` phải bắt đầu bằng `/api/v1/admin`.
  - Một controller không được map đồng thời đường dẫn public và admin.
  - Controller không được phụ thuộc vào `..entity..`.

**Kiểm chứng**
- Integration test: ẩn danh hoặc khách gọi `POST /api/v1/chatbot/index-all` và `POST /api/v1/brands` nhận 403 hoặc 404; admin gọi đường dẫn mới nhận 2xx.
- Test fixture xác nhận rule ArchUnit thật sự bắt được vi phạm.
- Admin portal thêm, sửa, xóa được brand, category, màu sắc; đường dẫn cũ bị từ chối.

#### T4. ArchUnit kiểm tra ranh giới module, đóng băng vi phạm, thêm plugin chất lượng

**Mục tiêu:** không thêm được vi phạm mới; số vi phạm cũ chỉ giảm dần.

**Cách làm**
- Thêm rule:
  - `slices().matching("org.akira.ladux.(*)..").should().beFreeOfCycles()`.
  - Class module A không được phụ thuộc vào `B.repository` hay `B.service.impl` của module B khác.
  - Entity không được tham chiếu entity của module khác (đóng băng, chỉ ghi nhận, chưa sửa).
- Bọc các rule bằng `FreezingArchRule.freeze(...)`. Store ở `src/test/resources/archunit_store`, commit vào git. CI chạy với `-Darchunit.freeze.store.default.allowStoreCreation=false`.
- Thêm jacoco (chỉ báo cáo, chưa đặt ngưỡng) và spotless (`check` ở phase `verify`). Format một lần trong một commit riêng.

**Kiểm chứng**
- Một fixture class vi phạm (repository của module khác) làm test fail.
- Store được tạo với số vi phạm cụ thể; ghi con số này vào `docs`.
- Thêm thử `import ordering.repository` vào một class catalog thì `mvn verify` đỏ; bỏ đi thì xanh lại.

#### T5. API giữa các module cho các điểm nóng

**Mục tiêu:** bỏ truy cập repository của module khác ở đặt hàng, đánh giá, hoàn tiền; file đóng băng nhỏ đi.

**Cách làm**
- `identity` cung cấp `UserLookup` (`requireActiveUser(id)`, `getReference(id)` để lấy proxy JPA). Thay `UserRepository` trong ordering, inventory, procurement, notification, payment.
- `notification` cung cấp `NotificationService.notifyUser(userId, type, title, message)`; ordering thôi dùng `NotificationRepository`.
- `ordering` cung cấp `PurchaseVerification.hasDeliveredPurchase(userId, productId)` cho `ReviewServiceImpl`. `ProductVariantServiceImpl` dùng `OrderItemQuery` thay vì repository.
- `customer` cung cấp `LoyaltyService`, thay `CustomerRepository` trong `RefundWorkflowService`. `BootstrapAdminService` gọi `CartService.ensureCart(userId)`.
- Thay tên đầy đủ viết inline (`org.akira.ladux.payment.enums...`) bằng import, để ArchUnit thấy được các phụ thuộc này.
- Vòng phụ thuộc ordering ↔ payment vẫn đóng băng, ghi nhận là nợ kỹ thuật.

**Kiểm chứng**
- Unit test cho từng API mới; test checkout, VNPay, refund vẫn xanh.
- Số dòng trong store đóng băng giảm (xem diff của file store).
- Đặt hàng COD, đánh giá sản phẩm đã mua, hoàn tiền chạy như cũ.

#### T6. Event xử lý sau commit, chỉ mang ID

**Mục tiêu:** lỗi cộng điểm loyalty hoặc gửi thông báo không làm rollback việc chuyển trạng thái đơn.

**Cách làm**
- Đổi `OrderDeliveredEvent(Order)` thành `OrderDeliveredEvent(orderId, userId, amount)`. Thêm `OrderStatusChangedEvent(orderId, userId, from, to)`.
- Listener trong `customer` và `notification`: `@TransactionalEventListener(AFTER_COMMIT)` kèm `@Transactional(REQUIRES_NEW)`, có log lỗi và metric.
- Listener loyalty phải idempotent, kiểm tra theo `orderId` (ràng buộc unique hoặc cờ, qua migration Flyway V63).
- Ordering thôi gọi notification trực tiếp.
- **Đánh đổi:** nếu app sập đúng lúc vừa commit xong thì event bị mất. Nếu cần không mất event, thêm Event Publication Registry của Spring Modulith (chỉ phần events) ở task sau.

**Kiểm chứng**
- Listener loyalty ném lỗi thì đơn vẫn ở trạng thái DELIVERED.
- Gửi event hai lần thì điểm chỉ cộng một lần.
- Thông báo được tạo sau commit; admin chuyển đơn sang "đã giao" thì khách nhận thông báo và điểm.

#### T7. Xóa cache có chọn lọc

**Mục tiêu:** cache có tác dụng thật và không trả dữ liệu cũ sau khi ghi.

**Cách làm**
- Tách cache thành hai loại:
  - **Cache chi tiết theo key** (`products` key id/slug; `orders` key `user:{u}:order:{o}` và `admin:order:{o}`): xóa đúng key bằng `CacheInvalidator` của từng module.
  - **Cache danh sách phân trang** (`productPages`, `orderPages`, `couponPages`): xóa `allEntries`, đặt TTL ngắn riêng (ví dụ 60 giây) trong `RedisCacheConfig`.
- Checkout chỉ xóa: cart của user đó, các trang đơn hàng, chi tiết của SKU vừa bán, coupon đã dùng.
- Job hết hạn đơn bỏ `@Caching`; `OrderExpirationWorker` xóa key của từng đơn khi thực sự hủy.
- Bỏ `@Transactional` và `@Caching` lặp ở facade `OrderServiceImpl.updateOrderStatus` và `expirePendingOrders`. Job chỉ còn một điểm vào, chuyển sang package `ordering.scheduling`.
- Cache phải xóa sau commit: kiểm tra `transactionAware()` đã bật.

**Kiểm chứng** (integration test với Redis thật)
- Đọc product, rồi checkout, thì tồn kho mới hiển thị ngay.
- Job chạy khi không có đơn hết hạn thì số key trong cache không đổi.
- Hủy đơn thì chỉ key của đơn đó bị xóa.
- `redis-cli --scan` trước và sau một phút: key vẫn còn.

#### T8. Dọn cấu hình build và runtime ở backend

**Mục tiêu:** build gọn hơn, xung đột bean không bị che giấu.

**Cách làm**
- Bỏ Kotlin plugin và stdlib; trả lại `maven-compiler-plugin` mặc định.
- Bỏ Jackson 2 đang pin cứng; `SecurityConfig` dùng `JsonMapper` của Jackson 3 do Spring inject.
- Tắt `allow-bean-definition-overriding` và sửa các xung đột bean lộ ra.
- `JwtServiceImpl`: parse claims một lần mỗi request, thêm `iss` và `aud`.
- Chuyển `RefreshTokenReuseException` và `InsufficientStockException` về đúng module.

**Kiểm chứng**
- Toàn bộ test xanh; có test token sai `iss`.
- `mvn dependency:tree` không còn `com.fasterxml.jackson.core:jackson-databind` khai báo trực tiếp.
- App khởi động bình thường; response lỗi 401/403 giữ định dạng cũ.

### Giai đoạn 2: Frontend

#### T9. ESLint, ErrorBoundary, dọn dependency

**Mục tiêu:** có lưới an toàn trước khi tổ chức lại code.

**Cách làm**
- ESLint flat config: `typescript-eslint`, `react-hooks`, `import`. Thêm script `lint` vào `check`.
- `react-error-boundary` bọc mỗi layout và mỗi `Suspense`, giao diện lỗi có nút thử lại; lỗi tải chunk thì reload trang.
- Dùng `knip` tìm dependency không dùng (MUI, react-slick, spline, react-dnd...) rồi gỡ. Xóa `src/imports/`, `default_shadcn_theme.css`, `guidelines/` nếu không còn được tham chiếu.

**Kiểm chứng**
- Vitest: component ném lỗi thì hiển thị giao diện lỗi, không trắng trang.
- `npm run check` gồm cả lint.
- Giả lập lỗi trong `ProductDetailView`, phần còn lại của app vẫn dùng được. Ghi lại kích thước bundle trước và sau.

#### T10. Query layer cho catalog (storefront)

**Mục tiêu:** một cách lấy dữ liệu duy nhất cho sản phẩm, brand, category.

**Cách làm**
- Tạo `lib/queryClient.ts`, factory `queryOptions` cho từng nhóm (`productQueries.detail(id)`, `.list(params)`) và quy ước query key.
- Thay `useProductStore` (phần storefront) và `useEffect` trong `ProductDetailRoute` bằng `useQuery`.
- CRUD sản phẩm của admin chuyển sang các mutation đã có ở admin.

**Kiểm chứng**
- Vitest với `QueryClientProvider` và axios mock: kiểm tra loading, error, và hai component dùng chung một request.
- Trang danh sách và chi tiết sản phẩm chạy như cũ; React Query Devtools (chỉ dev) hiển thị cache.

#### T11. Chuyển cart, orders, wishlist, address sang TanStack Query; thu gọn StorefrontProvider

**Mục tiêu:** Zustand chỉ còn giữ state giao diện và phiên đăng nhập.

**Cách làm**
- Tạo `useCart`, `useAddToCart` (mutation, sau đó `invalidateQueries`), `useOrders`, `useWishlist`.
- Khi epoch của phiên thay đổi thì gọi `queryClient.clear()`, giữ nguyên cơ chế cách ly phiên hiện có.
- `StorefrontProvider` chỉ giữ search và category đang chọn; bỏ việc truyền props nhiều tầng từ `AppRouter`.
- Xóa các store không còn dùng.

**Kiểm chứng**
- `sessionIsolation.test.ts` và `checkoutPricing` vẫn xanh.
- Test mới: logout xóa cache query; thêm vào giỏ thì số lượng trên header cập nhật.
- Luồng thêm giỏ, checkout, xem đơn chạy như cũ; đổi tài khoản không thấy giỏ của tài khoản trước.

#### T12. Chuyển sang cấu trúc `features/`, chặn import chéo giữa các feature

**Mục tiêu:** cấu trúc `app → features → shared` được ESLint kiểm tra.

**Cách làm**
- Tạo `features/{catalog, smartfit, cart, checkout, orders, account, auth, assistant, admin}`, mỗi feature có `api/`, `components/`, `hooks/`, `utils/`.
- Phần dùng chung đặt ở `components/ui`, `lib`, `utils`, `types`.
- Không dùng barrel file.
- Chuyển từng feature một, mỗi feature một commit, dùng `git mv` để giữ lịch sử file.
- Thêm rule `import/no-restricted-paths` theo mẫu bulletproof-react.

**Kiểm chứng**
- `npm run check` xanh sau mỗi commit.
- Thêm import chéo giữa hai feature thì lint báo lỗi.

#### T13. Tách các component quá lớn

**Mục tiêu:** không file nào trong `features/` dài quá khoảng 300 dòng; ESLint `max-lines` ở mức cảnh báo.

**Cách làm**
- `AccountView` (1558 dòng) → `ProfileSection`, `AddressBook`, `SecuritySection`, `LoyaltyCard`.
- `OrdersView` → `OrderList`, `OrderDetail`, `ReturnRequestDialog`.
- `CheckoutView` → `AddressStep`, `PaymentStep`, `OrderSummary`.
- `Header` → `SearchBox`, `CategoryMenu`, `UserMenu`.
- Chuyển logic sang hook và hàm thuần để test được.

**Kiểm chứng**
- Test cho các hook và hàm thuần vừa tách; test giao diện cho luồng trả hàng và các bước checkout.
- Các trang hiển thị giống trước, so sánh ảnh chụp bằng script visual QA hiện có ở `output/` (chuyển sang `scripts/`).

### Giai đoạn 3: Vận hành

#### T14. Siết chặt Docker và compose

**Mục tiêu:** build image tái lập được, không che giấu lỗi.

**Cách làm**
- Pin image theo version, có thể kèm digest: `caddy:2.x`, `redis:7.x-alpine`, `pgvector:0.x-pg17`, `nginx:1.x-alpine`. Đổi nginx sang image unprivileged.
- Dùng Node 22 ở cả Dockerfile lẫn CI.
- Bỏ `|| true` trong backend Dockerfile.
- Thêm healthcheck và `mem_limit` cho Caddy; `mem_limit` cho Postgres.
- Đặt mật khẩu Redis (`requirepass`), truyền qua env.
- Thêm HSTS cho domain API.

**Kiểm chứng**
- `docker compose -f backend/docker-compose.prod.yml config` hợp lệ.
- `scripts/production-http-smoke.mjs` qua; chạy prod compose local với file env smoke, `--wait` thì mọi service healthy.

#### T15. Backup có lịch, không phải dừng app

**Mục tiêu:** backup tự động, không downtime, kiểm chứng được bằng restore.

**Cách làm**
- Sửa `production-backup.sh`: chạy `pg_dump -Fc` khi app vẫn chạy (pg_dump cho bản dump nhất quán), rồi tar thư mục uploads. Thêm giới hạn số bản giữ lại.
- Thêm ví dụ systemd timer hoặc cron vào runbook; bước tùy chọn chép backup ra ngoài host (rclone hoặc S3).
- Không lưu `backups/` trên thư mục được OneDrive đồng bộ.

**Kiểm chứng**
- `restore-smoke.sh` khôi phục được bản backup vừa tạo vào một container mới.
- Backup chạy trong khi app vẫn phục vụ request, và restore thành công.

#### T16. Bổ sung CI

**Mục tiêu:** CI bắt được cả lỗi build image và lỗi cấu hình.

**Cách làm**
- Thêm job build hai Docker image (không push) và chạy `docker compose config` cho cả hai file compose.
- Upload báo cáo jacoco làm artifact.
- Thêm `dependabot.yml` cho maven, npm, docker, github-actions.
- Store ArchUnit ở chế độ không được tạo mới.

**Kiểm chứng**
- PR thử với Dockerfile lỗi thì CI đỏ.
- CI trên PR hiển thị các job backend, frontend, docker, lint.

#### T17. Cập nhật tài liệu kiến trúc

**Mục tiêu:** tài liệu khớp với code.

**Cách làm**
- Sửa `backend/docs/architecture/README.md`: quy tắc giữa module, API công khai, event sau commit, chiến lược cache, số vi phạm đang đóng băng.
- Thêm `docs/adr/`, mỗi quyết định một ADR ngắn:
  - Đóng băng thay vì sửa hết một lần.
  - `AFTER_COMMIT` thay vì outbox.
  - Tách cache chi tiết và cache danh sách.
  - Tách controller admin.
  - Dùng TanStack Query cho server state.
- Gộp các tài liệu production bị trùng (hai file readiness, AUDIT, PLAN) vào `PROJECT_STATUS` và `docs/archive/`.

**Kiểm chứng**
- Script kiểm tra link chết trong `docs/`, hoặc kiểm tra thủ công một lần.
- Đi theo README đến từng ADR, mỗi quyết định có link tới code và test.

## 6. Nguồn tham khảo

Mục đích là học cách làm, không sao chép code. Nếu chép code thì phải kiểm tra license trước (bulletproof-react dùng MIT; các repo còn lại chưa kiểm tra).

- [spring-modular-monolith](https://github.com/sivaprasadreddy/spring-modular-monolith): module gọi nhau qua API công khai; Inventory và Notifications nhận `OrderCreatedEvent`; spotless và test riêng từng module.
- [ddd-by-examples/library](https://github.com/ddd-by-examples/library): mỗi bounded context một package, ArchUnit giữ ranh giới, event giữa module chỉ mang ID.
- [ArchUnit user guide, mục 8.6](https://www.archunit.org/userguide/html/000_Index.html): `FreezingArchRule` lưu vi phạm hiện có vào file text trong git, chỉ báo lỗi khi có vi phạm mới.
- [Spring Modulith events](https://docs.spring.io/spring-modulith/reference/events.html): `@TransactionalEventListener` kết hợp `REQUIRES_NEW`; Event Publication Registry nếu cần không mất event.
- [bulletproof-react](https://github.com/alan2207/bulletproof-react/blob/master/docs/project-structure.md): cấu trúc `app → features → shared`, `import/no-restricted-paths`, không dùng barrel file.
- [TkDodo: Practical React Query](https://tkdodo.eu/blog/practical-react-query): server state do TanStack Query quản lý, Zustand chỉ giữ state giao diện.
- [GitHub: Removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository): `git-filter-repo --sensitive-data-removal`, `push --force --mirror`, liên hệ GitHub Support, kiểm tra fork.
