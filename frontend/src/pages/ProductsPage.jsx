import { Link } from 'react-router-dom';
import { api, getUser, isAdmin } from '../api';
import { LowMark } from '../components/LowStock';
import { Layout } from '../components/Layout';
import { Messages } from '../components/Messages';
import { Table } from '../components/Table';
import { useAction, useList, useLowStock } from '../hooks';
import { lowIds, minimumText, parseMinimum } from '../lowStock';
import { amount, unitOf } from '../productOptions';

// Остатки штучных товаров. Приход и расход — в своих разделах.
export const ProductsPage = () => {
  const [products, reload, loadError] = useList('/products/');
  const { error, notice, busy, run } = useAction();
  const [low, reloadLow] = useLowStock();
  const lowProducts = lowIds(low).products;
  const admin = isAdmin(getUser());

  // The low-stock minimum in the product's unit; the server lets only the admin set it
  const setMinimum = async (product) => {
    const answer = window.prompt(
      `Предупреждать, когда «${product.name}» меньше, чем … (${unitOf(product)}; пусто — не предупреждать):`,
      minimumText(product.min_quantity, 'product'),
    );
    if (answer === null) return;
    const parsed = parseMinimum(answer, 'product');
    if (parsed.error) {
      window.alert(parsed.error);
      return;
    }
    const ok = await run(
      () => api(`/products/${product.id}/minimum`, { method: 'PUT', body: { min_quantity: parsed.value } }),
      parsed.value ? `«${product.name}»: предупреждать меньше ${amount(parsed.value, unitOf(product))}` : `«${product.name}»: без предупреждения`,
    );
    if (ok) {
      await reload();
      reloadLow();
    }
  };

  const remove = async (product) => {
    if (!window.confirm(`Удалить товар «${product.name}»?`)) return;
    const ok = await run(
      () => api(`/products/${product.id}`, { method: 'DELETE' }),
      `Товар «${product.name}» удалён`,
      // 409: the product was restocked or issued, its history must stay
      'У товара есть история прихода и расхода, удалить его нельзя',
    );
    if (ok) await reload();
  };

  return (
    <Layout title="Товары на складе">
      <section className="card">
        <p className="muted card-hint">
          Пополнить или завести товар — в разделе <Link to="/receive/products">«Приход»</Link>, выдать со склада — в
          разделе <Link to="/issue">«Расход»</Link>.
        </p>
        {products.length === 0 ? (
          <p className="muted">Товаров пока нет</p>
        ) : (
          <div className="table-wrap">
            <Table>
              <thead>
                <tr>
                  <th>Название</th>
                  <th>Тип</th>
                  <th>Место</th>
                  <th className="num">Количество</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {products.map((p) => (
                  <tr key={p.id}>
                    <td>{p.name}</td>
                    <td>{p.product_type?.name || '—'}</td>
                    <td>{p.location?.name || '—'}</td>
                    <td className="num">
                      {amount(p.quantity, unitOf(p))} <LowMark show={lowProducts.has(p.id)} />
                      {p.min_quantity && <div className="muted small">минимум {amount(p.min_quantity, unitOf(p))}</div>}
                    </td>
                    <td className="actions">
                      {admin && (
                        <button className="btn btn-ghost" disabled={busy} onClick={() => setMinimum(p)}>Минимум</button>
                      )}
                      {admin && (
                        <button className="btn btn-ghost" disabled={busy} onClick={() => remove(p)}>Удалить</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
        <Messages error={error || loadError} notice={notice} />
      </section>
    </Layout>
  );
};
