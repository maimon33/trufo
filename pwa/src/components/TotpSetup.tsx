import { useEffect, useState } from 'react'
import QRCode from 'qrcode'

export default function TotpSetup({ secret, uri }: { secret: string; uri: string }) {
  const [qr, setQr] = useState('')
  const [copied, setCopied] = useState(false)

  useEffect(() => { QRCode.toDataURL(uri, { width: 192, margin: 1 }).then(setQr) }, [uri])

  const copy = async () => {
    await navigator.clipboard.writeText(secret)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div>
      {qr && <img src={qr} alt="TOTP QR code" width={192} height={192} style={{ display: 'block', margin: '0 auto 0.6rem' }} />}
      <div className="copy-row">
        <span className="value mono">{secret}</span>
        <button type="button" className="btn btn-secondary btn-sm" onClick={copy}>{copied ? '✓' : 'Copy'}</button>
      </div>
      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
        Scan the QR or paste the key into Google Authenticator, Authy, 1Password, etc.
      </div>
    </div>
  )
}
