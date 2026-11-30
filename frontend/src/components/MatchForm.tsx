import { useState, type SubmitEvent } from 'react'
import { parseMatchId } from '../hooks/useMatchIdFromUrl'

interface MatchFormProps {
  initialMatchId: number | null
  onSubmit: (matchId: number) => void
}

export function MatchForm({ initialMatchId, onSubmit }: MatchFormProps) {
  const [text, setText] = useState(initialMatchId === null ? '' : String(initialMatchId))
  const [invalid, setInvalid] = useState(false)

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault()
    const matchId = parseMatchId(text)
    setInvalid(matchId === null)
    if (matchId !== null) {
      onSubmit(matchId)
    }
  }

  return (
    <form className="match-form" onSubmit={submit}>
      <label htmlFor="match-id">Match ID</label>
      <input
        id="match-id"
        inputMode="numeric"
        autoComplete="off"
        placeholder="e.g. 143507762"
        value={text}
        onChange={(event) => {
          setText(event.target.value)
        }}
        aria-invalid={invalid}
      />
      <button type="submit">Replay</button>
      {invalid && <span className="form-error">Enter a match ID: digits only.</span>}
    </form>
  )
}
