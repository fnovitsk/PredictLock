import type { ApiError, ApiErrorCode } from '../api'

const TITLES: Record<ApiErrorCode, string> = {
  not_available: 'Not available yet',
  not_live: 'Not being played',
  rate_limited: 'Live limit reached',
  not_standard: 'Not a standard match',
  no_model: 'No model promoted',
  upstream: "deadlock-api didn't answer",
  invalid: 'Invalid match ID',
  unknown: 'Something went wrong',
}

interface StatusMessageProps {
  title: string
  text: string
  tone?: 'info' | 'error'
}

export function StatusMessage({ title, text, tone = 'info' }: StatusMessageProps) {
  return (
    <div className={`status status-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <strong>{title}</strong>
      <p>{text}</p>
    </div>
  )
}

export function ErrorMessage({ error }: { error: ApiError }) {
  return <StatusMessage title={TITLES[error.code]} text={error.message} tone="error" />
}
