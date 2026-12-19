import { useEffect, useState } from 'react';
import { api } from '../api';
import { isFresh } from '../undoText';
import { ActionCard } from './ActionCard';

const SHOWN_FIRST = 3;

const replace = (list, changed) => list.map((a) => (a.event.id === changed.event.id ? changed : a));

/** "Мои действия сегодня" on the home page: each with its undo. */
export const RecentActions = () => {
  const [actions, setActions] = useState(null);
  const [error, setError] = useState('');
  // The home page is also the way to every section: keep the list short until asked
  const [all, setAll] = useState(false);

  const load = () => api('/actions/recent?limit=10').then(setActions).catch((err) => setError(err.message));
  useEffect(() => {
    load();
  }, []);

  // An undo can free other actions (a cut undone lets its receipt go), so load them all again
  const changed = (action) => {
    setActions((list) => replace(list, action));
    load();
  };

  if (error) return <p className="error" role="alert">{error}</p>;
  if (actions === null) return null;
  return (
    <section className="card">
      <h2>Мои действия сегодня</h2>
      {actions.length === 0 ? (
        <p className="muted">Сегодня вы ещё ничего не делали. Здесь появятся приходы, резки, выдачи и сборки — их можно отменить, если ошиблись.</p>
      ) : (
        <>
          <p className="muted card-hint">Ошиблись — отмените. Можно отменить всё действие или только его часть.</p>
          {(all ? actions : actions.slice(0, SHOWN_FIRST)).map((action) => (
            <ActionCard key={action.event.id} action={action} onChange={changed} />
          ))}
          {!all && actions.length > SHOWN_FIRST && (
            <button type="button" className="btn btn-ghost" onClick={() => setAll(true)}>
              Показать все ({actions.length})
            </button>
          )}
        </>
      )}
    </section>
  );
};

/**
 * Right after an action on a page: that action with its undo. `trigger`
 * changes after every success (e.g. a counter); the card shows only an action
 * made in the last two minutes, so it never offers to undo something older.
 * `onUndone` lets the page reload what the undo changed.
 */
export const LastAction = ({ trigger, onUndone }) => {
  const [action, setAction] = useState(null);

  useEffect(() => {
    if (!trigger) return undefined;
    let current = true;
    api('/actions/recent?limit=1')
      .then(([latest]) => current && setAction(latest && isFresh(latest.event) ? latest : null))
      .catch(() => current && setAction(null));
    return () => {
      current = false;
    };
  }, [trigger]);

  if (!action) return null;
  return (
    <div className="last-action">
      <p className="muted card-hint">Ошиблись? Это можно отменить:</p>
      <ActionCard
        action={action}
        onChange={(changed) => {
          setAction(changed);
          onUndone?.();
        }}
      />
    </div>
  );
};
