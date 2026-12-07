import { useState, useEffect, useRef } from 'react'
import { useParams, useSearchParams, Link } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import type { AccessResult, PeekResult, RecipientProof } from '../types'
import RecipientVerify from '../components/RecipientVerify'
import SecretValue from '../components/SecretValue'

const CODE_PATTERN = /^(\d{6}|[A-Z0-9]{4}-?[A-Z0-9]{4})$/

function CodeInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="form-group">
      <input
        className="input input-otp"
        placeholder="123456"
        value={value}
        onChange={e => onChange(e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, '').slice(0, 9))}
        autoComplete="one-time-code"
        autoCapitalize="characters"
        autoFocus
        maxLength={9}
      />
      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.35rem', textAlign: 'center' }}>
        6-digit code from your authenticator, or a backup code (XXXX-XXXX)
      </div>
    </div>
  )
}

export default function Access() {
  const { token } = useParams<{ token: string }>()
  const [searchParams] = useSearchParams()
  // Prefer the secret from the URL fragment (never sent to the server, logs or Referer);
  // fall back to the query string for links shared before the fragment change.
  const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ''))
  const hashSecret = hashParams.get('secret') || undefined
  const secret = hashSecret || searchParams.get('secret') || undefined

  const [result, setResult] = useState<AccessResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [needsTotp, setNeedsTotp] = useState(false)
  const [totpCode, setTotpCode] = useState('')
  const [copied, setCopied] = useState(false)
  const [approval, setApproval] = useState<'none' | 'ask' | 'pending' | 'denied'>('none')
  const [notice, setNotice] = useState('')
  const [recipientHint, setRecipientHint] = useState<string | null>(null)
  const [recipientRequestId, setRecipientRequestId] = useState('')
  const [approvalNext, setApprovalNext] = useState(false)
  const [reveal, setReveal] = useState<PeekResult | null>(null)
  const [expired, setExpired] = useState(false)
  const [peekFailed, setPeekFailed] = useState(false)
  const requestKey = `trufo-approval-${token}`
  // The "Open secret" button in the verification email carries a one-use proof in the fragment.
  const linkProof = useRef<RecipientProof | null>(
    hashParams.get('rv') && hashParams.get('rsig') ? { requestId: hashParams.get('rv')!, sig: hashParams.get('rsig')! } : null
  )
  if (linkProof.current && hashSecret) {
    window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#secret=${encodeURIComponent(hashSecret)}`)
  }

  const submitProof = async (proof: RecipientProof, withApproval: boolean) => {
    if (!withApproval) return load(undefined, true, proof)
    if (!token || !secret) return
    setError('')
    try {
      const res = await api.requestAccess(token, secret, undefined, proof)
      localStorage.setItem(requestKey, res.requestId)
      setRecipientHint(null)
      setApproval('pending')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send the request')
    }
  }

  const sendVerification = async (email: string, totp?: string) => {
    if (!token || !secret) return null
    setError('')
    try {
      const res = await api.sendRecipientVerification(token, secret, email, totp)
      setRecipientRequestId(res.requestId)
      return res.message
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send the email')
      return null
    }
  }

  const load = async (totp?: string, quiet = false, recipient?: RecipientProof) => {
    if (!token) return
    if (!quiet) setLoading(true)
    setError('')
    try {
      const res = await api.accessObject(token, secret, totp, localStorage.getItem(requestKey) || undefined, recipient)
      if (res.status === 'pending') {
        setApproval('pending')
        return
      }
      localStorage.removeItem(requestKey)
      setApproval('none')
      setRecipientHint(null)
      setResult(res)
      setNeedsTotp(false)
    } catch (err) {
      const data = err instanceof ApiError ? err.data : {}
      if (data.requiresRecipient) {
        localStorage.removeItem(requestKey)
        setApproval('none')
        setNeedsTotp(!!data.requiresTOTP)
        setApprovalNext(!!data.requiresApproval)
        setRecipientHint(prev => (data.recipientHint as string) || prev)
        const proof = linkProof.current
        linkProof.current = null
        if (proof && data.requiresApproval) submitProof(proof, true)
        else if (recipient) setError(err instanceof Error ? err.message : 'Verification failed')
      } else if (data.requiresApproval) {
        localStorage.removeItem(requestKey)
        setNeedsTotp(!!data.requiresTOTP)
        setApproval(prev => {
          if (prev === 'pending') setNotice('The request expired before the owner answered. You can ask again.')
          return 'ask'
        })
      } else if (data.requiresTOTP) {
        setNeedsTotp(true)
        if (totp) setError(err instanceof Error ? err.message : 'Invalid code')
      } else if (data.denied) {
        localStorage.removeItem(requestKey)
        setApproval('denied')
      } else {
        setError(err instanceof Error ? err.message : 'Could not load secret')
      }
    } finally {
      if (!quiet) setLoading(false)
    }
  }

  const start = async () => {
    if (token && secret && !linkProof.current) {
      setLoading(true); setError(''); setPeekFailed(false)
      try {
        const peek = await api.peekObject(token, secret)
        if (peek.oneTime && !peek.requiresCheck) { setReveal(peek); setLoading(false); return }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load secret')
        setPeekFailed(true)
        setLoading(false)
        return
      }
    }
    load(undefined, false, linkProof.current ?? undefined)
  }

  useEffect(() => { start() }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (approval !== 'pending') return
    const id = setInterval(() => load(undefined, true), 4000)
    return () => clearInterval(id)
  }, [approval]) // eslint-disable-line react-hooks/exhaustive-deps

  const handleRequestAccess = async () => {
    if (!token || !secret) return
    setError('')
    setNotice('')
    try {
      const res = await api.requestAccess(token, secret, needsTotp ? totpCode : undefined)
      localStorage.setItem(requestKey, res.requestId)
      setApproval('pending')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send the request')
    }
  }

  const handleCopy = async () => {
    if (!result || result.content === null) return
    await navigator.clipboard.writeText(String(result.content))
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const handleShare = async () => {
    if (!result || result.content === null) return
    if ('share' in navigator) {
      await navigator.share({ text: String(result.content) })
    } else {
      handleCopy()
    }
  }

  return (
    <div style={{ minHeight: '100dvh', background: 'var(--gradient)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '1.5rem' }}>
      <div style={{ background: 'white', borderRadius: 20, padding: '2rem 1.5rem', width: '100%', maxWidth: 400, boxShadow: '0 20px 60px rgba(0,0,0,0.18)' }}>
        <div style={{ textAlign: 'center', marginBottom: '1.25rem' }}>
          <div style={{ fontSize: '2rem' }}>🔒</div>
          <h2 style={{ fontWeight: 800, fontSize: '1.2rem', marginTop: '0.25rem' }}>Trufo Secret</h2>
        </div>

        {loading && (
          <div className="loading">
            <div className="spinner" />
            Loading…
          </div>
        )}

        {reveal && !result && !expired && !loading && (
          <>
            <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)', marginBottom: '1rem', textAlign: 'center' }}>
              This secret can be viewed once{reveal.viewSeconds ? ` and will show for ${reveal.viewSeconds < 60 ? `${reveal.viewSeconds} seconds` : `${reveal.viewSeconds / 60} minute${reveal.viewSeconds > 60 ? 's' : ''}`}` : ''}.
            </p>
            <button className="btn btn-primary" onClick={() => { setReveal(null); load() }}>Reveal</button>
          </>
        )}

        {expired && <div className="alert alert-info">Time's up. This secret is gone.</div>}

        {error && !loading && !recipientHint && (
          <div className="alert alert-error">{error}</div>
        )}

        {peekFailed && !loading && <button className="btn btn-secondary" style={{ marginBottom: '0.75rem' }} onClick={start}>Try again</button>}

        {recipientHint && approval === 'none' && !result && !loading && (
          <RecipientVerify
            hint={recipientHint}
            needsTotp={needsTotp}
            onSend={sendVerification}
            onCode={code => submitProof({ requestId: recipientRequestId, code }, approvalNext)}
            error={error}
          />
        )}

        {approval === 'ask' && !loading && (
          <>
            {notice && <div className="alert alert-info">{notice}</div>}
            <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)', marginBottom: '1rem', textAlign: 'center' }}>
              {needsTotp
                ? 'Enter your code, then the owner gets an email to approve this view.'
                : "The owner must approve each view of this secret. They'll get an email and can approve it right away."}
            </p>
            {needsTotp && <CodeInput value={totpCode} onChange={setTotpCode} />}
            <button className="btn btn-primary" onClick={handleRequestAccess} disabled={needsTotp && !CODE_PATTERN.test(totpCode)}>Request access</button>
          </>
        )}

        {approval === 'pending' && !loading && (
          <div className="loading" style={{ flexDirection: 'column', textAlign: 'center' }}>
            <div className="spinner" />
            Waiting for the owner to approve…
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.5rem' }}>
              Keep this page open. If you close it, open the link again to keep waiting.
            </div>
          </div>
        )}

        {approval === 'denied' && !loading && (
          <div className="alert alert-error">The owner declined this request.</div>
        )}

        {needsTotp && approval === 'none' && !recipientHint && !loading && (
          <form onSubmit={e => { e.preventDefault(); load(totpCode) }}>
            <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)', marginBottom: '1rem', textAlign: 'center' }}>
              This secret requires TOTP verification.
            </p>
            <CodeInput value={totpCode} onChange={setTotpCode} />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!CODE_PATTERN.test(totpCode)}
            >
              Verify
            </button>
          </form>
        )}

        {result && !loading && (
          <>
            {result.warning && <div className="alert alert-error">⚠️ {result.warning}{result.holdToView ? '' : ' Copy it now.'}</div>}
            <SecretValue result={result} onExpired={() => { setResult(null); setExpired(true) }} />

            {!result.holdToView && <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.75rem' }}>
              <button className="btn btn-secondary" style={{ flex: 1 }} onClick={handleCopy}>
                {copied ? '✓ Copied' : 'Copy'}
              </button>
              {'share' in navigator && (
                <button className="btn btn-primary" style={{ flex: 1 }} onClick={handleShare}>
                  ↗ Share
                </button>
              )}
            </div>}

            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', textAlign: 'center' }}>
              {result.hits} view{result.hits !== 1 ? 's' : ''}
              {result.type !== 'string' && ` · ${result.type}`}
            </div>
          </>
        )}

        <div style={{ marginTop: '1.25rem', textAlign: 'center' }}>
          <Link to="/" style={{ fontSize: '0.82rem', color: 'var(--primary)', textDecoration: 'none' }}>
            Open Trufo App →
          </Link>
        </div>
      </div>
    </div>
  )
}
