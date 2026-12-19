import { useEffect, useState } from 'react';
import { api } from '../api';
import { Stepper } from '../components/AssemblyCards';
import { ClientPicker } from '../components/Clients';
import { LengthField } from '../components/LengthField';
import { Layout } from '../components/Layout';
import { LastAction } from '../components/RecentActions';
import { AfterWarnings } from '../components/LowStock';
import { warningsAfter } from '../lowStock';
import { STATUS_LABELS } from '../labels';
import { useList } from '../hooks';
import { amount, findProducts, unitOf } from '../productOptions';
import { describeCustomer } from '../customer';
import { availableOf, commitRequest, markMissing, planRequest, restoreItem, unplacedOf } from '../assemblyDraft';
import {
  BOXES,
  STEPS,
  billRequest,
  choose,
  effectiveLines,
  extraQuantity,
  gateName,
  gateProblem,
  loadDraft2,
  newDraft2,
  progress,
  route,
  saveDraft2,
  setExtra,
  setGate,
  setOverride,
  takenLines,
  toAssemblyDraft,
  toggleTick,
} from '../assembly2';
import { cutErrorText } from '../stockCut';

const n = (value) => value.toLocaleString('ru-RU');
const mm = (value) => `${n(value)} мм`;

const NOTES = {
  not_in_catalogue: 'Нет в справочнике',
  other_colour: 'Другого цвета',
};

const errorText = (message) => {
  if (message?.startsWith('Not enough in stock')) return 'Товара на складе меньше, чем нужно. Проверьте количество.';
  if (message === 'The gate is not higher than its box') return 'Высота ворот должна быть больше короба.';
  return cutErrorText(message);
};

/** The same answer for the same question: the request as text. */
const useAnswer = (path, body) => {
  const signature = body ? JSON.stringify(body) : '';
  const [answer, setAnswer] = useState({ for: '', value: null, error: '' });
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (!signature) return undefined;
    let current = true;
    const timer = setTimeout(() => {
      api(path, { method: 'POST', body: JSON.parse(signature) })
        .then((value) => current && setAnswer({ for: signature, value, error: '' }))
        .catch((err) => current && setAnswer({ for: signature, value: null, error: errorText(err.message) }));
    }, 350);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [path, signature, refresh]);
  const fresh = Boolean(signature) && answer.for === signature;
  return {
    value: fresh ? answer.value : null,
    error: fresh ? answer.error : '',
    waiting: Boolean(signature) && !fresh,
    again: () => setRefresh((r) => r + 1),
  };
};

/**
 * Сборка 2 (проба, 16.12.2026): ворота по размерам. Шаги: клиент → ворота
 * (размеры, короб, цвет, мотор) → состав (программа считает по шаблону, можно
 * поправить и добавить аксессуары) → сбор по складу с отметками → готово.
 * Состав считает сервер (POST /gates/bill); раскрой и сохранение — те же, что у
 * «Сборки» (POST /assemblies/plan, POST /assemblies). Черновик хранится в браузере.
 */
export const Assembly2Page = () => {
  const [draft, setDraft] = useState(loadDraft2);
  const [products, reloadProducts] = useList('/products/');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(null);

  useEffect(() => saveDraft2(draft), [draft]);

  const bill = useAnswer('/gates/bill', billRequest(draft));
  const assembly = bill.value ? toAssemblyDraft(draft, bill.value) : null;
  const request = assembly ? planRequest(assembly) : null;
  const hasLines = Boolean(request && (request.materials.length > 0 || request.products.length > 0));
  const plan = useAnswer('/assemblies/plan', hasLines ? request : null);
  const lines = effectiveLines(bill.value, draft);

  const goTo = (step) => {
    setError('');
    setDraft({ ...draft, step });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const startNew = () => {
    if (!window.confirm('Начать новые ворота? Текущий список будет очищен.')) return;
    setDraft(newDraft2());
    setDone(null);
    setError('');
  };

  const finish = async () => {
    if (busy || !plan.value?.ok || !draft.customer?.id) return;
    const { done: ticked, total } = progress(route(plan.value), draft.ticked);
    if (ticked < total && !window.confirm(`Отмечено ${ticked} из ${total}. Всё взяли? Завершить сборку?`)) return;
    setBusy(true);
    setError('');
    try {
      const saved = await api('/assemblies/', { method: 'POST', body: commitRequest(assembly, plan.value, draft.customer.id) });
      setDone(saved);
      setDraft(newDraft2());
      window.scrollTo({ top: 0, behavior: 'smooth' });
      await reloadProducts();
    } catch (err) {
      setError(errorText(err.message));
      // Stock may have changed meanwhile: ask for a new layout
      plan.again();
    } finally {
      setBusy(false);
    }
  };

  // Which steps can be opened: the next one only when this one is filled in
  const reachable = [true, Boolean(draft.customer), Boolean(bill.value), Boolean(bill.value) && hasLines];

  return (
    <Layout title="Сборка 2">
      {done && <DoneCard assembly={done} onClose={() => setDone(null)} />}

      <nav className="steps" aria-label="Шаги сборки">
        {STEPS.map((step, index) => (
          <button
            key={step.key}
            type="button"
            className={index === draft.step ? 'active' : ''}
            aria-current={index === draft.step ? 'step' : undefined}
            disabled={!reachable.slice(0, index + 1).every(Boolean)}
            onClick={() => goTo(index)}
          >
            <span className="steps-number">{index + 1}</span> {step.title}
          </button>
        ))}
      </nav>

      {draft.step === 0 && <ClientStep draft={draft} setDraft={setDraft} onNext={() => goTo(1)} />}
      {draft.step === 1 && <GateStep draft={draft} setDraft={setDraft} bill={bill} onNext={() => goTo(2)} />}
      {draft.step === 2 && (
        <ListStep
          draft={draft}
          setDraft={setDraft}
          bill={bill}
          lines={lines}
          plan={plan}
          products={products}
          onNext={() => goTo(3)}
        />
      )}
      {draft.step === 3 && (
        <RouteStep draft={draft} setDraft={setDraft} plan={plan} busy={busy} error={error} onFinish={finish} />
      )}

      <div className="assembly2-foot">
        <span className="muted small">{gateName(draft)}{draft.customer && ` · ${draft.customer.name}`}</span>
        <button type="button" className="btn btn-ghost btn-small" onClick={startNew}>
          Новые ворота
        </button>
      </div>
    </Layout>
  );
};

// Шаг 1. Для кого: найти клиента или добавить нового
const ClientStep = ({ draft, setDraft, onNext }) => (
  <section className="card">
    <h2>Для кого ворота</h2>
    {draft.customer ? (
      <>
        <p>
          <b>{describeCustomer(draft.customer)}</b>
        </p>
        <div className="result-actions">
          <button type="button" className="btn" onClick={onNext}>
            Дальше: ворота →
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => setDraft({ ...draft, customer: null })}>
            Другой клиент
          </button>
        </div>
      </>
    ) : (
      <>
        <p className="muted card-hint">Найдите клиента по телефону или имени. Нет в списке — «+ Новый клиент».</p>
        <ClientPicker onPick={(customer) => setDraft({ ...draft, customer, step: 1 })} />
      </>
    )}
  </section>
);

const Segmented = ({ label, options, value, onChange }) => (
  <div className="segmented" role="radiogroup" aria-label={label}>
    {options.map(([option, title]) => (
      <button
        key={option}
        type="button"
        role="radio"
        aria-checked={value === option}
        className={value === option ? 'active' : ''}
        onClick={() => onChange(option)}
      >
        {title}
      </button>
    ))}
  </div>
);

// Шаг 2. Какие ворота: размеры, короб, ламель, цвет, мотор
const GateStep = ({ draft, setDraft, bill, onNext }) => {
  const gate = draft.gate;
  const set = (changes) => setDraft(setGate(draft, changes));
  const problem = gateProblem(draft);
  return (
    <section className="card">
      <h2>Роллетные гаражные ворота</h2>
      <div className="gate-fields">
        <LengthField label="Ширина проёма" value={gate.width} onChange={(width) => set({ width })} />
        <LengthField label="Высота проёма" value={gate.height} onChange={(height) => set({ height })} />
        <div className="gate-field">
          <span>Короб</span>
          <Segmented
            label="Короб"
            options={BOXES.map((box) => [box, `${box * 10}`])}
            value={gate.box}
            onChange={(box) => set({ box })}
          />
        </div>
        <label>
          Высота ламели, мм
          <input
            type="number"
            inputMode="numeric"
            value={gate.slat}
            min={20}
            max={200}
            onChange={(e) => set({ slat: e.target.value })}
          />
        </label>
        <label>
          Цвет
          <select value={gate.colour} onChange={(e) => set({ colour: e.target.value })}>
            <option value="">— любой —</option>
            {(bill.value?.colours ?? []).map((colour) => (
              <option key={colour} value={colour}>
                цвет {colour}
              </option>
            ))}
          </select>
        </label>
        <div className="gate-field">
          <span>Открывание</span>
          <Segmented
            label="Открывание"
            options={[['motor', 'Мотор'], ['manual', 'Вручную']]}
            value={gate.opening}
            onChange={(opening) => set({ opening })}
          />
        </div>
      </div>

      {problem ? (
        <p className="muted">{problem}</p>
      ) : bill.error ? (
        <p className="field-error">{bill.error}</p>
      ) : bill.value ? (
        <p className="muted">
          Ламелей: <b>{bill.value.slats}</b>. Мотор пока выбирается вручную на следующем шаге (по весу ворот — позже).
        </p>
      ) : (
        <p className="muted">Считаем…</p>
      )}
      <button type="button" className="btn form-submit" disabled={!bill.value} onClick={onNext}>
        Дальше: состав →
      </button>
    </section>
  );
};

// Шаг 3. Из чего ворота: программа посчитала, работник поправляет
const ListStep = ({ draft, setDraft, bill, lines, plan, products, onNext }) => {
  const [adding, setAdding] = useState(false);
  if (!bill.value) return <section className="card"><p className="muted">{bill.error || 'Считаем состав…'}</p></section>;

  const present = lines.filter((l) => l.chosen);
  const absent = lines.filter((l) => !l.chosen);
  const shortOf = (line) => {
    if (!plan.value || line.removed) return '';
    if (line.kind === 'material') {
      const short = unplacedOf(plan.value, { material_id: line.chosen.id, length_mm: line.length_mm, used: true, quantity: line.quantity });
      return short > 0 ? `Не хватает ${short} из ${line.quantity}: нет заготовки такой длины` : '';
    }
    const available = availableOf(plan.value, line.chosen.id);
    return available !== null && available < line.quantity ? `На складе только ${amount(available, line.chosen.unit)}` : '';
  };

  const lineRow = (line) => (
    <li key={line.role} className={[line.removed && 'removed', shortOf(line) && 'has-error'].filter(Boolean).join(' ')}>
      <div className="deck-line-text">
        <b>{line.title}</b>
        {line.length_mm && <span> — {mm(line.length_mm)}</span>}
        {line.note && <span className="warn small"> · {NOTES[line.note]}</span>}
        {line.candidates.length > 1 && !line.removed ? (
          <select
            aria-label={`Что взять: ${line.title}`}
            value={line.chosen.id}
            onChange={(e) => setDraft(choose(draft, line.role, Number(e.target.value)))}
          >
            {line.candidates.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        ) : (
          <div className="muted small">{line.chosen.name}</div>
        )}
        {shortOf(line) && <div className="field-error" role="alert">{shortOf(line)}</div>}
      </div>
      {line.removed ? (
        <button type="button" className="btn btn-ghost btn-small" onClick={() => setDraft(setOverride(draft, line.role, { removed: false }))}>
          Вернуть
        </button>
      ) : (
        <>
          <Stepper
            value={line.quantity}
            min={0}
            max={500}
            label={`Сколько: ${line.title}`}
            onChange={(quantity) => setDraft(setOverride(draft, line.role, { quantity }))}
          />
          <button
            type="button"
            className="chip-remove"
            aria-label={`Убрать: ${line.title}`}
            onClick={() => setDraft(setOverride(draft, line.role, { removed: true }))}
          >
            ×
          </button>
        </>
      )}
    </li>
  );

  const productOf = (id) => products.find((p) => p.id === id);

  return (
    <section className="card">
      <h2>Состав: {gateName(draft)}</h2>
      <p className="muted card-hint">
        Программа посчитала по шаблону. Поменяйте, что нужно: другое изделие — в списке, количество — кнопками − +, × убирает строку.
      </p>

      <h3 className="section-title">Профили — резать</h3>
      <ul className="deck-lines gate-lines">{present.filter((l) => l.kind === 'material').map(lineRow)}</ul>
      <h3 className="section-title">Комплектующие</h3>
      <ul className="deck-lines gate-lines">{present.filter((l) => l.kind === 'product').map(lineRow)}</ul>

      <h3 className="section-title">Аксессуары</h3>
      {draft.extras.length > 0 && (
        <ul className="deck-lines gate-lines">
          {draft.extras.map((extra) => {
            const product = productOf(extra.product_id);
            return (
              <li key={extra.product_id}>
                <div className="deck-line-text">
                  <b>{product?.name ?? `Товар №${extra.product_id}`}</b>
                  <div className="muted small">на складе {amount(product?.quantity ?? 0, unitOf(product))}</div>
                </div>
                <Stepper
                  value={extra.quantity}
                  min={0}
                  max={500}
                  label={product?.name ?? 'Аксессуар'}
                  onChange={(quantity) => setDraft(setExtra(draft, extra.product_id, quantity))}
                />
              </li>
            );
          })}
        </ul>
      )}
      {adding ? (
        <AccessoryPicker draft={draft} setDraft={setDraft} products={products} onClose={() => setAdding(false)} />
      ) : (
        <button type="button" className="btn btn-ghost" onClick={() => setAdding(true)}>
          + Добавить аксессуар
        </button>
      )}

      {absent.length > 0 && (
        <p className="muted small absent-lines">
          Нет в справочнике (по шаблону нужны, но такого товара на складе не заведено): {absent.map((l) => `${l.title} × ${l.quantity}`).join(', ')}.
        </p>
      )}

      {plan.waiting && <p className="muted">Проверяем склад…</p>}
      {plan.error && <p className="field-error">{plan.error}</p>}
      {plan.value && !plan.value.ok && <p className="field-error">Не всего хватает на складе — строки отмечены красным.</p>}
      <button type="button" className="btn form-submit" disabled={takenLines(lines).length + draft.extras.length === 0} onClick={onNext}>
        Дальше: сбор по складу →
      </button>
    </section>
  );
};

// «+ Добавить аксессуар»: поиск по товарам и количество кнопками − +
const AccessoryPicker = ({ draft, setDraft, products, onClose }) => {
  const [query, setQuery] = useState('');
  const shown = findProducts(products, query).slice(0, 30);
  return (
    <div className="accessory-picker">
      <div className="clients-head">
        <input
          type="search"
          className="deck-search"
          placeholder="Название или код"
          aria-label="Найти аксессуар"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button type="button" className="btn" onClick={onClose}>
          Готово
        </button>
      </div>
      <ul className="deck-lines gate-lines">
        {shown.map((p) => (
          <li key={p.id} className={extraQuantity(draft, p.id) > 0 ? 'taken' : ''}>
            <div className="deck-line-text">
              <b>{p.name}</b>
              <div className="muted small">на складе {amount(p.quantity ?? 0, unitOf(p))}</div>
            </div>
            <Stepper
              value={extraQuantity(draft, p.id)}
              min={0}
              max={Math.max(p.quantity ?? 0, extraQuantity(draft, p.id))}
              label={p.name}
              onChange={(quantity) => setDraft(setExtra(draft, p.id, quantity))}
            />
          </li>
        ))}
        {shown.length === 0 && <li className="muted">Ничего не найдено</li>}
      </ul>
    </div>
  );
};

// Шаг 4. Маршрут по складу: что где взять и что отрезать; отметки — по мере сбора
const RouteStep = ({ draft, setDraft, plan, busy, error, onFinish }) => {
  if (!plan.value) return <section className="card"><p className="muted">{plan.error || 'Считаем раскрой…'}</p></section>;
  const groups = route(plan.value);
  const { done, total } = progress(groups, draft.ticked);
  return (
    <section className="card">
      <h2>Сбор по складу</h2>
      <p className="muted card-hint">
        Идите по списку, отмечайте, что взяли. Трубы нет на месте — «Нет на месте» (или нажмите её номер), программа подберёт другую.
      </p>
      <div className="route-progress" role="status">
        Взято <b>{done}</b> из <b>{total}</b>
        <progress value={done} max={total || 1} />
      </div>

      {groups.map((group) => (
        <div key={group.place} className="route-place">
          <h3 className="section-title">{group.place}</h3>
          <ul className="route-steps">
            {group.steps.map((step) => {
              const ticked = draft.ticked.includes(step.key);
              return (
                <li key={step.key} className={[ticked && 'ticked', step.short && 'has-error'].filter(Boolean).join(' ')}>
                  <label className="route-check">
                    <input type="checkbox" checked={ticked} onChange={() => setDraft(toggleTick(draft, step.key))} />
                    <span>
                      <b>{step.title}</b>
                      <span className="route-detail">{step.detail}</span>
                      {step.rest && <span className="muted small">{step.rest}</span>}
                      {step.kind === 'cut' && step.items.length > 1 && (
                        <span className="route-items">
                          {step.items.map((item) => (
                            <button
                              key={item.id}
                              type="button"
                              className="code route-item"
                              title="Нажмите, если этой трубы нет на месте"
                              disabled={ticked}
                              onClick={(e) => {
                                e.preventDefault();
                                if (window.confirm(`${item.code} нет на месте? Программа подберёт другую, эта попадёт в журнал.`))
                                  setDraft(markMissing(draft, item));
                              }}
                            >
                              {item.code}
                            </button>
                          ))}
                        </span>
                      )}
                      {step.short && <span className="field-error">Не хватает на складе</span>}
                    </span>
                  </label>
                  {step.kind === 'cut' && !ticked && step.items.length === 1 && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      title="Программа подберёт другую, а эта попадёт в журнал для проверки"
                      onClick={() => setDraft(markMissing(draft, step.items[0]))}
                    >
                      Нет на месте
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}

      {draft.missing.length > 0 && (
        <p className="small">
          Нет на месте:{' '}
          {draft.missing.map((m) => (
            <span key={m.id} className="missing-item">
              <span className="code">{m.code}</span>
              <button
                type="button"
                className="chip-remove"
                aria-label={`${m.code} нашлась`}
                onClick={() => setDraft(restoreItem(draft, m.id))}
              >
                ×
              </button>
            </span>
          ))}{' '}
          <span className="muted">— попадут в журнал для проверки.</span>
        </p>
      )}
      {plan.error && <p className="field-error">{plan.error}</p>}
      <AfterWarnings lines={warningsAfter(plan.value)} />
      {!plan.value.ok && <p className="field-error">Не всего хватает на складе — вернитесь к составу и поправьте.</p>}
      {!draft.customer?.id && <p className="field-error">Выберите клиента на первом шаге.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <button
        type="button"
        className="btn form-submit"
        disabled={busy || !plan.value.ok || !draft.customer?.id}
        onClick={onFinish}
      >
        {busy ? 'Сохраняем…' : 'Завершить сборку'}
      </button>
    </section>
  );
};

// Готово: номера новых кусков и что списано
const DoneCard = ({ assembly, onClose }) => (
  <section className="card assembly-done" role="status">
    <div className="card-head">
      <h2>
        Сборка №{assembly.id} завершена{assembly.name && `: ${assembly.name}`}
      </h2>
      <button type="button" className="btn btn-ghost" onClick={onClose}>
        Скрыть
      </button>
    </div>
    {assembly.customer && <p>Клиент: {describeCustomer(assembly.customer)}</p>}
    {assembly.cuts.some((cut) => cut.results.some((r) => r.status === 'in_stock')) && (
      <p className="muted small">Подпишите номера на кусках, которые возвращаются на склад.</p>
    )}
    {assembly.cuts.map((cut) => (
      <div key={cut.id} className="assembly-done-cut">
        <div>
          Из <span className="code">{cut.source_item.code}</span>:
        </div>
        <ul className="assembly-pieces">
          {cut.results.map((r) => (
            <li key={r.id}>
              <span className="code">{r.code}</span> {mm(r.length_mm)}{' '}
              <span className={`status status-${r.status}`}>{STATUS_LABELS[r.status] || r.status}</span>
            </li>
          ))}
        </ul>
      </div>
    ))}
    {assembly.goods.length > 0 && (
      <ul className="assembly-goods">
        {assembly.goods.map((g) => (
          <li key={g.product.id}>
            {g.product.name} — {amount(g.quantity, unitOf(g.product))}
          </li>
        ))}
      </ul>
    )}
    <LastAction trigger={assembly} />
  </section>
);
