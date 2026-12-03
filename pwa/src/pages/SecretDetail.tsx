import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Layout from '../components/Layout'
import TotpSetup from '../components/TotpSetup'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import type { Secret, SecretUpdate, SecurityType } from '../types'

const TTL_OPTIONS = [
  { label: 'Keep', hours: 0 },
  { label: '1h', hours: 1 },
  { label: '24h', hours: 24 },
  { label: '7d', hours: 168 },
  { label: '30d', hours: 720 },
]

const SECURITY_LABELS: Record<SecurityType, string> = {
  none: 'None', basic: 'Email alert', totp: 'TOTP 2FA', approval: 'Owner approval',
}

export default function SecretDetail() {
  const { token } = useParams<{ token: string }>()
  const { auth } = useAuth()
  const navigate = useNavigate()
  const [secret, setSecret] = useState<Secret | null>(null)
  const [content, setContent] = useState<string | boolean>('')
  const [name, setName] = useState('')
  const [ttlHours, setTtlHours] = useState(0)
  const [oneTime, setOneTime] = useState(false)
  const [security, setSecurity] = useState<SecurityType>('none')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [codes, setCodes] = useState<string[] | null>(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    if (!auth || !token) return
    setLoading(true); setError('')
    try {
      const listed = await api.listSecrets(auth.email, auth.session)
      const found = listed.secrets.find(item => item.token === token)
      if (!found) { setError('Secret not found or has expired'); return }
      setSecret(found)
      setName(found.name); setOneTime(found.one_time); setSecurity(found.security); setTtlHours(0)
      const result = await api.getObjectContent(auth.email, auth.session, found.s3_key)
      setContent(result.content)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load secret')
    } finally { setLoading(false) }
  }, [auth, token])

  useEffect(() => { load() }, [load])

  const copy = async (value: string, message: string) => {
    await navigator.clipboard.writeText(value)
    setNotice(message)
    window.setTimeout(() => setNotice(''), 2000)
  }

  const save = async () => {
    if (!auth || !secret) return
    setSaving(true); setError('')
    const fields: SecretUpdate = { content }
    if (name.trim() !== secret.name) fields.name = name.trim()
    if (ttlHours) fields.ttlHours = ttlHours
    if (oneTime !== secret.one_time) fields.oneTimeAccess = oneTime
    if (security !== secret.security) fields.securityType = security
    try {
      const res = await api.updateObject(auth.email, auth.session, secret.s3_key, fields)
      setCodes(res.security?.recoveryCodes ?? null)
      await load()
      setNotice('Changes saved')
    } catch (err) { setError(err instanceof Error ? err.message : 'Save failed') }
    finally { setSaving(false) }
  }

  const regenerate = async () => {
    if (!auth || !secret || !confirm('Regenerate backup codes? Existing codes stop working immediately.')) return
    try { setCodes((await api.regenerateRecoveryCodes(auth.email, auth.session, secret.s3_key)).recoveryCodes) }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not regenerate codes') }
  }

  return <Layout title="Manage Secret" action={<button className="btn btn-ghost btn-sm" onClick={() => navigate('/')}>Done</button>}>
    {loading && <div className="loading"><div className="spinner" />Loading…</div>}
    {error && <div className="alert alert-error">{error}</div>}
    {notice && <div className="alert alert-success">{notice}</div>}
    {secret && !loading && <>
      <div className="card">
        <div className="form-label">Name</div><div style={{ fontWeight: 700, marginBottom: '0.8rem' }}>{secret.name}</div>
        <div className="form-label">Share link</div>
        <div className="copy-row"><span className="value">{secret.access_url}</span><button className="btn btn-secondary btn-sm" onClick={() => copy(secret.access_url, 'Share link copied')}>Copy</button></div>
      </div>
      <div className="card">
        <div className="form-group">
          <label className="form-label">Name</label>
          <input className="input" value={name} onChange={e => setName(e.target.value)} autoComplete="off" autoCapitalize="none" />
        </div>
        <div className="form-group">
          <label className="form-label">Content</label>
          {secret.type === 'string' ? <textarea className="input" rows={7} value={content as string} onChange={e => setContent(e.target.value)} /> :
            <div style={{ display: 'flex', gap: '0.5rem' }}><button className={`ttl-btn${content === true ? ' selected' : ''}`} style={{ flex: 1 }} onClick={() => setContent(true)}>True</button><button className={`ttl-btn${content === false ? ' selected' : ''}`} style={{ flex: 1 }} onClick={() => setContent(false)}>False</button></div>}
        </div>
        <div className="form-group">
          <label className="form-label">Expires · {ttlHours ? `in ${TTL_OPTIONS.find(o => o.hours === ttlHours)!.label} from now` : new Date(secret.ttl).toLocaleString()}</label>
          <div className="ttl-grid" style={{ gridTemplateColumns: 'repeat(5, 1fr)' }}>
            {TTL_OPTIONS.map(opt => <button key={opt.hours} type="button" className={`ttl-btn${ttlHours === opt.hours ? ' selected' : ''}`} onClick={() => setTtlHours(opt.hours)}>{opt.label}</button>)}
          </div>
        </div>
        <div className="toggle-row">
          <div><div className="toggle-row-label">One-time access</div><div className="toggle-row-sub">Delete after first view</div></div>
          <label className="toggle"><input type="checkbox" checked={oneTime} onChange={e => setOneTime(e.target.checked)} /><span className="toggle-slider" /></label>
        </div>
        <div className="toggle-row">
          <div>
            <div className="toggle-row-label">Security</div>
            <div className="toggle-row-sub">{security !== secret.security && (secret.security === 'totp' ? 'The current authenticator key will stop working' : security === 'totp' ? 'A new authenticator key is created on save' : '')}</div>
          </div>
          <select className="input" style={{ width: 'auto', padding: '0.35rem 0.5rem', fontSize: '0.82rem' }} value={security} onChange={e => setSecurity(e.target.value as SecurityType)}>
            {(Object.keys(SECURITY_LABELS) as SecurityType[]).map(k => <option key={k} value={k}>{SECURITY_LABELS[k]}</option>)}
          </select>
        </div>
        <button className="btn btn-primary" style={{ marginTop: '0.75rem' }} onClick={save} disabled={saving || !name.trim() || (secret.type === 'string' && !(content as string).trim())}>{saving ? 'Saving…' : 'Save changes'}</button>
      </div>
      {secret.security === 'totp' && secret.totp_secret && secret.totp_qr && <div className="card">
        <div className="form-label">Authenticator setup</div>
        <TotpSetup secret={secret.totp_secret} uri={secret.totp_qr} />
        <button className="btn btn-secondary" style={{ marginTop: '0.75rem' }} onClick={regenerate}>Regenerate backup codes</button>
        {codes && <div className="alert alert-info" style={{ marginTop: '0.75rem', marginBottom: 0, whiteSpace: 'pre-line' }}><strong>Save these backup codes now.</strong><br />{codes.join('\n')}</div>}
      </div>}
      <div className="card"><div className="form-label">Access</div><div>{secret.access_count} views · expires {new Date(secret.ttl).toLocaleString()}</div></div>
    </>}
  </Layout>
}
