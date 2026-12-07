import { useEffect, useState } from 'react'
import type { SecurityFlags } from '../types'

const CHECKS: { key: 'requireTotp' | 'requireApproval'; label: string }[] = [
  { key: 'requireTotp', label: 'Enter an authenticator code' },
  { key: 'requireApproval', label: 'Get my approval by email' },
]

const SELF_DESTRUCT = [0, 3, 5, 10]

export default function SecurityOptions({ value, onChange, hints = {}, recipient, onRecipientChange, maxFailed = 0, onMaxFailedChange, holdToView = false, onHoldToViewChange }: {
  value: SecurityFlags
  onChange: (next: SecurityFlags) => void
  hints?: Partial<Record<keyof SecurityFlags, string>>
  recipient?: string
  onRecipientChange?: (next: string) => void
  maxFailed?: number
  onMaxFailedChange?: (next: number) => void
  holdToView?: boolean
  onHoldToViewChange?: (next: boolean) => void
}) {
  const set = (key: keyof SecurityFlags, on: boolean) => onChange({ ...value, [key]: on })
  const [verifyEmail, setVerifyEmail] = useState(!!recipient)
  useEffect(() => { if (recipient) setVerifyEmail(true) }, [recipient])
  const none = !value.requireTotp && !value.requireApproval && !verifyEmail
  const [open, setOpen] = useState(!none || maxFailed > 0 || holdToView)
  useEffect(() => { if (!none) setOpen(true) }, [none])

  return (
    <>
      <div className="toggle-row">
        <div>
          <div className="toggle-row-label">Notify me when viewed</div>
          <div className="toggle-row-sub">{hints.notifyOnView || 'Email after each view'}</div>
        </div>
        <label className="toggle">
          <input type="checkbox" checked={value.notifyOnView} onChange={e => set('notifyOnView', e.target.checked)} />
          <span className="toggle-slider" />
        </label>
      </div>
      <details className="toggle-row" style={{ display: 'block' }} open={open} onToggle={e => setOpen(e.currentTarget.open)}>
        <summary className="toggle-row-label" style={{ cursor: 'pointer' }}>Advanced security</summary>
        <div className="toggle-row-label" style={{ marginTop: '0.6rem' }}>Viewer must</div>
        {CHECKS.map(({ key, label }) => (
          <label key={key} style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '0.45rem', fontSize: '0.88rem' }}>
            <input type="checkbox" checked={value[key]} onChange={e => set(key, e.target.checked)} />
            {label}
          </label>
        ))}
        {onRecipientChange && (
          <>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '0.45rem', fontSize: '0.88rem' }}>
              <input type="checkbox" checked={verifyEmail} onChange={e => { setVerifyEmail(e.target.checked); if (!e.target.checked) onRecipientChange('') }} />
              Verify their email
            </label>
            {verifyEmail && (
              <input
                className="input"
                type="email"
                placeholder="recipient@example.com"
                value={recipient ?? ''}
                onChange={e => onRecipientChange(e.target.value)}
                required
                autoComplete="off"
                autoCapitalize="none"
                style={{ marginTop: '0.45rem' }}
              />
            )}
          </>
        )}
        <div className="toggle-row-sub" style={{ marginTop: '0.4rem' }}>
          {hints.requireTotp || hints.requireApproval || (none ? 'Nothing ticked: anyone with the link can view it' : value.requireTotp && value.requireApproval ? 'The code is checked before you get the approval email' : '')}
        </div>
        {onMaxFailedChange && (value.requireTotp || verifyEmail) && (
          <div style={{ marginTop: '0.75rem' }}>
            <div className="toggle-row-label">Delete after wrong attempts</div>
            <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.45rem' }}>
              {SELF_DESTRUCT.map(n => (
                <button key={n} type="button" className={`ttl-btn${maxFailed === n ? ' selected' : ''}`} style={{ flex: 1 }} onClick={() => onMaxFailedChange(n)}>
                  {n === 0 ? 'Off' : n}
                </button>
              ))}
            </div>
            <div className="toggle-row-sub" style={{ marginTop: '0.4rem' }}>Wrong authenticator or email codes, counted over the secret's life</div>
          </div>
        )}
        {onHoldToViewChange && (
          <div style={{ marginTop: '0.75rem' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.88rem' }}>
              <input type="checkbox" checked={holdToView} onChange={e => onHoldToViewChange(e.target.checked)} />
              Hold to view
            </label>
            <div className="toggle-row-sub" style={{ marginTop: '0.4rem' }}>Value stays blurred until the viewer holds it. Disables copy and makes viewing harder for them.</div>
          </div>
        )}
      </details>
    </>
  )
}
