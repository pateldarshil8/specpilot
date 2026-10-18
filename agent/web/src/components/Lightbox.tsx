import { useEffect } from 'react'

export default function Lightbox({ src, caption, onClose }: { src: string; caption: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={caption}
      className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-ink/80 p-4"
      onClick={onClose}
    >
      <img src={src} alt={caption} className="max-h-[85vh] max-w-full border border-rule bg-white" />
      <p className="text-sm text-panel">{caption} (click or press Escape to close)</p>
    </div>
  )
}
