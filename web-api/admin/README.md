# AgriPulse Admin · INT

Mở [Quản trị thông báo](https://d2escos1j99vfn.cloudfront.net/admin). Dùng địa chỉ được mời, nhập mật khẩu tạm trong thư Cognito và chọn mật khẩu mới từ 12 ký tự có chữ hoa, chữ thường, chữ số và ký tự đặc biệt. Phiên ứng dụng kéo dài 15 phút. Đăng xuất khi xong.

## Đăng ký nhận tin

1. Chọn Người nhận → Thêm người nhận. Nhập email, chọn một trong năm điểm và ngưỡng nếu cần. Một dòng tương ứng một email tại một điểm. Khi muốn nhận nhiều điểm, tạo từng đăng ký.
2. Xác nhận người nhận đã đồng ý. Chọn Kiểm tra SES. Nếu chưa có danh tính, chọn Gửi thư xác minh và xác nhận địa chỉ. Thao tác này yêu cầu Amazon SES gửi thư thật.
3. Trong khi chờ người nhận xác minh, bỏ chọn Bật gửi thông báo để lưu đăng ký ở trạng thái tạm dừng. Sau khi xác minh, mở Sửa → Kiểm tra SES rồi bật và lưu. Bản tin 06:30 giờ Việt Nam và đính chính phụ thuộc điều kiện dữ liệu của TV4. Cảnh báo giá chỉ phát sinh khi giá đi qua ngưỡng đã đặt.
4. Sửa, tạm dừng hoặc xóa bằng nút tương ứng. Xóa chỉ gỡ đăng ký, giữ danh tính SES và lịch sử sự kiện. SENT cho biết SES đã chấp nhận thư. Tab lịch sử hiển thị tối đa 100 lượt gần nhất. Tab hệ thống đọc trạng thái mới mỗi lần mở hoặc tải lại.

## Triển khai

Trang admin tách riêng để giữ nguyên bản web công khai. Khi triển khai lại phần web chính, loại trừ các khóa S3 admin, admin/ và admin-assets/* nếu dùng sync --delete. Các tài nguyên quản trị được tạo bằng AWS CLI độc lập với stack SAM của TV3. Không xóa bucket hay distribution dùng chung trong quá trình cập nhật.

- User pool ap-southeast-1_X41mcFB2u chỉ cho phép mời người dùng. Thêm quản trị viên trong Cognito bằng Create user và nhóm Admins. Khi cần thu hồi, gỡ khỏi nhóm và vô hiệu hóa tài khoản. Token đã phát có thể còn hiệu lực đến khi hết hạn.
- Hosted UI, OAuth code + PKCE. Client 3jidukqv654n7pp83av3t99f2f. Callback và logout https://d2escos1j99vfn.cloudfront.net/admin. Không đặt mật khẩu hoặc client secret trong mã.
- HTTP API 8y9p8kn3lb, authorizer 2ajgp8, scope openid. Lambda agripulse-int-admin kiểm tra access token và nhóm Admins. IAM role agripulse-int-admin-execution. Tài nguyên trong ap-southeast-1.
- Bảng agripulse-int-notification-Notifications-1SEZBK5D7YL6R dùng chung TV4. Thao tác chuyển địa điểm hoặc đổi email dùng giao dịch. Lịch sử và danh sách hiện dùng Scan phân trang trong Lambda, phù hợp quy mô INT nhỏ. Khi tăng số bản ghi nên dùng chỉ mục và phân trang API.
- Giao diện React và Vite trong ui. Hàm Python 3.12 dùng boto3 có sẵn trên Lambda. Các biến TABLE, CLIENT_ID, MAPPING đã được đặt lúc triển khai. Xem deploy.ps1 để cập nhật mã trên tài nguyên hiện hữu. Script không khởi tạo lại hạ tầng.

~~~powershell
Set-Location web-api/admin
npm ci --prefix ui
py -3.12 -m pytest -q
$env:AWS_PROFILE='<ten-profile-INT>'
./deploy.ps1 -Part all
~~~

Kiểm thử cục bộ dùng pytest, boto3 và moto[dynamodb]. Có thể thay all bằng ui hoặc api để triển khai một phần. Khi tài khoản SES bị giới hạn Sandbox, giao diện kiểm tra từng email trước khi kích hoạt. Xác minh email trong SES khác với việc cấp quyền quản trị Cognito.
