# Runbook TV2 — Triển Khai, Kiểm Thử & Vận Hành (`AnalysisEngine`)

## 1. Chuẩn bị môi trường local
- Region AWS: **`ap-southeast-1` (Singapore)**
- Python runtime: **3.12**
- Kích hoạt môi trường ảo và kiểm thử unit test:
  ```powershell
  cd analytics
  .\.venv\Scripts\python.exe -m pytest tests/ -v
  ```

## 2. Triển khai môi trường DEV cô lập (`agripulse-dev-tv2`)
DEV tự tạo `agripulse-dev-tv2-SourceData` và `agripulse-dev-tv2-NotificationQueue`, lịch `EventBridge Scheduler` mặc định `DISABLED`.
```powershell
sam validate --lint
sam build
sam deploy --config-env dev --profile agripulse-duong
```
Nạp fixture chuẩn hóa từ nhánh TV1 (`data-collection/fixtures/normalized/`):
```powershell
.\.venv\Scripts\python.exe scripts/seed_dev.py --stack-name agripulse-dev-tv2 --region ap-southeast-1 --profile agripulse-duong
```

## 3. Triển khai môi trường INT (`agripulse-int-analytics`) — Ngày 6
Chỉ deploy sau khi **TV1** bàn giao `SourceTableName/Arn/StreamArn` và **TV4** bàn giao `QueueUrl/Arn`:
```powershell
sam deploy --config-env int --profile agripulse-duong `
  --parameter-overrides `
  "Environment=int ScheduleState=DISABLED ExternalSourceTableName=<TV1> ExternalSourceTableArn=<TV1> ExternalSourceStreamArn=<TV1> ExternalQueueUrl=<TV4> ExternalQueueArn=<TV4>"
```
Seed vùng & quy tắc đã duyệt và chạy rebuild lần đầu:
```powershell
.\.venv\Scripts\python.exe scripts/seed_config_int.py --stack-name agripulse-int-analytics --region ap-southeast-1 --profile agripulse-duong
.\.venv\Scripts\python.exe scripts/invoke_rebuild.py --stack-name agripulse-int-analytics --region ap-southeast-1 --profile agripulse-duong
```
Bàn giao Outputs (`ConfigurationTableName/Arn`, `RegionalInsightsTableName/Arn`) cho TV3 & TV4. Chỉ chuyển `ScheduleState=ENABLED` ở Ngày 9–10 khi cả nhóm sẵn sàng.

## 4. Xử lý sự cố & Dọn dẹp (Clean-up)
- **Outbox `PENDING` bị kẹt:** Kiểm tra `AnalyticsTechnicalDlq` và chạy thủ công tick recovery:
  ```powershell
  aws lambda invoke --function-name agripulse-dev-tv2-AnalysisEngine --payload '{"source":"scheduler","job":"tick"}' --cli-binary-format raw-in-base64-out out.json --region ap-southeast-1 --profile agripulse-duong
  ```
- **Xóa stack sau khi được nhóm duyệt:**
  ```powershell
  sam delete --stack-name agripulse-dev-tv2 --region ap-southeast-1 --profile agripulse-duong
  ```
  (Với `agripulse-int-analytics`, chỉ xóa sau khi TV3 đã gỡ stack application và TV4 đã tắt worker).
