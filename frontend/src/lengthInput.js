// Lengths as a worker types them: "2700", "2 700", "2,7 м", "2.7", "270 см",
// "2700 мм". A number with a comma or a dot and no unit is metres ("2,7" is
// 2 700 mm), a whole number without a unit is millimetres (decision of the
// owner, 16.12.2026). The site always shows the millimetres before using them.
// Pure functions, tested in lengthInput.test.js.

// Longest length the server accepts for a piece
export const MAX_LENGTH_MM = 100000;

const UNITS = { мм: 1, mm: 1, см: 10, cm: 10, м: 1000, m: 1000 };

const PATTERN = /^(\d+(?:[.,]\d+)?)(мм|mm|см|cm|м|m)?\.?$/;

/**
 * Read a typed length. Returns { mm } with whole millimetres, { mm: null }
 * for an empty field, or { error } with the reason in Russian.
 */
export const parseLength = (text) => {
  const compact = String(text ?? '')
    .toLowerCase()
    .replace(/[\s\u00a0\u202f]/g, '');
  if (compact === '') return { mm: null };
  const match = PATTERN.exec(compact);
  if (!match) return { error: 'Не понятно, какая длина. Пример: 2700 или 2,7 м' };
  const [, number, unit] = match;
  const decimal = /[.,]/.test(number);
  const factor = unit ? UNITS[unit] : decimal ? 1000 : 1;
  const value = Number(number.replace(',', '.')) * factor;
  const mm = Math.round(value);
  if (Math.abs(value - mm) > 1e-6) return { error: 'Точность — до миллиметра' };
  if (mm <= 0) return { error: 'Длина должна быть больше нуля' };
  if (mm > MAX_LENGTH_MM) return { error: `Слишком длинно: не больше ${MAX_LENGTH_MM.toLocaleString('ru-RU')} мм` };
  return { mm };
};

/** "2 700 мм" */
export const formatMm = (mm) => `${mm.toLocaleString('ru-RU')} мм`;

/**
 * The line under the field: what the program understood, when it is not
 * obvious from what was typed (a plain "2700" needs no "= 2 700 мм").
 */
export const lengthHint = (text) => {
  const parsed = parseLength(text);
  if (parsed.error) return { error: parsed.error };
  if (parsed.mm === null) return null;
  const plain = String(text).replace(/[\s\u00a0\u202f]/g, '') === String(parsed.mm);
  return plain ? null : { text: `= ${formatMm(parsed.mm)}` };
};
