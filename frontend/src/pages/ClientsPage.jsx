import { useState } from 'react';
import { api } from '../api';
import { ClientForm, NewClient } from '../components/Clients';
import { Layout } from '../components/Layout';
import { Table } from '../components/Table';
import { changes, clientErrorText, formatPhone, fromServer, localPhone, missingFields } from '../customer';
import { useClientSearch } from '../hooks';

// Клиенты: список, поиск по телефону или имени, новый клиент и правка.
// Те же клиенты, что выбираются в «Сборке» и «Сборке 2».
export const ClientsPage = () => {
  const [query, setQuery] = useState('');
  // Bumped after a save, so the list is asked for again
  const [version, setVersion] = useState(0);
  const { list, searching, error } = useClientSearch(query, version);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editError, setEditError] = useState('');
  const [notice, setNotice] = useState('');

  const saveEdit = async () => {
    const changed = changes(editing);
    if (!changed) {
      setEditing(null);
      return;
    }
    setBusy(true);
    setEditError('');
    try {
      const saved = await api(`/customers/${editing.id}`, { method: 'PATCH', body: changed });
      setEditing(null);
      setNotice(`Сохранено: ${saved.name}`);
      setVersion((v) => v + 1);
    } catch (err) {
      setEditError(clientErrorText(err.message));
    } finally {
      setBusy(false);
    }
  };

  const missing = editing ? missingFields(editing) : [];

  return (
    <Layout title="Клиенты">
      <section className="card">
        {adding ? (
          <>
            <h2>Новый клиент</h2>
            <NewClient
              initial={/\d/.test(query) ? { phone: query } : { name: query }}
              onCancel={() => setAdding(false)}
              onSaved={(saved) => {
                setAdding(false);
                setNotice(`Клиент добавлен: ${saved.name}`);
                setQuery('');
                setVersion((v) => v + 1);
              }}
            />
          </>
        ) : (
          <div className="clients-head">
            <input
              type="search"
              className="deck-search"
              placeholder="Телефон или имя"
              aria-label="Найти клиента"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setNotice('');
              }}
            />
            <button type="button" className="btn" onClick={() => setAdding(true)}>
              + Новый клиент
            </button>
          </div>
        )}
        {notice && <p className="notice" role="status">{notice}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      {editing && (
        <section className="card">
          <h2>Изменить: {editing.original?.name}</h2>
          <ClientForm value={editing} onChange={setEditing} disabled={busy} />
          {missing.length > 0 && <p className="muted card-hint">Заполните: {missing.join(', ')}.</p>}
          {editError && <p className="error" role="alert">{editError}</p>}
          <div className="result-actions">
            <button type="button" className="btn" disabled={busy || missing.length > 0} onClick={saveEdit}>
              {busy ? 'Сохраняем…' : 'Сохранить'}
            </button>
            <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => setEditing(null)}>
              Отмена
            </button>
          </div>
        </section>
      )}

      <section className="card">
        <p className="muted card-hint">
          {query.trim() ? 'Найденные клиенты' : 'Последние клиенты'} — не больше 20. Ищите по телефону или имени.
        </p>
        {!searching && list.length === 0 ? (
          <p className="muted">{query.trim() ? 'Никого не нашли.' : 'Клиентов пока нет.'}</p>
        ) : (
          <div className="table-wrap">
            <Table>
              <thead>
                <tr>
                  <th>Имя</th>
                  <th>Телефон</th>
                  <th>Адрес</th>
                  <th>Примечание</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {list.map((c) => (
                  <tr key={c.id}>
                    <td className="wrap">
                      {c.name}
                      {c.kind === 'company' && <span className="muted small"> · компания</span>}
                    </td>
                    <td>{formatPhone(localPhone(c.phone))}</td>
                    <td className="wrap">{c.address}</td>
                    <td className="muted note">{c.note || ''}</td>
                    <td className="actions">
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => {
                          setEditError('');
                          setNotice('');
                          setEditing(fromServer(c));
                        }}
                      >
                        Изменить
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </section>
    </Layout>
  );
};
