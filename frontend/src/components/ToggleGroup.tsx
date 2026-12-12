export interface ToggleOption<T extends string> {
  value: T
  label: string
}

interface ToggleGroupProps<T extends string> {
  label: string
  options: ToggleOption<T>[]
  isOn: (value: T) => boolean
  onToggle: (value: T) => void
}

export function ToggleGroup<T extends string>({
  label,
  options,
  isOn,
  onToggle,
}: ToggleGroupProps<T>) {
  return (
    <div className="toggle-row">
      <span className="toggle-label">{label}</span>
      <div className="segmented" role="group" aria-label={label}>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            className={isOn(option.value) ? 'segment segment-on' : 'segment'}
            aria-pressed={isOn(option.value)}
            onClick={() => {
              onToggle(option.value)
            }}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  )
}
