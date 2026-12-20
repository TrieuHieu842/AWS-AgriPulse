# AgriPulse · Kịch bản quay khoảng 2 phút

Trên Windows, mở `demo/Mo-demo.cmd` bằng cách nhấp đúp. Hoặc chạy `python demo/demo.py` từ thư mục gốc bằng Python 3.12 có Tkinter. Không cần đăng nhập AWS để xem trước. Muốn nhận thư, dùng một hộp thư đã xác minh tại SES Singapore, có sự đồng ý của người nhận. Khi gửi thật, công cụ dùng AWS CLI và profile hiện tại tại Singapore. Đặt biến môi trường `AWS_PROFILE` cho tài khoản triển khai trước khi mở ứng dụng nếu cần. Profile phải có quyền đọc cấu hình Lambda agripulse-int-notification-worker, kiểm tra danh tính SES và gửi email.

**Chuẩn bị.** Mở sẵn [Admin](https://d2escos1j99vfn.cloudfront.net/admin), bảng điều khiển cục bộ và hộp thư lọc theo tiêu đề AgriPulse. Che email và thông tin tài khoản trong video. Khi gửi thật, hộp thoại xác nhận sẽ hiện địa chỉ đầy đủ. Dừng quay tại bước này nếu cần. Không quay mật khẩu.

**00:00–00:20** — “Ở trang quản trị, tôi đang theo dõi Buôn Ma Thuột và đặt ngưỡng tăng 80.000 đồng/kg. Để minh họa đủ ba trường hợp trong hai phút, tôi dùng dữ liệu mẫu, chạy các hàm phân tích của TV2 và kiểm tra điều kiện gửi của TV4 trên máy.” Bảng demo cố định ngưỡng 80.000 và không đọc cấu hình Admin.

**00:20–00:45** — Chọn 1. “Bình thường lúc 06:30, hệ thống tạo bản tin cho từng vùng. Tình huống mẫu có nhiệt độ 25°C, dự báo khô từ 09:00 đến 12:00.” Chỉ vào khung giờ để người xem nhớ. Nếu muốn gửi thật, nhập email, bấm Gửi 1 email qua SES, xác nhận, chờ MessageId và mở thư.

**00:45–01:10** — Chọn 2. “Phiên trước 79.000 đồng/kg, phiên mới 81.000. Giá đã đi từ dưới ngưỡng 80.000 lên trên nên đủ điều kiện cảnh báo. Nếu cả hai phiên cùng trên ngưỡng thì không phát cảnh báo tăng mới.” Lặp thao tác gửi nếu muốn.

**01:10–01:40** — Chọn 3. “Khi thời tiết thay đổi, khung khô ráo không còn. Bộ phân tích đánh dấu WINDOW_REVOKED. Thư đính chính nhắc lại mã bản tin sáng và khuyến nghị che phủ.” Gửi tới đúng địa chỉ đã nhận mục 1 trong cùng phiên. Nếu chỉ quay màn hình, cả ba mục đều xem được mà không cần gửi.

**01:40–02:00** — Nếu đã gửi, cho xem ba thư có nhãn [DỮ LIỆU MẪU]. MessageId cho thấy SES chấp nhận yêu cầu. Hộp thư là bằng chứng thư đã tới. Nếu chỉ xem trước, nói rõ đây là minh họa nội dung và điều kiện gửi.

## Ranh giới demo

Công cụ dựng sự kiện cục bộ. Không thay đổi đăng ký, không kích hoạt Lambda, không ghi dữ liệu vào DynamoDB hay SQS. Gửi tùy chọn qua SES thật đến đúng một địa chỉ, tính vào hạn mức tài khoản. Không phát sinh bản ghi trong Lịch sử gửi của Admin. Mỗi lần bấm xác nhận là một yêu cầu mới. Nếu mạng lỗi, kiểm tra hộp thư trước khi gửi lại.

Trong INT, lịch 06:30 giờ Việt Nam tạo tối đa một DIGEST/ngày/điểm. Gọi lại trong ngày sẽ bỏ qua mã đã có. Cảnh báo cần sự kiện giá mới, phiên hợp lệ và vượt ngưỡng, tăng khi cũ < ngưỡng ≤ mới hoặc giảm khi cũ > ngưỡng ≥ mới. Đính chính cần bản tin ngày đó và một thay đổi đủ điều kiện như mất khung khô, xuất hiện cảnh báo mưa hoặc độ tin cậy từ FRESH sang CONFLICT/UNAVAILABLE. Nút Xác nhận đang mưa trên web người dùng chỉ thay đổi hiển thị cục bộ. Không sửa dữ liệu INT để ép gửi.
