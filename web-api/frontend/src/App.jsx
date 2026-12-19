import { useEffect, useMemo, useState } from 'react'
import './App.css'

const REGION_GROUPS = [
  {
    province: 'Đắk Lắk',
    regions: [
      { id: 'dl-bmt', name: 'Buôn Ma Thuột' },
      { id: 'dl-bh', name: 'Buôn Hồ' },
    ],
  },
  { province: 'Đắk Nông', regions: [{ id: 'dn-gn', name: 'Gia Nghĩa' }] },
  { province: 'Lâm Đồng', regions: [{ id: 'ld-dl', name: 'Di Linh' }] },
  { province: 'Gia Lai', regions: [{ id: 'gl-pl', name: 'Pleiku' }] },
]
const REGIONS = REGION_GROUPS.flatMap(({ province, regions }) =>
  regions.map((region) => ({ ...region, province })),
)
const FIXTURE_REGION_IDS = {
  'dl-bmt': 'dak-lak',
  'dl-bh': 'dak-lak',
  'dn-gn': 'dak-lak',
  'ld-dl': 'dak-lak',
  'gl-pl': 'gia-lai',
}

function formatValue(value, suffix = '') {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return 'Chưa có dữ liệu'
  }
  return `${value}${suffix}`
}

function formatDate(value) {
  if (!value) return 'Chưa có dữ liệu'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('vi-VN', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Asia/Ho_Chi_Minh',
  }).format(date)
}

function rainStorageKey(regionId) {
  return `agripulse-rain-${regionId}`
}

function readRainConfirmation(regionId) {
  const raw = localStorage.getItem(rainStorageKey(regionId))
  if (!raw) return false
  try {
    const saved = JSON.parse(raw)
    return Boolean(saved.confirmed && saved.expiresAt > Date.now())
  } catch {
    localStorage.removeItem(rainStorageKey(regionId))
    return false
  }
}

function App() {
  const [regionId, setRegionId] = useState('dl-bmt')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(!navigator.onLine)
  const [rainConfirmed, setRainConfirmed] = useState(() => readRainConfirmation('dl-bmt'))

  const selectedRegion = useMemo(
    () => REGIONS.find((region) => region.id === regionId),
    [regionId],
  )
  const regionName = selectedRegion?.name || regionId

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      setError('')
      try {
        const apiUrl = import.meta.env.VITE_API_URL?.replace(/\/$/, '')
        const url = apiUrl
          ? `${apiUrl}/regions/${regionId}/briefing`
          : `/fixtures/regions/${FIXTURE_REGION_IDS[regionId]}/briefing.json`
        const response = await fetch(url, { cache: 'no-store' })
        if (!response.ok) {
          throw new Error(`Dữ liệu khu vực không sẵn sàng (${response.status})`)
        }
        const responseData = await response.json()
        setData(apiUrl ? responseData : { ...responseData, regionId })
      } catch (requestError) {
        setError(requestError.message)
      } finally {
        setLoading(false)
      }
    }

    load()
    const timer = window.setInterval(() => {
      if (!document.hidden) load()
    }, 5 * 60 * 1000)
    return () => window.clearInterval(timer)
  }, [regionId])

  useEffect(() => {
    const handleOnline = () => setOffline(false)
    const handleOffline = () => setOffline(true)
    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [])

  const toggleRain = () => {
    const next = !rainConfirmed
    setRainConfirmed(next)
    if (next) {
      localStorage.setItem(rainStorageKey(regionId), JSON.stringify({
        confirmed: true,
        expiresAt: Date.now() + 2 * 60 * 60 * 1000,
      }))
    } else {
      localStorage.removeItem(rainStorageKey(regionId))
    }
  }

  const advice = data?.advice || []
  const visibleAdvice = advice.filter((item) => {
    const message = typeof item === 'string' ? item : item?.message
    if (!message) return false
    if (rainConfirmed && /phơi|nắng|khô/i.test(message)) return false
    if (['STALE', 'UNAVAILABLE', 'CONFLICT'].includes(data?.status)) {
      return item?.sensitive !== true
    }
    return true
  })

  const price = data?.price
  const weather = data?.weather
  const waterBalance = data?.waterBalance
  const verification = data?.verification
  const forecastHourly = weather?.forecastHourly || []
  const verificationLeads = verification?.leads || []
  const waterWindows = waterBalance?.windows || {}
  const weatherWindowList = Array.isArray(data?.weatherWindows)
    ? data.weatherWindows
    : data?.weatherWindows?.windows || []

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">AgriPulse Robusta</p>
          <h1>Theo dõi canh tác</h1>
        </div>
        <label className="region-picker">
          Điểm thời tiết
          <select
            value={regionId}
            onChange={(event) => {
              const nextRegionId = event.target.value
              setRegionId(nextRegionId)
              setData(null)
              setRainConfirmed(readRainConfirmation(nextRegionId))
            }}
          >
            {REGION_GROUPS.map((group) => (
              <optgroup key={group.province} label={group.province}>
                {group.regions.map((region) => (
                  <option key={region.id} value={region.id}>{region.name}</option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
      </header>

      {offline && (
        <aside className="banner offline-banner">Không có kết nối. Không hiển thị dữ liệu cũ như dữ liệu mới.</aside>
      )}
      {loading && <aside className="banner">Đang tải dữ liệu {regionName}...</aside>}
      {error && <aside className="banner error-banner">{error}</aside>}

      {data && (
        <>
          <section className="status-row">
            <span className={`status status-${String(data.status).toLowerCase()}`}>
              {data.status || 'UNKNOWN'}
            </span>
            <span>{selectedRegion?.name} · {selectedRegion?.province}</span>
            <span>Cập nhật: {formatDate(data.generatedAt)}</span>
            <span>Hết hạn: {formatDate(data.expiresAt)}</span>
            {data.isFixture && <span className="fixture-tag">Dữ liệu mẫu</span>}
          </section>

          <section className="grid">
            <article className="card">
              <h2>Giá cà phê</h2>
              <div className="metric">{formatValue(price?.currentPrice, ' VND/kg')}</div>
              <p>Phiên trước: {formatValue(price?.previousPrice, ' VND/kg')}</p>
              <p>Biến động: {formatValue(price?.change, ' VND/kg')} ({formatValue(price?.changePercent, '%')})</p>
              <div className="two-columns">
                <p>SMA7: {formatValue(price?.sma7, ' VND/kg')}</p>
                <p>SMA30: {formatValue(price?.sma30, ' VND/kg')}</p>
              </div>
            </article>

            <article className="card">
              <h2>Thời tiết</h2>
              <div className="weather-grid">
                <p>Nhiệt độ <strong>{formatValue(weather?.temperatureC, ' °C')}</strong></p>
                <p>Mưa <strong>{formatValue(weather?.precipitationMm, ' mm')}</strong></p>
                <p>Độ ẩm <strong>{formatValue(weather?.humidityPercent, '%')}</strong></p>
                <p>Gió <strong>{formatValue(weather?.windSpeedKmh, ' km/h')}</strong></p>
              </div>
              <p>Nguồn: {weather?.source || 'Chưa có dữ liệu'} · Hiệu lực: {formatDate(weather?.validTime)}</p>
              {weather?.status && <span className={`status status-${String(weather.status).toLowerCase()}`}>{weather.status}</span>}
            </article>

            <article className="card wide-card">
              <h2>Dự báo theo giờ</h2>
              {forecastHourly.length ? (
                <div className="forecast-list">
                  {forecastHourly.slice(0, 6).map((hour, index) => (
                    <div className="forecast-item" key={hour.validTime || index}>
                      <strong>{formatDate(hour.validTime)}</strong>
                      <span>{formatValue(hour.temperatureC, ' °C')}</span>
                      <span>Mưa: {formatValue(hour.precipitationMm, ' mm')}</span>
                      <span>Xác suất: {formatValue(hour.rainProbabilityPct, '%')}</span>
                      <span>Gió: {formatValue(hour.windSpeedKmh, ' km/h')}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p>Chưa có dữ liệu dự báo theo giờ.</p>
              )}
              {weather?.forecastModel && <p>Mô hình: {weather.forecastModel}</p>}
              {weather?.forecastValidFrom && (
                <p>Khoảng dự báo: {formatDate(weather.forecastValidFrom)} – {formatDate(weather.forecastValidTo)}</p>
              )}
            </article>

            <article className="card wide-card">
              <h2>Khung thời tiết canh tác</h2>
              {weatherWindowList.length ? (
                <div className="weather-window-list">
                  {weatherWindowList.map((window, index) => (
                    <article className="weather-window-item" key={window.id || window.startTime || index}>
                      <p className="weather-window-time">
                        {window.startTime || window.startAt ? formatDate(window.startTime || window.startAt) : 'Chưa rõ giờ bắt đầu'}
                        {' – '}
                        {window.endTime || window.endAt ? formatDate(window.endTime || window.endAt) : 'Chưa rõ giờ kết thúc'}
                      </p>
                      {(window.message || window.condition || window.note) && (
                        <p className="weather-window-note">{window.message || window.condition || window.note}</p>
                      )}
                    </article>
                  ))}
                </div>
              ) : (
                <p>Hiện chưa có khung thời tiết phù hợp hoặc dữ liệu chưa đủ.</p>
              )}
            </article>

            <article className="card advice-card">
              <div className="card-heading">
                <h2>Lời khuyên</h2>
                <button type="button" className={rainConfirmed ? 'rain-button active' : 'rain-button'} onClick={toggleRain}>
                  {rainConfirmed ? 'Tại vườn đang mưa: bật' : 'Xác nhận đang mưa'}
                </button>
              </div>
              {visibleAdvice.length ? (
                <ul>
                  {visibleAdvice.map((item, index) => (
                    <li key={typeof item === 'string' ? index : item.ruleId || index}>
                      {typeof item === 'string' ? item : item.message}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>Không có lời khuyên cụ thể cho tình trạng dữ liệu hiện tại.</p>
              )}
            </article>

            <article className="card">
              <h2>Cân bằng nước 7/14 ngày</h2>
              {waterWindows['7'] || waterWindows['14'] ? (
                <>
                  {['7', '14'].map((period) => {
                    const window = waterWindows[period]
                    if (!window) return null
                    return (
                      <div className="water-window" key={period}>
                        <h3>{period} ngày</h3>
                        <p>{window.startDate || 'Chưa có ngày bắt đầu'} – {window.endDate || 'Chưa có ngày kết thúc'}</p>
                        <p>Số ngày hợp lệ: {formatValue(window.n)}</p>
                        <p>ET₀: {formatValue(window.ET0, ' mm')}</p>
                        <p>Mưa: {formatValue(window.rain, ' mm')}</p>
                        <p>Chênh lệch: {formatValue(window.difference, ' mm')}</p>
                        <p>Độ trễ: {formatValue(window.lagDays, ' ngày')}</p>
                        {window.note && <p>{window.note}</p>}
                        {window.missingReason && <p>{window.missingReason}</p>}
                      </div>
                    )
                  })}
                </>
              ) : waterBalance?.startDate || waterBalance?.endDate ? (
                <>
                  <p>{waterBalance.startDate || 'Chưa có ngày bắt đầu'} – {waterBalance.endDate || 'Chưa có ngày kết thúc'}</p>
                  <p>Số ngày: {formatValue(waterBalance.n)}</p>
                  <p>ET₀: {formatValue(waterBalance.ET0, ' mm')}</p>
                  <p>Mưa: {formatValue(waterBalance.rain, ' mm')}</p>
                  <p>Chênh lệch: {formatValue(waterBalance.difference, ' mm')}</p>
                </>
              ) : (
                <p>Chưa đủ dữ liệu hoặc chuỗi ngày lịch liên tiếp{waterBalance?.latestReferenceDate ? ` (ngày tham chiếu ${waterBalance.latestReferenceDate})` : ''}.</p>
              )}
            </article>

            <article className="card wide-card">
              <h2>Đánh giá dự báo lịch sử</h2>
              {verificationLeads.length ? (
                <div className="verification-grid">
                  {verificationLeads.map((lead) => (
                    <section className="verification-item" key={lead.leadHours || lead.model}>
                      <h3>Lead {formatValue(lead.leadHours, ' giờ')}</h3>
                      <p>Mô hình: {lead.model || 'Chưa có'}{lead.referenceModel ? ` · Đối chiếu: ${lead.referenceModel}` : ''}</p>
                      <p>Số mẫu: {formatValue(lead.n)}{lead.minRequired ? ` / tối thiểu ${lead.minRequired}` : ''}</p>
                      <p>Accuracy: {formatValue(lead.accuracy, '%')}</p>
                      <p>Recall: {formatValue(lead.recall, '%')}</p>
                      <p>MAE nhiệt độ: {formatValue(lead.maeTemperature, ' °C')}</p>
                      <p>MAE mưa: {formatValue(lead.maeRain, ' mm/ngày')}</p>
                      <p>Nguồn tham chiếu: {lead.referenceSource || 'Chưa có'}</p>
                      <p>{lead.startDate || 'Chưa có'} – {lead.endDate || 'Chưa có'}</p>
                      {lead.missingReason && <p>{lead.missingReason}</p>}
                    </section>
                  ))}
                </div>
              ) : verification && !Array.isArray(verification.leads) ? (
                <>
                  <p>Mô hình: {verification.model || 'Chưa có'} · Lead: {formatValue(verification.leadHours, ' giờ')}</p>
                  <p>Số mẫu: {formatValue(verification.n)}</p>
                  <p>Accuracy: {formatValue(verification.accuracy, '%')}</p>
                  <p>Recall: {formatValue(verification.recall, '%')}</p>
                  <p>MAE nhiệt độ: {formatValue(verification.maeTemperature, ' °C')}</p>
                  <p>MAE mưa: {formatValue(verification.maeRain, ' mm/ngày')}</p>
                  <p>Nguồn tham chiếu: {verification.referenceSource || 'Chưa có'}</p>
                  <p>{verification.startDate || 'Chưa có'} – {verification.endDate || 'Chưa có'}</p>
                </>
              ) : (
                <p>Chưa đủ dữ liệu; yêu cầu tối thiểu 30 cặp hợp lệ.</p>
              )}
            </article>
          </section>
        </>
      )}
    </main>
  )
}

export default App
