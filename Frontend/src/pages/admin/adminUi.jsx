import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import { CountUp } from '../../components/Motion'
import { MiniSky } from '../../components/TravelFx'
import { fmtInt } from '../../lib/format'
import { ChartModal, downloadCsv, ExpandButton, niceScale, opensChart } from './ChartZoom'

export const FIELD_LABELS = {
  name: 'ชื่อสถานที่',
  address: 'ที่อยู่',
  district: 'อำเภอ/เขต',
  province: 'จังหวัด',
  province_en: 'จังหวัด (EN)',
  lat: 'ละติจูด',
  lng: 'ลองจิจูด',
  location: 'พิกัด',
  google_maps_url: 'ลิงก์ Google Maps',
  primary_type: 'ประเภท',
  is_food: 'เป็นร้านอาหาร',
  hidden: 'ซ่อนจากผู้ใช้',
  hidden_reason: 'เหตุผลที่ซ่อน',
  image: 'รูปภาพ',
  caption: 'คำบรรยายรูป',
  credit: 'เครดิตรูป',
}

export const ACTION_LABELS = {
  edit: 'แก้ไข',
  hide: 'ซ่อน',
  unhide: 'เลิกซ่อน',
  image_add: 'เพิ่มรูป',
  image_edit: 'แก้ข้อความรูป',
  image_replace: 'เปลี่ยนรูป',
  image_remove: 'ลบรูป',
  image_order: 'จัดลำดับรูป',
  wiki_off: 'ปิดรูป Wikipedia',
  wiki_on: 'เปิดรูป Wikipedia',
}

export const fmtDateTime = (iso) =>
  iso ? new Date(iso).toLocaleString('th-TH', { dateStyle: 'medium', timeStyle: 'short' }) : '–'

export function fmtValue(v) {
  if (v === true) return 'ใช่'
  if (v === false) return 'ไม่'
  if (v == null || v === '') return '(ว่าง)'
  return String(v)
}

export function AdminShell({ title, subtitle, actions, children }) {
  const tab = ({ isActive }) => `admin-tab ${isActive ? 'is-active' : ''}`
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <header className="admin-hero relative overflow-hidden">
        <MiniSky />
        <div className="relative z-[1] px-5 py-6 text-white sm:px-8 sm:py-8">
          <nav className="flex flex-wrap gap-2" aria-label="เมนูผู้ดูแลระบบ">
            <NavLink to="/admin" end className={tab}>แดชบอร์ด</NavLink>
            <NavLink to="/admin/places" className={tab}>จัดการสถานที่</NavLink>
            <NavLink to="/admin/audit" className={tab}>ประวัติการแก้ไข</NavLink>
          </nav>
          <div className="mt-6 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="hero-in page-banner-title text-3xl font-semibold sm:text-4xl">{title}</h1>
              {subtitle && <p className="hero-in mt-1 text-white/85" style={{ '--d': '.1s' }}>{subtitle}</p>}
            </div>
            {actions}
          </div>
        </div>
      </header>
      <div className="mt-6">{children}</div>
    </div>
  )
}

const TILE_ICONS = {
  users: 'M16 11a4 4 0 10-8 0 4 4 0 008 0zM4 20a8 8 0 0116 0',
  pulse: 'M3 12h4l2-6 4 12 2-6h6',
  trip: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zm10 3a3 3 0 100-6 3 3 0 000 6z',
  pin: 'M12 2a7 7 0 017 7c0 5-7 13-7 13S5 14 5 9a7 7 0 017-7zm0 9.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  chat: 'M4 5h16v11H8l-4 4z',
  brain: 'M9 4a3 3 0 00-3 3 3 3 0 00-2 5 3 3 0 002 5 3 3 0 006 0V4zm6 0a3 3 0 013 3 3 3 0 012 5 3 3 0 01-2 5 3 3 0 01-6 0',
}

export function StatTile({ label, value, sub, icon, tone = 'teal', index = 0 }) {
  return (
    <div className={`stat-tile tone-${tone} card-in`} style={{ '--i': index }}>
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm text-muted">{label}</p>
        {icon && (
          <span className="stat-tile-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d={TILE_ICONS[icon]} /></svg>
          </span>
        )}
      </div>
      <p className="mt-1 text-2xl font-semibold text-ink tabular-nums">
        {typeof value === 'number' ? <CountUp value={value} duration={1100} /> : value ?? '–'}
      </p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
    </div>
  )
}

const shortDate = (iso) => new Date(iso + 'T00:00:00').toLocaleDateString('th-TH', { day: 'numeric', month: 'short' })
const longDate = (iso) => new Date(iso + 'T00:00:00').toLocaleDateString('th-TH', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

/** Single-series daily bar chart (30 days). One hue, no legend (the title names it), hover tooltip per bar,
 *  4px rounded tops anchored to the baseline, 2px gap between bars, and a hidden table for screen readers.
 *  large: the zoomed version: taller, gridlines on round numbers, a date every few days, value labels, average line. */
function DailyChart({ title, data, unit, large = false }) {
  const [hover, setHover] = useState(null)
  const W = large ? 960 : 600, H = large ? 360 : 140, padB = large ? 30 : 20, padT = large ? 22 : 8, padL = large ? 40 : 0
  const n = data.length || 1
  const peak = Math.max(0, ...data.map((d) => d.count))
  const { top: max, step: tick } = large ? niceScale(peak) : { top: Math.max(1, peak), step: 0 }
  const plotW = W - padL
  const step = plotW / n
  const bw = Math.max(2, step - (large ? 6 : 2))
  const y = (v) => H - padB - (v / max) * (H - padB - padT)
  const avg = data.reduce((s, d) => s + d.count, 0) / n
  const h = hover != null ? data[hover] : null
  const every = large ? Math.ceil(n / 10) : 0
  const fs = large ? 'text-[13px]' : 'text-[10px]'
  const ticks = large ? Array.from({ length: Math.round(max / tick) + 1 }, (_, k) => k * tick) : []
  const dateIdx = large ? data.map((_, i) => i).filter((i) => i % every === 0 || i === n - 1) : [0, Math.floor(n / 2), n - 1]
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className={large ? 'h-[min(52vh,420px)] w-full' : 'h-36 w-full'} role="img" aria-label={`${title} รายวัน 30 วันล่าสุด`} onMouseLeave={() => setHover(null)}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={padL} x2={W} y1={y(v)} y2={y(v)} stroke={v === 0 ? '#c9d5db' : '#e5ecef'} strokeDasharray={v === 0 ? undefined : '3 5'} />
            <text x={padL - 8} y={y(v) + 4} textAnchor="end" className={`fill-muted ${fs} tabular-nums`}>{fmtInt(v)}</text>
          </g>
        ))}
        {!large && <line x1="0" x2={W} y1={H - padB} y2={H - padB} stroke="currentColor" className="text-sand" strokeWidth="1" />}
        {!large && <text x="0" y={padT + 4} className="fill-muted text-[10px]">{fmtInt(max)}</text>}
        {data.map((d, i) => {
          const top = y(d.count)
          const hgt = H - padB - top
          const x = padL + i * step + (step - bw) / 2
          const r = Math.min(4, bw / 2, hgt)
          return (
            <g key={d.date} onMouseEnter={() => setHover(i)}>
              <rect x={padL + i * step} y={0} width={step} height={H - padB} fill="transparent" />
              {d.count > 0 && (
                <path
                  className={`col-grow ${hover === i ? 'fill-forest-deep' : 'fill-forest'}`}
                  style={{ '--i': i }}
                  d={`M${x},${H - padB} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${H - padB} Z`}
                />
              )}
              {large && d.count > 0 && (
                <text x={x + bw / 2} y={top - 6} textAnchor="middle" className={`fill-ink ${fs} font-semibold tabular-nums`}>{fmtInt(d.count)}</text>
              )}
            </g>
          )
        })}
        {large && avg > 0 && (
          <g pointerEvents="none">
            <line x1={padL} x2={W} y1={y(avg)} y2={y(avg)} stroke="#e2683f" strokeWidth="1.5" strokeDasharray="6 5" />
            <text x={W - 4} y={y(avg) - 6} textAnchor="end" className={`${fs} font-medium`} fill="#b94e2a">เฉลี่ย {avg.toFixed(1)}/วัน</text>
          </g>
        )}
        {dateIdx.map((i) => data[i] && (
          <text key={i} x={padL + i * step + step / 2} y={H - (large ? 8 : 5)} textAnchor={!large && i === 0 ? 'start' : !large && i === n - 1 ? 'end' : 'middle'} className={`fill-muted ${fs}`}>
            {shortDate(data[i].date)}
          </text>
        ))}
      </svg>
      {h && (
        <div
          className="pointer-events-none absolute -top-2 whitespace-nowrap rounded-lg bg-ink px-2.5 py-1 text-xs text-white shadow"
          style={{ left: `${((padL + (hover + 0.5) * step) / W) * 100}%`, transform: `translateX(${hover > n * 0.7 ? '-100%' : hover < n * 0.3 ? '0' : '-50%'})` }}
        >
          {large ? longDate(h.date) : shortDate(h.date)} · <b>{fmtInt(h.count)}</b>{unit}
        </div>
      )}
    </div>
  )
}

function DailyDetail({ title, data, unit }) {
  const [table, setTable] = useState(false)
  const n = data.length || 1
  const sum = (a) => a.reduce((s, d) => s + d.count, 0)
  const total = sum(data)
  const peak = data.reduce((best, d) => (d.count > (best?.count ?? -1) ? d : best), null)
  const active = data.filter((d) => d.count > 0).length
  const last7 = sum(data.slice(-7)), prev7 = sum(data.slice(-14, -7))
  const change = prev7 > 0 ? (last7 - prev7) / prev7 : null
  const changeText = change == null
    ? (last7 > 0 ? 'สัปดาห์ก่อนไม่มีเลย' : 'ทั้ง 2 สัปดาห์ยังไม่มี')
    : `${change >= 0 ? '▲' : '▼'} ${Math.abs(change * 100).toFixed(0)}% จาก 7 วันก่อน (${fmtInt(prev7)})`
  const hasPeak = peak && peak.count > 0
  const stats = [
    ['รวม 30 วัน', `${fmtInt(total)}${unit}`],
    ['เฉลี่ยต่อวัน', `${(total / n).toFixed(1)}${unit}`],
    ['วันที่สูงสุด', hasPeak ? `${fmtInt(peak.count)}${unit}` : '–', hasPeak ? shortDate(peak.date) : 'ยังไม่มีข้อมูล'],
    ['วันที่มีความเคลื่อนไหว', `${fmtInt(active)} / ${fmtInt(n)} วัน`],
    ['7 วันล่าสุด', `${fmtInt(last7)}${unit}`, changeText, change == null ? '' : change >= 0 ? 'text-forest' : 'text-alert'],
  ]
  return (
    <div>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {stats.map(([label, value, sub, tone]) => (
          <div key={label} className="rounded-xl bg-mist px-3 py-2.5">
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums text-ink">{value}</dd>
            {sub && <dd className={`text-xs ${tone || 'text-muted'}`}>{sub}</dd>}
          </div>
        ))}
      </dl>
      <div className="mt-6"><DailyChart title={title} data={data} unit={unit} large /></div>
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-sand pt-4">
        <button onClick={() => setTable((t) => !t)} className="rounded-full bg-mist px-4 py-1.5 text-sm text-forest transition hover:bg-leaf" aria-expanded={table}>
          {table ? 'ซ่อนตาราง' : 'ดูเป็นตาราง'}
        </button>
        <button
          onClick={() => downloadCsv(`${title}.csv`, ['วันที่', title], data.map((d) => [d.date, d.count]))}
          className="rounded-full bg-mist px-4 py-1.5 text-sm text-forest transition hover:bg-leaf"
        >
          ดาวน์โหลด CSV
        </button>
        <span className="ml-auto text-xs text-muted">ชี้ที่แท่งเพื่อดูวันที่ · กด Esc เพื่อปิด</span>
      </div>
      {table && (
        <div className="mt-3 max-h-64 overflow-auto rounded-xl ring-1 ring-sand">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white text-left text-muted"><tr><th className="px-3 py-1.5 font-normal">วันที่</th><th className="px-3 py-1.5 text-right font-normal">{title}</th></tr></thead>
            <tbody>
              {[...data].reverse().map((d) => (
                <tr key={d.date} className="border-t border-sand"><td className="px-3 py-1">{longDate(d.date)}</td><td className="px-3 py-1 text-right tabular-nums">{fmtInt(d.count)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export function DailyBars({ title, data, unit = '' }) {
  const [open, setOpen] = useState(false)
  const total = data.reduce((s, d) => s + d.count, 0)
  return (
    <>
      <figure className="insight-card chart-zoomable" {...opensChart(() => setOpen(true))}>
        <figcaption className="flex items-baseline justify-between gap-2">
          <span className="font-medium text-ink">{title}</span>
          <span className="flex items-center gap-2 text-sm text-muted">
            รวม 30 วัน {fmtInt(total)}{unit}
            <ExpandButton onClick={() => setOpen(true)} label={`ขยายกราฟ${title}`} />
          </span>
        </figcaption>
        <div className="mt-2"><DailyChart title={title} data={data} unit={unit} /></div>
        <table className="sr-only">
          <caption>{title}</caption>
          <tbody>{data.map((d) => <tr key={d.date}><td>{d.date}</td><td>{d.count}</td></tr>)}</tbody>
        </table>
      </figure>
      <ChartModal open={open} onClose={() => setOpen(false)} eyebrow="รายวัน · 30 วันล่าสุด" title={title}>
        <DailyDetail title={title} data={data} unit={unit} />
      </ChartModal>
    </>
  )
}
