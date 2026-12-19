import { lengthHint } from '../lengthInput';

const n = (value) => value.toLocaleString('ru-RU');

/**
 * Поле длины: принимает «2700», «2 700», «2,7 м», «270 см». Под полем —
 * что поняла программа («= 2 700 мм») или что не так. Разбор — lengthInput.js.
 */
export const LengthField = ({ value, onChange, label = 'Длина', inputRef, required = false, disabled = false }) => {
  const hint = lengthHint(value);
  return (
    <label className="length-field">
      {label}
      <input
        ref={inputRef}
        type="text"
        inputMode="decimal"
        autoComplete="off"
        value={value}
        placeholder="3000 или 2,7 м"
        aria-invalid={Boolean(hint?.error)}
        required={required}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint?.error && <span className="field-error small">{hint.error}</span>}
      {hint?.text && <span className="muted small">{hint.text}</span>}
    </label>
  );
};

/** Кнопки частых длин этого материала; нажатие — `onPick(мм)`. Нет истории — ничего не показывает. */
export const QuickLengths = ({ lengths, onPick, disabled = false, title = 'Часто' }) => {
  if (!lengths?.length) return null;
  return (
    <div className="quick-lengths" role="group" aria-label="Частые длины">
      <span className="muted small">{title}:</span>
      {lengths.map((length) => (
        <button
          key={length}
          type="button"
          className="btn btn-ghost btn-small"
          disabled={disabled}
          onClick={() => onPick(length)}
        >
          {n(length)}
        </button>
      ))}
    </div>
  );
};
