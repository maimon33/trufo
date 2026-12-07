export type ObjectType = 'string' | 'boolean' | 'toggle'
export interface SecurityFlags {
  notifyOnView: boolean
  requireTotp: boolean
  requireApproval: boolean
}

export interface Secret {
  token: string
  name: string
  access_secret: string
  type: ObjectType
  notify_on_view: boolean
  require_totp: boolean
  require_approval: boolean
  recipient_email?: string | null
  max_failed_attempts?: number | null
  failed_attempts?: number
  ttl: number         // unix ms
  preview: string
  created: number     // unix ms
  one_time: boolean
  view_seconds?: number | null
  hold_to_view?: boolean
  access_count: number
  access_url: string
  s3_key: string
  totp_secret?: string | null
  totp_qr?: string | null
}

export interface CreateResult {
  token: string
  accessSecret: string
  name: string
  type: ObjectType
  notifyOnView: boolean
  requireTotp: boolean
  requireApproval: boolean
  recipientHint?: string | null
  oneTimeAccess: boolean
  ttl: number
  createdAt: number
}

export interface AccessResult {
  name: string
  type: ObjectType
  content: string | boolean | null
  hits: number
  requiresTOTP?: boolean
  totpQR?: string
  status?: 'pending'
  warning?: string
  viewSeconds?: number | null
  holdToView?: boolean
}

export interface PeekResult {
  oneTime: boolean
  viewSeconds: number | null
  holdToView: boolean
  requiresCheck: boolean
}

export interface RecipientProof {
  requestId: string
  code?: string
  sig?: string
}

export interface AccessRequest {
  name: string
  status: 'pending' | 'approved' | 'denied'
  requestedAt: number
  expires: number
  sourceIp?: string | null
}

export interface SecretUpdate {
  name?: string
  content?: string | boolean
  ttlHours?: number
  oneTimeAccess?: boolean
  notifyOnView?: boolean
  requireTotp?: boolean
  requireApproval?: boolean
  recipientEmail?: string
  maxFailedAttempts?: number
  viewSeconds?: number
  holdToView?: boolean
}
