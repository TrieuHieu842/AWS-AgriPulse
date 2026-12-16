# Rà soát nội dung bản tin Robusta

Năm quy tắc dưới đây dành cho cà phê vối giai đoạn kinh doanh tại Tây Nguyên. Tôi đã đối chiếu chủ đề và cách diễn đạt với nguồn được ghi ở mỗi dòng. TV2 xác nhận trường đầu vào, giai đoạn mùa vụ, điều kiện kỹ thuật và trạng thái `reviewStatus` trước khi nạp vào `Configuration`. Các quy tắc hiện ở trạng thái `DRAFT`.

| Mã | Điều kiện TV2 cần ánh xạ | Nội dung dự thảo | Căn cứ |
|---|---|---|---|
| `RBT-01` | `POST_HARVEST`, đã xác nhận kết thúc thu hái | Kiểm tra vườn sau thu hoạch và lên lịch tỉa cành khô hoặc cành không còn hiệu quả. | [WASI ICM, phần II mục 6.1.2](https://wasi.org.vn/quy-trinh-quan-ly-cay-trong-tong-hop-icm-cho-ca-phe-voi-giai-doan-kinh-doanh/) |
| `RBT-02` | `FLOWERING`, mùa khô, có dữ liệu mưa và ET₀ đủ mới | Kiểm tra ẩm đất và giai đoạn mầm hoa tại vườn trước khi quyết định có tưới. | [WASI ICM, phần II mục 4.1](https://wasi.org.vn/quy-trinh-quan-ly-cay-trong-tong-hop-icm-cho-ca-phe-voi-giai-doan-kinh-doanh/) |
| `RBT-03` | `HARVEST`, có quả chín theo xác nhận tại vườn | Ưu tiên thu quả chín theo đợt. Thống nhất nơi tiếp nhận và sơ chế trước khi hái. | [WASI ICM, phần II mục 8.1–8.3](https://wasi.org.vn/quy-trinh-quan-ly-cay-trong-tong-hop-icm-cho-ca-phe-voi-giai-doan-kinh-doanh/) |
| `RBT-04` | `HARVEST`, dự báo mưa còn hiệu lực, người đọc đang phơi ngoài trời | Chuẩn bị bạt che phù hợp và kiểm tra tình hình mưa tại chỗ nếu đang phơi cà phê. | [WASI, quy trình cà phê vối hữu cơ, mục thu hoạch và sau thu hoạch](https://wasi.org.vn/wp-content/uploads/2025/10/6.-1-Quy-trinh-ca-phe-voi-huu-co.pdf#page=16) |
| `RBT-05` | `POST_HARVEST`, đã hoàn thành thu hái | Rà soát quả khô còn sót trên cây và dưới đất khi vệ sinh vườn sau thu hoạch. | [WASI ICM, phần II mục 7.2.1](https://wasi.org.vn/quy-trinh-quan-ly-cay-trong-tong-hop-icm-cho-ca-phe-voi-giai-doan-kinh-doanh/) |

Với các thao tác phụ thuộc thời tiết, `STALE`, `UNKNOWN`, `CONFLICT`, `UNAVAILABLE` hoặc thiếu trường bắt buộc sẽ chặn lời khuyên chọn thời điểm. TV2 cần kiểm chứng logic này bằng fixture trước khi duyệt. Các tin thử chỉ lấy nội dung mô phỏng, có nhãn dữ liệu mẫu và không quy đổi ET₀ ra lượng tưới.
