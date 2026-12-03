import { useState, useEffect } from 'react'
import { useParams, useSearchParams, Link } from 'react-router-dom'
import { api } from '../lib/api'
import type { AccessRequest } from '../types'

export default function Approve() {
  const { requestId } = useParams<{ requestId: string }>()
  const [searchParams] = useSearchParams()
  const sig = searchParams.get('sig') || ''

  const [request, setRequest] = useState<AccessRequest | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!requestId) return
    api.getAccessRequest(requestId, sig)
      .then(setRequest)
      .catch(err => setError(err instanceof Error ? err.message : 'Could not load the request'))
  }, [requestId, sig])

  const decide = async (decision: 'approve' | 'deny') => {
    if (!requestId || !request) return
    setBusy(true)
    setError('')
    try {
      const res = await api.decideAccessRequest(requestId, sig, decision)
      setRequest({ ...request, status: res.status as AccessRequest['status'] })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update the request')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div style={{ minHeight: '100dvh', background: 'var(--gradient)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '1.5rem' }}>
      <div style={{ background: 'white', borderRadius: 20, padding: '2rem 1.5rem', width: '100%', maxWidth: 400, boxShadow: '0 20px 60px rgba(0,0,0,0.18)' }}>
        <div style={{ textAlign: 'center', marginBottom: '1.25rem' }}>
          <div style={{ fontSize: '2rem' }}>🛂</div>
          <h2 style={{ fontWeight: 800, fontSize: '1.2rem', marginTop: '0.25rem' }}>Access Request</h2>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        {!request && !error && (
          <div className="loading"><div className="spinner" />Loading…</div>
        )}

        {request && (
          <>
            <div className="card" style={{ marginBottom: '1rem' }}>
              <div className="form-label">Secret</div>
              <div style={{ fontWeight: 700, marginBottom: '0.75rem' }}>{request.name}</div>
              <div className="form-label">Requested</div>
              <div style={{ marginBottom: '0.75rem' }}>{new Date(request.requestedAt * 1000).toLocaleString()}</div>
              {request.sourceIp && <>
                <div className="form-label">From IP</div>
                <div className="mono">{request.sourceIp}</div>
              </>}
            </div>

            {request.status === 'pending' ? (
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button className="btn btn-secondary" style={{ flex: 1 }} disabled={busy} onClick={() => decide('deny')}>Deny</button>
                <button className="btn btn-primary" style={{ flex: 1 }} disabled={busy} onClick={() => decide('approve')}>Approve</button>
              </div>
            ) : (
              <div className={`alert ${request.status === 'approved' ? 'alert-success' : 'alert-info'}`}>
                {request.status === 'approved'
                  ? 'Approved. The viewer can see the secret once, within 15 minutes.'
                  : 'Denied. Nothing was shared.'}
              </div>
            )}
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
