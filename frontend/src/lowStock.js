// Low-stock warnings (item 8): the admin sets a minimum per material (total
// metres of free pieces) and per product (in its unit); the home page lists
// what is below it, «Склад» marks it, and the assemblies warn when taking
// something leaves it below. Pure functions, tested in lowStock.test.js.

import { amount } from './productOptions.js';

/** "9 м", "9,5 м", "0,3 м": metres with at most one decimal. */
export const metresText = (mm) => `${(mm / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} м`;

/** "9 м из 18 м", "1 шт. из 4" — how much is left of its minimum. */
export const leftText = (entry) =>
  entry.kind === 'material'
    ? `${metresText(entry.left)} из ${metresText(entry.minimum)}`
    : `${amount(entry.left, entry.unit)} из ${entry.minimum}`;

/** Where the worker sees it in «Склад». */
export const linkOf = (entry) => (entry.kind === 'material' ? `/stock?material=${entry.id}` : '/products');

/** Ids below their minimum, by kind, to mark tiles and rows. */
export const lowIds = (entries) => ({
  materials: new Set((entries ?? []).filter((e) => e.kind === 'material').map((e) => e.id)),
  products: new Set((entries ?? []).filter((e) => e.kind === 'product').map((e) => e.id)),
});

/**
 * The minimum as the admin types it: metres for a material ("50", "12,5"),
 * a count for a product. '' — no minimum. Returns { value } (mm or count,
 * null for none) or { error }.
 */
export const parseMinimum = (text, kind) => {
  const clean = String(text ?? '').replace(/[\s ]/g, '').replace(/м$/i, '').replace(',', '.');
  if (clean === '') return { value: null };
  if (!/^\d+(\.\d+)?$/.test(clean)) return { error: kind === 'material' ? 'Введите метры, например 50 или 12,5' : 'Введите целое число' };
  const number = Number(clean);
  if (kind === 'material') return { value: Math.round(number * 1000) || null };
  if (!Number.isInteger(number)) return { error: 'Введите целое число' };
  return { value: number || null };
};

/** The minimum as the prompt shows it again: "50" (metres) or "4"; '' when none. */
export const minimumText = (value, kind) => {
  if (!value) return '';
  return kind === 'material' ? String(value / 1000).replace('.', ',') : String(value);
};

/**
 * What an assembly (its plan from POST /assemblies/plan) leaves below the
 * minimum: one line per material or product, e.g. "Вал RT70: останется 3 м
 * (минимум 10 м)". Things already below stay in the list: taking more
 * makes it worse.
 */
export const warningsAfter = (plan) => {
  const lines = [];
  for (const planned of plan?.materials ?? []) {
    const minimum = planned.material.min_stock_mm;
    if (minimum && planned.cuts.length > 0 && planned.left_after_mm < minimum) {
      lines.push(
        `${planned.material.name}: останется ${metresText(Math.max(planned.left_after_mm, 0))} (минимум ${metresText(minimum)})`,
      );
    }
  }
  for (const planned of plan?.products ?? []) {
    const minimum = planned.product.min_quantity;
    const after = planned.available - planned.quantity;
    if (minimum && after < minimum) {
      lines.push(
        `${planned.product.name}: останется ${amount(Math.max(after, 0), planned.product.unit ?? 'шт')} (минимум ${minimum})`,
      );
    }
  }
  return lines;
};
