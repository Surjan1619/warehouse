import test from 'node:test';
import assert from 'node:assert/strict';
import { blockText, canOfferUndo, confirmText, isFresh, partText, undoAllLabel, wholeBlockText } from './undoText.js';
import { describeEvent } from './journalText.js';

const receipt = { id: 1, action: 'receive', quantity: 3, length_mm: 18000, details: { piece_length_mm: 6000, item_ids: [5, 6, 7] } };

test('reasons are told in words, with the pieces concerned', () => {
  assert.equal(blockText(null), '');
  assert.equal(blockText({ code: 'cut_further', items: ['T-000012'] }), 'Кусок T-000012 уже разрезан дальше. Сначала отмените ту резку');
  assert.equal(blockText({ code: 'pieces_changed', items: ['T-000001'] }), 'Заготовку T-000001 уже разрезали, выдали или списали');
  assert.equal(
    blockText({ code: 'pieces_changed', items: ['T-000001', 'T-000002'] }),
    'Заготовки T-000001, T-000002 уже разрезали, выдали или списали',
  );
  assert.equal(blockText({ code: 'not_enough', items: [], left: 1200 }), 'Часть уже выдана: на складе осталось 1 200');
  assert.match(blockText({ code: 'not_today' }), /только сегодняшние/);
  assert.equal(blockText({ code: 'something new' }), 'Отменить нельзя');
});

test('the question names exactly what is undone', () => {
  assert.equal(
    confirmText(receipt),
    'Отменить приход 3 шт. по 6 000 мм? Они исчезнут из остатков.',
  );
  const piece = { item: { id: 6, code: 'T-000006', length_mm: 6000 }, event: receipt };
  assert.equal(confirmText(receipt, piece), 'Отменить приход заготовки T-000006 (6 000 мм)? Она исчезнет из остатков.');

  const assembly = { action: 'assemble', details: { assembly_id: 12 } };
  const issue = { action: 'product_issue', quantity: 2, product: { name: 'Пульт' }, details: { unit: 'шт' } };
  assert.equal(confirmText(assembly, { event: issue }), 'Вернуть на склад: Пульт +2 шт.?');
  assert.match(confirmText(assembly), /всю сборку №12/);
  const cut = { action: 'cut', stock_item: { code: 'T-000003' } };
  assert.equal(confirmText(cut), 'Отменить резку T-000003? Она вернётся на склад целой, куски будут отменены.');
});

test('a part reads as a piece or as its journal entry', () => {
  assert.equal(partText({ item: { code: 'T-000006', length_mm: 6000 } }), 'T-000006 — 6 000 мм');
  const cut = { action: 'cut', length_mm: 6000, stock_item: { code: 'T-000003' }, details: { pieces_mm: [2000], remainder_mm: 4000 } };
  assert.equal(partText({ event: cut }), describeEvent(cut));
});

test('the whole-action button says how much it takes back', () => {
  assert.equal(undoAllLabel(receipt), 'Отменить весь приход (3 шт.)');
  assert.equal(undoAllLabel({ ...receipt, quantity: 1 }), 'Отменить');
  assert.equal(undoAllLabel({ action: 'assemble' }), 'Отменить всю сборку');
  assert.equal(undoAllLabel({ action: 'import' }), 'Отменить весь документ');
  // After a part was undone, the button takes back the rest
  assert.equal(undoAllLabel(receipt, { partly: false, left: 3 }), 'Отменить весь приход (3 шт.)');
  assert.equal(undoAllLabel(receipt, { partly: true, left: 2 }), 'Отменить остальные (2 шт.)');
  assert.equal(undoAllLabel({ action: 'assemble' }, { partly: true, left: 1 }), 'Отменить остальное в сборке');
});

test('only an action of the last two minutes is offered after a page action', () => {
  const now = Date.parse('2026-12-15T10:00:00Z');
  assert.equal(isFresh({ created_at: '2026-12-15T09:59:00+00:00' }, now), true);
  assert.equal(isFresh({ created_at: '2026-12-15T09:57:00+00:00' }, now), false);
  assert.equal(isFresh(null, now), false);
});

test('the journal offers undo only where it makes sense', () => {
  assert.equal(canOfferUndo(receipt), true);
  assert.equal(canOfferUndo({ ...receipt, undone_at: '2026-12-15T10:00:00+00:00' }), false);
  assert.equal(canOfferUndo({ action: 'scrap', cut_operation_id: 4 }), false);
  assert.equal(canOfferUndo({ action: 'scrap', cut_operation_id: null }), true);
  assert.equal(canOfferUndo({ action: 'missing' }), false);
  assert.equal(canOfferUndo({ action: 'undo' }), false);
});

test('the whole action points at its parts when only some of them are stuck', () => {
  const parts = [{ undone: false, blocked: { code: 'pieces_changed', items: ['T-1'] } }, { undone: false, blocked: null }];
  const stuck = { state: 'done', blocked: { code: 'pieces_changed', items: ['T-1'] }, parts };
  assert.equal(wholeBlockText(stuck), 'Часть уже нельзя отменить — отмените остальное по отдельности');
  assert.equal(wholeBlockText({ ...stuck, parts: [] }), 'Заготовку T-1 уже разрезали, выдали или списали');
  assert.match(wholeBlockText({ ...stuck, blocked: { code: 'not_today' } }), /только сегодняшние/);
  assert.equal(wholeBlockText({ ...stuck, state: 'undone' }), '');
  assert.equal(wholeBlockText({ ...stuck, blocked: null }), '');
});
