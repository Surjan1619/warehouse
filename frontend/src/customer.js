// The customer of an assembly, as the worker fills it in at the top of the
// assembly page. Pure functions, tested in customer.test.js.
//
// A customer in the draft: { id, kind, name, phone, address, note, original }.
// `id` is null until the customer is saved on the server; `original` keeps the
// server's values of a picked customer, so that only real corrections are sent.

export const KINDS = ['person', 'company'];
const FIELDS = ['kind', 'name', 'phone', 'address', 'note'];

export const emptyCustomer = () => ({
  id: null, kind: 'person', name: '', phone: '', address: '', note: '', original: null,
});

/** The digits of a typed phone. */
export const phoneDigits = (text) => (text ?? '').replace(/\D/g, '');

/**
 * The local form the server keeps: "+374 91 12-34-56" and "091 12 34 56" are
 * both "091123456". Same rule as normalize_phone in app/repo/customers.py.
 */
export const localPhone = (text) => {
  let digits = phoneDigits(text);
  if (digits.startsWith('00')) digits = digits.slice(2);
  if (digits.startsWith('374') && digits.length === 11) digits = `0${digits.slice(3)}`;
  return digits;
};

/** "091123456" → "091 12 34 56"; other lengths stay as they are. */
export const formatPhone = (digits) =>
  /^\d{9}$/.test(digits ?? '') ? `${digits.slice(0, 3)} ${digits.slice(3, 5)} ${digits.slice(5, 7)} ${digits.slice(7)}` : digits ?? '';

/** A customer from the server, as the draft keeps it. */
export const fromServer = (c) => {
  const values = {
    kind: KINDS.includes(c.kind) ? c.kind : 'person',
    name: c.name ?? '',
    phone: formatPhone(c.phone),
    address: c.address ?? '',
    note: c.note ?? '',
  };
  return { id: c.id, ...values, original: values };
};

/** Fields the worker still has to fill in, in Russian, in the order of the form. */
export const missingFields = (customer) => {
  const missing = [];
  if (localPhone(customer.phone).length < 6) missing.push('телефон');
  if (!customer.name.trim()) missing.push(customer.kind === 'company' ? 'название компании' : 'имя');
  if (!customer.address.trim()) missing.push('адрес');
  return missing;
};

export const isComplete = (customer) => missingFields(customer).length === 0;

const clean = (customer) => ({
  kind: customer.kind,
  name: customer.name.trim(),
  phone: customer.phone.trim(),
  address: customer.address.trim(),
  note: customer.note.trim() || null,
});

/** Body of POST /customers for a customer that is not saved yet. */
export const createBody = (customer) => clean(customer);

/**
 * Body of PATCH /customers/{id}: only the fields the worker changed after
 * picking the customer; null when nothing changed. A phone written another
 * way but with the same digits is not a change.
 */
export const changes = (customer) => {
  if (customer.id === null || !customer.original) return null;
  const now = clean(customer);
  const before = clean(customer.original);
  const changed = {};
  for (const field of FIELDS) {
    const same = field === 'phone' ? localPhone(now.phone) === localPhone(before.phone) : now[field] === before[field];
    if (!same) changed[field] = now[field];
  }
  return Object.keys(changed).length > 0 ? changed : null;
};

/**
 * What to search for while the worker types: the phone once three digits are
 * typed, otherwise the name once two letters are. Empty: nothing to search.
 */
export const searchQuery = (customer) => {
  if (customer.id !== null) return '';
  if (phoneDigits(customer.phone).length >= 3) return customer.phone.trim();
  if (customer.name.trim().length >= 2) return customer.name.trim();
  return '';
};

/** One line about a customer for a suggestion or a summary. */
export const describeCustomer = (c) =>
  [c.name, formatPhone(localPhone(c.phone)), c.address].filter(Boolean).join(' · ');

/** A customer from an old or damaged draft becomes a valid one. */
export const normalizeCustomer = (value) => {
  if (!value || typeof value !== 'object') return emptyCustomer();
  const text = (v) => (typeof v === 'string' ? v : '');
  const id = Number.isInteger(value.id) && value.id > 0 ? value.id : null;
  return {
    id,
    kind: KINDS.includes(value.kind) ? value.kind : 'person',
    name: text(value.name),
    phone: text(value.phone),
    address: text(value.address),
    note: text(value.note),
    original: id !== null && value.original && typeof value.original === 'object' ? value.original : null,
  };
};

/** Server messages about a client, in Russian. */
export const clientErrorText = (message) => {
  if (message === 'A customer with this phone already exists') return 'Клиент с таким телефоном уже есть. Найдите его в поиске.';
  if (message === 'Invalid phone number') return 'Проверьте телефон: нужно от 6 до 15 цифр.';
  if (message === 'Customer not found') return 'Этого клиента больше нет в базе.';
  return message;
};
