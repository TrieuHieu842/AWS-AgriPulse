# AgriPulse v4 · TV4 · Thông báo và vận hành

Gói TV4 dùng Python 3.12, AWS SAM, DynamoDB, SQS Standard, SES và CloudWatch tại Singapore (`ap-southeast-1`). Queue và bảng `Notifications` có thể tạo trước cùng stack. Khi TV1 và TV2 bàn giao bảng, cập nhật stack đó để thêm worker. Bản mặc định dùng `dry-run`, polling tắt. Email thật chỉ gửi khi người vận hành chuyển chế độ rõ ràng.

## 10 nhiệm vụ và tình trạng bàn giao

| Nhiệm vụ | Trạng thái ngày 15/12/2026 |
|---|---|
| TV4.01 | Đã xác minh quyền AWS, SES Singapore, địa chỉ gửi và hộp thư nhận bản tin mẫu. |
| TV4.02 | Đã triển khai bảng Notifications, queue và DLQ trên DEV, INT và môi trường nghiệm thu riêng. |
| TV4.03 | Đã kiểm queue và worker trên AWS. Luồng TV2 → SQS thử → TV4 đạt ba ca ở chế độ dry-run. |
| TV4.04 | Đã kiểm cơ chế chống gửi trùng và ghi nhận kết quả SES bằng mailbox simulator. Tải vận hành và số thư gửi trong phiên nhóm còn cần chốt. |
| TV4.05 | Đã soạn mẫu email và năm quy tắc Robusta. TV2 cần xác nhận ánh xạ điều kiện và trạng thái duyệt trước khi nạp. |
| TV4.06 | Đã kiểm lọc ngưỡng giá và sự kiện thật của TV2 trên dữ liệu INT. Ca PRICE_CHANGE qua queue riêng đạt. |
| TV4.07 | Đã kiểm bản tin và đính chính qua queue riêng. TV2 và TV4 cần chốt cách xử lý đính chính khi bản tin chuyển sang CONFLICT hoặc UNAVAILABLE. |
| TV4.08 | Đã kiểm quota SES, cảnh báo và message lỗi đi vào DLQ trên DEV. Đã redrive một message mẫu từ DLQ riêng và đối soát worker xử lý thành công. |
| TV4.09 | Đã thu số đo TV4 và chuẩn bị đầu vào dự toán. Dự toán nhóm còn cần tải mục tiêu, chi phí tài nguyên dùng chung và kỳ đo đã thống nhất. |
| TV4.10 | Đã chuẩn bị hướng dẫn triển khai, demo và bàn giao. TV1 cần xác nhận kiểm tra chéo. Cleanup theo lịch nhóm phê duyệt. |

## Kiểm thử cục bộ

Chạy từ thư mục này trong PowerShell.

```powershell
py -3.12 -m pip install -r requirements-dev.txt
$env:PYTHONPATH = 'src'
py -3.12 -m unittest discover -s tests -v
sam validate --lint --region ap-southeast-1
sam build
```

Test nghiệp vụ đi qua batch SQS của worker. Bộ test adapter dùng DynamoDB và SES mô phỏng trong tiến trình. Kiểm thử local không xác minh hộp thư thực, IAM của tài khoản nhóm, cơ chế redrive của SQS hay quota thực tế.

## Kiểm tra tài khoản và triển khai DEV

Cần AWS CLI, SAM CLI, Python 3.12 và profile được cấp. Nếu dùng SSO, đăng nhập profile trước khi chạy. Preflight của gói báo region, hậu tố tài khoản, trạng thái SES và quota, chỉ đọc cấu hình. Xác nhận đúng tài khoản nhóm trước khi deploy.

```powershell
$agriProfile = 'agripulse-lab'
aws sso login --profile $agriProfile
py -3.12 scripts/lab.py --profile $agriProfile preflight
sam build
sam deploy --resolve-s3 --capabilities CAPABILITY_IAM --region ap-southeast-1 --profile $agriProfile `
  --stack-name agripulse-dev-tv4 --parameter-overrides `
  Environment=dev Phase=worker UseFixtures=true EnablePolling=true SendMode=dry-run
py -3.12 scripts/lab.py --profile $agriProfile smoke --case price --repeat 2
```

Trong DEV, `UseFixtures=true` tạo hai bảng mẫu riêng. Lệnh smoke tạo mốc thời gian hiện tại, seed bảng mẫu và gửi JSON vào queue. Chạy thêm `--case digest` và `--case correction`, chờ worker xử lý mỗi ca trước khi chạy ca kế tiếp vì cả hai cùng dùng bản tin mới nhất của một vùng. Kiểm log `notification_dry_run`. Dry-run có thể đọc dữ liệu và tiêu thụ message, không tạo bản ghi gửi và không gọi SES. Dừng producer và xử lý hết queue dry-run trước khi chuyển chế độ.

Để thử SES, xác minh From và hộp thư nhận đã đồng ý trong SES Singapore. Có thể dùng `success@simulator.amazonses.com` cho ca mô phỏng thành công. Chạy lại `sam deploy` với cùng tham số DEV, đổi thành `SendMode=test` và thêm `SesFrom` và `SesIdentity` (địa chỉ hoặc tên miền đã xác minh). Sau đó chạy mỗi ca với `--recipient` đã xác minh. `--case price --repeat 2` gửi hai message cùng `eventId`. Nghiệm thu có một dòng `SENT` và một `sesMessageId` trên mỗi subscription. `SENT` ghi nhận SES chấp nhận yêu cầu. Minh chứng hộp thư đến cần kiểm riêng.

## INT · Thông tin bàn giao

TV4 bàn giao URL và ARN queue qua CloudFormation Outputs `QueueUrl` và `QueueArn`. Producer dùng quyền IAM `sqs:SendMessage` trên queue đã được nhóm chọn. Lệnh triển khai base bên dưới dùng khi tạo stack INT lần đầu. Với stack INT đã có, dùng lệnh đọc Outputs.

```powershell
sam deploy --resolve-s3 --capabilities CAPABILITY_IAM --region ap-southeast-1 --profile $agriProfile `
  --stack-name agripulse-int-notification --parameter-overrides Environment=int Phase=base
aws cloudformation describe-stacks --stack-name agripulse-int-notification --region ap-southeast-1 `
  --profile $agriProfile --query 'Stacks[0].Outputs'
```

| Người phụ trách | Đầu vào TV4 cần xác nhận | Dùng ở đâu |
|---|---|---|
| **TV1** | `SourceTableName`, `SourceTableArn`, hai bản ghi giá hợp lệ và dữ liệu `HEALTH` đã khử thông tin nhạy cảm, cách ánh xạ `marketRegionId`/`weatherRegionId` | Nối quyền đọc, so cặp phiên mới nhất, kiểm độ mới của current và forecast |
| **TV2** | `InsightsName`, `InsightsArn`, một `BRIEFING#LATEST`, hợp đồng thật và payload mẫu cho ba loại sự kiện | Nối quyền đọc, kiểm phiên bản, thời hạn, nội dung bản tin/đính chính, diễn tập đầu-cuối |
| **TV3** | Số request, lưu lượng và dung lượng S3/CloudFront, log và tỷ lệ cache khi có | Tổng hợp AWS Pricing Calculator. Luồng gửi email không phụ thuộc việc TV3 hoàn thành web |
| **TV1–TV4** | Số đo CloudWatch, DynamoDB, SQS, lịch và tài nguyên DEV/INT | Đối chiếu và xuất dự toán nhóm |

Hợp đồng tạm dùng `PRICE#<marketRegionId>#<seriesId>` + `DATE#YYYY-MM-DD`, giá lưu ở `priceVndPerKg`. Giá sử dụng `currency=VND`, `unit=kg` hoặc `VND/kg`. Nếu payload thiếu `marketRegionId`, worker kiểm ánh xạ `marketRegionId` của đúng điểm thời tiết và môi trường trong `BRIEFING#LATEST` trước khi tra giá. Fixture cũ dùng trực tiếp mã vùng giá vẫn được hỗ trợ. `PRICE_CHANGE` thuộc TV2, TV4 chỉ gửi khi cặp trong message vẫn trùng với hai phiên hợp lệ mới nhất và thỏa ngưỡng. Giá giữ nguyên cùng phía và cặp lịch sử cũ được bỏ qua. `DIGEST` nhận `payload.summary` nếu có. `CORRECTION` cần `supersedesEventId` và nhận `payload.message` nếu có. Với `payload: {}`, TV4 soạn nội dung từ bản ghi đúng phiên bản, chỉ dùng giá hợp lệ, nhiệt độ ghi nhận và lời khuyên có `reviewStatus=APPROVED`. Đính chính nêu ID bản tin được cập nhật. Bản tin đọc `version`, `isFixture`, `status` và `expiresAt` từ bản ghi mới nhất. Khi có `weatherRegionId`, worker đối chiếu `HEALTH` và `LATEST` của TV1, dùng `validTime` của current và khoảng `validFrom`–`validTo` của forecast TV1. Mốc gửi là 60 phút cho current và 4 giờ kể từ lần lấy forecast thành công gần nhất trong `HEALTH`. Forecast phải đang có hiệu lực, kể cả khi `LATEST` được giữ nguyên qua nhiều lần lấy thành công. Worker vẫn hỗ trợ forecast mẫu dùng `validTime` và kiểm `modelRunAt` khi có. Khi bản tin không có ID điểm, cần có `weatherFreshUntil` do TV2 tính và xác nhận. Thiếu cả hai bằng chứng thì worker bỏ qua việc gửi. Các khóa nguồn và khoảng dự báo đã đối chiếu với repo TV1. TV2 vẫn cần xác nhận vị trí trường `weatherRegionId` hoặc cung cấp `weatherFreshUntil` trong bản tin thật.

Sau khi đối chiếu schema, cập nhật **chính stack** `agripulse-int-notification` với `Environment=int Phase=worker UseFixtures=false EnablePolling=false SendMode=dry-run SourceTableName=<TV1> InsightsName=<TV2>`. Template tạo quyền đọc ARN từ tên bảng trong cùng tài khoản và region. So ARN với Outputs của TV1/TV2. Khi nghiệm thu đầu-cuối, dùng queue riêng và worker ở `dry-run` để bảo toàn message trong queue INT. Phối hợp TV2 tạo sự kiện có thời hạn và đối chiếu log. Chỉ chuyển INT sang `SendMode=live` với SES From/identity đã xác minh khi nhóm đã duyệt nội dung, hộp thư nhận và cách xử lý các message đang chờ. TV4 sinh bản ghi `REGION#<regionId>/SUB#<id>` qua CLI/Console IAM, mỗi người nhận một subscription trong vùng, có email, `active` và `consent` kiểu Boolean. Các trường giá gồm `priceSeriesId`, `priceDirection` (`ABOVE`/`BELOW`) và `priceThresholdVndPerKg` kiểu số.

## Lỗi gửi, DLQ và vận hành

Worker có thể gửi đính chính khi bản tin mới chuyển sang `CONFLICT` hoặc `UNAVAILABLE`. Sự kiện phải còn hạn, khớp phiên bản mới nhất và có `payload.message` từ TV2. Bản tin gốc được xác minh trong outbox cùng vùng và cùng ngày Việt Nam, với trạng thái `QUEUED` và `payload.status=FRESH`. Email dùng nội dung cảnh báo để thu hồi khuyến nghị trước đó, kể cả khi dữ liệu thời tiết hiện không đủ mới.

- SQS batch 1, concurrency tối đa 2, timeout worker 30 giây và visibility 180 giây. Message có thể giao lại. Dòng `EVENT#<eventId>/DELIVERY#<subscriptionId>` có điều kiện ghi và TTL 30 ngày sau khi event hết hạn.
- Lỗi SES xác định chắc chắn chưa được chấp nhận do throttle chuyển `RETRYABLE`, yêu cầu SQS giao lại. Lỗi từ chối dứt khoát chuyển `FAILED`. Timeout hoặc phản hồi không rõ chuyển `UNKNOWN`. SDK chỉ gọi SES một lần trong một lượt thử. Giới hạn giữa các worker của cùng stack được thực thi bằng DynamoDB; khi DEV/INT cùng tài khoản, chỉ chạy một chế độ gửi tại một thời điểm hoặc phối hợp lưu lượng theo quota tài khoản.
- `SENDING` treo sau timeout cần đối soát thủ công. Dừng polling nếu cần, đối chiếu bản ghi và minh chứng SES của ca thử. Khi chắc worker cũ đã kết thúc, cập nhật **có điều kiện** `status = SENDING AND updatedAt = giá trị đã đọc`, đánh dấu `UNKNOWN`, giữ dòng để chặn gửi lại. Không đổi `SENDING` hay `UNKNOWN` về `RETRYABLE`.
- Diễn tập redrive trên DEV hoặc môi trường kiểm thử riêng. Gửi `smoke --case dlq`, chờ 5 lần nhận và kiểm `ApproximateNumberOfMessagesVisible` trong DLQ. Với visibility 180 giây, ca có thể mất khoảng 15 phút hoặc hơn tùy polling. Lưu log, message count và alarm. Thử redrive với message thử có lỗi có thể khắc phục hoặc chấp nhận để message sai schema quay lại DLQ. Đọc loại lỗi trước khi quyết định redrive và giữ email live tắt trong diễn tập.
- `OpsEmail` bật SNS cho alarms, địa chỉ phải xác nhận subscription. `CreateAccountBudget=true` tạo một budget toàn tài khoản ở INT với các ngưỡng 50%, 80%, 100% của 10 USD. Chỉ tạo khi nhóm đã thống nhất dùng budget này trên tài khoản lab. Budget theo dõi chi phí, không cắt dịch vụ khi vượt ngưỡng.

[AWS Lambda và SQS](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) · [Lỗi quota SES](https://docs.aws.amazon.com/ses/latest/dg/manage-sending-quotas-errors.html) · [SES sandbox](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html)

## Minh chứng, dự toán và dọn tài nguyên

Demo DEV theo thứ tự **luồng thành công → gửi lặp → lỗi DLQ**, sau đó demo INT với dữ liệu TV1/TV2. Lưu stack events/outputs (ẩn thông tin tài khoản khi chia sẻ), kết quả Lambda, một `sesMessageId` đã che phần cần thiết, bằng chứng hộp thư nhận, số message DLQ, alarm, kết quả dry-run và log kiểm thử. Nhờ TV1 dựng lại DEV theo hướng dẫn để nghiệm thu chéo.

[Bảng đầu vào Pricing Calculator](docs/DAU_VAO_PRICING_CALCULATOR.csv) dùng giả định quy mô từ proposal v4. Điền các phần chưa có bằng CloudWatch và Billing được phép truy cập, nhập vào AWS Pricing Calculator với Region Singapore, tính riêng DEV và INT, ghi rõ kỳ đo và điều kiện credits. Trường trống là số liệu cần thu thập. [AWS Pricing Calculator](https://calculator.aws/) · [Nội dung bản tin và quy tắc](docs/QUY_TAC_ROBUSTA.md)

Cleanup sau khi nhóm duyệt. Phối hợp TV2 tắt lịch/producer, tắt polling, xem còn message nào cần giữ và lưu minh chứng. Chạy `sam delete` cho đúng stack TV4, account và region. Kiểm queue/DLQ, bảng DynamoDB, log group, Lambda mapping, SNS, alarms và budget do stack tạo. Kiểm bucket artifact hoặc identity SES tạo ngoài stack rồi chỉ xóa những tài nguyên thuộc riêng TV4 được nhóm duyệt. Giữ các tài nguyên dùng chung hoặc còn bên sử dụng.

### SES Sandbox và triển khai lại INT

Ở chế độ live, quyền ses:SendEmail của worker bao gồm địa chỉ gửi cấu hình sẵn và các ARN email identity/*@* trong cùng tài khoản và Region. SES có thể kiểm tra tài nguyên người nhận mà không kèm thông tin người gửi. Nếu có ses:FromAddress, giá trị phải trùng SesFrom. Quy tắc này không cấp quyền thay đổi IAM cho Admin. SES Sandbox vẫn yêu cầu xác minh địa chỉ. Trong Admin, kiểm tra SES, xác nhận sự đồng ý và bật đăng ký. Nếu lưu tạm dừng trước khi xác minh thì cần bật lại sau đó. Không cần cập nhật IAM theo từng email.

Khi triển khai lại INT, giữ SesFrom, SesIdentity, SendMode=live, Phase=worker, EnablePolling=true, Environment=int, UseFixtures=false và hai bảng INT thực tế. Stack cũ có thông số dry-run nên cần đối chiếu với Lambda đang chạy. Chính sách trực tiếp AgriPulseIntLiveSes đã được cập nhật trên role hiện tại. Khi stack quản lý đầy đủ quyền tương đương, kiểm tra chính sách trùng trước khi dọn dẹp.

CloudWatch ghi ses_send_error với mã lỗi, HTTP, loại tài nguyên và request ID. Với sự kiện cần giới hạn đích, trường targetSubscriptionId ở cấp cao nhất là phần sau SUB# của khóa đăng ký. Khi có trường này, worker chỉ tra cứu đúng đăng ký đó và vẫn kiểm tra sự đồng ý, trạng thái và hạn dữ liệu. Bỏ trường này sẽ dùng danh sách theo vùng như trước. Không gửi lại bản ghi SENT, SENDING hoặc UNKNOWN khi chưa đối soát.
