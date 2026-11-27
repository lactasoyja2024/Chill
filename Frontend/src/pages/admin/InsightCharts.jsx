import { useState } from 'react'
import { CircleMarker, MapContainer, TileLayer, Tooltip } from 'react-leaflet'
import { CountUp, useInView } from '../../components/Motion'
import { fmtInt } from '../../lib/format'
import { ChartModal, ExpandButton, opensChart, useExpanded } from './ChartZoom'

/* Dashboard charts built on the dataset + ML insights (/api/admin/insights).
   Colors: one validated pair — teal for the main / positive series, coral for negative / wrong —
   plus a neutral gray for "not analysed". Sequential encodings use teal only, light to dark. */
export const TEAL = '#0e8aa0'
export const CORAL = '#e2683f'
export const GRAY = '#9fb0b8' // neutral: the gray midpoint between the two poles
const BLANK = '#e6ecef' // not analysed
const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
const ATTRIBUTION = import.meta.env.VITE_MAP_ATTRIBUTION || '&copy; OpenStreetMap contributors'

const pct = (v, digits = 0) => `${(v * 100).toFixed(digits)}%`

/** Card shell for every chart: eyebrow + title + optional note, fades in when scrolled to.
 *  expand (default on): clicking the chart or the ⤢ button opens it big in a modal. Turn it off for tables / lists. */
export function InsightCard({ eyebrow, title, note, right, className = '', expand = true, children }) {
  const [ref, seen] = useInView()
  const [open, setOpen] = useState(false)
  return (
    <section ref={ref} className={`insight-card reveal ${seen ? 'in' : ''} ${expand ? 'chart-zoomable' : ''} ${className}`} {...(expand ? opensChart(() => setOpen(true)) : {})}>
      <header className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          {eyebrow && <p className="insight-eyebrow">{eyebrow}</p>}
          <h2 className="text-lg font-semibold text-ink">{title}</h2>
          {note && <p className="mt-0.5 text-xs text-muted">{note}</p>}
        </div>
        <div className="flex items-center gap-2">
          {right}
          {expand && <ExpandButton onClick={() => setOpen(true)} label={`ขยาย: ${title}`} />}
        </div>
      </header>
      {children}
      {expand && (
        <ChartModal open={open} onClose={() => setOpen(false)} eyebrow={eyebrow} title={title} note={note}>
          {children}
        </ChartModal>
      )}
    </section>
  )
}

function Legend({ items }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
      {items.map(([label, color]) => (
        <li key={label} className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} aria-hidden="true" />
          {label}
        </li>
      ))}
    </ul>
  )
}

function Tip({ show, x, children }) {
  if (!show) return null
  return (
    <div className="chart-tip" style={{ left: `${x * 100}%`, transform: `translateX(${x > 0.75 ? '-100%' : x < 0.25 ? '0' : '-50%'})` }}>
      {children}
    </div>
  )
}

/* ------------------------------------------------------------------ map */

export function ProvinceMap({ provinces }) {
  const large = useExpanded()
  const max = Math.max(...provinces.map((p) => p.count), 1)
  const radius = (n) => 4 + Math.sqrt(n / max) * 24 // area, not radius, follows the count
  return (
    <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
      <div className="insight-map overflow-hidden rounded-2xl ring-1 ring-forest/10">
        <MapContainer center={[13.2, 100.9]} zoom={large ? 6 : 5} minZoom={5} maxZoom={10} scrollWheelZoom={large} className={large ? "h-[68vh] w-full" : "h-[420px] w-full"}>
          <TileLayer url={TILE_URL} attribution={ATTRIBUTION} />
          {[...provinces].reverse().map((p) => (
            <CircleMarker
              key={p.province}
              center={[p.lat, p.lng]}
              radius={radius(p.count)}
              pathOptions={{ color: '#fff', weight: 2, fillColor: TEAL, fillOpacity: 0.55 }}
              eventHandlers={{ mouseover: (e) => e.target.setStyle({ fillOpacity: 0.85 }), mouseout: (e) => e.target.setStyle({ fillOpacity: 0.55 }) }}
            >
              <Tooltip direction="top" offset={[0, -4]}>
                <b>{p.province}</b> · {fmtInt(p.count)} แห่ง{p.avg_rating ? ` · ★ ${p.avg_rating.toFixed(2)}` : ''}
              </Tooltip>
            </CircleMarker>
          ))}
        </MapContainer>
      </div>
      <div>
        <p className="mb-2 text-sm font-medium text-ink">{large ? `ทุกจังหวัด (${fmtInt(provinces.length)})` : '10 จังหวัดที่มีข้อมูลมากที่สุด'}</p>
        <ol className={large ? 'max-h-[64vh] space-y-1.5 overflow-auto pr-2' : 'space-y-1.5'}>
          {provinces.slice(0, large ? provinces.length : 10).map((p, i) => (
            <li key={p.province} className="rank-row" style={{ '--i': Math.min(i, 12) }}>
              <span className="w-6 text-right text-xs tabular-nums text-muted">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="truncate">{p.province}</span>
                  <span className="tabular-nums text-muted">{fmtInt(p.count)}</span>
                </span>
                <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-mist">
                  <span className="bar-grow block h-full rounded-full" style={{ width: pct(p.count / max), background: TEAL }} />
                </span>
              </span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ sentiment donut */

export function SentimentDonut({ sentiment }) {
  const large = useExpanded()
  const [hover, setHover] = useState(null)
  const parts = [
    { key: 'positive', label: 'เชิงบวก', value: sentiment.positive, color: TEAL },
    { key: 'neutral', label: 'กลางๆ', value: sentiment.neutral || 0, color: GRAY },
    { key: 'negative', label: 'เชิงลบ', value: sentiment.negative, color: CORAL },
    { key: 'unanalyzed', label: 'ยังไม่วิเคราะห์ (ไม่มีข้อความ)', value: sentiment.unanalyzed, color: BLANK },
  ].filter((p) => p.key !== 'neutral' || p.value > 0)
  const total = parts.reduce((s, p) => s + p.value, 0) || 1
  const analysed = sentiment.positive + (sentiment.neutral || 0) + sentiment.negative || 1
  const R = 70, r = 48, C = 90
  let angle = -Math.PI / 2
  const gap = 0.025 // the 2px-ish surface gap between segments
  const arcs = parts.map((p) => {
    const sweep = (p.value / total) * Math.PI * 2
    const a0 = angle + gap / 2, a1 = angle + sweep - gap / 2
    angle += sweep
    const large = a1 - a0 > Math.PI ? 1 : 0
    const pt = (rad, a) => `${C + rad * Math.cos(a)},${C + rad * Math.sin(a)}`
    return { ...p, d: `M${pt(R, a0)} A${R},${R} 0 ${large} 1 ${pt(R, a1)} L${pt(r, a1)} A${r},${r} 0 ${large} 0 ${pt(r, a0)} Z` }
  })
  const h = hover != null ? arcs[hover] : null
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row">
      <svg viewBox="0 0 180 180" className={`donut shrink-0 ${large ? 'h-72 w-72' : 'h-44 w-44'}`} role="img" aria-label={`รีวิวเชิงบวก ${pct(sentiment.positive / analysed)} ของรีวิวที่วิเคราะห์`} onMouseLeave={() => setHover(null)}>
        {arcs.map((a, i) => (
          <path key={a.key} d={a.d} fill={a.color} className="donut-seg" style={{ '--i': i, opacity: hover == null || hover === i ? 1 : 0.45 }} onMouseEnter={() => setHover(i)} />
        ))}
        <text x={C} y={C - 4} textAnchor="middle" className="fill-ink text-[22px] font-semibold">{h ? fmtInt(h.value) : pct(sentiment.positive / analysed, 1)}</text>
        <text x={C} y={C + 15} textAnchor="middle" className="fill-muted text-[10px]">{h ? h.label.split(' ')[0] : 'เชิงบวก (ที่วิเคราะห์)'}</text>
      </svg>
      <ul className={`w-full space-y-2 ${large ? 'text-base' : 'text-sm'}`}>
        {parts.map((p, i) => (
          <li key={p.key} className={`flex items-center gap-2 rounded-lg px-2 py-1 transition ${hover === i ? 'bg-mist' : ''}`} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <span className="h-3 w-3 shrink-0 rounded-sm" style={{ background: p.color }} aria-hidden="true" />
            <span className="flex-1">{p.label}</span>
            <span className="tabular-nums text-ink">{fmtInt(p.value)}</span>
            <span className="w-12 text-right tabular-nums text-muted">{pct(p.value / total)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ------------------------------------------------------------------ aspects: 100% stacked bars */

export function AspectBars({ aspects }) {
  const [hover, setHover] = useState(null)
  return (
    <div>
      <Legend items={[['คำชม', TEAL], ['กลางๆ', GRAY], ['คำติ', CORAL]]} />
      <ul className="mt-3 space-y-2.5">
        {aspects.map((a, i) => {
          const neg = a.negative_share ?? 1 - a.positive_share
          const neu = a.neutral_share ?? Math.max(0, 1 - a.positive_share - neg)
          const dim = hover == null || hover === i ? 1 : 0.6
          return (
            <li key={a.key} className="rank-row block" style={{ '--i': i }} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <div className="flex items-baseline justify-between gap-2 text-sm">
                <span className="truncate">{a.label}</span>
                <span className="shrink-0 text-xs text-muted">
                  {hover === i ? `${fmtInt(a.mentions)} รีวิว · ชม ${pct(a.positive_share, 1)} · กลางๆ ${pct(neu, 1)}` : <>ติ <b className="font-medium text-ink">{pct(neg, 1)}</b></>}
                </span>
              </div>
              <div className="mt-1 flex h-2.5 gap-[2px] overflow-hidden rounded-full">
                <span className="bar-grow block h-full rounded-l-full" style={{ width: pct(a.positive_share, 2), background: TEAL, opacity: dim }} />
                {neu > 0.0005 && <span className="bar-grow block h-full" style={{ width: pct(neu, 2), background: GRAY, opacity: dim }} />}
                <span className="bar-grow block h-full rounded-r-full" style={{ width: pct(neg, 2), background: CORAL, opacity: dim }} />
              </div>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/* ------------------------------------------------------------------ reviews per year */

export function YearColumns({ data }) {
  const large = useExpanded()
  const [hover, setHover] = useState(null)
  const W = large ? 960 : 600, H = large ? 380 : 200, padB = 26, padT = large ? 26 : 18
  const n = data.length || 1
  const max = Math.max(1, ...data.map((d) => d.count))
  const step = W / n, bw = Math.max(4, step - 6)
  const y = (v) => H - padB - (v / max) * (H - padB - padT)
  const last = data[data.length - 1]
  const h = hover != null ? data[hover] : null
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className={large ? 'h-[min(55vh,440px)] w-full' : 'h-52 w-full'} role="img" aria-label="จำนวนรีวิวต่อปี" onMouseLeave={() => setHover(null)}>
        {[0.5, 1].map((f) => (
          <g key={f}>
            <line x1="0" x2={W} y1={y(max * f)} y2={y(max * f)} stroke="#e5ecef" strokeDasharray="3 4" />
            <text x="0" y={y(max * f) - 3} className="fill-muted text-[10px]">{fmtInt(Math.round(max * f))}</text>
          </g>
        ))}
        <line x1="0" x2={W} y1={H - padB} y2={H - padB} stroke="#d5dee3" />
        {data.map((d, i) => {
          const top = y(d.count), x = i * step + (step - bw) / 2, hgt = H - padB - top, r = Math.min(4, bw / 2, hgt)
          return (
            <g key={d.year} onMouseEnter={() => setHover(i)}>
              <rect x={i * step} y="0" width={step} height={H - padB} fill="transparent" />
              {d.count > 0 && (
                <path
                  className="col-grow"
                  style={{ '--i': i }}
                  d={`M${x},${H - padB} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${H - padB} Z`}
                  fill={TEAL}
                  opacity={hover == null || hover === i ? 1 : 0.55}
                />
              )}
              {large && d.count > 0 && (
                <text x={i * step + step / 2} y={top - 6} textAnchor="middle" className="fill-ink text-[12px] font-semibold tabular-nums">{fmtInt(d.count)}</text>
              )}
              {(large || i % 2 === n % 2 || i === n - 1) && (
                <text x={i * step + step / 2} y={H - 6} textAnchor="middle" className="fill-muted text-[10px]">{d.year}</text>
              )}
            </g>
          )
        })}
        {last && hover == null && !large && (
          <text x={(n - 0.5) * step} y={y(last.count) - 5} textAnchor="end" className="fill-ink text-[11px] font-semibold">{fmtInt(last.count)}</text>
        )}
      </svg>
      <Tip show={!!h} x={hover != null ? (hover + 0.5) / n : 0}>
        ปี {h?.year} · <b>{fmtInt(h?.count)}</b> รีวิว
      </Tip>
      <table className="sr-only"><caption>รีวิวต่อปี</caption><tbody>{data.map((d) => <tr key={d.year}><td>{d.year}</td><td>{d.count}</td></tr>)}</tbody></table>
    </div>
  )
}

/* ------------------------------------------------------------------ simple horizontal bars */

export function HBars({ rows, color = TEAL, valueFmt = fmtInt, total }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  const sum = total ?? rows.reduce((s, r) => s + r.value, 0)
  return (
    <ul className="space-y-2">
      {rows.map((r, i) => (
        <li key={r.label} className="rank-row grid grid-cols-[5.5rem_1fr_auto] items-center gap-3 text-sm" style={{ '--i': i }} title={`${r.label}: ${valueFmt(r.value)}`}>
          <span className="truncate text-ink">{r.label}</span>
          <span className="h-3 overflow-hidden rounded-r-full bg-mist">
            <span className="bar-grow block h-full rounded-r-full" style={{ width: pct(r.value / max, 2), background: r.color || color }} />
          </span>
          <span className="w-24 text-right tabular-nums text-muted">
            {valueFmt(r.value)} <span className="text-xs">({pct(r.value / sum)})</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

/* ------------------------------------------------------------------ ML */

export function ModelComparison({ rows, current = true }) {
  const best = Math.max(...rows.map((r) => r.f1_macro))
  return (
    <div>
      <Legend items={current ? [['โมเดลที่ใช้จริงบนเว็บ', TEAL], ['โมเดลอื่น / baseline', '#9fc4cc']] : [['โมเดลในการทดลอง (2 คลาส)', '#9fc4cc']]} />
      <ul className="mt-3 space-y-2">
        {rows.map((r, i) => (
          <li key={r.key} className="rank-row grid grid-cols-[2.2rem_1fr] items-center gap-2 text-sm" style={{ '--i': i }}>
            <span className={`rounded-md px-1.5 py-0.5 text-center text-xs font-medium ${r.production ? 'bg-forest text-white' : 'bg-mist text-forest'}`}>{r.key}</span>
            <span className="min-w-0">
              <span className="flex items-baseline justify-between gap-2">
                <span className="truncate text-xs text-muted">{r.name}</span>
                <span className={`tabular-nums ${r.f1_macro === best ? 'font-semibold text-ink' : 'text-muted'}`}>{r.f1_macro.toFixed(3)}</span>
              </span>
              <span className="mt-1 block h-2 overflow-hidden rounded-r-full bg-mist">
                <span className="bar-grow block h-full rounded-r-full" style={{ width: pct(r.f1_macro, 2), background: r.production ? TEAL : '#9fc4cc' }} />
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

const CM_NAMES = { negative: 'เชิงลบ', neutral: 'กลางๆ', positive: 'เชิงบวก' }

export function ConfusionMatrix({ confusion }) {
  const { labels, matrix } = confusion
  const rowTotals = matrix.map((row) => row.reduce((s, v) => s + v, 0) || 1)
  const shade = (share) => {
    // sequential teal: light -> dark by the row share
    const mix = (a, b) => Math.round(a + (b - a) * share)
    const [r1, g1, b1] = [0xe8, 0xf5, 0xf7], [r2, g2, b2] = [0x0b, 0x5f, 0x70]
    return `rgb(${mix(r1, r2)}, ${mix(g1, g2)}, ${mix(b1, b2)})`
  }
  return (
    <div>
      <div className="grid gap-[3px] text-sm" style={{ gridTemplateColumns: `auto repeat(${labels.length}, minmax(0, 1fr))` }}>
        <span />
        {labels.map((l) => <span key={l} className="pb-1 text-center text-xs text-muted">ทายว่า{CM_NAMES[l] || l}</span>)}
        {matrix.map((row, i) => (
          <div key={labels[i]} className="contents">
            <span className="flex items-center pr-2 text-xs text-muted">จริง: {CM_NAMES[labels[i]] || labels[i]}</span>
            {row.map((v, j) => {
              const share = v / rowTotals[i]
              return (
                <div key={j} className="cm-cell" style={{ background: shade(share), color: share > 0.5 ? '#fff' : 'var(--color-ink)', '--i': i * labels.length + j }} title={`${fmtInt(v)} รีวิว (${pct(share, 1)} ของแถว)`}>
                  <span className={`${labels.length > 2 ? 'text-lg' : 'text-xl'} font-semibold tabular-nums`}>{fmtInt(v)}</span>
                  <span className="text-xs opacity-80">{pct(share, 1)} {i === j ? '✓ ถูก' : '✗ ผิด'}</span>
                </div>
              )
            })}
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">
        {labels.map((l, i) => `${CM_NAMES[l] || l} ทายถูก ${pct(matrix[i][i] / rowTotals[i], 1)}`).join(' · ')} (สีเข้ม = สัดส่วนในแถวสูง)
      </p>
    </div>
  )
}

/* ------------------------------------------------------------------ completeness + funnel */

export function Completeness({ rows, total }) {
  return (
    <ul className="space-y-3">
      {rows.map((r, i) => {
        const share = r.count / (total || 1)
        return (
          <li key={r.key} className="rank-row block" style={{ '--i': i }}>
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span>{r.label}</span>
              <span className="tabular-nums text-muted">{fmtInt(r.count)} · <b className="font-medium text-ink">{pct(share)}</b></span>
            </div>
            <div className="mt-1 h-2 overflow-hidden rounded-full bg-mist">
              <div className="bar-grow h-full rounded-full" style={{ width: pct(share, 2), background: TEAL }} />
            </div>
          </li>
        )
      })}
    </ul>
  )
}

export function Funnel({ funnel }) {
  const steps = [
    ['เปิดดูสถานที่', funnel.views],
    ['เพิ่มลงทริป', funnel.trip_adds],
    ['ทริปที่บันทึก', funnel.trips],
  ]
  const max = Math.max(1, steps[0][1])
  return (
    <ol className="space-y-2">
      {steps.map(([label, v], i) => (
        <li key={label} className="rank-row block" style={{ '--i': i }}>
          <div className="funnel-step" style={{ width: `${Math.max(34, (v / max) * 100)}%`, background: i === 0 ? TEAL : i === 1 ? '#3fa3b5' : '#9fd3dc', color: i === 2 ? 'var(--color-ink)' : '#fff' }}>
            <span>{label}</span>
            <CountUp value={v} className="font-semibold" />
          </div>
          {i > 0 && steps[i - 1][1] > 0 && (
            <p className="mt-0.5 pl-2 text-xs text-muted">↳ {pct(v / steps[i - 1][1])} ของขั้นก่อนหน้า</p>
          )}
        </li>
      ))}
    </ol>
  )
}
