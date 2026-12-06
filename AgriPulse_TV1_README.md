# AgriPulse AI – Thu thập và xử lý dữ liệu

## 1. Tổng quan

Phần thu thập dữ liệu của AgriPulse AI được phát triển bằng Python nhằm cung cấp thông tin về giá cà phê Robusta, thời tiết và dữ liệu phục vụ phân tích, hỗ trợ canh tác.

## 2. Các chức năng đã xây dựng

| Chức năng | Nội dung |
|---|---|
| Thời tiết hiện tại | Thu thập nhiệt độ, độ ẩm, lượng mưa, tốc độ gió và trạng thái thời tiết. |
| Dự báo thời tiết | Thu thập dự báo 7 ngày, bao gồm dữ liệu theo giờ và theo ngày. |
| Thời tiết lịch sử | Thu thập nhiệt độ, lượng mưa và lượng bốc thoát hơi tham chiếu (ET₀) từ dữ liệu ERA5. |
| Đánh giá dự báo | Ghép dữ liệu dự báo trước 24, 48 và 72 giờ với dữ liệu tái phân tích ERA5 để phục vụ đánh giá sai số. |
| Giá cà phê | Thu thập tự động giá cà phê theo tỉnh và ngày giao dịch từ Chocaphe.vn. |

Dữ liệu thời tiết được lấy từ Open-Meteo API tại 5 khu vực: Buôn Ma Thuột, Buôn Hồ, Gia Nghĩa, Pleiku và Di Linh. Dữ liệu giá cà phê được thu thập tại Đắk Lắk, Đắk Nông, Gia Lai và Lâm Đồng.

## 3. Xử lý và lưu trữ dữ liệu

- Kiểm tra dữ liệu thiếu, sai định dạng hoặc có giá trị không hợp lệ.
- Chuẩn hóa tên trường, đơn vị đo, thời gian và cấu trúc dữ liệu.
- Hỗ trợ thử lại khi gặp lỗi kết nối tạm thời.
- Xây dựng cơ chế lưu trữ DynamoDB nhằm hạn chế ghi trùng, bảo vệ dữ liệu mới và giữ lại dữ liệu hợp lệ khi nguồn gặp lỗi.
- Xây dựng Lambda Handler để điều phối các chức năng thu thập và ghi log phục vụ theo dõi trên CloudWatch.

Luồng xử lý của hệ thống:

```text
Nguồn dữ liệu → Thu thập → Kiểm tra và chuẩn hóa → Lưu trữ → Phân tích
```

## 4. Kết quả thu thập thực tế

- Thu thập thời tiết thành công tại 5 điểm.
- Thu thập được dữ liệu dự báo 7 ngày và dữ liệu thời tiết lịch sử.
- Tạo được 900 cặp dữ liệu dự báo và tái phân tích hợp lệ trong 60 ngày, phục vụ đánh giá dự báo ở ba mốc 24, 48 và 72 giờ.
- Thu thập thành công 20 bản ghi giá cà phê tại 4 tỉnh trong 5 ngày giao dịch.

## 5. Trạng thái hiện tại

Các chức năng thu thập dữ liệu đã được chạy thử thành công trên môi trường local. Phần lưu trữ, điều phối và theo dõi đã có mã nguồn, đang chờ xác nhận kết quả kiểm thử tích hợp trước khi triển khai lên AWS. Quyền sử dụng nguồn giá cho việc thu thập định kỳ cũng cần được xác nhận.

## 6. Hướng dẫn sử dụng repository

### Yêu cầu môi trường

- Git và Python 3.12 (phiên bản dự kiến sử dụng trên AWS Lambda).
- Kết nối Internet để thu thập dữ liệu thực tế.
- Quyền truy cập repository nếu repository ở chế độ private.

### Cài đặt

Mở PowerShell và chạy các lệnh sau. Thay `URL_REPOSITORY` bằng URL GitHub thực tế và `TEN_REPOSITORY` bằng tên thư mục vừa clone.

```powershell
git clone URL_REPOSITORY
cd TEN_REPOSITORY
git switch feature/tv1-data-collection
```

Nếu thư mục `data-collection` nằm bên trong repository, chuyển vào thư mục đó trước khi tiếp tục. Các lệnh dưới đây được chạy tại thư mục chứa `src/`, `scripts/`, `tests/` và `requirements-dev.txt`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

### Chạy các chức năng thu thập dữ liệu

| Chức năng | Lệnh thực thi |
|---|---|
| Thời tiết hiện tại | `python -m scripts.run_current` |
| Dự báo 7 ngày | `python -m scripts.run_forecast` |
| Thời tiết lịch sử 7 ngày | `python -m scripts.run_historical --days 7` |
| Dữ liệu đánh giá dự báo 7 ngày | `python -m scripts.run_verification --days 7` |
| Giá cà phê | `python -m scripts.run_price` |

Các chức năng lịch sử và đánh giá dự báo hỗ trợ tham số `--days` từ 1 đến 60. Nên bắt đầu với 7 ngày để giảm thời gian chạy và số lượng dữ liệu yêu cầu. Chỉ chạy thu thập giá trực tiếp khi có quyền sử dụng nguồn phù hợp; có thể sử dụng CSV mẫu để thử nghiệm mà không truy cập website.

```powershell
python -m scripts.import_price_csv
```

### Xem kết quả

- `fixtures/`: dữ liệu mẫu và dữ liệu thời tiết được lưu để kiểm thử local; không dùng trực tiếp làm dữ liệu thật trên AWS.
- `local_data/price/price_records.json`: kết quả thu thập giá khi cả bốn tỉnh thành công. Thư mục `local_data/` không được đưa lên GitHub.
- Terminal: thông tin kết quả thu thập và lỗi phát sinh.

### Kiểm thử

```powershell
python -m pytest tests/ -q
```

Các bài kiểm thử sử dụng dữ liệu giả lập và Moto cho DynamoDB, không yêu cầu tài khoản AWS. Kết quả kiểm thử thực tế cần được xác nhận sau khi chạy.

### Cấu trúc repository

| Thư mục | Nội dung |
|---|---|
| `src/collectors/` | Các chức năng thu thập dữ liệu. |
| `src/services/` | Lưu trữ DynamoDB và theo dõi hoạt động. |
| `src/utils/` | Kiểm tra, chuẩn hóa và hỗ trợ xử lý dữ liệu. |
| `src/config/` | Danh sách khu vực thu thập. |
| `scripts/` | Các chương trình chạy thử trên máy local. |
| `tests/` | Kiểm thử các chức năng. |
| `fixtures/` | Dữ liệu phục vụ kiểm thử. |
| `docs/` | Tài liệu kỹ thuật và cấu trúc dữ liệu. |

Hiện tại repository phục vụ phát triển và kiểm thử local. Việc triển khai Lambda, DynamoDB và lịch thu thập tự động trên AWS chưa được xác nhận hoàn thành. Không đưa thông tin xác thực AWS, access key hoặc dữ liệu riêng tư lên repository.
