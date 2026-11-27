import { publicUrl } from '../lib/publicUrl'
import { useEffect, useRef, useState } from 'react'
import { prefersReducedMotion } from '../lib/fx'

/* Decorative travel touches: hero sky scene, rotating words, marquee and 3D tilt.
   Everything here is aria-hidden or purely visual and steps aside for reduced-motion users. */

/** Pointer + scroll parallax: writes --mx / --my (-1..1) and --sy (px scrolled) on the element. */
export function useParallax(dep) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el || prefersReducedMotion()) return
    let raf = 0
    let mx = 0
    let my = 0
    const paint = () => {
      raf = 0
      el.style.setProperty('--mx', mx.toFixed(3))
      el.style.setProperty('--my', my.toFixed(3))
      el.style.setProperty('--sy', String(Math.min(window.scrollY, 800)))
    }
    const queue = () => {
      if (!raf) raf = requestAnimationFrame(paint)
    }
    const onMove = (e) => {
      const r = el.getBoundingClientRect()
      mx = ((e.clientX - r.left) / r.width) * 2 - 1
      my = ((e.clientY - r.top) / r.height) * 2 - 1
      queue()
    }
    const onLeave = () => {
      mx = 0
      my = 0
      queue()
    }
    el.addEventListener('pointermove', onMove)
    el.addEventListener('pointerleave', onLeave)
    window.addEventListener('scroll', queue, { passive: true })
    return () => {
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
      window.removeEventListener('scroll', queue)
      cancelAnimationFrame(raf)
    }
  }, [dep])
  return ref
}

/** Cards that lean toward the pointer, with a soft glare that follows it. */
export function useTilt(max = 8) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el || prefersReducedMotion() || !window.matchMedia('(hover: hover)').matches) return
    const onMove = (e) => {
      const r = el.getBoundingClientRect()
      const x = (e.clientX - r.left) / r.width
      const y = (e.clientY - r.top) / r.height
      el.style.setProperty('--rx', `${((0.5 - y) * max).toFixed(2)}deg`)
      el.style.setProperty('--ry', `${((x - 0.5) * max).toFixed(2)}deg`)
      el.style.setProperty('--gx', `${(x * 100).toFixed(1)}%`)
      el.style.setProperty('--gy', `${(y * 100).toFixed(1)}%`)
    }
    const onLeave = () => {
      el.style.setProperty('--rx', '0deg')
      el.style.setProperty('--ry', '0deg')
    }
    el.addEventListener('pointermove', onMove)
    el.addEventListener('pointerleave', onLeave)
    return () => {
      el.removeEventListener('pointermove', onMove)
      el.removeEventListener('pointerleave', onLeave)
    }
  }, [max])
  return ref
}

/** One word at a time, sliding up into place. Screen readers get the whole list once. */
export function RotatingWord({ words, ms = 2600, className = '' }) {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (prefersReducedMotion()) return
    const t = setInterval(() => setI((x) => (x + 1) % words.length), ms)
    return () => clearInterval(t)
  }, [words, ms])
  return (
    <span className={`rotating-word ${className}`}>
      <span className="sr-only">{words.join(', ')}</span>
      <span key={i} className="rotating-word-in" aria-hidden="true">{words[i]}</span>
    </span>
  )
}

const Cloud = ({ className, style }) => (
  <svg viewBox="0 0 120 50" className={className} style={style} aria-hidden="true">
    <path d="M22 46h80a16 16 0 000-32 22 22 0 00-41-7A17 17 0 0034 22a12 12 0 00-12 24z" fill="#fff" />
  </svg>
)

const Bird = ({ style }) => (
  <span className="hero-bird" style={style} aria-hidden="true">
    <svg viewBox="0 0 24 10" width="22" height="9">
      <path d="M1 8c4-5 7-6 11-1 4-5 7-4 11 1" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  </span>
)

/** Smaller sky for page banners and side panels: sun, two clouds and the plane. */
export function MiniSky() {
  return (
    <div className="hero-sky mini-sky pointer-events-none absolute inset-0" aria-hidden="true">
      <span className="hero-sun" />
      <Cloud className="hero-cloud" style={{ top: '10%', left: '20%', width: 110, '--dur': '40s', '--delay': '-8s', opacity: 0.7 }} />
      <Cloud className="hero-cloud" style={{ top: '42%', left: '70%', width: 80, '--dur': '52s', '--delay': '-30s', opacity: 0.45 }} />
      <div className="hero-plane-track">
        <div className="hero-plane">
          <span className="hero-contrail" />
          <svg viewBox="0 0 64 64" width="26" height="26">
            <path d="M60 30.5c0-2-1.6-3.5-3.5-3.5H40.6L26 6h-6l7 21H14l-5-6H4l3.3 11L4 43h5l5-6h13l-7 21h6l14.6-21h15.9c1.9 0 3.5-1.6 3.5-3.5z" fill="#fff" transform="rotate(-8 32 32)" />
          </svg>
        </div>
      </div>
    </div>
  )
}

/** Photo banner that opens a page: title, subtitle and an optional action on the right. */
export function PageBanner({ title, subtitle, image = publicUrl('hero-sea.jpg'), right, children }) {
  const ref = useParallax()
  return (
    <section ref={ref} className="page-banner relative mb-8 overflow-hidden">
      <div className="hero-photo absolute inset-0" aria-hidden="true">
        <div className="kenburns absolute inset-0 bg-cover bg-center" style={{ backgroundImage: `url(${image})` }} />
      </div>
      <div className="absolute inset-0 bg-gradient-to-r from-[#0f2731]/80 via-[#0f2731]/45 to-transparent" aria-hidden="true" />
      <MiniSky />
      <div className="relative flex flex-col gap-4 px-6 pb-12 pt-8 text-white sm:flex-row sm:items-end sm:justify-between sm:px-10 sm:pb-14 sm:pt-12">
        <div className="min-w-0">
          <h1 className="hero-in page-banner-title text-3xl font-semibold drop-shadow-md sm:text-4xl">{title}</h1>
          {subtitle && <p className="hero-in mt-2 max-w-2xl text-[15px] text-white/90" style={{ '--d': '.12s' }}>{subtitle}</p>}
          {children}
        </div>
        {right && <div className="hero-in shrink-0" style={{ '--d': '.2s' }}>{right}</div>}
      </div>
      <div className="hero-waves absolute inset-x-0 bottom-0 h-8 sm:h-10" aria-hidden="true">
        <svg viewBox="0 0 2880 80" preserveAspectRatio="none" className="hero-wave hero-wave-back">
          <path d="M0 40c120 25 240 38 360 30S600 30 720 28s240 22 360 26 240-10 360-14c120 25 240 38 360 30s240-40 360-42 240 22 360 26 240-10 360-14v50H0z" className="fill-cream" opacity=".4" />
        </svg>
        <svg viewBox="0 0 2880 80" preserveAspectRatio="none" className="hero-wave hero-wave-front">
          <path d="M0 52c160 18 300 22 440 12s260-30 400-28 280 26 400 24 160-12 200-8c160 18 300 22 440 12s260-30 400-28 280 26 400 24 160-12 200-8v38H0z" className="fill-cream" />
        </svg>
      </div>
    </section>
  )
}

/** Sky layer for the home hero: sun glow, drifting clouds, a passing plane and a few birds. */
export function HeroSky() {
  return (
    <div className="hero-sky pointer-events-none absolute inset-0" aria-hidden="true">
      <span className="hero-sun" />
      <div className="hero-layer" style={{ '--depth': 10 }}>
        <Cloud className="hero-cloud" style={{ top: '14%', left: '8%', width: 150, '--dur': '48s', '--delay': '-6s', opacity: 0.85 }} />
        <Cloud className="hero-cloud" style={{ top: '30%', left: '62%', width: 90, '--dur': '36s', '--delay': '-22s', opacity: 0.6 }} />
      </div>
      <div className="hero-layer" style={{ '--depth': 22 }}>
        <Cloud className="hero-cloud" style={{ top: '6%', left: '40%', width: 210, '--dur': '64s', '--delay': '-40s', opacity: 0.7 }} />
        <Cloud className="hero-cloud" style={{ top: '48%', left: '85%', width: 120, '--dur': '54s', '--delay': '-12s', opacity: 0.45 }} />
      </div>
      <div className="hero-plane-track">
        <div className="hero-plane">
          <span className="hero-contrail" />
          <svg viewBox="0 0 64 64" width="34" height="34">
            <path
              d="M60 30.5c0-2-1.6-3.5-3.5-3.5H40.6L26 6h-6l7 21H14l-5-6H4l3.3 11L4 43h5l5-6h13l-7 21h6l14.6-21h15.9c1.9 0 3.5-1.6 3.5-3.5z"
              fill="#fff"
              transform="rotate(-8 32 32)"
            />
          </svg>
        </div>
      </div>
      <div className="hero-layer" style={{ '--depth': 16 }}>
        <Bird style={{ left: '72%', top: '22%', '--delay': '0s' }} />
        <Bird style={{ left: '76%', top: '18%', '--delay': '-.3s' }} />
        <Bird style={{ left: '79%', top: '25%', '--delay': '-.6s' }} />
        <Bird style={{ left: '14%', top: '40%', '--delay': '-.2s' }} />
      </div>
    </div>
  )
}

/** Endless ribbon of trip ideas. Duplicated once so the loop is seamless; the copy is hidden from AT. */
export function Marquee({ items, renderItem, label }) {
  return (
    <div className="marquee" role="region" aria-label={label}>
      <ul className="marquee-track">
        {items.map((it, i) => <li key={`a${i}`}>{renderItem(it)}</li>)}
        {items.map((it, i) => <li key={`b${i}`} aria-hidden="true" inert="">{renderItem(it)}</li>)}
      </ul>
    </div>
  )
}
