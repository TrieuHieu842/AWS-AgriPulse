import { useEffect, useMemo, useState } from 'react'
import './App.css'

const REGIONS = [
  { id: 'dak-lak', name: 'Đắk Lắk' },
  { id: 'gia-lai', name: 'Gia Lai' },
]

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
  const [regionId, setRegionId] = useState('dak-lak')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(!navigator.onLine)
  const [rainConfirmed, setRainConfirmed] = useState(() => readRainConfirmation('dak-lak'))

  const regionName = useMemo(
    () => REGIONS.find((region) => region.id === regionId)?.name || regionId,
    [regionId],
  )

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      setError('')
      try {
        const apiUrl = import.meta.env.VITE_API_URL?.replace(/\/$/, '')
        const url = apiUrl
          ? `${apiUrl}/regions/${regionId}/briefing`
          : `/fixtures/regions/${regionId}/briefing.json`
        const response = await fetch(url, { cache: 'no-store' })
        if (!response.ok) {
          throw new Error(`Dữ liệu khu vực không sẵn sàng (${response.status})`)
        }
        setData(await response.json())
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

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">AgriPulse Robusta</p>
          <h1>Theo dõi canh tác</h1>
        </div>
        <label className="region-picker">
          Khu vực
          <select
            value={regionId}
            onChange={(event) => {
              const nextRegionId = event.target.value
              setRegionId(nextRegionId)
              setData(null)
              setRainConfirmed(readRainConfirmation(nextRegionId))
            }}
          >
            {REGIONS.map((region) => (
              <option key={region.id} value={region.id}>{region.name}</option>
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
              {waterBalance ? (
                <>
                  <p>{waterBalance.startDate || 'Chưa có ngày bắt đầu'} – {waterBalance.endDate || 'Chưa có ngày kết thúc'}</p>
                  <p>Số ngày: {formatValue(waterBalance.n)}</p>
                  <p>ET₀: {formatValue(waterBalance.ET0, ' mm')}</p>
                  <p>Mưa: {formatValue(waterBalance.rain, ' mm')}</p>
                  <p>Chênh lệch: {formatValue(waterBalance.difference, ' mm')}</p>
                </>
              ) : (
                <p>Chưa đủ dữ liệu hoặc chuỗi ngày lịch liên tiếp.</p>
              )}
            </article>

            <article className="card wide-card">
              <h2>Đánh giá dự báo lịch sử</h2>
              {verification ? (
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
