# AgriPulse — Analytics & Outbox Contract v1 (Draft for TV3 & TV4)

**Chủ sở hữu:** TV2 (`AnalysisEngine`, `Configuration`, `RegionalInsights`)
**Trạng thái:** Bản nháp v1 dùng cho DEV & đề xuất chốt với TV3 (Web/API) và TV4 (NotificationWorker).

---

## 1. Bảng `RegionalInsights` (Đầu ra cho TV3 & Outbox cho TV4)

- **PK:** `REGION#<weatherRegionId>` (ví dụ `REGION#dl-bmt`)
- **SK:**
  - `BRIEFING#LATEST` — Bản phân tích mới nhất (TV3 đọc trực tiếp)
  - `BRIEFING#<version:06d>` — Lịch sử phiên bản (TTL 30 ngày qua `ttlEpoch`)
  - `ALERT#<eventId>` — Bản ghi Outbox (GSI `OutboxIndex`: `outboxPk=PENDING`, `outboxSk=<nextAttemptAt>#<eventId>`)

### Trường chính trong `BRIEFING#LATEST` (TV3 chỉ trả trường công khai)
- `weatherRegionId`, `marketRegionId`, `regionName`, `version` (int tăng đơn điệu), `generatedAt` (UTC ISO), `expiresAt` (UTC ISO), `isFixture` (bool).
- `status`: `"FRESH" | "STALE" | "UNAVAILABLE" | "CONFLICT"`.
- `modelFreshness`: `"KNOWN" | "UNKNOWN"` (nếu `modelRunAt` của Open-Meteo là `null` → `"UNKNOWN"`).
- `price`: `latestPrice`, `latestDate`, `deltaVndPerKg`, `deltaPct`, `sma7`, `sma7MissingReason`, `sma30`, `sma30MissingReason`, `history[]`.
- `weather`: `current`, `currentValidTime`, `currentSource`, `forecastModel`, `forecastValidFrom`, `forecastValidTo`, `forecastHourly[]` (48h gần nhất).
- `weatherWindows`: `status` (`VALID | INSUFFICIENT_DATA | RESTRICTED`), `windows[]` (`startTime`, `endTime`, `startTimeVn`, `endTimeVn`, `durationHours`).
- `waterBalance`: `windows["7"]` và `windows["14"]` với `status`, `startDate`, `endDate`, `n`, `lagDays`, `totalEt0Mm`, `totalRainMm`, `differenceMm`, `note`.
- `verification`: `leads["24"|"48"|"72"]` với `status`, `n`, `model`, `referenceModel`, `dateRange`, `accuracyPct`, `recallPct` (`null` nếu không có ngày mưa), `maeTempC`, `maeRainMm`.
- `advice[]`: Danh sách quy tắc đã qua `Reliability Gate` (`ruleId`, `version`, `seasonContext`, `sensitiveToRain`, `message`, `sourceReference`).

---

## 2. Hợp đồng sự kiện SQS (TV2 phát → TV4 nhận)

```json
{
  "schemaVersion": 1,
  "isFixture": true,
  "eventId": "dl-bmt:DIGEST:2026-12-08",
  "regionId": "dl-bmt",
  "type": "DIGEST",
  "insightVersion": 2,
  "expiresAt": "2026-12-09T08:00:00Z",
  "supersedesEventId": null,
  "payload": {}
}
```

- **`DIGEST`:** `eventId = "<regionId>:DIGEST:<YYYY-MM-DD>"` (giờ VN). Tạo lúc 06:30 sáng bởi Scheduler.
- **`CORRECTION`:** `eventId = "<regionId>:CORRECTION:<insightVersion>"`, `supersedesEventId = "<regionId>:DIGEST:<YYYY-MM-DD>"`. Chỉ phát khi đã có `DIGEST` trong ngày và điều kiện thời tiết/khuyến nghị đổi chiều đáng kể.
- **`PRICE_CHANGE`:** `eventId = "<regionId>:PRICE_CHANGE:<seriesId>:<currentDate>"`. `payload` gồm `seriesId`, `previousPrice`, `currentPrice`, `previousDate`, `currentDate`, `currency`, `unit`. TV4 tự lọc subscription khớp `seriesId` và điều kiện `ABOVE`/`BELOW`.

---

## 3. CloudFormation Outputs bàn giao cho TV3 & TV4 (Ngày 6 INT)

- `ConfigurationTableName`, `ConfigurationTableArn`
- `RegionalInsightsTableName`, `RegionalInsightsTableArn`
- `AnalysisEngineFunctionName`, `AnalysisEngineFunctionArn`
