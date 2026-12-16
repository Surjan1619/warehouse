// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { SECTIONS, sectionHome, sectionOf, visibleSections } from './navigation.js';

test('a worker does not see the admin section', () => {
  const keys = visibleSections(false).map((s) => s.key);
  assert.deepEqual(keys, ['stock', 'receive', 'issue', 'clients', 'catalog']);
});

test('an admin sees every section', () => {
  assert.equal(visibleSections(true).length, SECTIONS.length);
});

test('product types are in the catalog, which a worker sees too', () => {
  assert.equal(sectionOf('/catalog/types').key, 'catalog');
  assert.ok(!sectionOf('/catalog/types').adminOnly);
  assert.equal(sectionOf('/admin/types'), null);
});

test('assembling and issuing goods are in one section, receiving in another', () => {
  assert.equal(sectionOf('/assembly').key, 'issue');
  assert.equal(sectionOf('/issue').key, 'issue');
  assert.equal(sectionOf('/receive').key, 'receive');
  assert.equal(sectionOf('/receive/products').key, 'receive');
});

test('cutting for stock is with the stock, assembling comes first in the issue section', () => {
  assert.equal(sectionOf('/cut').key, 'stock');
  assert.equal(SECTIONS.find((s) => s.key === 'issue').pages[0].path, '/assembly');
});

test('clients have their own section, the new assembly sits next to the old one', () => {
  assert.equal(sectionOf('/clients').key, 'clients');
  assert.equal(sectionOf('/assembly2').key, 'issue');
  assert.deepEqual(sectionOf('/assembly2').pages.map((p) => p.path).slice(0, 2), ['/assembly', '/assembly2']);
});

test('pages outside the sections have none', () => {
  assert.equal(sectionOf('/home'), null);
  assert.equal(sectionOf('/nowhere'), null);
});

test('a section opens on its first page', () => {
  assert.equal(sectionHome(sectionOf('/products')), '/stock');
  assert.equal(sectionHome(sectionOf('/journal')), '/admin');
});

test('every page belongs to exactly one section', () => {
  const paths = SECTIONS.flatMap((s) => s.pages.map((p) => p.path));
  assert.equal(new Set(paths).size, paths.length);
});
