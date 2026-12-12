# AgriPulse AI – Data Collection & Storage

## 1. Giới thiệu

AgriPulse AI là hệ thống hỗ trợ người trồng cà phê Robusta tại Tây Nguyên thông qua việc cung cấp thông tin giá cà phê, thời tiết, đánh giá chất lượng dự báo và khuyến nghị chăm sóc cây trồng.

Phân hệ Data Collection & Storage chịu trách nhiệm thu thập, chuẩn hóa, kiểm tra chất lượng và lưu trữ dữ liệu trên nền tảng AWS, cung cấp dữ liệu đầu vào cho các phân hệ phân tích và ứng dụng.

## 2. Chức năng

- Thu thập giá cà phê tại Đắk Lắk, Đắk Nông, Gia Lai và Lâm Đồng.
- Thu thập thời tiết hiện tại tại 5 khu vực.
- Thu thập dự báo thời tiết theo giờ và theo ngày trong 7 ngày.
- Thu thập dữ liệu thời tiết lịch sử từ ERA5.
- Thu thập dữ liệu phục vụ đánh giá dự báo tại các lead time 24, 48 và 72 giờ.
- Hỗ trợ nhập dữ liệu giá từ CSV dự phòng.
- Kiểm tra chất lượng, chống ghi trùng và hạn chế ghi đè dữ liệu cũ.
- Tự động hóa quá trình thu thập, xử lý lỗi và giám sát hệ thống.

## 3. Công nghệ sử dụng

| Công nghệ | Vai trò |
|---|---|
| Python 3.12 | Phát triển Data Collector |
| AWS Lambda | Thực thi các tác vụ thu thập |
| Amazon DynamoDB | Lưu trữ dữ liệu |
| DynamoDB Streams | Cung cấp sự kiện cho phân hệ phân tích |
| Amazon EventBridge Scheduler | Lập lịch thu thập |
| Amazon SQS | Lưu thông tin sự kiện thất bại |
| Amazon CloudWatch | Logging và giám sát |
| AWS IAM | Quản lý quyền truy cập |
| AWS SAM | Định nghĩa và triển khai hạ tầng |
| AWS CloudFormation | Quản lý vòng đời tài nguyên |
| Pytest | Kiểm thử phần mềm |
| GitHub | Quản lý mã nguồn |

## 4. Nguồn dữ liệu

| Dữ liệu | Nguồn |
|---|---|
| Giá cà phê | Chocaphe.vn hoặc CSV có nguồn gốc hợp lệ |
| Thời tiết hiện tại | Open-Meteo Forecast API |
| Dự báo thời tiết | Open-Meteo, GFS Seamless |
| Thời tiết lịch sử | Open-Meteo Historical API, ERA5 |
| Dự báo trong quá khứ | Open-Meteo Previous Runs API |

Việc thu thập giá tự động chỉ được kích hoạt khi đáp ứng điều kiện khai thác nguồn. ERA5 là dữ liệu tái phân tích, không phải dữ liệu quan trắc trực tiếp tại trạm.

## 5. Khu vực triển khai

| Khu vực | Weather Region ID | Market Region ID |
|---|---|---|
| Buôn Ma Thuột | dl-bmt | dak-lak |
| Buôn Hồ | dl-bh | dak-lak |
| Gia Nghĩa | dn-gn | dak-nong |
| Di Linh | ld-dl | lam-dong |
| Pleiku | gl-pl | gia-lai |

## 6. Lịch thu thập

| Tác vụ | Tần suất |
|---|---|
| Current Weather | 30 phút/lần |
| Forecast Weather | 3 giờ/lần |
| Coffee Price | 4 lần/ngày nếu được kích hoạt |
| Historical Weather | 1 lần/ngày |
| Forecast Verification | 1 lần/ngày |

## 7. Cấu trúc mã nguồn

- src/collectors/: Các module thu thập dữ liệu.
- src/services/: Lưu trữ DynamoDB và giám sát.
- src/utils/: Chuẩn hóa, kiểm tra và xử lý lỗi.
- src/config/: Cấu hình khu vực.
- scripts/: Công cụ triển khai, kiểm tra và vận hành.
- tests/: Kiểm thử đơn vị và tích hợp.
- fixtures/: Dữ liệu kiểm thử.
- docs/: Data Contract và tài liệu bàn giao.
- template.yaml: Định nghĩa hạ tầng AWS SAM.

## 8. Cài đặt môi trường

Yêu cầu Python 3.12, Git, AWS CLI và AWS SAM CLI.

Tạo môi trường ảo bằng lệnh `py -3.12 -m venv .venv312`.

Kích hoạt trên PowerShell bằng lệnh `.\.venv312\Scripts\Activate.ps1`.

Cài đặt thư viện bằng lệnh `python -m pip install -r requirements-dev.txt`.

## 9. Kiểm thử

Chạy toàn bộ kiểm thử:

`python -m pytest tests/ -q`

Kiểm tra dữ liệu trên môi trường INT:

- `python -m scripts.check_weather_aws --env int`
- `python -m scripts.check_backfill --env int`
- `python -m scripts.check_prices --env int`

## 10. Triển khai AWS

AWS Region: ap-southeast-1 (Singapore).

Hai môi trường được quản lý độc lập:

| Thành phần | DEV | INT |
|---|---|---|
| Stack | agripulse-dev-tv1 | agripulse-int-data |
| Lambda | agripulse-dev-data-collector | agripulse-int-data-collector |
| DynamoDB | agripulse-dev-source-data | agripulse-int-source-data |

Quy trình chuẩn bị triển khai:

1. Cấu hình AWS CLI với thông tin xác thực được cấp quyền.
2. Chạy `python -m scripts.prepare_lambda`.
3. Chạy `sam validate --lint`.
4. Chạy `sam build`.
5. Triển khai bằng `sam deploy` với tham số môi trường tương ứng.

Không lưu AWS credentials trong repository.

## 11. Tích hợp hệ thống

Phân hệ Data Collection cung cấp dữ liệu thông qua DynamoDB và DynamoDB Streams.

Các phân hệ sử dụng dữ liệu phải tuân thủ schema, quy tắc phân vùng, định dạng thời gian và quy tắc xử lý dữ liệu thiếu được mô tả trong Data Contract.

Tài liệu liên quan:

- [Data Contract](docs/data_contract.md)
- [Integration Handover](docs/handover.md)
- [Operations Guide](docs/operations.md)

## 12. Giới hạn

- Chất lượng và tính sẵn có của dữ liệu phụ thuộc nguồn bên ngoài.
- Dữ liệu tái phân tích không thay thế hoàn toàn dữ liệu quan trắc thực tế.
- Dữ liệu giá có thể không được cập nhật vào ngày nghỉ.
- Chi phí AWS phụ thuộc mức sử dụng và chính sách tài khoản.

---

AgriPulse AI – FCAJ Project

Module: Data Collection & Storage (TV1)