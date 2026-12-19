import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isAdminUser, localDayStart, mayCancelCut, mayChange, mayCorrectLength } from './permissions.js';

const admin = { id: 1, role: 'admin' };
const worker = { id: 2, role: 'worker' };
// Midday local time, so "earlier today" and "yesterday" do not depend on the time zone
const now = new Date(2026, 11, 17, 12, 0);
const earlierToday = new Date(2026, 11, 17, 9, 30).toISOString();
const yesterday = new Date(2026, 11, 16, 23, 59).toISOString();
// The server often sends UTC without an offset
const naive = (iso) => iso.replace('Z', '');

test('only the admin role is the admin', () => {
  assert.equal(isAdminUser(admin), true);
  assert.equal(isAdminUser(worker), false);
  assert.equal(isAdminUser(null), false);
});

test('local day starts at midnight', () => {
  const start = localDayStart(now);
  assert.equal(start.getHours(), 0);
  assert.equal(start.getDate(), 17);
});

test('a worker changes only their own of today', () => {
  assert.equal(mayChange(worker, 2, earlierToday, now), true);
  assert.equal(mayChange(worker, 2, naive(earlierToday), now), true);
  assert.equal(mayChange(worker, 3, earlierToday, now), false);
  assert.equal(mayChange(worker, 2, yesterday, now), false);
  assert.equal(mayChange(worker, 2, naive(yesterday), now), false);
  assert.equal(mayChange(worker, null, earlierToday, now), false);
  assert.equal(mayChange(worker, 2, null, now), false);
  assert.equal(mayChange(null, 2, earlierToday, now), false);
});

test('the admin changes anything', () => {
  assert.equal(mayChange(admin, 3, yesterday, now), true);
  assert.equal(mayChange(admin, null, null, now), true);
});

test('length: who received the piece', () => {
  const piece = { created_by: { id: 2 }, created_at: naive(earlierToday) };
  assert.equal(mayCorrectLength(worker, piece, now), true);
  assert.equal(mayCorrectLength({ id: 5, role: 'worker' }, piece, now), false);
  assert.equal(mayCorrectLength(worker, { created_by: null, created_at: earlierToday }, now), false);
});

test('cancel cut: who made the cut, not who received the piece', () => {
  const piece = { created_by: { id: 5 }, created_at: yesterday, cut_by_id: 2, cut_at: naive(earlierToday) };
  assert.equal(mayCancelCut(worker, piece, now), true);
  assert.equal(mayCancelCut(worker, { ...piece, cut_at: yesterday }, now), false);
  assert.equal(mayCancelCut(worker, { ...piece, cut_by_id: 5 }, now), false);
  assert.equal(mayCancelCut(admin, { ...piece, cut_by_id: null, cut_at: null }, now), true);
});
