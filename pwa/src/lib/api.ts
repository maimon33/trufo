import type { Secret, CreateResult, AccessResult, AccessRequest, SecretUpdate, SecurityFlags, RecipientProof, PeekResult } from '../types'

const API_BASE = import.meta.env.VITE_API_URL || ''

export class ApiError extends Error {
  constructor(message: string, public data: Record<string, unknown>) {
    super(message)
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const data = await res.json()
  if (!res.ok) throw new ApiError(data.error || `HTTP ${res.status}`, data)
  return data as T
}

function recipientParams(proof?: RecipientProof): Record<string, string> {
  if (!proof) return {}
  return {
    recipientRequestId: proof.requestId,
    ...(proof.code && { recipientCode: proof.code }),
    ...(proof.sig && { recipientSig: proof.sig }),
  }
}

export const api = {
  sendOTP: (email: string) =>
    request<{ success: boolean }>('/api/validate-email', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),

  verifyOTP: (email: string, code: string) =>
    request<{ verified: boolean; email: string; session: string }>('/api/verify-code', {
      method: 'POST',
      body: JSON.stringify({ email, code }),
    }),

  sendMagicLink: (email: string, returnUrl: string) =>
    request<{ success: boolean }>('/api/send-magic-link', {
      method: 'POST',
      body: JSON.stringify({ email, returnUrl }),
    }),

  verifyMagicLink: (token: string) =>
    request<{ success: boolean; email: string; session: string }>('/api/verify-magic-link', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),

  listSecrets: (email: string, session: string) =>
    request<{ secrets: Secret[]; total: number }>('/api/list-secrets', {
      method: 'POST',
      body: JSON.stringify({ email, session }),
    }),

  createObject: (data: SecurityFlags & {
    name: string
    type: string
    content: string | boolean
    ttlHours: number
    email: string
    ownerEmail: string
    ownerName: string
    session: string
    oneTimeAccess: boolean
    recipientEmail?: string
    maxFailedAttempts?: number
    viewSeconds?: number
    holdToView?: boolean
  }) =>
    request<{
      success: boolean
      object: CreateResult
      session: string
      security?: { totpSecret: string; totpQR: string; recoveryCodes: string[] }
    }>('/api/objects', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  accessObject: (token: string, secret?: string, totpCode?: string, requestId?: string, recipient?: RecipientProof) => {
    const params = new URLSearchParams({ token, ...recipientParams(recipient) })
    if (secret) params.set('secret', secret)
    if (totpCode) params.set('totpCode', totpCode)
    if (requestId) params.set('requestId', requestId)
    return request<AccessResult>(`/api/objects?${params}`)
  },

  peekObject: (token: string, secret: string) =>
    request<PeekResult>(`/api/objects?${new URLSearchParams({ token, secret, peek: 'true' })}`),

  requestAccess: (token: string, secret: string, totpCode?: string, recipient?: RecipientProof) =>
    request<{ requestId: string; expires: number }>('/api/access-requests', {
      method: 'POST',
      body: JSON.stringify({ token, secret, totpCode, ...recipientParams(recipient) }),
    }),

  sendRecipientVerification: (token: string, secret: string, email: string, totpCode?: string) =>
    request<{ requestId: string; expires: number; message: string }>('/api/recipient-verifications', {
      method: 'POST',
      body: JSON.stringify({ token, secret, email, totpCode }),
    }),

  getAccessRequest: (requestId: string, sig: string) =>
    request<AccessRequest>(`/api/access-requests/${encodeURIComponent(requestId)}?${new URLSearchParams({ sig })}`),

  decideAccessRequest: (requestId: string, sig: string, decision: 'approve' | 'deny') =>
    request<{ status: string }>(`/api/access-requests/${encodeURIComponent(requestId)}/decision`, {
      method: 'POST',
      body: JSON.stringify({ sig, decision }),
    }),

  deleteObject: (email: string, session: string, objectId: string, s3Key: string) =>
    request<{ success: boolean }>('/api/delete-object', {
      method: 'POST',
      body: JSON.stringify({ email, session, objectId, s3Key }),
    }),

  getObjectContent: (email: string, session: string, s3Key: string) =>
    request<{ content: string | boolean }>('/api/get-object-content', {
      method: 'POST',
      body: JSON.stringify({ email, session, s3Key }),
    }),

  updateObject: (email: string, session: string, s3Key: string, fields: SecretUpdate) =>
    request<{ success: boolean; security?: { totpSecret: string; totpQR: string; recoveryCodes: string[] } }>('/api/update-object', {
      method: 'POST',
      body: JSON.stringify({ email, session, s3Key, ...fields }),
    }),

  regenerateRecoveryCodes: (email: string, session: string, s3Key: string) =>
    request<{ success: boolean; recoveryCodes: string[] }>('/api/regenerate-recovery-codes', {
      method: 'POST',
      body: JSON.stringify({ email, session, s3Key }),
    }),
}
