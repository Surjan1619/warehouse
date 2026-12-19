import { useState } from 'react';
import { api } from '../api';
import { describeEvent } from '../journalText';
import { ACTION_LABELS } from '../labels';
import { FOLD_PARTS_OVER, STATE_LABELS, blockText, confirmText, partText, timeOf, undoAllLabel, wholeBlockText } from '../undoText';

// One part of an action with its own undo: a piece of a receipt, a cut or goods of an assembly, a row of a document
const PartRow = ({ part, busy, onUndo }) => (
  <li className={part.undone ? 'action-part undone' : 'action-part'}>
    <span className="action-part-text">{partText(part)}</span>
    {part.undone ? (
      <span className="badge">отменено</span>
    ) : part.blocked ? (
      <span className="action-part-why">{blockText(part.blocked)}</span>
    ) : (
      <button type="button" className="btn btn-ghost btn-warn btn-small" disabled={busy} onClick={() => onUndo(part)}>
        Отменить
      </button>
    )}
  </li>
);

/**
 * An action of the journal with what can be undone in it: the whole, or each part
 * on its own. `onChange` gets the action as the server returns it after an undo.
 */
export const ActionCard = ({ action, onChange }) => {
  const { event, state, blocked, parts } = action;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const undo = async (part = null) => {
    if (!window.confirm(confirmText(event, part))) return;
    setBusy(true);
    setError('');
    try {
      const target = part && !part.item ? part.event.id : event.id;
      const body = part?.item ? { item_ids: [part.item.id] } : undefined;
      onChange(await api(`/actions/${target}/undo`, { method: 'POST', body }));
    } catch (err) {
      // Something changed meanwhile: show why, with the action as it is now
      setError(err.status === 409 || err.status === 403 ? 'Отменить не получилось: с тех пор что-то изменилось.' : err.message);
      try {
        onChange(await api(`/actions/${event.id}`));
      } catch {
        // the message above is enough
      }
    } finally {
      setBusy(false);
    }
  };

  const canUndoAll = state !== 'undone' && !blocked;
  const rows = parts.map((part) => (
    <PartRow key={part.item ? `item-${part.item.id}` : `event-${part.event.id}`} part={part} busy={busy} onUndo={undo} />
  ));

  return (
    <div className={`action-card state-${state}`}>
      <div className="action-head">
        <div className="action-title">
          <span className="muted">{timeOf(event.created_at)}</span>{' '}
          <span className={`status action-${event.action}`}>{ACTION_LABELS[event.action]}</span>
          {STATE_LABELS[state] && <span className="badge">{STATE_LABELS[state]}</span>}
          <p className="action-text">{describeEvent(event)}</p>
        </div>
        {canUndoAll && (
          <button type="button" className="btn btn-ghost btn-warn btn-small" disabled={busy} onClick={() => undo()}>
            {undoAllLabel(event, { partly: state === 'partly_undone', left: parts.filter((p) => !p.undone).length })}
          </button>
        )}
      </div>
      {wholeBlockText(action) && <p className="action-part-why">{wholeBlockText(action)}</p>}
      {parts.length > 0 &&
        (parts.length > FOLD_PARTS_OVER ? (
          <details className="action-fold">
            <summary>По отдельности ({parts.length})</summary>
            <ul className="action-parts">{rows}</ul>
          </details>
        ) : (
          <ul className="action-parts">{rows}</ul>
        ))}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
};
