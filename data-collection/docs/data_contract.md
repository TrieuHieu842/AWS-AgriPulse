# AgriPulse – SourceData Contract v1

## 1. Cấu hình lưu trữ

- Owner: TV1.
- DynamoDB: SourceData.
- Partition Key: PK (String).
- Sort Key: SK (String).
- Capacity: On-demand.
- Stream: NEW_IMAGE.
- TTL attribute: expiresAt.
- Snapshot retention: 30 ngày.
- Schema version: 1.

## 2. Cấu trúc khóa

| Data type | PK | SK |
|---|---|---|
| PRICE | PRICE#marketRegionId#seriesId | DATE#YYYY-MM-DD |
| CURRENT | WEATHER#weatherRegionId#CURRENT | LATEST |
| FORECAST | WEATHER#weatherRegionId#FORECAST | LATEST |
| REANALYSIS | WEATHER#weatherRegionId#REANALYSIS | DATE#YYYY-MM-DD |
| VERIFY | VERIFY#weatherRegionId#model#leadHours | DATE#YYYY-MM-DD |
| HEALTH | PK của CURRENT/FORECAST | HEALTH |
| SNAPSHOT | PK của CURRENT/FORECAST | SNAPSHOT#id |

## 3. Ánh xạ khu vực

Mapping version: 1 (đề xuất).

| weatherRegionId | marketRegionId | Địa điểm |
|---|---|---|
| dl-bmt | dak-lak | Buôn Ma Thuột |
| dl-bh | dak-lak | Buôn Hồ |
| dn-gn | dak-nong | Gia Nghĩa |
| ld-dl | lam-dong | Di Linh |
| gl-pl | gia-lai | Pleiku |

## 4. Quy ước dữ liệu

- Timestamp: UTC ISO 8601.
- Ngày thị trường: Asia/Ho_Chi_Minh.
- Giá: VND/kg.
- Nhiệt độ: °C.
- Độ ẩm và xác suất mưa: %.
- Lượng mưa và ET₀: mm.
- Tốc độ gió: km/h.
- Dữ liệu thiếu: null kèm lý do.
- Không nội suy dữ liệu giá bị thiếu.
- Không sử dụng fetchedAt thay cho modelRunAt.
- Dữ liệu kiểm thử: isFixture = true.
- Không trộn fixture với dữ liệu vận hành.

## 5. Quy tắc cập nhật

- Chỉ cập nhật LATEST và DATE# khi dữ liệu nghiệp vụ thay đổi có ý nghĩa.
- Không ghi đè dữ liệu mới bằng dữ liệu cũ.
- Giữ bản dữ liệu hợp lệ gần nhất khi nguồn gặp lỗi.
- HEALTH lưu lastAttemptAt, lastSuccessAt, nguồn và lỗi.
- Stream xử lý INSERT/MODIFY trên LATEST và DATE# cần phân tích.
- HEALTH và SNAPSHOT không kích hoạt phân tích.
- Backfill trước khi bật Stream mapping hoặc rebuild có kiểm soát.

## 6. Lịch thu thập

| Job | Tần suất |
|---|---|
| Current Weather | 30 phút/lần |
| Forecast Weather | 3 giờ/lần |
| Coffee Price | 4 lần/ngày |
| Historical Weather | 1 lần/ngày |
| Forecast Verification | 1 lần/ngày |

## 7. Bàn giao AWS

- SourceTableName.
- SourceTableArn.
- SourceStreamArn.

TV1 chịu trách nhiệm Data Stack. TV2 chịu trách nhiệm Stream event source mapping và AnalysisEngine.

## 8. Trạng thái

Contract v1 – Draft.

Các thành viên cần thống nhất tên trường nghiệp vụ, ID khu vực, seriesId, mô hình dự báo và cấu trúc payload trước khi tích hợp chính thức.