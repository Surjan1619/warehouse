// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { formatMm, lengthHint, MAX_LENGTH_MM, parseLength } from './lengthInput.js';

const mm = (text) => parseLength(text).mm;

test('a whole number without a unit is millimetres', () => {
  assert.equal(mm('2700'), 2700);
  assert.equal(mm(' 2 700 '), 2700);
  assert.equal(mm('2 700'), 2700); // as the site itself prints numbers
});

test('a comma or a dot without a unit is metres', () => {
  assert.equal(mm('2,7'), 2700);
  assert.equal(mm('2.7'), 2700);
  assert.equal(mm('2,75'), 2750);
  assert.equal(mm('0,5'), 500);
});

test('units are understood in Russian and Latin, with or without a space', () => {
  assert.equal(mm('2,7 м'), 2700);
  assert.equal(mm('2,7м'), 2700);
  assert.equal(mm('3 М'), 3000);
  assert.equal(mm('3m'), 3000);
  assert.equal(mm('270 см'), 2700);
  assert.equal(mm('27,5 см'), 275);
  assert.equal(mm('2700 мм'), 2700);
  assert.equal(mm('2700mm'), 2700);
  assert.equal(mm('2,7 м.'), 2700);
});

test('an empty field is no length, not an error', () => {
  assert.deepEqual(parseLength(''), { mm: null });
  assert.deepEqual(parseLength('   '), { mm: null });
  assert.deepEqual(parseLength(undefined), { mm: null });
});

test('what cannot be a length is explained', () => {
  assert.match(parseLength('abc').error, /Не понятно/);
  assert.match(parseLength('2,7 км').error, /Не понятно/);
  assert.match(parseLength('-5').error, /Не понятно/);
  assert.match(parseLength('2,7555').error, /до миллиметра/);
  assert.match(parseLength('0').error, /больше нуля/);
  assert.match(parseLength('0,0').error, /больше нуля/);
  assert.match(parseLength('200 м').error, /Слишком длинно/);
  assert.equal(mm(String(MAX_LENGTH_MM)), MAX_LENGTH_MM);
});

test('the line under the field shows the millimetres when they are not obvious', () => {
  assert.equal(lengthHint('2700'), null);
  assert.equal(lengthHint(''), null);
  assert.deepEqual(lengthHint('2,7 м'), { text: `= ${formatMm(2700)}` });
  assert.deepEqual(lengthHint('2 700'), null);
  assert.ok(lengthHint('abc').error);
  assert.equal(formatMm(2700), '2 700 мм');
});

test('more ways of writing the same length', () => {
  assert.equal(mm('2,70 м'), 2700);
  assert.equal(mm('2.700'), 2700); // a dot is a decimal point: 2,7 metres
  assert.equal(mm('0,001 м'), 1);
  assert.equal(mm('1,5 cm'), 15);
  assert.equal(mm('007'), 7);
  assert.equal(mm('3 м'), 3000);
  assert.equal(mm('\t2700\n'), 2700);
});

test('two numbers or a unit in front are not a length', () => {
  assert.ok(parseLength('2,7,5').error);
  assert.ok(parseLength('м 2,7').error);
  assert.ok(parseLength('2 x 3').error);
  assert.ok(parseLength('1e3').error);
});
