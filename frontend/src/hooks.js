import { useEffect, useState } from 'react';
import { api } from './api';

/**
 * Load a list from the API.
 * Returns the items, a function to reload them, and the load error text.
 * With an empty `path` nothing is loaded (e.g. until the user picks what to show).
 */
export function useList(path) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!path) return;
    api(path).then(setItems).catch((err) => setError(err.message));
  }, [path]);

  const reload = async () => {
    if (path) setItems(await api(path));
  };
  return [items, reload, error];
}

/**
 * Run a create / delete request and keep its state for the page:
 * `busy` while it runs, then either `notice` (success) or `error`.
 */
export function useAction() {
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  // conflictText replaces the server message for 409 (duplicate) answers
  const run = async (action, successText, conflictText) => {
    setError('');
    setNotice('');
    setBusy(true);
    try {
      await action();
      setNotice(successText);
      return true;
    } catch (err) {
      setError(err.status === 409 && conflictText ? conflictText : err.message);
      return false;
    } finally {
      setBusy(false);
    }
  };

  return { error, notice, busy, run };
}

// Empty form fields are sent as null; numeric ones as numbers
export const textOrNull = (value) => (value.trim() === '' ? null : value.trim());
export const numberOrNull = (value) => (value === '' ? null : Number(value));

/**
 * Quick lengths per material (GET /materials/quick-lengths): `cut` or
 * `receive`. Returns a function material id -> lengths; without history or
 * on an error simply none, the page works all the same.
 */
export function useQuickLengths(kind) {
  const [map, setMap] = useState(() => new Map());
  useEffect(() => {
    let current = true;
    api(`/materials/quick-lengths?kind=${kind}`)
      .then((rows) => current && setMap(new Map(rows.map((row) => [row.material_id, row.lengths_mm]))))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [kind]);
  return (materialId) => map.get(Number(materialId)) ?? [];
}

/** Клиенты по набранному телефону или имени; пустой запрос — последние. */
export function useClientSearch(query, version = 0) {
  const [found, setFound] = useState({ query: null, list: [] });
  const [error, setError] = useState('');
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      api(`/customers/?q=${encodeURIComponent(query.trim())}`)
        .then((list) => {
          if (!current) return;
          setFound({ query, list });
          setError('');
        })
        .catch((err) => current && setError(err.message));
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query, version]);
  return { list: found.list, searching: found.query !== query, error };
}

/** Materials and products below their minimum (GET /low-stock/); none on an error. */
export function useLowStock() {
  const [entries, setEntries] = useState([]);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let current = true;
    api('/low-stock/')
      .then((list) => current && setEntries(list))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [version]);
  return [entries, () => setVersion((v) => v + 1)];
}
