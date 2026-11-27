import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { FEW_REVIEWS, Rating, SentimentPill } from '../components/Bits'
import MapView from '../components/MapView'
import PlaceArt from '../components/PlaceArt'
import PlaceGallery from '../components/PlaceGallery'
import { CountUp, Reveal } from '../components/Motion'
import { AddTripButton } from '../components/PlaceCard'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { useParallax } from '../components/TravelFx'
import { api } from '../lib/api'
import { fmtInt, fmtPct, fmtRating } from '../lib/format'
import { useAuth } from '../store/authStore'
import { useToast } from '../store/tripStore'

/** Positive / neutral / negative split; data from before the 3-class model has no neutral share. */
const splitOf = (o) => {
  const pos = o.positive_share ?? 0
  const neg = o.negative_share ?? Math.max(0, 1 - pos)
  return { pos, neu: o.neutral_share ?? Math.max(0, 1 - pos - neg), neg }
}

const SENTIMENT_LABEL = {
  positive: ['เชิงบวก', 'bg-leaf text-forest'],
  neutral: ['กลางๆ', 'bg-sun-soft text-[#7a5a10]'],
  negative: ['เชิงลบ', 'bg-alert-soft text-alert'],
}

function AspectBars({ aspects }) {
  if (!aspects?.length) return <p className="text-sm text-muted">รีวิวยังพูดถึงประเด็นเฉพาะไม่มากพอ</p>
  return (
    <>
      <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-hidden="true">
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-moss" />ชม</li>
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[#cfd8dc]" />กลางๆ</li>
        <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-coral" />ติ</li>
      </ul>
      <ul className="space-y-3">
        {aspects.map((a) => {
          const { pos, neu, neg } = splitOf(a)
          return (
            <li key={a.key}>
              <div className="flex flex-wrap justify-between gap-x-2 text-sm">
                <span className="font-medium">{a.label}</span>
                <span className="text-muted">
                  ชม {fmtPct(pos)} · กลางๆ {fmtPct(neu)} · ติ {fmtPct(neg)} จาก {a.mentions} รีวิว
                </span>
              </div>
              <div className="mt-1 flex h-2.5 gap-[2px] overflow-hidden rounded-full" aria-hidden="true">
                {pos > 0 && <div className="bar-grow bg-moss" style={{ width: `${pos * 100}%` }} />}
                {neu > 0 && <div className="bar-grow bg-[#cfd8dc]" style={{ width: `${neu * 100}%` }} />}
                {neg > 0 && <div className="bar-grow bg-coral" style={{ width: `${neg * 100}%` }} />}
              </div>
            </li>
          )
        })}
      </ul>
    </>
  )
}

function RatingDist({ dist }) {
  const total = Object.values(dist || {}).reduce((a, b) => a + b, 0)
  if (!total) return null
  return (
    <ul className="space-y-1.5">
      {[5, 4, 3, 2, 1].map((s) => {
        const n = dist[String(s)] || 0
        return (
          <li key={s} className="flex items-center gap-2 text-sm">
            <span className="w-8 text-muted">{s} ดาว</span>
            <span className="h-2 flex-1 overflow-hidden rounded-full bg-sand" aria-hidden="true">
              <span className="bar-grow block h-full bg-sun" style={{ width: `${(n / total) * 100}%` }} />
            </span>
            <span className="w-10 text-right text-muted">{fmtInt(n)}</span>
          </li>
        )
      })}
    </ul>
  )
}

function ReviewItem({ r }) {
  const s = r.sentiment
  return (
    <li className="fade-up rounded-2xl card-sky p-4 ring-1 ring-forest/5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {r.rating != null && <span className="font-semibold">{fmtRating(r.rating)} ดาว</span>}
        {s && SENTIMENT_LABEL[s.label] && (
          <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${SENTIMENT_LABEL[s.label][1]}`} title={s.neu_prob != null ? `บวก ${Math.round(s.pos_prob * 100)}% · กลางๆ ${Math.round(s.neu_prob * 100)}% · ลบ ${Math.round(s.neg_prob * 100)}%` : undefined}>
            ML: {SENTIMENT_LABEL[s.label][0]} ({Math.round(s.pos_prob * 100)}% บวก)
          </span>
        )}
        {r.review_time && <span className="text-muted">{new Date(r.review_time).toLocaleDateString('th-TH', { year: 'numeric', month: 'short' })}</span>}
      </div>
      <p className="mt-2 whitespace-pre-line text-[15px] leading-relaxed">{r.text}</p>
    </li>
  )
}

function Reviews({ placeId }) {
  const [filter, setFilter] = useState('all')
  const [data, setData] = useState({ loading: true })
  const [offset, setOffset] = useState(0)
  useEffect(() => {
    setData((d) => ({ ...d, loading: true }))
    api
      .placeReviews(placeId, { sentiment: filter, limit: 8, offset })
      .then((d) => setData((prev) => ({ ...d, items: offset ? [...(prev.items || []), ...d.items] : d.items })))
      .catch((error) => setData({ error }))
  }, [placeId, filter, offset])
  return (
    <div>
      <div className="mb-4 flex gap-1" role="tablist">
        {[
          ['all', 'ทั้งหมด'],
          ['positive', 'เชิงบวก'],
          ['neutral', 'กลางๆ'],
          ['negative', 'เชิงลบ'],
        ].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={filter === k} onClick={() => { setFilter(k); setOffset(0) }} className={`rounded-full px-4 py-1.5 text-sm font-medium transition ${filter === k ? 'chip-on bg-forest text-white' : 'text-forest hover:bg-mist'}`}>
            {l}
          </button>
        ))}
      </div>
      {data.error && <ErrorState error={data.error} />}
      {data.items?.length === 0 && !data.loading && <p className="text-muted">ไม่มีรีวิวในกลุ่มนี้</p>}
      <ul className="space-y-3">{data.items?.map((r) => <ReviewItem key={r.record_id} r={r} />)}</ul>
      {data.loading && <div className="mt-3"><Spinner /></div>}
      {data.total > (data.items?.length || 0) && !data.loading && (
        <button onClick={() => setOffset(data.items.length)} className="btn-ripple mt-4 rounded-full px-4 py-2 text-sm font-medium text-forest ring-1 ring-forest/25 transition hover:-translate-y-0.5 hover:bg-white hover:shadow-md">
          ดูรีวิวเพิ่ม ({fmtInt(data.total - data.items.length)})
        </button>
      )}
    </div>
  )
}

export default function PlaceDetail() {
  const { id } = useParams()
  const [state, setState] = useState({ loading: true })
  const [similar, setSimilar] = useState([])
  const [hotels, setHotels] = useState(null)
  const push = useToast((s) => s.push)
  const loggedIn = useAuth((s) => !!s.token)
  const heroRef = useParallax(state.p?.place_id)

  const load = () => {
    setState({ loading: true })
    api.place(id).then((p) => {
      setState({ p })
      if (!p.is_accommodation)
        api.hotelsNear({ lat: p.lat, lng: p.lng, radius_km: 15, limit: 6 }).then(setHotels).catch(() => setHotels({ items: [] }))
    }).catch((error) => setState({ error }))
    api.similar(id).then((d) => setSimilar(d.items)).catch(() => setSimilar([]))
  }
  useEffect(load, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  // remember what the user looks at (logged-in users only) for "because you viewed" recommendations
  useEffect(() => {
    if (loggedIn) api.logActivity(id, 'view').catch(() => {})
  }, [id, loggedIn])

  if (state.loading) return <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6"><Spinner label="กำลังโหลดข้อมูลสถานที่…" /></div>
  if (state.error)
    return (
      <div className="mx-auto max-w-3xl px-4 py-16">
        {state.error.status === 404 ? <EmptyState title="ไม่พบสถานที่นี้" action={<Link to="/recommend" className="text-forest underline">กลับไปค้นหา</Link>} /> : <ErrorState error={state.error} onRetry={load} />}
      </div>
    )
  const p = state.p
  const a = p.analysis
  const share = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href)
      push('คัดลอกลิงก์สถานที่แล้ว')
    } catch {
      push('คัดลอกลิงก์ไม่สำเร็จ', 'error')
    }
  }

  return (
    <div>
      <div ref={heroRef} className="place-hero relative overflow-hidden">
        <div className="hero-photo">
          <PlaceArt place={p} className="h-60 sm:h-[22rem]" showLabel={false} live showCredit w={1400} h={360} />
        </div>
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-[#0f2731]/35 to-transparent" aria-hidden="true" />
        <div className="hero-waves pointer-events-none absolute inset-x-0 bottom-0 h-8 sm:h-12" aria-hidden="true">
          <svg viewBox="0 0 2880 80" preserveAspectRatio="none" className="hero-wave hero-wave-back">
            <path d="M0 40c120 25 240 38 360 30S600 30 720 28s240 22 360 26 240-10 360-14c120 25 240 38 360 30s240-40 360-42 240 22 360 26 240-10 360-14v50H0z" className="fill-cream" opacity=".4" />
          </svg>
          <svg viewBox="0 0 2880 80" preserveAspectRatio="none" className="hero-wave hero-wave-front">
            <path d="M0 52c160 18 300 22 440 12s260-30 400-28 280 26 400 24 160-12 200-8c160 18 300 22 440 12s260-30 400-28 280 26 400 24 160-12 200-8v38H0z" className="fill-cream" />
          </svg>
        </div>
      </div>
      <div className="relative z-[2] mx-auto -mt-20 max-w-7xl px-4 sm:px-6">
        <div className="place-card fade-up relative rounded-3xl card-sky p-6 ring-1 ring-forest/5 sm:p-8">
          <span className="place-card-pin pin-bob" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="30" height="30"><path fill="#e2683f" stroke="#fff" strokeWidth="1.5" d="M12 2a7 7 0 017 7c0 5-7 13-7 13S5 14 5 9a7 7 0 017-7z" /><circle cx="12" cy="9" r="2.6" fill="#fff" /></svg>
          </span>
          <p className="hero-in text-sm font-medium text-[#b94f28]" style={{ '--d': '.1s' }}>{p.primary_type || 'สถานที่'}</p>
          <h1 className="hero-in page-banner-title place-title mt-1 text-3xl text-ink sm:text-4xl" style={{ '--d': '.18s' }}>{p.name}</h1>
          <p className="hero-in mt-1 text-muted" style={{ '--d': '.26s' }}>{p.address}</p>
          <div className="hero-in mt-3 flex flex-wrap items-center gap-3" style={{ '--d': '.34s' }}>
            <Rating rating={p.rating} count={p.rating_count} />
            <SentimentPill ml={p.ml} />
            {p.ml.top_interest_label && <span className="rounded-full bg-mist px-2.5 py-0.5 text-xs font-medium text-forest">เด่นด้าน{p.ml.top_interest_label}</span>}
          </div>
          <div className="hero-in mt-5 flex flex-wrap gap-2" style={{ '--d': '.42s' }}>
            {loggedIn && <AddTripButton place={p} className="px-5 py-2.5" />}
            {p.google_maps_url && (
              <a href={p.google_maps_url} target="_blank" rel="noreferrer" className="btn-ripple rounded-full px-5 py-2.5 text-sm font-medium text-forest ring-1 ring-forest/25 transition hover:-translate-y-0.5 hover:bg-mist hover:shadow-md">
                เปิดใน Google Maps
              </a>
            )}
            <button onClick={share} className="btn-ripple inline-flex items-center gap-1.5 rounded-full px-5 py-2.5 text-sm font-medium text-forest ring-1 ring-forest/25 transition hover:-translate-y-0.5 hover:bg-mist hover:shadow-md">
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10 14a4 4 0 005.700 0l3-3a4 4 0 00-5.700-5.700l-1 1M14 10a4 4 0 00-5.700 0l-3 3a4 4 0 005.700 5.700l1-1" /></svg>
              คัดลอกลิงก์
            </button>
          </div>
          {p.has_hours_on_google && (
            <p className="mt-4 text-sm text-muted">ชุดข้อมูลไม่มีเวลาเปิด–ปิด แต่ Google Maps มีข้อมูลนี้ — ตรวจสอบก่อนเดินทาง แล้วใส่เวลาเปิด–ปิดใน Trip Planner เพื่อให้ระบบเตือน</p>
          )}
          {p.booking?.price_usd_min != null && (
            <p className="mt-3 inline-block rounded-xl bg-sun-soft px-3 py-2 text-sm">
              ราคาเริ่มต้นจากชุดข้อมูล Booking.com: <b>${p.booking.price_usd_min}</b> ต่อคืน
              {p.booking.rating_10 && <> (คะแนน Booking {p.booking.rating_10}/10)</>}
            </p>
          )}
        </div>
      </div>

      <div className="mx-auto mt-8 grid max-w-7xl gap-8 px-4 sm:px-6 lg:grid-cols-[1fr_380px]">
        <div className="space-y-8">
          <PlaceGallery placeId={p.place_id} />
          <section className="rounded-3xl card-sky p-6 ring-1 ring-forest/5 sm:p-8">
            <h2 className="text-2xl text-ink">รีวิวพูดถึงอะไรบ้าง</h2>
            {!a.available ? (
              <p className="mt-3 text-muted">สถานที่นี้ยังไม่มีข้อความรีวิวในชุดข้อมูล จึงยังวิเคราะห์ไม่ได้</p>
            ) : (
              <>
                <div className="mt-5 grid gap-6 sm:grid-cols-[200px_1fr]">
                  <div className="rounded-2xl bg-mist p-5 text-center">
                    {a.n_analyzed < FEW_REVIEWS ? (
                      <>
                        <p className="font-display text-5xl text-forest">{Math.round(a.positive_share * a.n_analyzed)}<span className="text-2xl text-muted">/{a.n_analyzed}</span></p>
                        <p className="mt-1 text-sm text-muted">รีวิวที่ ML อ่านแล้วเป็นเชิงบวก (รีวิวยังน้อย จึงไม่แสดงเป็น %)</p>
                      </>
                    ) : (
                      <>
                        <CountUp value={a.positive_share} format={fmtPct} duration={1200} className="block font-display text-5xl text-forest" />
                        <p className="mt-1 text-sm text-muted">รีวิวเชิงบวก จาก {fmtInt(a.n_analyzed)} ข้อความที่ ML วิเคราะห์</p>
                        {a.neutral_share != null && (
                          <p className="mt-2 text-xs text-muted">กลางๆ {fmtPct(a.neutral_share)} · เชิงลบ {fmtPct(a.negative_share)}</p>
                        )}
                      </>
                    )}
                  </div>
                  <div>
                    {a.best_aspect_label && <p className="mb-2 text-[15px]">จุดที่คนชมมากที่สุด: <b className="text-forest">{a.best_aspect_label}</b></p>}
                    {a.concerns.length > 0 && <p className="mb-3 text-[15px]">เรื่องที่ควรรู้ก่อนไป: <b className="text-alert">{a.concerns.map((c) => c.label).join(', ')}</b></p>}
                    <Reveal><RatingDist dist={a.rating_distribution} /></Reveal>
                  </div>
                </div>
                <h3 className="mt-8 text-lg text-ink">ประเด็นสำคัญจากรีวิว</h3>
                <Reveal className="mt-3"><AspectBars aspects={a.aspects} /></Reveal>

                {(a.highlights.positive.length > 0 || a.highlights.negative.length > 0) && (
                  <>
                    <h3 className="mt-8 text-lg text-ink">รีวิวตัวแทน</h3>
                    <ul className="mt-3 space-y-3">
                      {[...a.highlights.positive, ...a.highlights.negative].map((r) => <ReviewItem key={r.record_id} r={r} />)}
                    </ul>
                  </>
                )}
              </>
            )}
          </section>

          <section>
            <h2 className="mb-4 text-2xl text-ink">รีวิวทั้งหมด</h2>
            <Reviews placeId={p.place_id} />
          </section>
        </div>

        <aside className="space-y-8">
          <MapView className="h-64" markers={[{ lat: p.lat, lng: p.lng, label: '●', title: p.name }]} dots={(hotels?.items || []).map((h) => ({ lat: h.lat, lng: h.lng, title: h.name, color: '#8a5a9e' }))} />

          {hotels && !p.is_accommodation && (
            <section>
              <h2 className="text-xl text-ink">ที่พักในรัศมี 15 กม.</h2>
              {hotels.items.length === 0 ? (
                <p className="mt-2 text-sm text-muted">ไม่พบที่พักในชุดข้อมูลใกล้ที่นี่</p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {hotels.items.map((h) => (
                    <li key={h.place_id} className="rounded-xl card-sky p-3 ring-1 ring-forest/5 transition hover:translate-x-1 hover:ring-forest/30">
                      <Link to={`/place/${encodeURIComponent(h.place_id)}`} className="font-medium hover:underline">{h.name}</Link>
                      <div className="mt-0.5 flex flex-wrap gap-x-3 text-sm text-muted">
                        <span>{h.distance_km} กม.</span>
                        {h.rating != null && <span>{fmtRating(h.rating)} ดาว ({fmtInt(h.rating_count)})</span>}
                        <span>{h.price ? `เริ่ม $${h.price.usd_min}/คืน` : 'ไม่มีข้อมูลราคา'}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {similar.length > 0 && (
            <section>
              <h2 className="text-xl text-ink">ที่เที่ยวที่คล้ายกัน</h2>
              <p className="text-sm text-muted">จากความคล้ายของเนื้อหารีวิวและประเภท</p>
              <ul className="mt-3 space-y-2">
                {similar.map((s) => (
                  <li key={s.place_id}>
                    <Link to={`/place/${encodeURIComponent(s.place_id)}`} className="group flex items-center gap-3 rounded-xl card-sky p-2 ring-1 ring-forest/5 transition hover:translate-x-1 hover:ring-forest/30">
                      <PlaceArt place={s} className="h-12 w-16 shrink-0 rounded-lg" showLabel={false} />
                      <span className="min-w-0">
                        <span className="block truncate font-medium">{s.name}</span>
                        <span className="block text-xs text-muted">{s.province}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>
    </div>
  )
}
