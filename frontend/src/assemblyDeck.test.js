// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { addCut, addGoods, goodsQuantity, newDraft, setGoodsQuantity } from './assemblyDraft.js';
import {
  applyOrder,
  cardIndexOf,
  cardAt,
  cutText,
  deckCards,
  linesOf,
  materialTitle,
  moveKey,
  orderKeys,
  piecesText,
  selectedCount,
  selectionRows,
  settleOffset,
} from './assemblyDeck.js';

const materials = [
  { id: 2, name: 'Шина' },
  { id: 1, name: 'Профиль 77' },
];
const motors = { id: 1, name: 'Моторы' };
const products = [
  { id: 10, name: 'Мотор 600', quantity: 3, unit: 'шт', product_type: motors },
  { id: 11, name: 'Мотор 800', quantity: 0, unit: 'шт', product_type: motors },
  { id: 12, name: 'Ролик', quantity: 100, unit: 'пар', product_type: null },
  { id: 13, name: 'Пульт', quantity: 0, unit: 'шт', product_type: { id: 2, name: 'Пульты' } },
];

test('the deck: customer, materials by name, product types, then the final card', () => {
  const cards = deckCards(materials, products, newDraft('k-12345678'));
  assert.deepEqual(
    cards.map((c) => c.key),
    ['customer', 'm1', 'm2', 't1', 't0', 'final'],
  );
  // Goods out of stock are not offered; a type with none in stock gets no card
  assert.deepEqual(cards[3].products.map((p) => p.id), [10]);
});

test('a product taken before it ran out keeps its card', () => {
  const draft = addGoods(newDraft('k-12345678'), { product_id: 13, quantity: 1 });
  const cards = deckCards(materials, products, draft);
  assert.ok(cards.some((c) => c.key === 't2'));
});

test('lines of a card, and the card of a line', () => {
  let draft = newDraft('k-12345678');
  draft = addCut(draft, { material_id: 1, length_mm: 3000, quantity: 2, used: true });
  draft = addCut(draft, { material_id: 2, length_mm: 500, quantity: 1, used: false });
  draft = addGoods(draft, { product_id: 10, quantity: 1 });
  const cards = deckCards(materials, products, draft);

  assert.deepEqual(linesOf(draft, cards[1]).map((l) => l.length_mm), [3000]);
  assert.deepEqual(linesOf(draft, cards[3]).map((l) => l.product_id), [10]);
  assert.deepEqual(linesOf(draft, cards[0]), []);
  assert.equal(selectedCount(draft), 3);
  assert.equal(cardIndexOf(cards, 'cuts', { material_id: 2 }), 2);
  assert.equal(cardIndexOf(cards, 'goods', { product_id: 10 }), 3);
  assert.equal(cardIndexOf(cards, 'cuts', { material_id: 99 }), -1);
});

test('the list under the bar follows the deck and names units', () => {
  let draft = newDraft('k-12345678');
  draft = addGoods(draft, { product_id: 12, quantity: 4 });
  draft = addCut(draft, { material_id: 2, length_mm: 500, quantity: 1, used: false });
  draft = addCut(draft, { material_id: 1, length_mm: 3000, quantity: 2, used: true });
  const cards = deckCards(materials, products, draft);
  const rows = selectionRows(draft, cards, materials, products);
  assert.deepEqual(
    rows.map((r) => [r.title, r.text, r.card]),
    [
      ['Профиль 77', '3\u00a0000 мм × 2', 1],
      ['Шина', '500 мм, на склад', 2],
      ['Ролик', '4 пар', 4],
    ],
  );
});

test('pieces and material titles', () => {
  const pieces = [{ length_mm: 3000 }, { length_mm: 1500 }, { length_mm: 1500 }];
  assert.equal(piecesText(pieces), '3 000 + 1 500 × 2');
  assert.equal(materialTitle({ name: 'Профиль 77', color: 'белый', sku: 'P-77' }), 'Профиль 77 · белый · арт. P-77');
  assert.equal(materialTitle({ name: 'Шина', color: null, sku: null }), 'Шина');
});

test('cut text: one piece has no count', () => {
  assert.equal(cutText({ length_mm: 1200, quantity: 1, used: true }), '1\u00a0200 мм');
});

test('the −/+ of a product adds, changes and removes its line', () => {
  let draft = newDraft('k-12345678');
  draft = setGoodsQuantity(draft, 10, 1);
  assert.equal(goodsQuantity(draft, 10), 1);
  draft = setGoodsQuantity(draft, 10, 3);
  assert.equal(draft.goods.length, 1);
  assert.equal(goodsQuantity(draft, 10), 3);
  draft = setGoodsQuantity(draft, 10, 0);
  assert.deepEqual(draft.goods, []);
  assert.equal(setGoodsQuantity(draft, 10, 0), draft);
});

test('the card on screen is found from the tops of the cards', () => {
  // Cards of different heights: tops relative to the screen
  const tops = [-1500, -300, 200, 900];
  assert.equal(cardAt(tops, 280), 2);
  assert.equal(cardAt(tops, 100), 1);
  assert.equal(cardAt([50, 900], 280), 0);
  // Above the deck (the page header on screen): the first card
  assert.equal(cardAt([400, 1200], 280), 0);
  assert.equal(cardAt([], 280), 0);
});

test("the worker's order: customer first, summary last, unknown cards after", () => {
  const cards = deckCards(materials, products, newDraft('k-12345678'));
  const keys = (list) => list.map((c) => c.key);
  assert.deepEqual(keys(applyOrder(cards, ['t0', 'm2', 'm99'])), ['customer', 't0', 'm2', 'm1', 't1', 'final']);
  assert.deepEqual(keys(applyOrder(cards, [])), keys(cards));
  assert.deepEqual(keys(applyOrder(cards, undefined)), keys(cards));
});

test('keys to order and moving one', () => {
  const cards = deckCards(materials, products, newDraft('k-12345678'));
  const keys = orderKeys(cards);
  assert.deepEqual(keys, ['m1', 'm2', 't1', 't0']);
  assert.deepEqual(moveKey(keys, 2, -1), ['m1', 't1', 'm2', 't0']);
  assert.deepEqual(moveKey(keys, 0, 1), ['m2', 'm1', 't1', 't0']);
  assert.equal(moveKey(keys, 0, -1), keys);
  assert.equal(moveKey(keys, 3, 1), keys);
});

// A phone screen of 750 px above the bottom bar; cards 12 px apart
const H = 750;

test('settling: inside a long card nothing moves', () => {
  const rects = [{ top: -900, bottom: 1600 }, { top: 1612, bottom: 2400 }];
  assert.equal(settleOffset(rects, H), 0);
});

test('settling: a card already in place does not move', () => {
  // Put in place by a button: its top 8 px below the screen top
  assert.equal(settleOffset([{ top: -800, bottom: -4 }, { top: 8, bottom: 760 }], H), 0);
  // A sliver of the next card at the very bottom is left alone too
  assert.equal(settleOffset([{ top: 8, bottom: 720 }, { top: 732, bottom: 1500 }], H), 0);
});

test('settling: the next card in the upper half is brought to the top', () => {
  const rects = [{ top: -500, bottom: 188 }, { top: 200, bottom: 950 }];
  assert.equal(settleOffset(rects, H), 192);
  // Stopped exactly half way: the next card wins
  assert.equal(settleOffset([{ top: -400, bottom: 363 }, { top: 375, bottom: 1100 }], H), 367);
});

test('settling: the next card only peeking, a short previous card goes back to its top', () => {
  const rects = [{ top: -100, bottom: 588 }, { top: 600, bottom: 1300 }];
  assert.equal(settleOffset(rects, H), -108);
  // After it: in place, nothing more
  assert.equal(settleOffset([{ top: 8, bottom: 696 }, { top: 708, bottom: 1408 }], H), 0);
});

test('settling: a long previous card shows its end', () => {
  const rects = [{ top: -1200, bottom: 580 }, { top: 592, bottom: 1400 }];
  // Its end goes to the bottom of the screen, the next card out of sight
  assert.equal(settleOffset(rects, H), -162);
  const after = rects.map((r) => ({ top: r.top + 162, bottom: r.bottom + 162 }));
  assert.equal(settleOffset(after, H), 0);
});

test('settling: the page header above the first card is not a card edge', () => {
  assert.equal(settleOffset([{ top: 300, bottom: 1050 }, { top: 1062, bottom: 1800 }], H), 0);
  assert.equal(settleOffset([], H), 0);
});

test('settling: with two edges on screen the one nearer the middle counts', () => {
  const rects = [
    { top: -600, bottom: 60 },
    { top: 72, bottom: 400 },
    { top: 412, bottom: 1200 },
  ];
  // Edge at 412 is nearer the middle (375) than the one at 72; it is in the lower half
  assert.equal(settleOffset(rects, H), 64);
});
