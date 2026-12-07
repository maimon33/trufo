import { useEffect, useState } from 'react'
import type { AccessResult } from '../types'

const block = (e: React.SyntheticEvent) => e.preventDefault()

export default function SecretValue({ result, onExpired }: { result: AccessResult; onExpired: () => void }) {
  const [left, setLeft] = useState(result.viewSeconds ?? 0)
  const [holding, setHolding] = useState(false)
  const hold = !!result.holdToView

  useEffect(() => {
    if (!result.viewSeconds) return
    const end = Date.now() + result.viewSeconds * 1000
    const id = setInterval(() => {
      const remaining = Math.ceil((end - Date.now()) / 1000)
      if (remaining <= 0) { clearInterval(id); onExpired() } else setLeft(remaining)
    }, 250)
    return () => clearInterval(id)
  }, [result.viewSeconds]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!hold) return
    const release = () => setHolding(false)
    const onVisibility = () => { if (document.hidden) release() }
    window.addEventListener('blur', release)
    window.addEventListener('pointerup', release)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.removeEventListener('blur', release)
      window.removeEventListener('pointerup', release)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [hold])

  const value = result.type === 'string'
    ? <div className="content-value">{String(result.content)}</div>
    : <div className={`bool-display ${result.content ? 'bool-true' : 'bool-false'}`}>{result.content ? 'TRUE' : 'FALSE'}</div>

  return (
    <div style={{ marginBottom: '1rem' }}>
      <div className="form-label" style={{ marginBottom: '0.5rem', display: 'flex', justifyContent: 'space-between' }}>
        <span>Content</span>
        {!!result.viewSeconds && <span>Hides in {left}s</span>}
      </div>
      {hold ? (
        <div
          className="hold-to-view"
          onPointerDown={() => setHolding(true)}
          onPointerLeave={() => setHolding(false)}
          onPointerCancel={() => setHolding(false)}
          onCopy={block}
          onCut={block}
          onContextMenu={block}
          onDragStart={block}
        >
          {holding ? value : <div className="content-value" style={{ filter: 'blur(6px)' }}>{'•'.repeat(12)}</div>}
          {!holding && <div className="hold-to-view-hint">Press and hold to view</div>}
        </div>
      ) : value}
    </div>
  )
}
