// «Сборка 2»: ворота по размерам. The worker picks a client, gives the size of
// the gate, the server works out what it is made of (POST /gates/bill), the
// worker corrects the list and adds accessories, then collects everything
// following the route and finishes. The list becomes an ordinary assembly
// draft (assemblyDraft.js), so planning and saving are the tested ones of
// «Сборка» (POST /assemblies/plan, POST /assemblies). Pure functions except
// load/save; tested in assembly2.test.js.

import { addCut, addGoods, newKey } from './assemblyDraft.js';
import { normalizeCustomer } from './customer.js';
import { formatMm, parseLength } from './lengthInput.js';

const STORAGE_KEY = 'assembly2_draft';

export const STEPS = [
  { key: 'client', title: 'Клиент' },
  { key: 'gate', title: 'Ворота' },
  { key: 'list', title: 'Состав' },
  { key: 'route', title: 'Сбор' },
];

export const BOXES = [30, 35, 40];
export const DEFAULT_SLAT_MM = 77;

const emptyGate = () => ({ width: '', height: '', box: 30, slat: String(DEFAULT_SLAT_MM), colour: '', opening: 'motor' });

// customer: the picked client (customer.js form) or null; choices: role -> catalogue id;
// overrides: role -> { quantity, removed }; extras: accessories { product_id, quantity };
// missing / skipped / chosen: the pipes the worker steered, as in assemblyDraft.js;
// ticked: keys of the route steps already collected
export const newDraft2 = (key = newKey()) => ({
  key,
  step: 0,
  customer: null,
  gate: emptyGate(),
  choices: {},
  overrides: {},
  extras: [],
  missing: [],
  skipped: [],
  chosen: [],
  ticked: [],
});

const DIMENSIONS = ['width', 'height', 'box', 'slat'];

/** Change the gate. A new size makes typed quantities stale: they are recalculated. */
export const setGate = (draft, changes) => {
  const resized = DIMENSIONS.some((field) => field in changes && changes[field] !== draft.gate[field]);
  const overrides = resized
    ? Object.fromEntries(
        Object.entries(draft.overrides)
          .map(([role, o]) => [role, { removed: Boolean(o.removed) }])
          .filter(([, o]) => o.removed),
      )
    : draft.overrides;
  return { ...draft, gate: { ...draft.gate, ...changes }, overrides };
};

/** Body of POST /gates/bill, or null while the size is not filled in correctly. */
export const billRequest = (draft) => {
  const width = parseLength(draft.gate.width).mm;
  const height = parseLength(draft.gate.height).mm;
  const slat = Number(draft.gate.slat);
  if (!width || !height || !Number.isInteger(slat) || slat <= 0) return null;
  if (height <= draft.gate.box * 10 || width <= 120) return null;
  return {
    template: 'roller_garage',
    width_mm: width,
    height_mm: height,
    box_cm: draft.gate.box,
    slat_height_mm: slat,
    opening: draft.gate.opening,
    ...(draft.gate.colour && { colour: draft.gate.colour }),
    choices: draft.choices,
  };
};

/** Why the size cannot be worked out yet, in Russian; '' when it can. */
export const gateProblem = (draft) => {
  const width = parseLength(draft.gate.width);
  const height = parseLength(draft.gate.height);
  if (width.error) return `Ширина: ${width.error.toLowerCase()}`;
  if (height.error) return `Высота: ${height.error.toLowerCase()}`;
  if (!width.mm || !height.mm) return 'Укажите ширину и высоту ворот';
  if (height.mm <= draft.gate.box * 10) return `Высота должна быть больше короба (${draft.gate.box * 10} мм)`;
  if (width.mm <= 120) return 'Слишком узкие ворота';
  if (!(Number(draft.gate.slat) > 0)) return 'Укажите высоту ламели';
  return '';
};

/** The lines of the bill with the worker's corrections: quantity, removed, the chosen item. */
export const effectiveLines = (bill, draft) =>
  (bill?.lines ?? []).map((line) => {
    const override = draft.overrides[line.role] ?? {};
    return {
      ...line,
      quantity: Number.isInteger(override.quantity) ? override.quantity : line.quantity,
      removed: Boolean(override.removed),
      chosen: line.candidates.find((c) => c.id === line.chosen_id) ?? null,
    };
  });

/** The lines that go into the assembly: in the catalogue, not removed, more than none. */
export const takenLines = (lines) => lines.filter((l) => l.chosen && !l.removed && l.quantity > 0);

export const setOverride = (draft, role, changes) => ({
  ...draft,
  overrides: { ...draft.overrides, [role]: { ...draft.overrides[role], ...changes } },
});

/** Pick another catalogue item for a line; the server keeps it on the next bill. */
export const choose = (draft, role, id) => ({ ...draft, choices: { ...draft.choices, [role]: id } });

/** An accessory's count; 0 takes it off the list. */
export const setExtra = (draft, productId, quantity) => {
  const others = draft.extras.filter((e) => e.product_id !== productId);
  return { ...draft, extras: quantity > 0 ? [...others, { product_id: productId, quantity }] : others };
};

export const extraQuantity = (draft, productId) => draft.extras.find((e) => e.product_id === productId)?.quantity ?? 0;

/** "Ворота 3 500 × 2 400 мм, цвет 213" — the name of the assembly. */
export const gateName = (draft) => {
  const width = parseLength(draft.gate.width).mm;
  const height = parseLength(draft.gate.height).mm;
  if (!width || !height) return 'Ворота';
  const size = `${width.toLocaleString('ru-RU')} × ${formatMm(height)}`;
  return `Ворота ${size}${draft.gate.colour ? `, цвет ${draft.gate.colour}` : ''}`;
};

/**
 * The list as an ordinary assembly draft (assemblyDraft.js): profiles become
 * pieces to cut (all go into the gate), goods and accessories become goods.
 * planRequest / commitRequest of assemblyDraft.js take it as it is.
 */
export const toAssemblyDraft = (draft, bill) => {
  let assembly = {
    key: draft.key,
    name: gateName(draft),
    note: '',
    cuts: [],
    goods: [],
    nextId: 1,
    missing: draft.missing,
    skipped: draft.skipped,
    chosen: draft.chosen,
    customer: draft.customer,
  };
  for (const line of takenLines(effectiveLines(bill, draft))) {
    assembly =
      line.kind === 'material'
        ? addCut(assembly, { material_id: line.chosen.id, length_mm: line.length_mm, quantity: line.quantity, used: true })
        : addGoods(assembly, { product_id: line.chosen.id, quantity: line.quantity });
  }
  for (const extra of draft.extras) assembly = addGoods(assembly, extra);
  return assembly;
};

const n = (value) => value.toLocaleString('ru-RU');

/** "3 490 × 2 + 1 000": equal lengths collapsed, in order of first appearance. */
const piecesText = (pieces) => {
  const counts = new Map();
  for (const piece of pieces) counts.set(piece.length_mm, (counts.get(piece.length_mm) ?? 0) + 1);
  return [...counts].map(([length, count]) => `${n(length)}${count > 1 ? ` × ${count}` : ''}`).join(' + ');
};

export const NO_PLACE = 'Место не указано';

/**
 * The route through the warehouse: steps grouped by storage place (places by
 * name, the ones without a place last), in each place the pipes to cut first,
 * then the goods. A step's key stays the same while the plan takes the same
 * pipe or product, so a tick survives a new plan.
 */
export const route = (plan) => {
  const places = new Map();
  const at = (location) => {
    const name = location?.name ?? NO_PLACE;
    if (!places.has(name)) places.set(name, { place: name, steps: [] });
    return places.get(name).steps;
  };
  for (const material of plan?.materials ?? []) {
    // Pipes of the same length in the same place cut the same way are one step:
    // "30 труб по 5 000 мм → от каждой отрезать 3 390 мм", not thirty steps
    const same = new Map();
    for (const cut of material.cuts) {
      const pieces = piecesText(cut.pieces);
      const key = `cut:${material.material.id}:${cut.item.location?.name ?? ''}:${cut.item.length_mm}:${pieces}`;
      if (same.has(key)) {
        same.get(key).items.push(cut.item);
        continue;
      }
      const step = {
        key,
        kind: 'cut',
        items: [cut.item],
        title: material.material.name,
        pieces,
        length_mm: cut.item.length_mm,
        rest:
          cut.remainder_mm > 0
            ? `остаток ${formatMm(cut.remainder_mm)} ${cut.remainder_fate === 'scrap' ? 'в отходы' : 'на склад'}`
            : 'без остатка',
      };
      same.set(key, step);
      at(cut.item.location).push(step);
    }
    for (const step of same.values()) {
      const many = step.items.length > 1;
      step.detail = many
        ? `${step.items.length} шт. по ${formatMm(step.length_mm)} → от каждой отрезать ${step.pieces} мм`
        : `${step.items[0].code} (${formatMm(step.length_mm)}) → отрезать ${step.pieces} мм`;
      if (many) step.rest = `${step.rest}, у каждой`;
    }
  }
  for (const line of plan?.products ?? []) {
    at(line.product.location).push({
      key: `goods:${line.product.id}`,
      kind: 'goods',
      title: line.product.name,
      detail: `${n(line.quantity)} ${line.product.unit ?? 'шт'}`,
      short: line.quantity > line.available,
    });
  }
  return [...places.values()]
    .map((group) => ({ ...group, steps: [...group.steps].sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'cut' ? -1 : 1)) }))
    .sort((a, b) => (a.place === NO_PLACE) - (b.place === NO_PLACE) || a.place.localeCompare(b.place, 'ru'));
};

/** How many steps of the route are ticked; ticks of steps no longer in it do not count. */
export const progress = (groups, ticked) => {
  const keys = groups.flatMap((g) => g.steps.map((s) => s.key));
  return { done: keys.filter((key) => ticked.includes(key)).length, total: keys.length };
};

export const toggleTick = (draft, key) => ({
  ...draft,
  ticked: draft.ticked.includes(key) ? draft.ticked.filter((k) => k !== key) : [...draft.ticked, key],
});

const ids = (value) => (Array.isArray(value) ? value.filter((x) => Number.isInteger(x) && x > 0) : []);

const isValid = (draft) =>
  Boolean(draft) && typeof draft.key === 'string' && draft.key.length >= 8 && draft.gate && typeof draft.gate === 'object';

/** A draft from the browser, made safe: anything broken gets its empty value. */
export const normalizeDraft2 = (draft) => {
  if (!isValid(draft)) return newDraft2();
  const gate = { ...emptyGate(), ...draft.gate };
  return {
    ...newDraft2(draft.key),
    step: Number.isInteger(draft.step) && draft.step >= 0 && draft.step < STEPS.length ? draft.step : 0,
    customer: draft.customer ? normalizeCustomer(draft.customer) : null,
    gate: {
      width: String(gate.width ?? ''),
      height: String(gate.height ?? ''),
      box: BOXES.includes(gate.box) ? gate.box : 30,
      slat: String(gate.slat ?? DEFAULT_SLAT_MM),
      colour: typeof gate.colour === 'string' ? gate.colour : '',
      opening: gate.opening === 'manual' ? 'manual' : 'motor',
    },
    choices: draft.choices && typeof draft.choices === 'object' ? draft.choices : {},
    overrides: draft.overrides && typeof draft.overrides === 'object' ? draft.overrides : {},
    extras: Array.isArray(draft.extras)
      ? draft.extras.filter((e) => Number.isInteger(e?.product_id) && Number.isInteger(e?.quantity) && e.quantity > 0)
      : [],
    missing: Array.isArray(draft.missing) ? draft.missing.filter((m) => Number.isInteger(m?.id) && typeof m.code === 'string') : [],
    skipped: ids(draft.skipped),
    chosen: ids(draft.chosen),
    ticked: Array.isArray(draft.ticked) ? draft.ticked.filter((k) => typeof k === 'string') : [],
  };
};

// Storage can be missing or blocked (private window); the page must work without it.
export const loadDraft2 = (storage = globalThis.localStorage) => {
  try {
    return normalizeDraft2(JSON.parse(storage.getItem(STORAGE_KEY)));
  } catch {
    return newDraft2();
  }
};

export const saveDraft2 = (draft, storage = globalThis.localStorage) => {
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(draft));
  } catch {
    // Nothing to do: the draft simply will not survive a reload
  }
};
