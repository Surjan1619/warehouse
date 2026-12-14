// The assembly as a deck of cards for a phone: the customer first, then one card
// per material (what is cut comes first), then one card per product type, then
// the final card with the whole list and the "Собрать" button. The worker
// scrolls down to the next card. Pure functions, tested in assemblyDeck.test.js.

import { groupByType, unitOf } from './productOptions.js';

const n = (value) => value.toLocaleString('ru-RU');
const byName = (a, b) => (a.name ?? '').localeCompare(b.name ?? '', 'ru') || a.id - b.id;

/**
 * The cards in their order. Every material of the catalog gets a card; a
 * product type gets one when some of its goods are in stock or already taken.
 */
export const deckCards = (materials, products, draft) => {
  const taken = new Set(draft.goods.map((l) => l.product_id));
  const offered = products.filter((p) => (p.quantity ?? 0) > 0 || taken.has(p.id));
  return [
    { key: 'customer', kind: 'customer' },
    ...[...materials].sort(byName).map((material) => ({ key: `m${material.id}`, kind: 'material', material })),
    ...groupByType(offered).map((group) => ({
      // Goods without a type are one group: "t0"
      key: `t${group.items[0].product_type?.id ?? 0}`,
      kind: 'type',
      title: group.title,
      products: group.items,
    })),
    { key: 'final', kind: 'final' },
  ];
};

/**
 * The worker's own order (keys saved on the server, see /assemblies/card-order).
 * The customer stays first and the summary last; cards the order does not know
 * (a material added later) follow in the program's order.
 */
export const applyOrder = (cards, keys) => {
  if (!keys?.length) return cards;
  const middle = cards.slice(1, -1);
  const place = new Map(keys.map((key, i) => [key, i]));
  const known = middle.filter((c) => place.has(c.key)).sort((a, b) => place.get(a.key) - place.get(b.key));
  const rest = middle.filter((c) => !place.has(c.key));
  return [cards[0], ...known, ...rest, cards[cards.length - 1]];
};

/** Keys of the cards the worker may move: all but the customer and the summary. */
export const orderKeys = (cards) => cards.filter((c) => c.kind === 'material' || c.kind === 'type').map((c) => c.key);

/** A card moved one place up (delta −1) or down (+1); at the edge nothing changes. */
export const moveKey = (keys, index, delta) => {
  const to = index + delta;
  if (index < 0 || to < 0 || to >= keys.length) return keys;
  const next = [...keys];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
};

/** Lines of the draft that belong to a card. */
export const linesOf = (draft, card) => {
  if (card.kind === 'material') return draft.cuts.filter((l) => l.material_id === card.material.id);
  if (card.kind === 'type') {
    const ids = new Set(card.products.map((p) => p.id));
    return draft.goods.filter((l) => ids.has(l.product_id));
  }
  return [];
};

/** How many positions are taken: every cut line and every product counts once. */
export const selectedCount = (draft) => draft.cuts.length + draft.goods.length;

/** The card a line of the draft was taken on; -1 when it has none (a material deleted meanwhile). */
export const cardIndexOf = (cards, kind, line) =>
  cards.findIndex((card) =>
    kind === 'cuts'
      ? card.kind === 'material' && card.material.id === line.material_id
      : card.kind === 'type' && card.products.some((p) => p.id === line.product_id),
  );

/** "Профиль 77 · белый · арт. P-77": what tells one material from another. */
export const materialTitle = (m) => [m.name, m.color, m.sku && `арт. ${m.sku}`].filter(Boolean).join(' · ');

/** "3 000 + 1 500 × 2": pieces of a cut, equal lengths collapsed. */
export const piecesText = (pieces) => {
  const counts = new Map();
  for (const p of pieces) counts.set(p.length_mm, (counts.get(p.length_mm) || 0) + 1);
  return [...counts].map(([length, count]) => `${n(length)}${count > 1 ? ` × ${count}` : ''}`).join(' + ');
};

/** "3 000 мм × 2"; pieces kept in stock say so. */
export const cutText = (line) =>
  `${n(line.length_mm || 0)} мм${line.quantity > 1 ? ` × ${line.quantity}` : ''}${line.used ? '' : ', на склад'}`;

/**
 * Rows of the list under the bottom bar, in the order of the cards:
 * { kind, id, title, text, card } where `card` is the index to go back to.
 */
export const selectionRows = (draft, cards, materials, products) => {
  const rows = [
    ...draft.cuts.map((line) => ({
      kind: 'cuts',
      id: line.id,
      title: materials.find((m) => m.id === line.material_id)?.name ?? `Материал №${line.material_id}`,
      text: cutText(line),
      card: cardIndexOf(cards, 'cuts', line),
    })),
    ...draft.goods.map((line) => {
      const product = products.find((p) => p.id === line.product_id);
      const unit = unitOf(product);
      return {
        kind: 'goods',
        id: line.id,
        title: product?.name ?? `Товар №${line.product_id}`,
        text: `${line.quantity} ${unit === 'шт' ? 'шт.' : unit}`,
        card: cardIndexOf(cards, 'goods', line),
      };
    }),
  ];
  // Lines without a card go last; the rest follow the deck
  const order = (row) => (row.card < 0 ? cards.length : row.card);
  return rows.sort((a, b) => order(a) - order(b) || a.id - b.id);
};

/**
 * The card on screen: the last one whose top is above `line` (a point in the
 * upper part of the screen). `tops` are the tops of the cards relative to the
 * screen, in order; cards are as tall as their content, so heights differ.
 */
export const cardAt = (tops, line) => {
  let index = 0;
  tops.forEach((top, i) => {
    if (top <= line) index = i;
  });
  return index;
};

/**
 * How far the page should move once the worker has stopped scrolling, in pixels
 * (positive: down). `rects` are the cards' { top, bottom } relative to the screen,
 * in order; `height` is the screen above the bottom bar.
 *
 * The page moves only when the edge between two cards is on screen, away from
 * the screen's edges. Then it goes to the next card if that card already takes
 * the upper half of the screen or more; otherwise back to the previous one: its
 * top when it fits the screen, its end (with the buttons) when it is longer.
 * Inside a long card, or with a card already in place, the answer is 0.
 * Settling twice gives 0 the second time, so the page never keeps jumping.
 */
export const settleOffset = (rects, height, margin = 8, tolerance = 24) => {
  const middle = height / 2;
  let edge = -1;
  for (let i = 1; i < rects.length; i += 1) {
    const top = rects[i].top;
    const onScreen = top > margin + tolerance && top < height - tolerance;
    if (onScreen && (edge < 0 || Math.abs(top - middle) < Math.abs(rects[edge].top - middle))) edge = i;
  }
  if (edge < 0) return 0;
  const next = rects[edge];
  const previous = rects[edge - 1];
  if (next.top <= middle) return Math.round(next.top - margin);
  const fits = previous.bottom - previous.top <= height - 2 * margin;
  return Math.round(fits ? previous.top - margin : previous.bottom - (height - margin));
};
