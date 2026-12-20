# AgriPulse

AgriPulse giúp người trồng cà phê Robusta ở Tây Nguyên theo dõi giá theo phiên, thời tiết theo giờ và các khung thời gian phù hợp để làm việc tại vườn. Hệ thống hỗ trợ năm điểm thời tiết gồm Buôn Ma Thuột, Buôn Hồ, Gia Nghĩa, Di Linh và Pleiku.

## Các thành phần

| Thư mục | Vai trò |
| --- | --- |
| [data-collection](data-collection/) | Thu thập và chuẩn hóa dữ liệu giá, thời tiết hiện tại, dự báo và lịch sử. |
| [analytics](analytics/docs/runbook_tv2.md) | Phân tích giá, cân bằng nước 7/14 ngày và độ tin cậy của dự báo. Tạo bản tin và sự kiện cảnh báo. |
| [web-api](web-api/README.md) | Cung cấp API theo vùng và giao diện công khai React trên CloudFront. |
| [web-api/admin](web-api/admin/README.md) | Quản lý đăng ký email bằng Cognito, kiểm tra xác minh SES, xem lịch sử gửi và trạng thái hệ thống. |
| [notification](notification/README.md) | Nhận sự kiện qua SQS, kiểm tra điều kiện gửi và ghi trạng thái từng lần gửi qua Amazon SES. |
| [demo](demo/Huong-dan.md) | Minh họa ba loại thông báo bằng dữ liệu mẫu trên máy. |

## Luồng bản tin

EventBridge Scheduler kích hoạt thu thập dữ liệu. DynamoDB Streams chuyển các thay đổi tới Lambda phân tích. Website đọc kết quả qua API Gateway. Các sự kiện thông báo đi qua SQS tới Notification Worker và Amazon SES.

- **Bản tin theo vùng** được lên lịch lúc 06:30 giờ Việt Nam. Worker kiểm tra dữ liệu còn hiệu lực và đăng ký đang bật.
- **Cảnh báo giá** xuất hiện khi hai phiên liên tiếp đi qua ngưỡng theo hướng người nhận đã chọn.
- **Đính chính** cập nhật bản tin đã phát hành trong ngày khi có thay đổi quan trọng như mất khung khô ráo hoặc xuất hiện cảnh báo mưa.

Khi thêm người nhận trong Admin, chọn điểm thời tiết và xác nhận người nhận đã đồng ý. Trong SES Sandbox, dùng **Gửi thư xác minh** rồi **Kiểm tra SES**. Khi địa chỉ đã xác minh, bật gửi và lưu đăng ký. Nếu đã lưu ở trạng thái tạm dừng, cần bật lại.

## Chạy ứng dụng demo

Dùng Python 3.12 có Tkinter. Trên Windows, nhấp đúp [Mo-demo.cmd](demo/Mo-demo.cmd) hoặc chạy từ thư mục gốc của bản clone.

~~~powershell
py -3.12 -X utf8 demo/demo.py
~~~

Chọn lần lượt **Bản tin theo vùng**, **Cảnh báo ngưỡng giá** và **Đính chính bản tin**. Xem trước không cần tài khoản AWS. Nếu xác nhận gửi, ứng dụng dùng AWS CLI để gửi một email thật qua SES. Thư demo có nhãn dữ liệu mẫu và không ghi vào lịch sử gửi của Admin. Xem [hướng dẫn quay video](demo/Huong-dan.md).

## Truy cập AgriPulse

Trang quản trị yêu cầu tài khoản được mời vào nhóm `Admins` trong Amazon Cognito. Người xem demo có thể dùng ứng dụng cục bộ ở trên mà không cần quyền quản trị.

- [Website AgriPulse](https://d2escos1j99vfn.cloudfront.net/)
- [Trang quản trị AgriPulse](https://d2escos1j99vfn.cloudfront.net/admin)
