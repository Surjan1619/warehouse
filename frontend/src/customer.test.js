// Run with: npm test   (Node built-in test runner, no extra packages)
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  changes,
  createBody,
  describeCustomer,
  emptyCustomer,
  formatPhone,
  fromServer,
  isComplete,
  localPhone,
  missingFields,
  normalizeCustomer,
  searchQuery,
} from './customer.js';

const server = { id: 3, kind: 'person', name: 'Арам Петросян', phone: '091123456', address: 'Ереван', note: null };

test('a phone written in different ways gives the same local digits as on the server', () => {
  for (const typed of ['+374 91 12-34-56', '00374 91 123456', '(091) 12 34 56', '091123456']) {
    assert.equal(localPhone(typed), '091123456');
  }
});

test('a local phone is shown in groups, other lengths as they are', () => {
  assert.equal(formatPhone('091123456'), '091 12 34 56');
  assert.equal(formatPhone('12345678'), '12345678');
  assert.equal(formatPhone(null), '');
});

test('a new customer needs a phone, a name and an address', () => {
  assert.deepEqual(missingFields(emptyCustomer()), ['телефон', 'имя', 'адрес']);
  const company = { ...emptyCustomer(), kind: 'company', phone: '010 55 66 77', address: 'Ереван' };
  assert.deepEqual(missingFields(company), ['название компании']);
  assert.ok(isComplete({ ...company, name: 'ООО Ворота' }));
  // Spaces are not a name, and five digits are not a phone
  assert.deepEqual(missingFields({ ...company, name: '   ', phone: '12345' }), ['телефон', 'название компании']);
});

test('a new customer is sent trimmed, an empty note as nothing', () => {
  const customer = { ...emptyCustomer(), name: ' Арам ', phone: ' 091 12 34 56 ', address: ' Ереван ', note: '  ' };
  assert.deepEqual(createBody(customer), {
    kind: 'person', name: 'Арам', phone: '091 12 34 56', address: 'Ереван', note: null,
  });
});

test('a picked customer sends only what the worker corrected', () => {
  const picked = fromServer(server);
  assert.equal(picked.phone, '091 12 34 56');
  assert.equal(changes(picked), null);
  // The same number written another way is not a change
  assert.equal(changes({ ...picked, phone: '+374 91 123456' }), null);
  assert.deepEqual(changes({ ...picked, address: ' Гюмри ', note: 'второй этаж' }), { address: 'Гюмри', note: 'второй этаж' });
  // A customer not saved yet has nothing to correct
  assert.equal(changes({ ...emptyCustomer(), name: 'Арам' }), null);
});

test('typing a phone or a name searches, a picked customer does not', () => {
  assert.equal(searchQuery({ ...emptyCustomer(), phone: '09' }), '');
  assert.equal(searchQuery({ ...emptyCustomer(), phone: '091' }), '091');
  assert.equal(searchQuery({ ...emptyCustomer(), name: 'Ар' }), 'Ар');
  assert.equal(searchQuery({ ...emptyCustomer(), phone: '091 1', name: 'Арам' }), '091 1');
  assert.equal(searchQuery(fromServer(server)), '');
});

test('a customer is described in one line', () => {
  assert.equal(describeCustomer(fromServer(server)), 'Арам Петросян · 091 12 34 56 · Ереван');
});

test('a customer from an old or damaged draft becomes a valid one', () => {
  assert.deepEqual(normalizeCustomer(undefined), emptyCustomer());
  assert.deepEqual(normalizeCustomer({ id: -1, kind: 'shop', name: 5, original: {} }), emptyCustomer());
  const picked = fromServer(server);
  assert.deepEqual(normalizeCustomer(JSON.parse(JSON.stringify(picked))), picked);
});

test('server messages about a client are in Russian', async () => {
  const { clientErrorText } = await import('./customer.js');
  assert.match(clientErrorText('A customer with this phone already exists'), /уже есть/);
  assert.match(clientErrorText('Invalid phone number'), /от 6 до 15 цифр/);
  assert.match(clientErrorText('Customer not found'), /больше нет/);
  assert.equal(clientErrorText('Something else'), 'Something else');
});
