import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useInterests } from '../../components/Bits'
import { CardSkeletons, ErrorState, Spinner } from '../../components/States'
import { api } from '../../lib/api'
import { fmtInt, fmtPct } from '../../lib/format'
import { ACTION_LABELS, AdminShell, DailyBars, fmtDateTime, StatTile } from './adminUi'
import {
  AspectBars, Completeness, ConfusionMatrix, Funnel, HBars, InsightCard, ModelComparison, ProvinceMap, SentimentDonut, YearColumns,
} from './InsightCharts'

const SOURCE_LABELS = { google: 'Google Maps', booking: 'Booking.com' }

function GroupTitle({ icon, children, sub }) {
  return (
    <div className="group-title">
      <span className="group-title-icon" aria-hidden="true">{icon}</span>
      <div>
        <h2 className="text-xl font-semibold text-ink">{children}</h2>
        {sub && <p className="text-sm text-muted">{sub}</p>}
      </div>
    </div>
  )
}

function Insights({ data }) {
  const interests = useInterests()
  const labelOf = Object.fromEntries(interests.map((i) => [i.key, i.label]))
  const { places, reviews, ml, funnel } = data
  const analysed = reviews.sentiment.positive + reviews.sentiment.negative

  return (
    <>
      <GroupTitle icon="🗺️" sub={`${fmtInt(places.total)} แห่ง ใน ${fmtInt(places.by_province.length)} จังหวัด`}>ข้อมูลสถานที่ทั่วไทย</GroupTitle>
      <InsightCard eyebrow="แผนที่" title="สถานที่กระจายอยู่ที่ไหนบ้าง" note="วงกลมยิ่งใหญ่ ยิ่งมีสถานที่ในจังหวัดนั้นมาก ชี้ที่วงกลมเพื่อดูจำนวนและคะแนนเฉลี่ย">
        <ProvinceMap provinces={places.by_province} />
      </InsightCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <InsightCard eyebrow="จัดหมวดด้วย ML" title="สถานที่แยกตามความสนใจ" note={`อีก ${fmtInt(places.uncategorized)} แห่งเนื้อหาไม่พอให้จัดหมวด จึงไม่อยู่ในกราฟ`}>
          <HBars rows={places.interests.map((i) => ({ label: labelOf[i.key] || i.key, value: i.count }))} />
        </InsightCard>
        <InsightCard eyebrow="ความครบถ้วน" title="ข้อมูลที่สถานที่มีครบแค่ไหน" note="สัดส่วนจากสถานที่ที่แสดงบนเว็บทั้งหมด">
          <Completeness rows={places.completeness} total={places.total} />
        </InsightCard>
      </div>

      <GroupTitle icon="💬" sub={`${fmtInt(reviews.total)} รีวิว · ภาษาไทย ${fmtInt(reviews.thai)} รีวิว`}>เสียงจากรีวิว</GroupTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_1.15fr]">
        <InsightCard eyebrow="Sentiment" title="รีวิวรู้สึกอย่างไร" note={`ML วิเคราะห์ ${fmtInt(analysed)} รีวิวที่มีข้อความ`}>
          <SentimentDonut sentiment={reviews.sentiment} />
          <div className="mt-5 border-t border-sand pt-4">
            <p className="mb-2 text-sm font-medium text-ink">แหล่งที่มาของรีวิว</p>
            <HBars rows={reviews.sources.map((s) => ({ label: SOURCE_LABELS[s.key] || s.key, value: s.count }))} />
          </div>
        </InsightCard>
        <InsightCard eyebrow="หัวข้อในรีวิว" title="เรื่องที่คนติมากที่สุด → ชมมากที่สุด" note="รวมทุกสถานที่ เรียงจากสัดส่วนคำติมากไปน้อย ชี้ที่แถวเพื่อดูจำนวนรีวิว">
          <AspectBars aspects={reviews.aspects} />
        </InsightCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <InsightCard eyebrow="ช่วงเวลา" title="จำนวนรีวิวต่อปี" note="นับเฉพาะรีวิวจาก Google เพราะรีวิวจาก Booking.com ไม่มีวันที่">
          <YearColumns data={reviews.by_year} />
        </InsightCard>
        <InsightCard eyebrow="คะแนนดาว" title="รีวิวให้กี่ดาว" note="ครึ่งดาวปัดลง เช่น 4.5 นับเป็น 4">
          <HBars rows={[...reviews.stars].reverse().map((s) => ({ label: '★'.repeat(s.stars), value: s.count }))} />
        </InsightCard>
      </div>

      {(ml.confusion || ml.comparison.rows.length > 0) && (
        <>
          <GroupTitle icon="🤖" sub="ผลทดสอบบนรีวิวชุดทดสอบที่โมเดลไม่เคยเห็น">โมเดล Machine Learning</GroupTitle>
          <div className="grid gap-6 lg:grid-cols-2">
            {ml.comparison.rows.length > 0 && (
              <InsightCard
                eyebrow={ml.comparison.current ? 'เทียบโมเดล' : 'การทดลองรุ่นก่อน (2 คลาส บวก/ลบ)'}
                title="F1 (macro) ของแต่ละโมเดล"
                note={ml.comparison.current
                  ? 'B1, B2 คือ baseline ที่ทายแบบไม่ต้องอ่านข้อความ ยิ่งสูงยิ่งดี'
                  : 'ผลจาก scripts/compare_models.py ที่เทียบโมเดล 2 คลาส ไม่รวมรีวิว 3 ดาว ตอนนี้เว็บใช้โมเดล 3 คลาสแล้ว จึงเทียบตัวเลขตรงๆ กับ Confusion matrix ไม่ได้'}
              >
                <ModelComparison rows={ml.comparison.rows} current={ml.comparison.current} />
              </InsightCard>
            )}
            {ml.confusion && (
              <InsightCard eyebrow="Confusion matrix" title="โมเดลทายถูก–ผิดตรงไหน" note={ml.model || undefined}>
                <ConfusionMatrix confusion={ml.confusion} />
              </InsightCard>
            )}
          </div>
        </>
      )}

      <InsightCard eyebrow="การใช้งาน" title="จากการเปิดดูสู่การวางทริป" note="นับตั้งแต่เปิดระบบ (เฉพาะสมาชิกที่ล็อกอิน)">
        <Funnel funnel={funnel} />
      </InsightCard>
    </>
  )
}

export default function AdminDashboard() {
  const [state, setState] = useState({ loading: true })
  const [insights, setInsights] = useState({ loading: true })
  const load = (refresh = false) => {
    setState({ loading: true })
    setInsights({ loading: true })
    api.admin.stats().then((data) => setState({ data })).catch((error) => setState({ error }))
    api.admin.insights(refresh).then((data) => setInsights({ data })).catch((error) => setInsights({ error }))
  }
  useEffect(() => load(), [])

  const s = state.data
  return (
    <AdminShell
      title="แดชบอร์ด"
      subtitle="ภาพรวมผู้ใช้ ทริป ข้อมูลสถานที่ รีวิว และโมเดล ML"
      actions={
        <button onClick={() => load(true)} className="btn-ripple inline-flex items-center gap-1.5 rounded-full bg-white px-4 py-2 text-sm font-medium text-forest shadow-lg shadow-black/10 transition hover:-translate-y-0.5">
          <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M20 11a8 8 0 10-2.3 5.7M20 4v7h-7" /></svg>
          รีเฟรช
        </button>
      }
    >
      {state.loading && <Spinner />}
      {state.error && <ErrorState error={state.error} onRetry={() => load()} />}
      {s && (
        <div className="space-y-8">
          <section aria-label="ตัวเลขหลัก" className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatTile index={0} icon="users" label="ผู้ใช้ทั้งหมด" value={s.users.total} sub={`ใหม่ 7 วัน ${fmtInt(s.users.new_7d)} · แอดมิน ${fmtInt(s.users.admins)}`} />
            <StatTile index={1} icon="pulse" tone="coral" label="ผู้ใช้ที่ใช้งาน 7 วัน" value={s.users.active_7d} sub="เปิดดูหรือเพิ่มสถานที่ลงทริป" />
            <StatTile index={2} icon="trip" tone="sun" label="ทริปทั้งหมด" value={s.trips.total} sub={`สร้างใหม่ 7 วัน ${fmtInt(s.trips.new_7d)}`} />
            <StatTile index={3} icon="eye" tone="sky" label="การเปิดดูสถานที่ 7 วัน" value={s.activity.views_7d} sub={`เพิ่มลงทริป ${fmtInt(s.activity.trip_adds_7d)} ครั้ง`} />
          </section>

          <section aria-label="ข้อมูลและโมเดล" className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatTile index={4} icon="pin" label="สถานที่ทั้งหมด" value={s.places.total} sub={`ที่พัก ${fmtInt(s.places.accommodation)} · ไม่มีคะแนน ${fmtInt(s.places.without_rating)}`} />
            <StatTile index={5} icon="shield" tone="coral" label="ซ่อน / แก้ไขโดยแอดมิน" value={`${fmtInt(s.places.hidden)} / ${fmtInt(s.places.edited)}`} sub={<Link to="/admin/places?status=hidden" className="text-forest hover:underline">ดูรายการที่ซ่อน</Link>} />
            <StatTile index={6} icon="chat" tone="sun" label="รีวิวที่ ML วิเคราะห์" value={s.reviews.analyzed} sub={`จาก ${fmtInt(s.reviews.total)} · เชิงลบ ${fmtInt(s.reviews.negative)}`} />
            <StatTile
              index={7}
              icon="brain"
              tone="sky"
              label="โมเดล Sentiment"
              value={s.ml.ready ? `F1 ${s.ml.f1_macro?.toFixed(3) ?? '–'}` : 'ไม่พร้อม'}
              sub={s.ml.ready ? `Accuracy ${fmtPct(s.ml.accuracy) ?? '–'}${s.ml.trained_at ? ` · train ${fmtDateTime(s.ml.trained_at)}` : ''}` : s.ml.error}
            />
          </section>

          <section aria-label="กราฟรายวัน" className="grid gap-4 lg:grid-cols-3">
            <DailyBars title="ผู้ใช้สมัครใหม่" data={s.users.signups_daily} unit=" คน" />
            <DailyBars title="ทริปที่สร้าง" data={s.trips.created_daily} unit=" ทริป" />
            <DailyBars title="การเปิดดูสถานที่" data={s.activity.views_daily} unit=" ครั้ง" />
          </section>

          {insights.loading && <CardSkeletons n={3} />}
          {insights.error && <ErrorState error={insights.error} onRetry={() => load()} />}
          {insights.data && <Insights data={insights.data} />}

          <GroupTitle icon="📋" sub="สิ่งที่ผู้ใช้สนใจ และการแก้ไขล่าสุดของแอดมิน">กิจกรรมล่าสุด</GroupTitle>
          <div className="grid gap-6 lg:grid-cols-2">
            <InsightCard title="สถานที่ยอดนิยม 30 วัน" expand={false}>
              {s.activity.top_places_30d.length === 0 ? (
                <p className="text-sm text-muted">ยังไม่มีการเปิดดูสถานที่</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-muted">
                    <tr><th className="py-1 font-normal">สถานที่</th><th className="py-1 text-right font-normal">เปิดดู</th><th className="py-1 text-right font-normal">ลงทริป</th></tr>
                  </thead>
                  <tbody>
                    {s.activity.top_places_30d.map((p) => (
                      <tr key={p.place_id} className="border-t border-sand transition hover:bg-mist/60">
                        <td className="py-1.5 pr-2">
                          <Link to={`/admin/places/${encodeURIComponent(p.place_id)}`} className="text-forest hover:underline">{p.name || p.place_id}</Link>
                          <span className="ml-1 text-muted">{p.province}</span>
                          {p.hidden && <span className="ml-1.5 rounded bg-alert-soft px-1.5 text-xs text-alert">ซ่อนอยู่</span>}
                        </td>
                        <td className="py-1.5 text-right tabular-nums">{fmtInt(p.views)}</td>
                        <td className="py-1.5 text-right tabular-nums">{fmtInt(p.trip_adds)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </InsightCard>

            <InsightCard title="จังหวัดที่อยู่ในทริปมากที่สุด" expand={false}>
              {s.trips.top_provinces.length === 0 ? (
                <p className="text-sm text-muted">ยังไม่มีทริป</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-muted">
                    <tr><th className="py-1 font-normal">จังหวัด</th><th className="py-1 text-right font-normal">ทริป</th><th className="py-1 text-right font-normal">สถานที่ในทริป</th></tr>
                  </thead>
                  <tbody>
                    {s.trips.top_provinces.map((p) => (
                      <tr key={p.province} className="border-t border-sand transition hover:bg-mist/60">
                        <td className="py-1.5">{p.province}</td>
                        <td className="py-1.5 text-right tabular-nums">{fmtInt(p.trips)}</td>
                        <td className="py-1.5 text-right tabular-nums">{fmtInt(p.places)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </InsightCard>
          </div>

          <InsightCard title="แก้ไขล่าสุด" expand={false} right={<Link to="/admin/audit" className="link-arrow text-sm text-forest">ดูทั้งหมด →</Link>}>
            {s.recent_edits.length === 0 ? (
              <p className="text-sm text-muted">ยังไม่มีการแก้ไขข้อมูลสถานที่</p>
            ) : (
              <ul className="audit-timeline text-sm">
                {s.recent_edits.map((a, i) => (
                  <li key={i} className="flex flex-wrap items-baseline gap-x-2 py-2">
                    <span className="rounded bg-mist px-1.5 text-xs text-forest">{ACTION_LABELS[a.action] || a.action}</span>
                    <Link to={`/admin/places/${encodeURIComponent(a.place_id)}`} className="text-forest hover:underline">{a.place_name}</Link>
                    <span className="text-muted">โดย {a.admin_name} · {fmtDateTime(a.ts)}</span>
                  </li>
                ))}
              </ul>
            )}
          </InsightCard>
        </div>
      )}
    </AdminShell>
  )
}
