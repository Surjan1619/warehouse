// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { markMissing, planRequest } from './assemblyDraft.js';
import { addStockPieces, batchRequest, cutErrorText, cutsCount, fromRecent, stockDraft, toRecentPieces } from './stockCut.js';

const item = (id, length_mm = 6000) => ({ id, code: `T-${String(id).padStart(6, '0')}`, length_mm });

test('the pipe the worker came with is cut first', () => {
  assert.deepEqual(stockDraft(12).chosen, [12]);
  assert.deepEqual(stockDraft().chosen, []);
  assert.deepEqual(stockDraft(Number('x') || null).chosen, []);
  assert.deepEqual(planRequest({ ...addStockPieces(stockDraft(12), 1, 1000, 2) }).prefer_item_ids, [12]);
});

test('every piece goes to stock, equal lengths make one line', () => {
  let draft = addStockPieces(stockDraft(), 1, 1000, 2);
  draft = addStockPieces(draft, 1, 1000, 3);
  draft = addStockPieces(draft, 1, 500, 1);
  assert.deepEqual(
    draft.cuts.map(({ length_mm, quantity, used }) => [length_mm, quantity, used]),
    [[1000, 5, false], [500, 1, false]],
  );
  assert.deepEqual(planRequest(draft).materials, [
    { material_id: 1, pieces: [{ length_mm: 1000, quantity: 5, used: false }, { length_mm: 500, quantity: 1, used: false }] },
  ]);
});

const plan = {
  ok: true,
  materials: [
    {
      material: { id: 1 },
      cuts: [
        { item: item(3), pieces: [{ length_mm: 1000, used: false }, { length_mm: 1000, used: false }] },
        { item: item(4), pieces: [{ length_mm: 500, used: false }] },
      ],
    },
  ],
};

test('the batch cuts exactly the pipes of the plan, pieces to stock', () => {
  assert.deepEqual(batchRequest(plan, stockDraft()), {
    cuts: [
      { source_item_id: 3, pieces: [{ length_mm: 1000, used: false }, { length_mm: 1000, used: false }] },
      { source_item_id: 4, pieces: [{ length_mm: 500, used: false }] },
    ],
  });
  assert.equal(cutsCount(plan), 2);
  assert.equal(cutsCount(null), 0);
});

test('pipes not found in place go with the batch to the journal', () => {
  const draft = markMissing(stockDraft(), item(9));
  assert.deepEqual(batchRequest(plan, draft).missing_item_ids, [9]);
});

test('a recent job goes back into the list, even one that had used pieces', () => {
  const draft = addStockPieces(addStockPieces(stockDraft(), 2, 1000, 2), 2, 700, 1);
  const pieces = toRecentPieces(draft);
  assert.deepEqual(pieces, [
    { length_mm: 1000, used: false },
    { length_mm: 1000, used: false },
    { length_mm: 700, used: false },
  ]);
  const back = fromRecent({ material_id: 2, pieces: [...pieces, { length_mm: 700, used: true }] });
  assert.deepEqual(
    back.cuts.map(({ material_id, length_mm, quantity, used }) => [material_id, length_mm, quantity, used]),
    [[2, 1000, 2, false], [2, 700, 2, false]],
  );
});

test('server messages are worded for the worker', () => {
  assert.match(cutErrorText('Piece T-000003 is no longer free (status: cut); refresh the plan'), /уже взяли/);
  assert.match(cutErrorText('This piece cannot be cut (current status: used)'), /уже взяли/);
  assert.match(cutErrorText('A piece marked as missing cannot be cut in the same action'), /нет на месте/);
  assert.equal(cutErrorText('Something else'), 'Something else');
  assert.equal(cutErrorText(''), '');
});
