import { useRef, useState } from 'react';
import { amount, findProducts, unitOf } from '../productOptions';
import { materialTitle, moveKey, orderKeys, piecesText } from '../assemblyDeck';
import { sameLengthOf } from '../assemblyDraft';
import { parseLength } from '../lengthInput';
import { LengthField, QuickLengths } from './LengthField';

// Cards of the assembly deck (pages/AssemblyPage.jsx): one material, one product
// type, and the bar at the bottom with what is taken. The logic is in assemblyDeck.js.

const n = (value) => value.toLocaleString('ru-RU');
const mm = (value) => `${n(value)} мм`;

const REMAINDER_TEXT = {
  none: 'без остатка',
  stock: 'вернётся на склад',
  scrap: 'уйдёт в отходы',
};

/** − 3 + with big buttons for a finger. */
export const Stepper = ({ value, min = 0, max = Infinity, onChange, label }) => (
  <div className="stepper" role="group" aria-label={label}>
    <button type="button" aria-label="Меньше" disabled={value <= min} onClick={() => onChange(value - 1)}>
      −
    </button>
    <span className="stepper-value" aria-live="polite">{value}</span>
    <button type="button" aria-label="Больше" disabled={value >= max} onClick={() => onChange(value + 1)}>
      +
    </button>
  </div>
);

/** The foot of every card: back, and on to the next card. */
export const CardNav = ({ index, count, taken, onGo }) => (
  <div className="deck-nav">
    <button type="button" className="btn btn-ghost" disabled={index === 0} onClick={() => onGo(index - 1)}>
      ↑ Назад
    </button>
    <span className="muted small">
      {index + 1} / {count}
    </span>
    {index < count - 1 ? (
      <button type="button" className="btn" onClick={() => onGo(index + 1)}>
        {taken ? 'Взял, дальше ↓' : 'Пропустить ↓'}
      </button>
    ) : (
      <span />
    )}
  </div>
);

/**
 * Pipes the worker did not find in place (×: it was found after all), and a
 * reset of the pipes picked by hand. `when` says when they go to the journal.
 */
export const ChoiceNotes = ({ missing, canReset, when, onRestore, onReset }) => {
  if (missing.length === 0 && !canReset) return null;
  return (
    <div className="item-choice-notes">
      {missing.length > 0 && (
        <div>
          <b>Нет на месте:</b>{' '}
          {missing.map((m) => (
            <span key={m.id} className="missing-item">
              <span className="code">{m.code}</span>
              <button
                type="button"
                className="chip-remove"
                title="Нашлась — снова можно резать"
                aria-label={`${m.code} нашлась`}
                onClick={() => onRestore(m.id)}
              >
                ×
              </button>
            </span>
          ))}
          <div className="small muted">Эти заготовки не будут резаться. {when} они попадут в журнал для проверки.</div>
        </div>
      )}
      {canReset && (
        <button type="button" className="btn btn-ghost btn-small" onClick={onReset}>
          Подобрать заново
        </button>
      )}
    </div>
  );
};

/**
 * Отрезки одного материала: длины вводит работник, раскрой приходит от сервера.
 * Та же карточка — на странице «Резка на склад» (`forStock`): там все куски
 * идут на склад, выбора «в сборку / на склад» и заголовка нет.
 */
export const MaterialCard = ({
  material,
  lines,
  planned,
  planState,
  chosen,
  unplaced,
  actions,
  nav,
  forStock = false,
  quick = [],
}) => {
  const [length, setLength] = useState('');
  const [quantity, setQuantity] = useState(1);
  const [used, setUsed] = useState(!forStock);
  const [error, setError] = useState('');
  const lengthRef = useRef(null);

  // Add pieces of this length with the count and destination chosen now
  const addLength = (length_mm) => {
    setError('');
    actions.add({ material_id: material.id, length_mm, quantity, used: forStock ? false : used });
    setQuantity(1);
  };

  const add = (e) => {
    e.preventDefault();
    const parsed = parseLength(length);
    if (parsed.error || parsed.mm === null) return setError(parsed.error || 'Введите длину');
    addLength(parsed.mm);
    setLength('');
    lengthRef.current?.focus();
  };

  const cuts = planned?.cuts ?? [];

  return (
    <>
      {!forStock && <h2 className="deck-title">{materialTitle(material)}</h2>}

      <form className="deck-form" onSubmit={add}>
        <LengthField
          inputRef={lengthRef}
          value={length}
          onChange={(value) => {
            setLength(value);
            setError('');
          }}
        />
        <div className="deck-field">
          <span>Штук</span>
          <Stepper value={quantity} min={1} max={200} onChange={setQuantity} label="Штук" />
        </div>
        {!forStock && (
          <div className="segmented deck-wide" role="radiogroup" aria-label="Куда пойдут">
            {[
              [true, 'В сборку'],
              [false, 'Вернуть на склад'],
            ].map(([value, title]) => (
              <button
                key={title}
                type="button"
                role="radio"
                aria-checked={used === value}
                className={used === value ? 'active' : ''}
                onClick={() => setUsed(value)}
              >
                {title}
              </button>
            ))}
          </div>
        )}
        {quick.length > 0 && (
          <div className="deck-wide">
            <QuickLengths lengths={quick} title="Часто, сразу добавить" onPick={addLength} />
          </div>
        )}
        {error && <p className="field-error deck-wide" role="alert">{error}</p>}
        <button className="btn deck-wide" type="submit" disabled={!length.trim()}>
          Добавить отрезок
        </button>
      </form>

      {lines.length > 0 && (
        <ul className="deck-lines" aria-label="Взятые отрезки">
          {lines.map((line) => {
            const short = unplaced(line);
            const same = sameLengthOf(planned, line);
            return (
              <li key={line.id} className={short ? 'has-error' : ''}>
                <div className="deck-line-text">
                  <b>{mm(line.length_mm)}</b>{' '}
                  {forStock ? (
                    <span className="muted small">на склад</span>
                  ) : (
                    <button
                      type="button"
                      className="link-button small"
                      title="Нажмите, чтобы поменять, куда пойдут куски"
                      onClick={() => actions.update(line.id, { used: !line.used })}
                    >
                      {line.used ? 'в сборку' : 'на склад'}
                    </button>
                  )}
                  {short > 0 && (
                    <div className="field-error" role="alert">
                      {short === line.quantity ? 'Не хватает' : `Не хватает ${short} из ${line.quantity}`}: нет
                      {same.length > 0 ? ' более длинной заготовки, из которой его вырезать' : ' свободной заготовки такой длины'}
                    </div>
                  )}
                  {same.length > 0 && (
                    <div className="muted small">
                      Уже на складе такой длины: {same.join(', ')} — их не режем, номер у них уже есть
                    </div>
                  )}
                </div>
                <Stepper
                  value={line.quantity}
                  min={1}
                  max={200}
                  label={`Штук по ${mm(line.length_mm)}`}
                  onChange={(value) => actions.update(line.id, { quantity: value })}
                />
                <button type="button" className="chip-remove" aria-label="Убрать" onClick={() => actions.remove(line.id)}>
                  ×
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {lines.length > 0 && (
        <div className="deck-plan">
          <h3 className="section-title">Из чего резать</h3>
          {!planState.fresh ? (
            <p className={planState.error ? 'field-error' : 'muted'}>{planState.error || 'Считаем раскрой…'}</p>
          ) : cuts.length === 0 ? (
            <p className="muted">Ни один отрезок не помещается в заготовки на складе.</p>
          ) : (
            cuts.map((c) => (
              <div key={c.item.id} className="deck-cut">
                <div className="deck-cut-head">
                  <span className="code">{c.item.code}</span> {mm(c.item.length_mm)}
                  {c.item.location?.name && <span className="muted"> · {c.item.location.name}</span>}
                  {chosen.includes(c.item.id) && <span className="muted small"> · выбрана вручную</span>}
                </div>
                <div>Куски: {piecesText(c.pieces)} мм</div>
                <div className={c.remainder_fate === 'scrap' ? 'warn' : 'muted'}>
                  Остаток {mm(c.remainder_mm)} — {REMAINDER_TEXT[c.remainder_fate]}
                  {c.kerf_loss_mm > 0 && `, пропил ${mm(c.kerf_loss_mm)}`}
                </div>
                <div className="deck-cut-actions">
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    title="Программа подберёт другую, а эта попадёт в журнал для проверки"
                    onClick={() => actions.missing(c.item)}
                  >
                    Нет на месте
                  </button>
                  <select
                    aria-label={`Взять другую вместо ${c.item.code}`}
                    value=""
                    disabled={c.options.length === 0}
                    onChange={(e) => e.target.value && actions.replace(c.item.id, Number(e.target.value))}
                  >
                    <option value="">{c.options.length === 0 ? 'Других подходящих нет' : 'Взять другую…'}</option>
                    {c.options.map((item) => (
                      <option key={item.id} value={item.id}>
                        {[item.code, mm(item.length_mm), item.location?.name].filter(Boolean).join(' · ')}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {nav}
    </>
  );
};

// Товары одного типа: −/+ у каждого, поиск, если их много
export const TypeCard = ({ title, products, quantityOf, availableOf, onSet, nav }) => {
  const [query, setQuery] = useState('');
  const shown = findProducts(products, query);

  return (
    <>
      <h2 className="deck-title">{title}</h2>
      {products.length > 6 && (
        <input
          type="search"
          className="deck-search"
          placeholder="Поиск по названию или коду"
          aria-label={`Поиск: ${title}`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      )}
      <ul className="deck-lines" aria-label={title}>
        {shown.map((p) => {
          const taken = quantityOf(p.id);
          const available = availableOf(p);
          const short = taken > available;
          return (
            <li key={p.id} className={[short && 'has-error', taken > 0 && 'taken'].filter(Boolean).join(' ')}>
              <div className="deck-line-text">
                <b>{p.name}</b>
                <div className="muted small">
                  {p.sku && `${p.sku} · `}на складе {amount(available, unitOf(p))}
                  {p.location?.name && ` · ${p.location.name}`}
                </div>
                {short && (
                  <div className="field-error" role="alert">
                    На складе только {amount(available, unitOf(p))}
                  </div>
                )}
              </div>
              <Stepper
                value={taken}
                min={0}
                max={Math.max(available, taken)}
                label={p.name}
                onChange={(value) => onSet(p.id, value)}
              />
            </li>
          );
        })}
        {shown.length === 0 && <li className="muted">Ничего не найдено</li>}
      </ul>
      {nav}
    </>
  );
};

/** What is taken, one row per line; a tap on the name goes to its card. */
export const SelectionList = ({ rows, onGo, onRemove }) =>
  rows.length === 0 ? (
    <p className="muted">Пока ничего не взято.</p>
  ) : (
    <ul className="selection-list">
      {rows.map((row) => (
        <li key={`${row.kind}${row.id}`}>
          <button type="button" className="selection-go" disabled={row.card < 0} onClick={() => onGo(row.card)}>
            <span>{row.title}</span>
            <span className="muted">{row.text}</span>
          </button>
          <button
            type="button"
            className="chip-remove"
            aria-label={`Убрать: ${row.title}`}
            onClick={() => onRemove(row.kind, row.id)}
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  );

// Полоска внизу экрана: сколько взято; по нажатию раскрывается список
export const SelectionBar = ({ rows, onGo, onRemove, finalIndex }) => {
  const [open, setOpen] = useState(false);
  const go = (index) => {
    setOpen(false);
    onGo(index);
  };

  return (
    <div className={`selection-bar${open ? ' open' : ''}`}>
      {open && (
        <div className="selection-sheet" role="region" aria-label="Выбрано">
          <SelectionList rows={rows} onGo={go} onRemove={onRemove} />
        </div>
      )}
      <div className="selection-bar-row">
        <button type="button" className="selection-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
          Выбрано: <b>{rows.length}</b> {open ? '▾' : '▴'}
        </button>
        <button type="button" className="btn btn-small" onClick={() => go(finalIndex)}>
          К итогу ↓
        </button>
      </div>
    </div>
  );
};

const cardName = (card) => (card.kind === 'material' ? materialTitle(card.material) : card.title);

// Свой порядок карточек: ↑ ↓ у каждой; сохраняется на сервере у этого работника
export const CardOrderEditor = ({ cards, busy, error, onSave, onReset, onClose }) => {
  const [keys, setKeys] = useState(() => orderKeys(cards));
  const byKey = new Map(cards.map((card) => [card.key, card]));

  return (
    <div className="order-editor" role="dialog" aria-modal="true" aria-label="Порядок карточек">
      <div className="order-editor-box">
        <h2 className="deck-title">Порядок карточек</h2>
        <p className="muted card-hint">
          Поставьте карточки в том порядке, в каком вам удобно брать. «Заказчик» всегда первая, «Итог» — последняя.
          Порядок свой у каждого работника.
        </p>
        <ol className="order-list">
          {keys.map((key, index) => {
            const card = byKey.get(key);
            return (
              <li key={key}>
                <span className="order-name">
                  {cardName(card)}
                  <span className="muted small"> · {card.kind === 'material' ? 'режется' : 'товары'}</span>
                </span>
                <button
                  type="button"
                  className="btn btn-ghost order-move"
                  aria-label={`${cardName(card)}: выше`}
                  disabled={index === 0}
                  onClick={() => setKeys(moveKey(keys, index, -1))}
                >
                  ↑
                </button>
                <button
                  type="button"
                  className="btn btn-ghost order-move"
                  aria-label={`${cardName(card)}: ниже`}
                  disabled={index === keys.length - 1}
                  onClick={() => setKeys(moveKey(keys, index, 1))}
                >
                  ↓
                </button>
              </li>
            );
          })}
        </ol>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="order-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => onSave(keys)}>
            {busy ? 'Сохраняем…' : 'Сохранить'}
          </button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={onReset}>
            Как в программе
          </button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={onClose}>
            Отмена
          </button>
        </div>
      </div>
    </div>
  );
};
