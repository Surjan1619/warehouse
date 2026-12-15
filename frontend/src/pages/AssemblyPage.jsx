import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { CardNav, CardOrderEditor, MaterialCard, SelectionBar, SelectionList, TypeCard } from '../components/AssemblyCards';
import { Layout } from '../components/Layout';
import { Messages } from '../components/Messages';
import { LastAction } from '../components/RecentActions';
import { STATUS_LABELS } from '../labels';
import { useList } from '../hooks';
import { amount, unitOf } from '../productOptions';
import {
  addCut,
  allLinesValid,
  availableOf,
  commitRequest,
  goodsQuantity,
  hasChoice,
  isEmpty,
  loadDraft,
  markMissing,
  newDraft,
  planRequest,
  planSignature,
  removeLine,
  replaceItem,
  replacementOptions,
  resetChoice,
  restoreItem,
  saveDraft,
  setGoodsQuantity,
  totals,
  unplacedOf,
  updateLine,
} from '../assemblyDraft';
import { applyOrder, cardAt, deckCards, linesOf, piecesText, selectionRows, settleOffset } from '../assemblyDeck';
import {
  changes,
  createBody,
  describeCustomer,
  emptyCustomer,
  fromServer,
  isComplete,
  localPhone,
  missingFields,
  searchQuery,
} from '../customer';

const n = (value) => value.toLocaleString('ru-RU');
const mm = (value) => `${n(value)} мм`;

// Server messages a worker may see here, in Russian
const translate = (message) => {
  if (!message) return '';
  if (message.startsWith('Not enough in stock')) return 'Товара на складе меньше, чем нужно. Проверьте количество.';
  if (message.includes('refresh the plan') || message.includes('cannot be cut'))
    return 'Пока вы собирали, одну из заготовок уже взяли. Раскрой пересчитан — проверьте его и завершите ещё раз.';
  if (message.startsWith('Pieces do not fit')) return 'Куски не помещаются в заготовку. Раскрой пересчитан — проверьте его.';
  if (message.startsWith('A piece marked as missing'))
    return 'Заготовка отмечена как «нет на месте», но стоит в раскрое. Раскрой пересчитан — проверьте его.';
  if (message === 'Stock item not found') return 'Одной из отмеченных заготовок больше нет в базе. Уберите её из списка «Нет на месте».';
  if (message.startsWith('Too many pieces')) return 'Слишком много кусков одного материала: не больше 200.';
  if (message === 'A customer with this phone already exists')
    return 'Заказчик с таким телефоном уже есть. Сотрите последнюю цифру телефона и наберите её снова — программа подставит его.';
  if (message === 'Invalid phone number') return 'Проверьте телефон заказчика: нужно от 6 до 15 цифр.';
  if (message === 'Customer not found')
    return 'Этого заказчика больше нет в базе. Нажмите «Другой заказчик» и введите его заново.';
  return message;
};

// Заказчик: телефон первым — по нему находится уже известный заказчик
const CustomerCard = ({ customer, onChange, disabled }) => {
  const [found, setFound] = useState([]);
  // The query the suggestions were found for; others are stale
  const [foundFor, setFoundFor] = useState('');
  const query = searchQuery(customer);
  const set = (field) => (e) => onChange({ ...customer, [field]: e.target.value });

  useEffect(() => {
    if (!query) return undefined;
    let current = true;
    const timer = setTimeout(() => {
      api(`/customers/?q=${encodeURIComponent(query)}`)
        .then((result) => {
          if (!current) return;
          setFound(result);
          setFoundFor(query);
          // The whole number typed belongs to a known customer: take it without a tap
          const same = result.find((c) => c.phone === localPhone(query));
          if (same) onChange(fromServer(same));
        })
        .catch(() => {});
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
    // onChange changes on every render; the search depends on the query only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  const suggestions = query && foundFor === query ? found : [];
  const missing = missingFields(customer);
  const company = customer.kind === 'company';

  return (
    <>
      <div className="card-head">
        <h2 className="deck-title">Заказчик</h2>
        {customer.id !== null && (
          <button type="button" className="btn btn-ghost btn-small" disabled={disabled} onClick={() => onChange(emptyCustomer())}>
            Другой заказчик
          </button>
        )}
      </div>
      {customer.id !== null && <p className="muted card-hint">Заказчик из базы. Если что-то изменилось, исправьте — сохранится при завершении.</p>}

      <div className="customer-fields">
        <label>
          Телефон
          <input
            type="tel"
            inputMode="tel"
            autoComplete="off"
            value={customer.phone}
            placeholder="091 12 34 56"
            maxLength={30}
            disabled={disabled}
            onChange={set('phone')}
          />
        </label>

        {suggestions.length > 0 && (
          <ul className="customer-suggestions" aria-label="Найденные заказчики">
            {suggestions.slice(0, 5).map((c) => (
              <li key={c.id}>
                <button type="button" disabled={disabled} onClick={() => onChange(fromServer(c))}>
                  {describeCustomer(c)}
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className="segmented" role="radiogroup" aria-label="Кто заказчик">
          {[['person', 'Клиент'], ['company', 'Компания']].map(([kind, title]) => (
            <button
              key={kind}
              type="button"
              role="radio"
              aria-checked={customer.kind === kind}
              className={customer.kind === kind ? 'active' : ''}
              disabled={disabled}
              onClick={() => onChange({ ...customer, kind })}
            >
              {title}
            </button>
          ))}
        </div>

        <label>
          {company ? 'Название компании' : 'Имя'}
          <input type="text" value={customer.name} maxLength={150} disabled={disabled} onChange={set('name')} />
        </label>
        <label>
          Адрес
          <input type="text" value={customer.address} maxLength={300} disabled={disabled} onChange={set('address')} />
        </label>
        <label>
          Примечание
          <input type="text" value={customer.note} maxLength={500} disabled={disabled} onChange={set('note')} />
        </label>
      </div>

      {missing.length > 0 && <p className="muted card-hint">Заполните: {missing.join(', ')}.</p>}
    </>
  );
};

// How long scrolling must have stopped before the page settles on a card
const SETTLE_DELAY_MS = 200;

/**
 * The page is the only thing that scrolls. This keeps `current` (the card on
 * screen) up to date and, once the worker has let go and scrolling has
 * stopped with the edge between two cards on screen, brings one of them into
 * place (settleOffset in assemblyDeck.js). It never moves the page while a
 * finger is on the screen, while a field is being typed in (the keyboard is
 * open), while the page is moving by itself, or when only a tap happened.
 */
const useDeckScroll = (deckRef, setCurrent, state) => {
  useEffect(() => {
    let frame = 0;
    let timer = 0;
    let touching = false;
    let moved = false;
    const slides = () => [...(deckRef.current?.children ?? [])];
    // The bar at the bottom covers the end of the screen
    const screen = () => window.innerHeight - (document.querySelector('.selection-bar')?.offsetHeight ?? 0);

    const settle = () => {
      timer = 0;
      if (touching || state.current.paused || performance.now() < state.current.autoUntil) return;
      if (document.activeElement?.matches('input, select, textarea')) return;
      const offset = settleOffset(
        slides().map((slide) => slide.getBoundingClientRect()),
        screen(),
      );
      if (offset === 0) return;
      state.current.autoUntil = performance.now() + 700;
      window.scrollBy({ top: offset, behavior: 'smooth' });
    };
    const settleLater = () => {
      clearTimeout(timer);
      timer = setTimeout(settle, SETTLE_DELAY_MS);
    };
    const update = () => {
      frame = 0;
      setCurrent(cardAt(slides().map((slide) => slide.getBoundingClientRect().top), window.innerHeight / 3));
    };

    const onScroll = () => {
      if (!frame) frame = requestAnimationFrame(update);
      moved = true;
      settleLater();
    };
    const onTouchStart = () => {
      touching = true;
      moved = false;
      clearTimeout(timer);
    };
    const onTouchEnd = () => {
      touching = false;
      // A tap (a button, a field) is not a scroll: nothing to settle
      if (moved) settleLater();
    };

    const options = { passive: true };
    window.addEventListener('scroll', onScroll, options);
    window.addEventListener('touchstart', onTouchStart, options);
    window.addEventListener('touchend', onTouchEnd, options);
    window.addEventListener('touchcancel', onTouchEnd, options);
    return () => {
      window.removeEventListener('scroll', onScroll, options);
      window.removeEventListener('touchstart', onTouchStart, options);
      window.removeEventListener('touchend', onTouchEnd, options);
      window.removeEventListener('touchcancel', onTouchEnd, options);
      clearTimeout(timer);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [deckRef, setCurrent, state]);
};

/**
 * Сборка: всё, что берётся со склада для одного изделия (например, ворот), — колода
 * карточек для телефона. Первая — заказчик, дальше по одной на каждый материал
 * (длины вводит работник, раскрой считает сервер: POST /assemblies/plan), потом по
 * одной на каждый тип товаров (−/+), последняя — итог и «Собрать». Карточки
 * листаются вниз вместе со страницей (своей прокрутки у карточек нет, чтобы
 * длинная карточка не перехватывала жест); остановились между карточками —
 * страница доезжает до одной из них (useDeckScroll). Полоска внизу показывает,
 * сколько взято. Пока сборка не
 * завершена, склад не меняется: черновик хранится в браузере. Завершение выполняет
 * все резки и списания одной транзакцией (POST /assemblies).
 */
export const AssemblyPage = () => {
  const [materials, , materialsError] = useList('/materials/');
  const [products, reloadProducts, productsError] = useList('/products/');
  const [draft, setDraftState] = useState(loadDraft);
  const [plan, setPlan] = useState(null);
  // Signature of the draft the plan was made for; a plan for another draft is stale
  const [planFor, setPlanFor] = useState('');
  const [planError, setPlanError] = useState('');
  // Bumped to ask for a new layout of the same draft (after a failed finish)
  const [refresh, setRefresh] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // The assembly just finished, shown until a new one is started
  const [done, setDone] = useState(null);
  const deckRef = useRef(null);
  const [current, setCurrent] = useState(0);

  // paused: the page must not move by itself (the order window is open);
  // autoUntil: the page is moving by itself until then (a button pressed)
  const scrollState = useRef({ paused: false, autoUntil: 0 });
  useDeckScroll(deckRef, setCurrent, scrollState);
  // The worker's own order of the cards, kept on the server; empty: the program's order
  const [order, setOrder] = useState([]);
  const [editingOrder, setEditingOrder] = useState(false);
  const [orderBusy, setOrderBusy] = useState(false);
  const [orderError, setOrderError] = useState('');

  useEffect(() => {
    let current = true;
    api('/assemblies/card-order')
      .then((result) => current && setOrder(result.keys))
      // Without it the program's order is used: the page works all the same
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    scrollState.current.paused = editingOrder;
  }, [editingOrder]);

  const saveOrder = async (keys) => {
    setOrderBusy(true);
    setOrderError('');
    try {
      const result = await api('/assemblies/card-order', { method: 'PUT', body: { keys } });
      setOrder(result.keys);
      setEditingOrder(false);
    } catch (err) {
      setOrderError(`Не удалось сохранить порядок: ${err.message}`);
    } finally {
      setOrderBusy(false);
    }
  };

  // Whatever changed it, the draft on screen is the one kept in the browser
  useEffect(() => saveDraft(draft), [draft]);

  const setDraft = (next) => {
    setDraftState(next);
    setConfirming(false);
    setError('');
  };

  // From the latest draft: a found customer may arrive while the worker is still typing
  const setCustomer = (customer) => {
    setDraftState((previous) => ({ ...previous, customer }));
    setError('');
  };

  // A new customer is created, a corrected one updated; returns the id to finish with
  const saveCustomer = async () => {
    const { customer } = draft;
    if (customer.id === null) {
      const saved = await api('/customers/', { method: 'POST', body: createBody(customer) });
      setCustomer(fromServer(saved));
      return saved.id;
    }
    const corrected = changes(customer);
    if (corrected) {
      const saved = await api(`/customers/${customer.id}`, { method: 'PATCH', body: corrected });
      setCustomer(fromServer(saved));
    }
    return customer.id;
  };

  const signature = planSignature(draft);
  const request = planRequest(draft);
  const hasLines = request.materials.length > 0 || request.products.length > 0;

  // Ask the server for the layout whenever the question changes; a short pause
  // lets the worker finish typing a number first
  useEffect(() => {
    if (!hasLines) return undefined;
    let current = true;
    const timer = setTimeout(() => {
      api('/assemblies/plan', { method: 'POST', body: JSON.parse(signature) })
        .then((result) => {
          if (!current) return;
          setPlan(result);
          setPlanFor(signature);
          setPlanError('');
        })
        .catch((err) => current && setPlanError(translate(err.message)));
    }, 350);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [signature, hasLines, refresh]);

  const fresh = hasLines && plan !== null && planFor === signature;
  const customerReady = isComplete(draft.customer);
  const ready = fresh && plan.ok && allLinesValid(draft) && customerReady;

  const cards = applyOrder(deckCards(materials, products, draft), order);
  const finalIndex = cards.length - 1;
  const rows = selectionRows(draft, cards, materials, products);
  const sum = totals(draft);

  const productOf = (id) => products.find((p) => p.id === id);
  // What the plan knows is newer than the list loaded with the page
  const availableFor = (product) => (fresh ? availableOf(plan, product.id) : null) ?? product.quantity ?? 0;
  const plannedOf = (materialId) => {
    const planned = fresh ? plan.materials.find((m) => m.material.id === materialId) : null;
    return planned && { ...planned, cuts: planned.cuts.map((c) => ({ ...c, options: replacementOptions(planned, c) })) };
  };
  const hasProblem = (card) =>
    fresh &&
    linesOf(draft, card).some((line) =>
      card.kind === 'material'
        ? unplacedOf(plan, line) > 0
        : line.quantity > availableFor(productOf(line.product_id) ?? { id: line.product_id }),
    );
  const problemIndex = cards.findIndex(hasProblem);

  // The page is the only thing that scrolls: a card inside a scrolling deck
  // took the swipes for itself once it grew long. Go to a card by scrolling the page.
  const goTo = (index) => {
    const slide = deckRef.current?.children[Math.max(index, 0)];
    if (!slide) return;
    // The page is moving by itself: no settling on the way
    scrollState.current.autoUntil = performance.now() + 1200;
    slide.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const resetPlan = () => {
    setPlan(null);
    setPlanFor('');
  };

  const startNew = () => {
    if (!isEmpty(draft) && !window.confirm('Начать новую сборку? Текущий список будет очищен.')) return;
    setDraft(newDraft());
    resetPlan();
    setDone(null);
    goTo(0);
  };

  const finish = async () => {
    if (busy || !ready) return;
    setBusy(true);
    setError('');
    try {
      const customerId = await saveCustomer();
      const assembly = await api('/assemblies/', { method: 'POST', body: commitRequest(draft, plan, customerId) });
      setDone(assembly);
      // A new key: the next assembly must not be mistaken for a repeat of this one
      setDraft(newDraft());
      resetPlan();
      window.scrollTo({ top: 0, behavior: 'smooth' });
      await reloadProducts();
    } catch (err) {
      setError(translate(err.message));
      setConfirming(false);
      // Stock may have changed meanwhile: ask for a new layout
      resetPlan();
      setRefresh((r) => r + 1);
      await reloadProducts().catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const cutActions = {
    add: (line) => setDraft(addCut(draft, line)),
    update: (id, change) => setDraft(updateLine(draft, 'cuts', id, change)),
    remove: (id) => setDraft(removeLine(draft, 'cuts', id)),
    missing: (item) => setDraft(markMissing(draft, item)),
    replace: (itemId, replacementId) => setDraft(replaceItem(draft, itemId, replacementId)),
  };
  const removeRow = (kind, id) => setDraft(removeLine(draft, kind, id));

  const navOf = (index, taken) => <CardNav index={index} count={cards.length} taken={taken} onGo={goTo} />;

  const slide = (card, index) => {
    if (card.kind === 'customer') {
      return (
        <>
          <CustomerCard customer={draft.customer} onChange={setCustomer} disabled={busy} />
          <div className="customer-fields deck-assembly">
            <label>
              Что собираем
              <input
                type="text"
                value={draft.name}
                placeholder="Например: ворота 3 × 2,7 м"
                maxLength={150}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
            </label>
            <label>
              Примечание к сборке
              <input type="text" value={draft.note} maxLength={500} onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
            </label>
          </div>
          {materials.length === 0 && (
            <p className="muted card-hint">
              Материалов нет. Добавьте их в <Link to="/catalog">справочниках</Link>.
            </p>
          )}
          <div className="deck-buttons">
            <button type="button" className="btn btn-ghost" onClick={startNew} disabled={busy}>
              Новая сборка
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setOrderError('');
                setEditingOrder(true);
              }}
            >
              Порядок карточек
            </button>
          </div>
          {navOf(index, customerReady)}
        </>
      );
    }
    if (card.kind === 'material') {
      return (
        <MaterialCard
          material={card.material}
          lines={linesOf(draft, card)}
          planned={plannedOf(card.material.id)}
          planState={{ fresh, error: planError }}
          chosen={draft.chosen}
          unplaced={(line) => (fresh ? unplacedOf(plan, line) : 0)}
          actions={cutActions}
          nav={navOf(index, linesOf(draft, card).length > 0)}
        />
      );
    }
    if (card.kind === 'type') {
      return (
        <TypeCard
          title={card.title}
          products={card.products}
          quantityOf={(id) => goodsQuantity(draft, id)}
          availableOf={availableFor}
          onSet={(id, quantity) => setDraft(setGoodsQuantity(draft, id, quantity))}
          nav={navOf(index, linesOf(draft, card).length > 0)}
        />
      );
    }
    return (
      <>
        <h2 className="deck-title">Итог{draft.name.trim() && `: ${draft.name.trim()}`}</h2>
        {customerReady && <p className="muted">Заказчик: {describeCustomer(draft.customer)}</p>}
        <SelectionList rows={rows} onGo={goTo} onRemove={removeRow} />

        {(sum.materials.size > 0 || sum.goods > 0) && (
          <div className="cut-summary">
            {[...sum.materials].map(([id, t]) => (
              <div key={id}>
                {materials.find((m) => m.id === id)?.name ?? `Материал №${id}`}: <b>{t.pieces} шт.</b>, {mm(t.length_mm)}
                {t.used_mm !== t.length_mm && <span className="muted"> (в сборку {mm(t.used_mm)})</span>}
              </div>
            ))}
            {sum.goods > 0 && (
              <div>
                Товаров: <b>{draft.goods.length} наим.</b>
              </div>
            )}
          </div>
        )}

        {(draft.missing.length > 0 || hasChoice(draft)) && (
          <div className="item-choice-notes">
            {draft.missing.length > 0 && (
              <div>
                <b>Нет на месте:</b>{' '}
                {draft.missing.map((m) => (
                  <span key={m.id} className="missing-item">
                    <span className="code">{m.code}</span>
                    <button
                      type="button"
                      className="chip-remove"
                      title="Нашлась — снова можно резать"
                      aria-label={`${m.code} нашлась`}
                      onClick={() => setDraft(restoreItem(draft, m.id))}
                    >
                      ×
                    </button>
                  </span>
                ))}
                <div className="small muted">
                  Эти заготовки не будут резаться. При завершении сборки они попадут в журнал для проверки.
                </div>
              </div>
            )}
            {hasChoice(draft) && (
              <button type="button" className="btn btn-ghost btn-small" onClick={() => setDraft(resetChoice(draft))}>
                Подобрать заново
              </button>
            )}
          </div>
        )}

        {!customerReady && (
          <p className="field-error">
            Укажите заказчика: {missingFields(draft.customer).join(', ')}.{' '}
            <button type="button" className="link-button" onClick={() => goTo(0)}>
              К заказчику ↑
            </button>
          </p>
        )}
        {!allLinesValid(draft) && <p className="field-error">Заполните длину и количество во всех строках.</p>}
        {hasLines && !fresh && <p className={planError ? 'field-error' : 'muted'}>{planError || 'Считаем раскрой…'}</p>}
        {fresh && !plan.ok && (
          <p className="field-error">
            Материала или товара не хватает.{' '}
            {problemIndex >= 0 && (
              <button type="button" className="link-button" onClick={() => goTo(problemIndex)}>
                Показать ↑
              </button>
            )}
          </p>
        )}
        {error && <p className="error" role="alert">{error}</p>}

        {confirming && ready ? (
          <Summary plan={plan} draft={draft} busy={busy} onConfirm={finish} onBack={() => setConfirming(false)} />
        ) : (
          <button type="button" className="btn form-submit deck-submit" disabled={!ready || busy} onClick={() => setConfirming(true)}>
            Собрать
          </button>
        )}
        {navOf(index, false)}
      </>
    );
  };

  return (
    <Layout title="Сборка">
      <Messages error={materialsError || productsError} />

      {done && <DoneCard assembly={done} onClose={() => setDone(null)} />}

      <div className="deck" ref={deckRef} aria-label="Карточки сборки">
        {cards.map((card, index) => (
          <section
            key={card.key}
            className="deck-slide"
            aria-current={index === current ? 'step' : undefined}
            aria-label={`Карточка ${index + 1} из ${cards.length}`}
          >
            <div className={`card deck-card${hasProblem(card) ? ' has-problem' : ''}`}>{slide(card, index)}</div>
          </section>
        ))}
      </div>

      <SelectionBar rows={rows} onGo={goTo} onRemove={removeRow} finalIndex={finalIndex} />

      {editingOrder && (
        <CardOrderEditor
          cards={cards}
          busy={orderBusy}
          error={orderError}
          onSave={saveOrder}
          onReset={() => saveOrder([])}
          onClose={() => setEditingOrder(false)}
        />
      )}
    </Layout>
  );
};

// Итог перед подтверждением: что будет разрезано, получено, возвращено и списано
const Summary = ({ plan, draft, busy, onConfirm, onBack }) => {
  const cuts = plan.materials.flatMap((m) => m.cuts.map((c) => ({ ...c, material: m.material })));
  const pieces = cuts.flatMap((c) => c.pieces);
  const usedPieces = pieces.filter((p) => p.used);
  const keptPieces = pieces.filter((p) => !p.used);
  const kept = cuts.filter((c) => c.remainder_fate === 'stock');
  const scrap = cuts.filter((c) => c.remainder_fate === 'scrap');
  const usedLength = usedPieces.reduce((s, p) => s + p.length_mm, 0);
  const name = draft.name.trim();

  return (
    <div className="assembly-summary" role="region" aria-label="Итог сборки">
      <h3>Проверьте перед завершением{name && `: ${name}`}</h3>
      <ul>
        <li>
          <b>Заказчик:</b> {describeCustomer(draft.customer)}
        </li>
        {cuts.length > 0 && (
          <li>
            <b>Разрезать заготовки ({cuts.length}):</b>{' '}
            {cuts.map((c) => `${c.item.code} (${c.material.name}, ${mm(c.item.length_mm)})`).join(', ')}
          </li>
        )}
        {usedPieces.length > 0 && (
          <li>
            <b>В сборку кусков: {usedPieces.length}</b> — {piecesText(usedPieces)} мм, всего {mm(usedLength)}
          </li>
        )}
        {keptPieces.length > 0 && (
          <li>
            <b>На склад кусков: {keptPieces.length}</b> — {piecesText(keptPieces)} мм
          </li>
        )}
        {kept.length > 0 && (
          <li>
            <b>Остатки вернутся на склад:</b> {kept.map((c) => mm(c.remainder_mm)).join(', ')}
          </li>
        )}
        {scrap.length > 0 && (
          <li className="warn">
            <b>В отходы:</b> {scrap.map((c) => mm(c.remainder_mm)).join(', ')}
          </li>
        )}
        {draft.missing.length > 0 && (
          <li>
            <b>Отметить в журнале как ненайденные:</b> {draft.missing.map((m) => m.code).join(', ')}
          </li>
        )}
        {plan.products.length > 0 && (
          <li>
            <b>Списать товары:</b> {plan.products.map((p) => `${p.product.name} — ${amount(p.quantity, unitOf(p.product))}`).join(', ')}
          </li>
        )}
      </ul>
      <div className="result-actions">
        <button type="button" className="btn" disabled={busy} onClick={onConfirm}>
          {busy ? 'Сохраняем…' : 'Подтвердить и завершить'}
        </button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={onBack}>
          Назад
        </button>
      </div>
    </div>
  );
};

// Что получилось: номера кусков, чтобы подписать их, и списанные товары.
// Куски — отдельные плашки, которые переносятся: одна длинная строка из
// номеров раздвигала страницу на телефоне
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
    {assembly.customer && <p>Заказчик: {describeCustomer(assembly.customer)}</p>}
    {assembly.cuts.length > 0 && (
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
      <>
        <div>Списано:</div>
        <ul className="assembly-goods">
          {assembly.goods.map((g) => (
            <li key={g.product.id}>
              {g.product.name} — {amount(g.quantity, unitOf(g.product))}
            </li>
          ))}
        </ul>
      </>
    )}
    <LastAction trigger={assembly} />
  </section>
);
