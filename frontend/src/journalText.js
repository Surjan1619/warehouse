// Wording of activity journal entries: what was done and with what.
// Pure functions, tested in journalText.test.js.
import { CLEAR_GROUP_LABELS } from './labels.js';
import { formatPhone } from './customer.js';
import { amount } from './productOptions.js';

const n = (value) => value.toLocaleString('ru-RU');
const mm = (value) => `${n(value)} мм`;

/** "Мотор 600 (Моторы)"; the name kept in the entry survives deleting the product. */
export const productName = (event) => {
  const name = event.product?.name ?? event.details?.product_name ?? 'товар';
  const type = event.product?.product_type?.name ?? event.details?.product_type;
  return type ? `${name} (${type})` : name;
};

// What an undo entry took back, by the action of the undone entry
const UNDO_OF = {
  receive: 'приход заготовок',
  cut: 'резка',
  use: 'расход',
  scrap: 'списание в отходы',
  product_receive: 'приход товара',
  product_issue: 'выдача товара',
};

const assemblyRef = (event) => (event.details?.assembly_id ? `, сборка №${event.details.assembly_id}` : '');

// Entries written before units existed have none: those goods were pieces
const unitIn = (event) => event.details?.unit ?? 'шт';

const remaining = (event) =>
  Number.isInteger(event.details?.quantity_after) ? `, осталось ${amount(event.details.quantity_after, unitIn(event))}` : '';

/** One line telling what the entry is about. */
export const describeEvent = (event) => {
  const code = event.stock_item?.code;
  const details = event.details ?? {};
  switch (event.action) {
    case 'receive':
      return event.quantity === 1
        ? `Принята заготовка ${code || ''} — ${mm(event.length_mm)}`
        : `Принято ${event.quantity} шт. по ${mm(details.piece_length_mm ?? 0)}`;
    case 'cut': {
      const pieces = (details.pieces_mm || []).map(n).join(' + ');
      return `Разрезана ${code || 'заготовка'} (${mm(event.length_mm)})${pieces ? `: ${pieces}` : ''}${
        details.remainder_mm ? `, остаток ${mm(details.remainder_mm)}` : ''
      }`;
    }
    case 'use':
      return `Израсходовано ${event.quantity} шт.${code ? ` (${code})` : ''}`;
    case 'scrap':
      return `В отходы ${code || 'заготовка'}`;
    case 'product_receive':
      return `${details.new ? 'Новый товар' : 'Пополнение'}: ${productName(event)} +${amount(event.quantity, unitIn(event))}${remaining(event)}`;
    case 'product_issue':
      return `Выдано: ${productName(event)} −${amount(event.quantity, unitIn(event))}${remaining(event)}${assemblyRef(event)}`;
    case 'assemble': {
      const parts = [];
      const cuts = details.cut_operation_ids?.length ?? 0;
      if (cuts) parts.push(`резок: ${cuts}`);
      const goods = (details.products || []).map((p) => `${p.name ?? `товар №${p.product_id}`} — ${amount(p.quantity, p.unit)}`);
      if (goods.length) parts.push(`товары: ${goods.join(', ')}`);
      if (details.missing?.length) parts.push(`нет на месте: ${details.missing.join(', ')}`);
      const customer = details.customer?.name
        ? ` для ${details.customer.name}${details.customer.phone ? ` (${formatPhone(details.customer.phone)})` : ''}`
        : '';
      return `Сборка №${details.assembly_id ?? '?'}${details.name ? ` «${details.name}»` : ''}${customer}${
        parts.length ? ` — ${parts.join('; ')}` : ''
      }`;
    }
    case 'missing': {
      const where = details.assembly_id
        ? `при сборке №${details.assembly_id}${details.name ? ` «${details.name}»` : ''}`
        : 'при резке на склад';
      return `Нет на месте: ${code || details.code || 'заготовка'} (${mm(event.length_mm)}) — не нашли ${where}, проверить`;
    }
    case 'import': {
      const doc = details.number ? `№ ${details.number}` : details.filename || '';
      const from = details.supplier ? `, ${details.supplier}` : '';
      const parts = [`строк: ${details.rows ?? event.quantity}`];
      if (details.stock_pieces) parts.push(`заготовок: ${n(details.stock_pieces)}`);
      if (details.new_materials) parts.push(`новых материалов: ${details.new_materials}`);
      if (details.new_products) parts.push(`новых товаров: ${details.new_products}`);
      return `Приход по документу ${doc}${from} — ${parts.join(', ')}`;
    }
    case 'reset': {
      const groups = (details.groups || []).map((g) => CLEAR_GROUP_LABELS[g] ?? g).join(', ');
      const rows = Object.values(details.deleted || {}).reduce((sum, value) => sum + value, 0);
      return `База очищена: ${groups || '—'}; удалено строк: ${rows}`;
    }
    case 'undo': {
      const what = UNDO_OF[details.of] ?? 'действие';
      const pieces = details.codes?.length ? `: ${details.codes.join(', ')}` : '';
      const goods = details.product_name
        ? `: ${details.product_name} ${amount(event.quantity, details.unit ?? 'шт')}, теперь ${amount(details.quantity_after ?? 0, details.unit ?? 'шт')}`
        : '';
      const cut = details.of === 'cut' && code ? ` ${code}` : '';
      return `Отменено: ${what}${cut}${pieces}${goods} (запись №${details.event_id ?? '?'})`;
    }
    default:
      return event.action;
  }
};

/** What the entry concerns, for the "Материал / товар" column. */
export const subjectOf = (event) => {
  if (event.action === 'product_receive' || event.action === 'product_issue') return productName(event);
  return event.material?.name || '—';
};

/** Lengths make sense only for cuttable stock. */
export const lengthOf = (event) => (event.material || event.stock_item ? n(event.length_mm) : '—');
