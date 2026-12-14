// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { rowLabels } from './tableLabels.js';

test('every cell gets the heading of its column', () => {
  assert.deepEqual(rowLabels(['Номер', 'Длина, мм', 'Статус', ''], [1, 1, 1, 1]), ['Номер', 'Длина, мм', 'Статус', '']);
});

test('a cell spanning columns takes the heading where it starts', () => {
  assert.deepEqual(rowLabels(['Из заготовки', 'Номер', 'Длина, мм', 'Статус'], [2, 1, 1]), ['Из заготовки', 'Длина, мм', 'Статус']);
});

test('cells beyond the headings get no label', () => {
  assert.deepEqual(rowLabels(['Номер'], [1, 1]), ['Номер', '']);
  assert.deepEqual(rowLabels([], [1]), ['']);
});

test('a missing or zero span counts as one column', () => {
  assert.deepEqual(rowLabels(['A', 'B'], [0, undefined]), ['A', 'B']);
});
