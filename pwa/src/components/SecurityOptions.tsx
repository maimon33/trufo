import type { SecurityFlags } from '../types'

const CHECKS: { key: 'requireTotp' | 'requireApproval'; label: string }[] = [
  { key: 'requireTotp', label: 'Enter an authenticator code' },
  { key: 'requireApproval', label: 'Get my approval by email' },
]

export default function SecurityOptions({ value, onChange, hints = {} }: {
  value: SecurityFlags
  onChange: (next: SecurityFlags) => void
  hints?: Partial<Record<keyof SecurityFlags, string>>
}) {
  const set = (key: keyof SecurityFlags, on: boolean) => onChange({ ...value, [key]: on })
  const none = !value.requireTotp && !value.requireApproval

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
        <div className="toggle-row-sub" style={{ marginTop: '0.4rem' }}>
          {hints.requireTotp || hints.requireApproval || (none ? 'Nothing ticked: anyone with the link can view it' : value.requireTotp && value.requireApproval ? 'The code is checked before you get the approval email' : '')}
        </div>
      </div>
    </>
  )
}
