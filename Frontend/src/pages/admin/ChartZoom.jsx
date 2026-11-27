import { createContext, useContext, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'

/* "Open this chart big": a modal that re-renders a chart at full size.
   Charts read useExpanded() to draw themselves larger (taller SVG, every axis label, value labels). */

const ExpandedContext = createContext(false)
export const useExpanded = () => useContext(ExpandedContext)

export function ChartModal({ open, onClose, eyebrow, title, note, children }) {
  const closeRef = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const before = document.activeElement
    const onKey = (e) => e.key === 'Escape' && onClose()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    document.addEventListener('keydown', onKey)
    closeRef.current?.focus()
    return () => {
      document.body.style.overflow = overflow
      document.removeEventListener('keydown', onKey)
      before?.focus?.()
    }
  }, [open, onClose])
  if (!open) return null
  return createPortal(
    <div className="chart-modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title} className="chart-modal">
        <header className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            {eyebrow && <p className="insight-eyebrow">{eyebrow}</p>}
            <h2 className="text-xl font-semibold text-ink sm:text-2xl">{title}</h2>
            {note && <p className="mt-1 text-sm text-muted">{note}</p>}
          </div>
          <button ref={closeRef} onClick={onClose} className="chart-modal-close" aria-label="ปิด (Esc)" title="ปิด (Esc)">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </header>
        <div className="mt-5">
          <ExpandedContext.Provider value>{children}</ExpandedContext.Provider>
        </div>
      </div>
    </div>,
    document.body,
  )
}

export function ExpandButton({ onClick, label = 'ขยายกราฟ' }) {
  return (
    <button type="button" onClick={onClick} className="chart-expand-btn" aria-label={label} title={label}>
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7" /></svg>
    </button>
  )
}

/** Clicking anywhere on a chart opens it, except on things that have their own click (links, buttons, the map). */
export function opensChart(open) {
  return {
    onClick: (e) => {
      if (e.target.closest('a, button, input, select, textarea, .leaflet-container')) return
      open()
    },
  }
}

/** Round axis maximum + step, so gridlines land on readable numbers (1, 2, 5 × 10ⁿ). */
export function niceScale(max, ticks = 4) {
  if (max <= 0) return { top: 1, step: 1 }
  const raw = max / ticks
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw)
  const s = Math.max(step, Number.isInteger(max) ? 1 : 0)
  return { top: Math.ceil(max / s) * s, step: s }
}

export function downloadCsv(filename, header, rows) {
  const esc = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v))
  const text = '﻿' + [header, ...rows].map((r) => r.map(esc).join(',')).join('\n') // BOM: Thai opens right in Excel
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  a.click()
  URL.revokeObjectURL(url)
}
