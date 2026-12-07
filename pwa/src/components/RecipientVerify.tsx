import { useState } from 'react'

const TOTP_PATTERN = /^(\d{6}|[A-Z0-9]{4}-?[A-Z0-9]{4})$/
const EMAIL_CODE_PATTERN = /^\d{6}$/
const muted = { fontSize: '0.88rem', color: 'var(--text-muted)', marginBottom: '1rem', textAlign: 'center' as const }

export default function RecipientVerify({ hint, needsTotp, onSend, onCode, error }: {
  hint: string
  needsTotp: boolean
  onSend: (email: string, totpCode?: string) => Promise<string | null>
  onCode: (code: string) => void
  error: string
}) {
  const [email, setEmail] = useState('')
  const [totp, setTotp] = useState('')
  const [code, setCode] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    setSending(true)
    try { setMessage(await onSend(email.trim(), needsTotp ? totp : undefined)) }
    finally { setSending(false) }
  }

  if (message) {
    return (
      <form onSubmit={e => { e.preventDefault(); onCode(code) }}>
        <div className="alert alert-info">{message}</div>
        {error && <div className="alert alert-error">{error}</div>}
        <div className="form-group">
          <input
            className="input input-otp"
            placeholder="123456"
            value={code}
            onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            autoComplete="one-time-code"
            inputMode="numeric"
            autoFocus
          />
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.35rem', textAlign: 'center' }}>
            6-digit code from the email, or use its "Open secret" button
          </div>
        </div>
        <button type="submit" className="btn btn-primary" disabled={!EMAIL_CODE_PATTERN.test(code)}>Open secret</button>
        <button type="button" className="btn btn-secondary" style={{ marginTop: '0.5rem' }} onClick={() => { setMessage(null); setCode('') }}>
          Send again
        </button>
      </form>
    )
  }

  return (
    <form onSubmit={send}>
      <p style={muted}>This secret is for <strong>{hint}</strong>. Enter the full address to receive a verification email.</p>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="form-group">
        <input
          className="input"
          type="email"
          placeholder="you@example.com"
          value={email}
          onChange={e => setEmail(e.target.value)}
          required
          autoComplete="email"
          autoCapitalize="none"
          autoFocus
        />
      </div>
      {needsTotp && (
        <div className="form-group">
          <input
            className="input input-otp"
            placeholder="Authenticator code"
            value={totp}
            onChange={e => setTotp(e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, '').slice(0, 9))}
            autoComplete="one-time-code"
            autoCapitalize="characters"
            maxLength={9}
          />
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.35rem', textAlign: 'center' }}>
            6-digit code from your authenticator, or a backup code (XXXX-XXXX)
          </div>
        </div>
      )}
      <button type="submit" className="btn btn-primary" disabled={sending || !email.trim() || (needsTotp && !TOTP_PATTERN.test(totp))}>
        {sending ? 'Sending…' : 'Send'}
      </button>
    </form>
  )
}
