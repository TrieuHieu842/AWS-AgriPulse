# AgriPulse TV3 - Web va Backend API

Phan he TV3 gom BackendApi Lambda, API Gateway HTTP API, frontend React/Vite,
S3 private va CloudFront/OAC.

## Phat trien local

Backend:

```bash
cd AWS-AgriPulse/web-api
.venv/Scripts/python.exe -m unittest discover -s backend/tests -p "test_*.py"
```

Frontend fixture:

```bash
cd AWS-AgriPulse/web-api/frontend
npm install
npm run lint
npm run build
npm run dev
```

Frontend dev doc trong `public/fixtures/regions`. De goi API thuc:

```bash
npm run build
```

Dat bien moi truong Vite `VITE_API_URL` truoc build khi frontend goi API ngoai fixture.

## Cau truc

- `backend/src/handlers/api_handler.py`: route va response.
- `backend/src/repositories/fixture_repository.py`: repository DEV fixture.
- `backend/src/repositories/dynamodb_repository.py`: repository INT.
- `backend/src/services/freshness.py`: tinh freshness.
- `fixtures/`: fixture backend.
- `frontend/`: React/Vite.
- `infrastructure/template.yaml`: SAM cho Lambda, HTTP API, S3 va CloudFront.

## API

- `GET /regions/{id}/briefing`
- `GET /regions/{id}/price`
- `GET /regions/{id}/weather`

Tat ca response phai co `Cache-Control: no-store`.

The web exposes all five configured weather stations, grouped under four
provinces:

| API region ID | Display name | `marketRegionId` |
|---|---|---|
| `dl-bmt` | Buôn Ma Thuột (Đắk Lắk) | `dak-lak` |
| `dl-bh` | Buôn Hồ (Đắk Lắk) | `dak-lak` |
| `dn-gn` | Gia Nghĩa (Đắk Nông) | `dak-nong` |
| `ld-dl` | Di Linh (Lâm Đồng) | `lam-dong` |
| `gl-pl` | Pleiku (Gia Lai) | `gia-lai` |

`Configuration` is read by key `REGIONS / REGION#<weatherRegionId>`, and
`RegionalInsights` by `REGION#<weatherRegionId> / BRIEFING#LATEST`. The
DynamoDB repository normalizes the TV2 nested price, weather, verification,
advice and water-balance fields into the public API shape. Legacy API region
IDs (`dak-lak`, `dak-nong`, `lam-dong`, `gia-lai`) remain mapped to one
representative station for compatibility. Add new stations in
`REGION_DEFINITIONS`, the frontend selector and fixture region metadata together.

## Deploy DEV

1. Kiem tra AWS profile va MFA:

```bash
aws sts get-caller-identity
aws configure sso --profile agripulse
aws sso login --profile agripulse
```

2. Build va validate:

```bash
cd AWS-AgriPulse/web-api/infrastructure
sam validate --lint
sam build
```

3. Deploy fixture:

```bash
sam deploy \
  --stack-name agripulse-dev-tv3 \
  --region ap-southeast-1 \
  --parameter-overrides Environment=dev RepositoryMode=fixture \
  --capabilities CAPABILITY_IAM
```

4. Lay output:

```bash
aws cloudformation describe-stacks \
  --stack-name agripulse-dev-tv3 \
  --region ap-southeast-1 \
  --query 'Stacks[0].Outputs'
```

## Deploy INT

TV2 cung cap `ConfigurationName/Arn` va `InsightsName/Arn`. Truyen ten bang vao
SAM parameters va dat `RepositoryMode=dynamo`:

```bash
sam deploy \
  --stack-name agripulse-int-application \
  --region ap-southeast-1 \
  --parameter-overrides \
    Environment=int \
    RepositoryMode=dynamo \
    ConfigurationTableName=<ConfigurationTableName> \
    InsightsTableName=<InsightsTableName> \
  --capabilities CAPABILITY_IAM
```

Sau do build frontend voi `VITE_API_URL=<ApiUrl>`, upload thu muc `dist` len bucket
tu output `BucketName`.

## Kiem thu

- Vung hop le: 200.
- Vung khong ton tai: 404.
- Khong co data dung: 503.
- Du lieu qua han: 200 kem status STALE/UNAVAILABLE neu van co the hien.
- Gia va weather thieu gia tri: hien `Chua co du lieu`, khong dung 0.
- Nut dang mua chi luu local tren thiet bi hien tai.
- S3 khong truy cap public; chi CloudFront/OAC duoc doc object.
