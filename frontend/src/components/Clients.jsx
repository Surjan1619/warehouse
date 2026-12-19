import { useState } from 'react';
import { api } from '../api';
import { clientErrorText, createBody, describeCustomer, emptyCustomer, fromServer, missingFields } from '../customer';
import { useClientSearch } from '../hooks';

// Клиенты: форма клиента и поиск с выбором. Страница «Клиенты» и шаг
// «Клиент» в «Сборке 2». Старая «Сборка» пользуется своим кодом и не меняется.

/** Телефон, кто это (клиент / компания), имя, адрес, примечание. */
export const ClientForm = ({ value, onChange, disabled = false }) => {
  const set = (field) => (e) => onChange({ ...value, [field]: e.target.value });
  const company = value.kind === 'company';
  return (
    <div className="customer-fields">
      <label>
        Телефон
        <input
          type="tel"
          inputMode="tel"
          autoComplete="off"
          value={value.phone}
          placeholder="091 12 34 56"
          maxLength={30}
          disabled={disabled}
          onChange={set('phone')}
        />
      </label>
      <div className="segmented" role="radiogroup" aria-label="Кто клиент">
        {[['person', 'Клиент'], ['company', 'Компания']].map(([kind, title]) => (
          <button
            key={kind}
            type="button"
            role="radio"
            aria-checked={value.kind === kind}
            className={value.kind === kind ? 'active' : ''}
            disabled={disabled}
            onClick={() => onChange({ ...value, kind })}
          >
            {title}
          </button>
        ))}
      </div>
      <label>
        {company ? 'Название компании' : 'Имя'}
        <input type="text" value={value.name} maxLength={150} disabled={disabled} onChange={set('name')} />
      </label>
      <label>
        Адрес
        <input type="text" value={value.address} maxLength={300} disabled={disabled} onChange={set('address')} />
      </label>
      <label>
        Примечание
        <input type="text" value={value.note} maxLength={500} disabled={disabled} onChange={set('note')} />
      </label>
    </div>
  );
};

/** Новый клиент: форма и «Сохранить»; сохранённый уходит в `onSaved`. */
export const NewClient = ({ onSaved, onCancel, initial }) => {
  const [client, setClient] = useState(() => ({ ...emptyCustomer(), ...initial }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const missing = missingFields(client);

  const save = async () => {
    if (missing.length > 0) return;
    setBusy(true);
    setError('');
    try {
      onSaved(await api('/customers/', { method: 'POST', body: createBody(client) }));
    } catch (err) {
      setError(clientErrorText(err.message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="client-new">
      <ClientForm value={client} onChange={setClient} disabled={busy} />
      {missing.length > 0 && <p className="muted card-hint">Заполните: {missing.join(', ')}.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="result-actions">
        <button type="button" className="btn" disabled={busy || missing.length > 0} onClick={save}>
          {busy ? 'Сохраняем…' : 'Сохранить клиента'}
        </button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={onCancel}>
          Отмена
        </button>
      </div>
    </div>
  );
};

/**
 * Выбор клиента: поиск по телефону или имени, нажатие на строку — выбор.
 * «+ Новый клиент» открывает форму; сохранённый клиент сразу выбирается.
 */
export const ClientPicker = ({ onPick }) => {
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);
  const { list, searching, error } = useClientSearch(query);

  if (adding) {
    // A typed phone or name goes into the new client's form
    const typed = /\d/.test(query) ? { phone: query } : { name: query };
    return (
      <NewClient
        initial={typed}
        onCancel={() => setAdding(false)}
        onSaved={(saved) => {
          setAdding(false);
          onPick(fromServer(saved));
        }}
      />
    );
  }

  return (
    <div className="client-picker">
      <input
        type="search"
        className="deck-search"
        placeholder="Телефон или имя клиента"
        aria-label="Найти клиента"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {error && <p className="error" role="alert">{error}</p>}
      <ul className="customer-suggestions" aria-label="Найденные клиенты">
        {list.slice(0, 8).map((c) => (
          <li key={c.id}>
            <button type="button" onClick={() => onPick(fromServer(c))}>
              {describeCustomer(c)}
            </button>
          </li>
        ))}
        {!searching && list.length === 0 && <li className="muted">{query.trim() ? 'Никого не нашли' : 'Клиентов пока нет'}</li>}
      </ul>
      <button type="button" className="btn btn-ghost" onClick={() => setAdding(true)}>
        + Новый клиент
      </button>
    </div>
  );
};
