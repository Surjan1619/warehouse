import { Link } from 'react-router-dom';
import { useLowStock } from '../hooks';
import { leftText, linkOf } from '../lowStock';

// «Заканчивается» на главной: всё, что ниже минимума, заданного администратором.
// Нечего показать — ничего не показывает.
export const LowStockList = () => {
  const [entries] = useLowStock();
  if (entries.length === 0) return null;
  return (
    <section className="card low-stock" aria-label="Заканчивается">
      <h2>Заканчивается</h2>
      <ul>
        {entries.map((entry) => (
          <li key={`${entry.kind}:${entry.id}`}>
            <Link to={linkOf(entry)}>{entry.name}</Link>
            <span className="warn"> — {leftText(entry)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
};

/** Жёлтая пометка «мало» у плитки материала или строки товара. */
export const LowMark = ({ show }) => (show ? <span className="status low-mark">мало</span> : null);

/** Что после сборки окажется ниже минимума — перед завершением. */
export const AfterWarnings = ({ lines }) =>
  lines.length > 0 ? (
    <div className="low-after" role="status">
      <b>После этого будет меньше минимума:</b>
      <ul>
        {lines.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </div>
  ) : null;
