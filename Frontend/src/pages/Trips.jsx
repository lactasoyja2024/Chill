import { publicUrl } from '../lib/publicUrl'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CardSkeletons, EmptyState, ErrorState } from '../components/States'
import { api } from '../lib/api'
import { fmtDuration, fmtThaiDate, relativeTime } from '../lib/format'
import { getOwnerKey } from '../lib/ownerKey'
import { useAuth } from '../store/authStore'
import { PageBanner } from '../components/TravelFx'
import { useNotifications } from '../store/notificationStore'
import { useToast, useTrip } from '../store/tripStore'

export default function Trips() {
  const [state, setState] = useState({ loading: true })
  const push = useToast((s) => s.push)
  const currentId = useTrip((s) => s.tripId)
  const resetDraft = useTrip((s) => s.reset)
  const user = useAuth((s) => s.user)

  const load = () => {
    setState({ loading: true })
    api.listTrips({ owner_key: getOwnerKey() }).then(setState).catch((error) => setState({ error }))
  }
  useEffect(load, [user?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const remove = async (t) => {
    if (!window.confirm(`ลบทริป “${t.name}” ออกจากฐานข้อมูล?`)) return
    try {
      await api.deleteTrip(t.id)
      if (currentId === t.id) resetDraft()
      push('ลบทริปแล้ว')
      useNotifications.getState().load()
      load()
    } catch (e) {
      push(e.message, 'error')
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <PageBanner
        image={publicUrl('place-photos/baan-rabiang-na.jpg')}
        title="ทริปของฉัน"
        subtitle={`ทริปในบัญชีของ ${user?.name || ''}`}
        right={<Link to="/planner" className="btn-ripple inline-block rounded-full bg-white px-5 py-2.5 text-sm font-medium text-forest shadow-lg shadow-black/15 transition hover:-translate-y-0.5">วางแผนทริป</Link>}
      />
      <div>
        {state.loading && <CardSkeletons n={3} />}
        {state.error && <ErrorState error={state.error} onRetry={load} />}
        {state.items?.length === 0 && (
          <EmptyState title="ยังไม่มีทริปที่บันทึกไว้" action={<Link to="/recommend" className="rounded-full bg-forest px-5 py-2.5 text-sm font-medium text-white">หาที่เที่ยวเพื่อเริ่มทริป</Link>}>
            เพิ่มสถานที่ลงทริปจากหน้าค้นหา แล้วกดบันทึกในหน้าวางแผนทริป
          </EmptyState>
        )}
        <ul className="space-y-4">
          {state.items?.map((t, i) => {
            const snap = t.schedule_snapshot || {}
            const wc = snap.warning_counts || {}
            const nDays = snap.days?.length
            return (
              <li key={t.id} style={{ '--i': i }} className="card-in card-lift rounded-3xl card-sky p-5 ring-1 ring-forest/5">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <h2 className="text-xl text-ink">{t.name}</h2>
                    <p className="text-sm text-muted">
                      {fmtThaiDate(t.start_date)}{nDays ? `, ${nDays} วัน` : ''}, ออกเดินทาง {t.start_time}
                    </p>
                    {snap.available && (
                      <p className="mt-1 text-sm">
                        ระยะทาง {snap.totals.distance_km} กม., เดินทาง {fmtDuration(snap.totals.travel_min)}
                        {wc.error > 0 && <span className="ml-2 rounded-full bg-alert-soft px-2 py-0.5 text-xs text-alert">ปัญหา {wc.error}</span>}
                        {wc.warning > 0 && <span className="ml-2 rounded-full bg-sun-soft px-2 py-0.5 text-xs text-[#6b4f0e]">ควรระวัง {wc.warning}</span>}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-muted">แก้ไขล่าสุด {relativeTime(t.updated_at)}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Link to={`/trips/${t.id}`} className="rounded-full btn-primary px-4 py-2 text-sm font-medium text-white">ดูแผนรายวัน</Link>
                    <Link to={`/planner/${t.id}`} className="btn-ripple rounded-full px-4 py-2 text-sm font-medium text-forest ring-1 ring-forest/25 transition hover:-translate-y-0.5 hover:bg-mist hover:shadow-md">แก้ไข</Link>
                    <button onClick={() => remove(t)} className="btn-ripple rounded-full px-4 py-2 text-sm font-medium text-alert transition hover:bg-alert-soft">ลบ</button>
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      </div>
    </div>
  )
}
