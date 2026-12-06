import { useEffect, useState } from 'react'
import type { SecurityFlags } from '../types'

const CHECKS: { key: 'requireTotp' | 'requireApproval'; label: string }[] = [
  { key: 'requireTotp', label: 'Enter an authenticator code' },
  { key: 'requireApproval', label: 'Get my approval by email' },
]

export default function SecurityOptions({ value, onChange, hints = {}, recipient, onRecipientChange }: {
  value: SecurityFlags
  onChange: (next: SecurityFlags) => void
  hints?: Partial<Record<keyof SecurityFlags, string>>
  recipient?: string
  onRecipientChange?: (next: string) => void
}) {
  const set = (key: keyof SecurityFlags, on: boolean) => onChange({ ...value, [key]: on })
  const [verifyEmail, setVerifyEmail] = useState(!!recipient)
  useEffect(() => { if (recipient) setVerifyEmail(true) }, [recipient])
  const none = !value.requireTotp && !value.requireApproval && !verifyEmail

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
      <div className="toggle-row" style={{ display: 'block' }}>
        <div className="toggle-row-label">Viewer must</div>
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
      </div>
    </>
  )
}
