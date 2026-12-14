// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { NO_TYPE, amount, findProducts, groupByType, productLabel, unitOf } from './productOptions.js';

const product = (id, name, type, extra = {}) => ({
  id,
  name,
  quantity: 1,
  product_type: type ? { id: type.length, name: type } : null,
  location: null,
  ...extra,
});

test('the label shows the name, the type, the quantity and the place', () => {
  assert.equal(
    productLabel(product(1, 'Мотор 600', 'Моторы', { quantity: 5, location: { name: 'Стеллаж А' } })),
    'Мотор 600 · Моторы — 5 шт. (Стеллаж А)',
  );
});

test('without a type the label stays short, and a product that ran out says so', () => {
  assert.equal(productLabel(product(1, 'Ручка', null, { quantity: null })), 'Ручка — нет на складе');
  assert.equal(productLabel(product(1, 'Ручка', null, { quantity: 0, unit: 'пар' })), 'Ручка — нет на складе');
});

const goods = [
  product(1, 'Мотор AM2-600', 'Приводы', { sku: 'AM2-600-KIT' }),
  product(2, 'Пульт 4 кнопки', 'Пульты', { sku: 'AT-4N' }),
  product(3, 'Ёлочка крепёжная', null, { sku: null }),
];
const ids = (list) => list.map((p) => p.id);

test('search finds goods by any part of the name, in any case and order', () => {
  assert.deepEqual(ids(findProducts(goods, 'мотор')), [1]);
  assert.deepEqual(ids(findProducts(goods, '600 МОТОР')), [1]);
  assert.deepEqual(ids(findProducts(goods, 'мотор пульт')), []);
});

test('search finds goods by the supplier code and by the type', () => {
  assert.deepEqual(ids(findProducts(goods, 'at-4n')), [2]);
  assert.deepEqual(ids(findProducts(goods, 'привод')), [1]);
});

test('search does not tell е from ё', () => {
  assert.deepEqual(ids(findProducts(goods, 'елочка')), [3]);
});

test('an empty search keeps every product', () => {
  assert.deepEqual(ids(findProducts(goods, '  ')), [1, 2, 3]);
});

test('products are grouped by type, goods without a type last', () => {
  const groups = groupByType([
    product(1, 'Пульт 4 кнопки', 'Пульты'),
    product(2, 'Ручка', null),
    product(3, 'Мотор 800', 'Моторы'),
    product(4, 'Мотор 600', 'Моторы'),
  ]);
  assert.deepEqual(
    groups.map((g) => [g.title, g.items.map((p) => p.id)]),
    [['Моторы', [4, 3]], ['Пульты', [1]], [NO_TYPE, [2]]],
  );
});

test('an empty list gives no groups', () => {
  assert.deepEqual(groupByType([]), []);
});

test('pairs and sets keep their number and show their unit', () => {
  assert.equal(productLabel(product(2, 'Ролик RGV/77', null, { quantity: 100, unit: 'пар' })), 'Ролик RGV/77 — 100 пар');
  assert.equal(amount(60, 'кмт'), '60 кмт');
  assert.equal(amount(5, 'шт'), '5 шт.');
});

test('goods without a unit are pieces', () => {
  assert.equal(unitOf({ quantity: 3 }), 'шт');
  assert.equal(unitOf(undefined), 'шт');
  assert.equal(amount(null), '0 шт.');
});
