# AgriPulse AI – Data Collection Handover

## 1. Thông tin môi trường

- Module: Data Collection & Storage.
- Owner: TV1.
- AWS Region: ap-southeast-1.
- Environment: INT.
- CloudFormation Stack: agripulse-int-data.
- Schema Version: 1.

## 2. Tài nguyên tích hợp

| Thành phần | Tên tài nguyên |
|---|---|
| DynamoDB | agripulse-int-source-data |
| Lambda | agripulse-int-data-collector |
| Scheduler Group | agripulse-int-data |
| Log Group | /aws/lambda/agripulse-int-data-collector |
| Scheduler DLQ | agripulse-int-scheduler-dlq |
| Collector Failure Queue | agripulse-int-collector-failures |

ARN được lấy từ CloudFormation Outputs và cung cấp nội bộ cho thành viên có trách nhiệm tích hợp.

## 3. Bàn giao cho TV2 – Analysis

Thông tin cần cung cấp:

- SourceTableName.
- SourceTableArn.
- SourceStreamArn.
- Data Contract.
- Cấu hình khu vực.
- Quy tắc đánh giá dự báo.

TV2 chịu trách nhiệm cấu hình Event Source Mapping, xử lý sự kiện DynamoDB Streams, tính toán các chỉ số và tạo khuyến nghị.

Không xử lý HEALTH, SNAPSHOT hoặc dữ liệu fixture như sự kiện nghiệp vụ.

Dữ liệu lịch sử đã Backfill cần được phân tích khởi tạo có kiểm soát.

## 4. Bàn giao cho TV3 – API

Thông tin cần cung cấp:

- SourceTableName.
- SourceTableArn.
- Cấu trúc PK/SK.
- Schema dữ liệu.
- Quy tắc dữ liệu thiếu và dữ liệu quá hạn.

TV3 chịu trách nhiệm xây dựng API truy xuất dữ liệu và cung cấp cho ứng dụng.

## 5. Bàn giao cho TV4 – Integration & Operations

Thông tin cần cung cấp:

- CloudFormation Stack.
- Lambda Function Name.
- Scheduler Group.
- CloudWatch Log Group.
- CloudWatch Alarm.
- SQS Queues.
- Kết quả kiểm thử và thông tin chi phí.

## 6. Tiêu chí nghiệm thu

| Hạng mục | Mục tiêu |
|---|---|
| Current Weather | 5/5 khu vực |
| Forecast Weather | 5/5 khu vực |
| Historical | 300 bản ghi trong cửa sổ 60 ngày |
| Verification | 900 bản ghi |
| Verification Coverage | Tối thiểu 30 cặp hợp lệ cho mỗi nhóm |
| Coffee Price | 4/4 tỉnh |
| Unit và Integration Tests | PASS |
| CloudFormation | CREATE_COMPLETE hoặc UPDATE_COMPLETE |

Kết quả thực tế được xác nhận bằng các script kiểm tra và nhật ký triển khai.

## 7. Bảo mật

Không chia sẻ AWS Access Key, Secret Access Key hoặc file credentials.

Các thành viên sử dụng IAM identity được cấp quyền phù hợp. Tên tài nguyên và ARN không thay thế cho IAM Policy.

## 8. Các giới hạn và điều kiện vận hành

- Nguồn giá tự động chỉ được bật khi đáp ứng điều kiện khai thác.
- CSV dự phòng phải có nguồn gốc hợp lệ.
- ERA5 là nguồn tái phân tích.
- Dữ liệu quá hạn cần được hiển thị trạng thái phù hợp.
- Chi phí và quota API cần được theo dõi trong quá trình tích hợp.