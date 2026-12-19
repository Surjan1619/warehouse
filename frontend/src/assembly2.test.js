// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { commitRequest, markMissing, planRequest } from './assemblyDraft.js';
import {
  NO_PLACE,
  billRequest,
  choose,
  effectiveLines,
  gateName,
  gateProblem,
  loadDraft2,
  newDraft2,
  normalizeDraft2,
  progress,
  route,
  setExtra,
  setGate,
  setOverride,
  takenLines,
  toAssemblyDraft,
  toggleTick,
} from './assembly2.js';

const sized = (gate = {}) => setGate(newDraft2('k'.repeat(8)), { width: '3,5 м', height: '2400', ...gate });

const candidate = (id, name, extra = {}) => ({ id, name, colour: null, unit: 'шт', available: 10, ...extra });

const bill = {
  slats: 30,
  colours: ['213'],
  lines: [
    { role: 'box', title: 'Короб', kind: 'material', length_mm: 3490, quantity: 1, chosen_id: 1, candidates: [candidate(1, 'Короб')], note: null },
    { role: 'slats', title: 'Ламели', kind: 'material', length_mm: 3390, quantity: 30, chosen_id: 2, candidates: [candidate(2, 'AG/77'), candidate(3, 'PD/77')], note: null },
    { role: 'bottom', title: 'Концевой', kind: 'material', length_mm: 3390, quantity: 1, chosen_id: 4, candidates: [candidate(4, 'ESU')], note: null },
    { role: 'motor', title: 'Привод', kind: 'product', length_mm: null, quantity: 1, chosen_id: 7, candidates: [candidate(7, 'AM2/60'), candidate(8, 'AM2/80')], note: null },
    { role: 'plugs', title: 'Заглушки', kind: 'product', length_mm: null, quantity: 30, chosen_id: null, candidates: [], note: 'not_in_catalogue' },
  ],
};

test('the gate size is read as the worker types it', () => {
  const body = billRequest(sized({ colour: '213' }));
  assert.deepEqual(body, {
    template: 'roller_garage', width_mm: 3500, height_mm: 2400, box_cm: 30, slat_height_mm: 77,
    opening: 'motor', colour: '213', choices: {},
  });
  assert.equal(billRequest(newDraft2()), null);
  assert.equal(billRequest(sized({ height: '30 см' })), null); // not higher than the box
});

test('what is wrong with the size is said in Russian', () => {
  assert.equal(gateProblem(newDraft2()), 'Укажите ширину и высоту ворот');
  assert.match(gateProblem(sized({ width: 'abc' })), /^Ширина: не понятно/);
  assert.equal(gateProblem(sized({ height: '250' })), 'Высота должна быть больше короба (300 мм)');
  assert.equal(gateProblem(sized()), '');
});

test('a new size drops typed quantities, removed lines stay removed', () => {
  let draft = setOverride(sized(), 'slats', { quantity: 25 });
  draft = setOverride(draft, 'plugs', { removed: true });
  assert.deepEqual(setGate(draft, { colour: '213' }).overrides, draft.overrides);
  assert.deepEqual(setGate(draft, { height: '2500' }).overrides, { plugs: { removed: true } });
});

test('corrections are applied to the bill', () => {
  let draft = setOverride(sized(), 'slats', { quantity: 28 });
  draft = setOverride(draft, 'bottom', { removed: true });
  const lines = effectiveLines(bill, draft);
  assert.equal(lines.find((l) => l.role === 'slats').quantity, 28);
  assert.ok(lines.find((l) => l.role === 'bottom').removed);
  assert.equal(lines.find((l) => l.role === 'motor').chosen.name, 'AM2/60');
  assert.deepEqual(takenLines(lines).map((l) => l.role), ['box', 'slats', 'motor']);
  assert.deepEqual(choose(draft, 'motor', 8).choices, { motor: 8 });
});

test('the list becomes an ordinary assembly, ready for the planner and for saving', () => {
  let draft = setExtra(sized(), 20, 2);
  draft = { ...draft, customer: { id: 5, name: 'Иван' } };
  const assembly = toAssemblyDraft(draft, bill);
  assert.equal(assembly.name, 'Ворота 3 500 × 2 400 мм');
  assert.deepEqual(planRequest(assembly), {
    materials: [
      { material_id: 1, pieces: [{ length_mm: 3490, quantity: 1, used: true }] },
      { material_id: 2, pieces: [{ length_mm: 3390, quantity: 30, used: true }] },
      { material_id: 4, pieces: [{ length_mm: 3390, quantity: 1, used: true }] },
    ],
    products: [{ product_id: 7, quantity: 1 }, { product_id: 20, quantity: 2 }],
  });
  const plan = { materials: [], products: [{ product: { id: 7 }, quantity: 1 }] };
  assert.equal(commitRequest(assembly, plan, 5).customer_id, 5);
  assert.equal(commitRequest(assembly, plan, 5).client_key, draft.key);
});

test('accessories: 0 takes one off the list', () => {
  let draft = setExtra(sized(), 20, 2);
  draft = setExtra(draft, 20, 3);
  assert.deepEqual(draft.extras, [{ product_id: 20, quantity: 3 }]);
  assert.deepEqual(setExtra(draft, 20, 0).extras, []);
});

test('the name says size and colour', () => {
  assert.equal(gateName(newDraft2()), 'Ворота');
  assert.equal(gateName(sized({ colour: '213' })), 'Ворота 3 500 × 2 400 мм, цвет 213');
});

const plan = {
  ok: true,
  materials: [
    {
      material: { id: 2, name: 'Ламели AG/77' },
      cuts: [
        {
          item: { id: 11, code: 'T-000011', length_mm: 7000, location: { name: 'Стеллаж Б' } },
          pieces: [{ length_mm: 3390 }, { length_mm: 3390 }],
          remainder_mm: 220,
          remainder_fate: 'scrap',
        },
      ],
    },
    {
      material: { id: 1, name: 'Короб' },
      cuts: [{ item: { id: 12, code: 'T-000012', length_mm: 3490, location: null }, pieces: [{ length_mm: 3490 }], remainder_mm: 0, remainder_fate: 'none' }],
    },
  ],
  products: [
    { product: { id: 7, name: 'AM2/60', unit: 'кмт', location: { name: 'Стеллаж Б' } }, quantity: 1, available: 3 },
    { product: { id: 9, name: 'Кольцо', unit: 'шт', location: { name: 'Полка А' } }, quantity: 5, available: 2 },
  ],
};

test('the route goes place by place, pipes before goods, no place last', () => {
  const groups = route(plan);
  assert.deepEqual(groups.map((g) => g.place), ['Полка А', 'Стеллаж Б', NO_PLACE]);
  const shelf = groups[1].steps;
  assert.deepEqual(shelf.map((s) => s.kind), ['cut', 'goods']);
  assert.equal(shelf[1].key, 'goods:7');
  assert.equal(shelf[0].detail, 'T-000011 (7 000 мм) → отрезать 3 390 × 2 мм');
  assert.equal(shelf[0].rest, 'остаток 220 мм в отходы');
  assert.equal(groups[2].steps[0].rest, 'без остатка');
  assert.ok(groups[0].steps[0].short);
  assert.equal(route(null).length, 0);
});

test('pipes cut the same way are one step, with their numbers', () => {
  const slats = (id) => ({
    item: { id, code: `T-0000${id}`, length_mm: 5000, location: null },
    pieces: [{ length_mm: 3390 }],
    remainder_mm: 1610,
    remainder_fate: 'stock',
  });
  const many = { materials: [{ material: { id: 2, name: 'Ламели' }, cuts: [slats(75), slats(76), slats(77)] }], products: [] };
  const [step] = route(many)[0].steps;
  assert.deepEqual(step.items.map((i) => i.code), ['T-000075', 'T-000076', 'T-000077']);
  assert.equal(step.detail, '3 шт. по 5\u00a0000 мм → от каждой отрезать 3\u00a0390 мм');
  assert.equal(step.rest, 'остаток 1\u00a0610 мм на склад, у каждой');
  // The same key whichever pipes the plan takes: a tick survives "Нет на месте"
  const other = { ...many, materials: [{ ...many.materials[0], cuts: [slats(78), slats(76), slats(77)] }] };
  assert.equal(route(other)[0].steps[0].key, step.key);
});

test('ticks count only for steps still on the route', () => {
  const cutKey = route(plan)[1].steps[0].key;
  let draft = toggleTick(sized(), cutKey);
  draft = toggleTick(draft, 'cut:999');
  assert.deepEqual(progress(route(plan), draft.ticked), { done: 1, total: 4 });
  assert.deepEqual(toggleTick(draft, cutKey).ticked, ['cut:999']);
});

test('"Нет на месте" works on this draft as in the old assembly', () => {
  const draft = markMissing(sized(), { id: 11, code: 'T-000011' });
  assert.deepEqual(draft.missing, [{ id: 11, code: 'T-000011' }]);
  assert.deepEqual(planRequest(toAssemblyDraft(draft, bill)).exclude_item_ids, [11]);
});

test('a broken or old draft in the browser becomes a valid one', () => {
  const storage = (value) => ({ getItem: () => value, setItem: () => {} });
  assert.equal(loadDraft2(storage('not json')).step, 0);
  assert.equal(loadDraft2(storage(null)).customer, null);
  const fixed = normalizeDraft2({ key: 'abcdefgh', step: 9, gate: { box: 99, opening: 'x', width: 3500 }, extras: [{ product_id: 'a' }] });
  assert.equal(fixed.step, 0);
  assert.equal(fixed.gate.box, 30);
  assert.equal(fixed.gate.opening, 'motor');
  assert.equal(fixed.gate.width, '3500');
  assert.deepEqual(fixed.extras, []);
});

test('the same item on two lines, or as a line and an accessory, is taken once', () => {
  const twice = {
    ...bill,
    lines: [
      { ...bill.lines[1] },
      { ...bill.lines[2], chosen_id: 2, candidates: [candidate(2, 'AG/77')], length_mm: 3390, quantity: 1 },
      { ...bill.lines[3] },
    ],
  };
  const draft = setExtra(sized(), 7, 2);
  const request = planRequest(toAssemblyDraft(draft, twice));
  assert.deepEqual(request.materials, [{ material_id: 2, pieces: [{ length_mm: 3390, quantity: 31, used: true }] }]);
  assert.deepEqual(request.products, [{ product_id: 7, quantity: 3 }]);
});

test('a line set to none or removed is not taken, nor is one not in the catalogue', () => {
  let draft = setOverride(sized(), 'box', { quantity: 0 });
  draft = setOverride(draft, 'motor', { removed: true });
  const request = planRequest(toAssemblyDraft(draft, bill));
  assert.deepEqual(request.materials.map((m) => m.material_id), [2, 4]);
  assert.deepEqual(request.products, []);
});

test('changing colour or opening keeps the worker\'s counts', () => {
  const draft = setOverride(sized(), 'slats', { quantity: 25 });
  assert.deepEqual(setGate(draft, { opening: 'manual' }).overrides, { slats: { quantity: 25 } });
  assert.deepEqual(setGate(draft, { width: draft.gate.width }).overrides, { slats: { quantity: 25 } });
});

test('without a plan there is no route, a wrong slat height is said', () => {
  assert.deepEqual(progress(route({ materials: [], products: [] }), []), { done: 0, total: 0 });
  assert.equal(gateProblem(sized({ slat: '0' })), 'Укажите высоту ламели');
  assert.equal(gateProblem(sized({ width: '100' })), 'Слишком узкие ворота');
});
