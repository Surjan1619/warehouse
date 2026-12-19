// End-to-end flows of the site's logic: the modules chained the way the pages
// chain them, from what the worker types to the body sent to the server, with
// server answers shaped like the real ones. Each test is one whole job.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  billRequest, choose, effectiveLines, gateProblem, loadDraft2, newDraft2, progress, route, saveDraft2,
  setExtra, setGate, setOverride, toAssemblyDraft, toggleTick,
} from './assembly2.js';
import { commitRequest, markMissing, planRequest, planSignature } from './assemblyDraft.js';
import { parseLength } from './lengthInput.js';
import { warningsAfter } from './lowStock.js';
import { mayCancelCut, mayCorrectLength } from './permissions.js';
import { addRecent, makeEntry } from './recentCuts.js';
import { addStockPieces, batchRequest, fromRecent, stockDraft, toRecentPieces } from './stockCut.js';

// ru-RU numbers use a narrow no-break space between thousands
const plain = (text) => text.replace(/[\s\u00a0\u202f]/g, " ");

const memoryStorage = () => {
  const data = new Map();
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)) };
};

// --- Server answers, shaped like POST /gates/bill and POST /assemblies/plan ---

const candidate = (id, name, extra = {}) => ({ id, name, colour: '213', ...extra });
const BILL = {
  template: 'roller_garage',
  title: 'Роллетные гаражные ворота',
  slats: 30,
  colours: ['213'],
  lines: [
    { role: 'box', title: 'Короб', kind: 'material', length_mm: 3490, quantity: 1, chosen_id: 11, candidates: [candidate(11, 'Короб SB45/300')], note: null },
    { role: 'shaft', title: 'Вал', kind: 'material', length_mm: 3380, quantity: 1, chosen_id: 12, candidates: [candidate(12, 'Вал RT70')], note: null },
    { role: 'slats', title: 'Ламели', kind: 'material', length_mm: 3390, quantity: 30, chosen_id: 13, candidates: [candidate(13, 'Профиль AG/77')], note: null },
    { role: 'rails', title: 'Шины', kind: 'material', length_mm: 2100, quantity: 2, chosen_id: 14,
      candidates: [candidate(14, 'Шина GR90 213'), candidate(15, 'Шина GR90 292', { colour: '292' })], note: null },
    { role: 'seal', title: 'Уплотнитель', kind: 'material', length_mm: 3390, quantity: 1, chosen_id: null, candidates: [], note: 'not_in_catalogue' },
    { role: 'motor', title: 'Мотор', kind: 'product', length_mm: null, quantity: 1, chosen_id: 21,
      candidates: [candidate(21, 'Мотор AM2-PP/60', { unit: 'шт', available: 3 })], note: null },
    { role: 'plugs', title: 'Заглушки', kind: 'product', length_mm: null, quantity: 30, chosen_id: 22,
      candidates: [candidate(22, 'Заглушка ламели', { unit: 'шт', available: 500 })], note: null },
  ],
};

const place = (name) => (name ? { id: name.length, name } : null);
const item = (id, length_mm, location = 'Стеллаж A') => ({ id, code: `T-${String(id).padStart(6, '0')}`, length_mm, location: place(location) });
const cut = (source, lengths, remainder, fate = 'stock') => ({
  item: source,
  pieces: lengths.map((length_mm) => ({ length_mm, used: true })),
  remainder_mm: remainder,
  remainder_fate: fate,
});
const material = (id, name, cuts, extra = {}) => ({
  material: { id, name, min_stock_mm: null }, cuts, unplaced: [], free_items: [], same_length_items: [],
  in_stock_mm: 50000, left_after_mm: 40000, ...extra,
});

test('Сборка 2: from the size the worker types to the body that finishes the assembly', () => {
  // 1. The worker picks a client and types the size the way people say it
  let draft = { ...newDraft2('gate-key-0001'), customer: { id: 7, kind: 'person', name: 'Ваге', phone: '091000000', address: '' } };
  draft = setGate(draft, { width: '3,5 м', height: '2400', colour: '213' });
  assert.equal(gateProblem(draft), '');
  assert.deepEqual(billRequest(draft), {
    template: 'roller_garage', width_mm: 3500, height_mm: 2400, box_cm: 30, slat_height_mm: 77,
    opening: 'motor', colour: '213', choices: {},
  });

  // 2. The worker corrects the list: brown rails, 3 slats spare, no plugs, two remotes extra
  draft = choose(draft, 'rails', 15);
  assert.deepEqual(billRequest(draft).choices, { rails: 15 });
  const bill = { ...BILL, lines: BILL.lines.map((l) => (l.role === 'rails' ? { ...l, chosen_id: 15 } : l)) };
  draft = setOverride(draft, 'slats', { quantity: 33 });
  draft = setOverride(draft, 'plugs', { removed: true });
  draft = setExtra(draft, 31, 2);
  const lines = effectiveLines(bill, draft);
  assert.equal(lines.find((l) => l.role === 'slats').quantity, 33);
  assert.equal(lines.find((l) => l.role === 'seal').chosen, null); // nothing in the catalogue: not taken

  // 3. It becomes an ordinary assembly: what is asked of the server
  const assembly = toAssemblyDraft(draft, bill);
  // ru-RU numbers use a narrow no-break space between thousands
  assert.equal(plain(assembly.name), 'Ворота 3 500 × 2 400 мм, цвет 213');
  assert.deepEqual(planRequest(assembly), {
    materials: [
      { material_id: 11, pieces: [{ length_mm: 3490, quantity: 1, used: true }] },
      { material_id: 12, pieces: [{ length_mm: 3380, quantity: 1, used: true }] },
      { material_id: 13, pieces: [{ length_mm: 3390, quantity: 33, used: true }] },
      { material_id: 15, pieces: [{ length_mm: 2100, quantity: 2, used: true }] },
    ],
    products: [{ product_id: 21, quantity: 1 }, { product_id: 31, quantity: 2 }],
  });

  // 4. The plan comes back; the route groups it by shelf, pipes before goods
  const slatPipes = Array.from({ length: 17 }, (_, i) => item(100 + i, 7000, 'Стеллаж B'));
  const plan = {
    ok: true,
    materials: [
      material(11, 'Короб SB45/300', [cut(item(1, 7000), [3490], 3510)]),
      material(12, 'Вал RT70', [cut(item(2, 6000), [3380], 2620)]),
      material(13, 'Профиль AG/77', slatPipes.map((p, i) => cut(p, i < 16 ? [3390, 3390] : [3390], i < 16 ? 220 : 3610, i < 16 ? 'scrap' : 'stock'))),
      material(15, 'Шина GR90 292', [cut(item(3, 6000, null), [2100, 2100], 1800)]),
    ],
    products: [
      { product: { id: 21, name: 'Мотор AM2-PP/60', unit: 'шт', location: place('Стеллаж A'), min_quantity: 3 }, quantity: 1, available: 3 },
      { product: { id: 31, name: 'Пульт', unit: 'шт', location: null, min_quantity: null }, quantity: 2, available: 1 },
    ],
  };
  const groups = route(plan);
  assert.deepEqual(groups.map((g) => g.place), ['Стеллаж A', 'Стеллаж B', 'Место не указано']);
  assert.deepEqual(groups[0].steps.map((s) => s.kind), ['cut', 'cut', 'goods']);
  // 16 identical slat pipes are one step, the 17th another
  const slatSteps = groups[1].steps;
  assert.equal(slatSteps.length, 2);
  assert.equal(plain(slatSteps[0].detail), '16 шт. по 7 000 мм → от каждой отрезать 3 390 × 2 мм');
  assert.equal(plain(slatSteps[0].rest), 'остаток 220 мм в отходы, у каждой');
  // Not enough remotes: the step says so
  assert.equal(groups[2].steps.find((s) => s.kind === 'goods').short, true);
  // The motor drops to its minimum: the warning before finishing
  assert.deepEqual(warningsAfter(plan).map(plain), ['Мотор AM2-PP/60: останется 2 шт. (минимум 3)']);

  // 5. Ticks survive a new plan with the same pipes; a pipe not in place leaves the plan
  for (const step of groups[0].steps) draft = toggleTick(draft, step.key);
  assert.deepEqual(progress(groups, draft.ticked), { done: 3, total: 7 });
  assert.deepEqual(progress(route(plan), draft.ticked), { done: 3, total: 7 });
  const missingAssembly = markMissing(assembly, { id: 2, code: 'T-000002' });
  assert.deepEqual(planRequest(missingAssembly).exclude_item_ids, [2]);
  assert.notEqual(planSignature(missingAssembly), planSignature(assembly));

  // 6. Finishing sends exactly the cuts of the plan on screen, for the picked client
  const body = commitRequest(missingAssembly, plan);
  assert.equal(body.client_key, 'gate-key-0001');
  assert.equal(body.customer_id, 7);
  assert.equal(body.cuts.length, 20);
  assert.equal(body.cuts.flatMap((c) => c.pieces).filter((p) => p.length_mm === 3390).length, 33);
  assert.ok(body.cuts.every((c) => c.pieces.every((p) => p.used === true)));
  assert.deepEqual(body.missing_item_ids, [2]);
  assert.deepEqual(body.products, [{ product_id: 21, quantity: 1 }, { product_id: 31, quantity: 2 }]);

  // 7. A new size keeps what was removed but recounts typed quantities
  const resized = setGate(draft, { width: '4000' });
  assert.deepEqual(resized.overrides, { plugs: { removed: true } });
});

test('Сборка 2: the draft survives a reload, and a broken one starts clean', () => {
  const storage = memoryStorage();
  let draft = setGate(newDraft2('reload-key-01'), { width: '3500', height: '2,4 м' });
  draft = setExtra(choose(draft, 'motor', 21), 31, 1);
  saveDraft2(draft, storage);
  const loaded = loadDraft2(storage);
  assert.deepEqual(billRequest(loaded), billRequest(draft));
  assert.deepEqual(loaded.extras, [{ product_id: 31, quantity: 1 }]);

  storage.setItem('assembly2_draft', '{"key": 5, "gate": null}');
  for (const broken of ['{"key": 5, "gate": null}', 'not json', 'null']) {
    const s = memoryStorage();
    s.setItem('assembly2_draft', broken);
    const fresh = loadDraft2(s);
    assert.equal(fresh.gate.width, '');
    assert.equal(billRequest(fresh), null);
  }
  // Storage blocked (private window): the page still works
  const blocked = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
  assert.equal(loadDraft2(blocked).step, 0);
  assert.doesNotThrow(() => saveDraft2(draft, blocked));
});

test('Резка на склад: typed lengths, the plan, the batch, then repeating it from "recent"', () => {
  const lengths = ['2,1 м', '2100', '210 см'].map((t) => parseLength(t).mm);
  assert.deepEqual(lengths, [2100, 2100, 2100]);
  let draft = stockDraft(5);
  for (const mm of lengths) draft = addStockPieces(draft, 9, mm, 1);
  draft = addStockPieces(draft, 9, parseLength('1,5').mm, 2);
  // Equal lengths are one line; everything goes to stock; the pipe the worker came with goes first
  assert.deepEqual(planRequest(draft), {
    materials: [{ material_id: 9, pieces: [{ length_mm: 2100, quantity: 3, used: false }, { length_mm: 1500, quantity: 2, used: false }] }],
    products: [],
    prefer_item_ids: [5],
  });

  const plan = {
    ok: true,
    materials: [material(9, 'Шина GR90', [
      cut(item(5, 6000), [2100, 2100, 1500], 300),
      cut(item(6, 6000), [2100, 1500], 2400),
    ])],
    products: [],
  };
  draft = markMissing(draft, { id: 8, code: 'T-000008' });
  const body = batchRequest(plan, draft);
  assert.deepEqual(body.cuts.map((c) => c.source_item_id), [5, 6]);
  assert.ok(body.cuts.every((c) => c.pieces.every((p) => p.used === false)));
  assert.deepEqual(body.missing_item_ids, [8]);

  // Saved as a recent job and brought back: the same question to the server
  const recent = addRecent([], makeEntry(9, toRecentPieces(draft)));
  const again = fromRecent(recent[0]);
  assert.deepEqual(planRequest(again).materials, planRequest(draft).materials);
});

test('Who sees the buttons on a cut pipe, across midnight', () => {
  const worker = { id: 2, role: 'worker' };
  const cutAt = new Date(2026, 11, 17, 23, 50).toISOString().replace('Z', '');
  const pipe = { created_by: { id: 2 }, created_at: cutAt, cut_by_id: 2, cut_at: cutAt };
  // Ten minutes later, still the same day: the worker may
  assert.equal(mayCancelCut(worker, pipe, new Date(2026, 11, 17, 23, 59)), true);
  assert.equal(mayCorrectLength(worker, pipe, new Date(2026, 11, 17, 23, 59)), true);
  // After midnight it is yesterday's: only the admin
  assert.equal(mayCancelCut(worker, pipe, new Date(2026, 11, 18, 0, 1)), false);
  assert.equal(mayCancelCut({ id: 1, role: 'admin' }, pipe, new Date(2026, 11, 18, 0, 1)), true);
});
