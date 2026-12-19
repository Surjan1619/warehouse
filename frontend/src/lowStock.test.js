// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { leftText, linkOf, lowIds, metresText, minimumText, parseMinimum, warningsAfter } from './lowStock.js';

test('metres with at most one decimal', () => {
  assert.equal(metresText(9000), '9 м');
  assert.equal(metresText(9500), '9,5 м');
  assert.equal(metresText(300), '0,3 м');
  assert.equal(metresText(12345), '12,3 м');
  assert.equal(metresText(120000), '120 м');
});

test('how much is left of the minimum', () => {
  assert.equal(leftText({ kind: 'material', left: 9000, minimum: 18000 }), '9 м из 18 м');
  assert.equal(leftText({ kind: 'product', left: 1, minimum: 4, unit: 'шт' }), '1 шт. из 4');
  assert.equal(leftText({ kind: 'product', left: 2, minimum: 5, unit: 'пар' }), '2 пар из 5');
});

test('each warning leads to its place in «Склад»', () => {
  assert.equal(linkOf({ kind: 'material', id: 3 }), '/stock?material=3');
  assert.equal(linkOf({ kind: 'product', id: 3 }), '/products');
  const ids = lowIds([{ kind: 'material', id: 3 }, { kind: 'product', id: 3 }, { kind: 'product', id: 5 }]);
  assert.deepEqual([...ids.materials], [3]);
  assert.deepEqual([...ids.products], [3, 5]);
  assert.equal(lowIds(null).materials.size, 0);
});

test('the admin types metres for a material, a count for goods', () => {
  assert.deepEqual(parseMinimum('50', 'material'), { value: 50000 });
  assert.deepEqual(parseMinimum('12,5 м', 'material'), { value: 12500 });
  assert.deepEqual(parseMinimum(' ', 'material'), { value: null });
  assert.deepEqual(parseMinimum('0', 'material'), { value: null });
  assert.ok(parseMinimum('много', 'material').error);
  assert.deepEqual(parseMinimum('4', 'product'), { value: 4 });
  assert.ok(parseMinimum('2,5', 'product').error);
  assert.ok(parseMinimum('-1', 'product').error);
  assert.equal(minimumText(12500, 'material'), '12,5');
  assert.equal(minimumText(4, 'product'), '4');
  assert.equal(minimumText(null, 'product'), '');
});

const plan = {
  materials: [
    { material: { name: 'Вал', min_stock_mm: 10000 }, cuts: [{}], left_after_mm: 3000 },
    { material: { name: 'Короб', min_stock_mm: 5000 }, cuts: [{}], left_after_mm: 9000 },
    { material: { name: 'Шина', min_stock_mm: null }, cuts: [{}], left_after_mm: 0 },
    { material: { name: 'Ламели', min_stock_mm: 5000 }, cuts: [], left_after_mm: 0 },
  ],
  products: [
    { product: { name: 'Мотор', min_quantity: 2, unit: 'кмт' }, available: 2, quantity: 1 },
    { product: { name: 'Пульт', min_quantity: 2, unit: 'шт' }, available: 9, quantity: 1 },
    { product: { name: 'Кольцо', min_quantity: null, unit: 'шт' }, available: 1, quantity: 1 },
  ],
};

test('what an assembly leaves below its minimum', () => {
  assert.deepEqual(warningsAfter(plan), [
    'Вал: останется 3 м (минимум 10 м)',
    'Мотор: останется 1 кмт (минимум 2)',
  ]);
  assert.deepEqual(warningsAfter(null), []);
});
