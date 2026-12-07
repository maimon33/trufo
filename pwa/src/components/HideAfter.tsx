const CHOICES = [
  { seconds: 0, label: 'Off' },
  { seconds: 10, label: '10s' },
  { seconds: 30, label: '30s' },
  { seconds: 60, label: '1m' },
  { seconds: 300, label: '5m' },
]

export default function HideAfter({ value, onChange }: { value: number; onChange: (seconds: number) => void }) {
  return (
    <div style={{ padding: '0.25rem 0 0.75rem' }}>
      <div className="toggle-row-label">Hide after</div>
      <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.45rem' }}>
        {CHOICES.map(({ seconds, label }) => (
          <button key={seconds} type="button" className={`ttl-btn${value === seconds ? ' selected' : ''}`} style={{ flex: 1 }} onClick={() => onChange(seconds)}>
            {label}
          </button>
        ))}
      </div>
      <div className="toggle-row-sub" style={{ marginTop: '0.4rem' }}>The value disappears from the viewer's screen after they reveal it</div>
    </div>
  )
}
