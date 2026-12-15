// Wording of "my recent actions" and their undo (API /actions, app/repo/undo.py).
// Pure functions, tested in undoText.test.js.
import { describeEvent, productName } from './journalText.js';
import { amount } from './productOptions.js';

const n = (value) => value.toLocaleString('ru-RU');
const list = (codes) => codes.join(', ');

/** Why an action or a part cannot be undone, in words a worker understands. */
export const blockText = (block) => {
  if (!block) return '';
  const items = block.items ?? [];
  switch (block.code) {
    case 'not_yours':
      return 'Это действие другого работника';
    case 'not_today':
      return 'Отменить можно только сегодняшние действия. Обратитесь к администратору';
    case 'undone':
      return 'Уже отменено';
    case 'not_undoable':
      return 'Это не отменяется';
    case 'pieces_changed':
      return items.length === 1
        ? `Заготовку ${items[0]} уже разрезали, выдали или списали`
        : `Заготовки ${list(items)} уже разрезали, выдали или списали`;
    case 'cut_further':
      return `Кусок ${list(items)} уже разрезан дальше. Сначала отмените ту резку`;
    case 'not_enough':
      return `Часть уже выдана: на складе осталось ${n(block.left ?? 0)}`;
    case 'product_deleted':
      return 'Товар удалён из справочника';
    case 'piece_changed':
      return `Заготовка ${list(items)} с тех пор изменилась`;
    case 'parts_blocked':
      return 'Часть уже нельзя отменить — отмените остальное по отдельности';
    default:
      return 'Отменить нельзя';
  }
};

export const STATE_LABELS = {
  done: '',
  partly_undone: 'частично отменено',
  undone: 'отменено',
};

const mm = (value) => `${n(value)} мм`;

/** One line for a part: a piece of a receipt, or an entry of an assembly or a document. */
export const partText = (part) =>
  part.item ? `${part.item.code} — ${mm(part.item.length_mm)}` : describeEvent(part.event);

/** What returns where if this is undone: the question before undoing. */
export const confirmText = (event, part = null) => {
  if (part?.item) {
    return `Отменить приход заготовки ${part.item.code} (${mm(part.item.length_mm)})? Она исчезнет из остатков.`;
  }
  const target = part ? part.event : event;
  const code = target.stock_item?.code;
  switch (target.action) {
    case 'receive':
      return target.quantity === 1
        ? `Отменить приход заготовки ${code ?? ''}? Она исчезнет из остатков.`
        : `Отменить приход ${target.quantity} шт. по ${mm(target.details?.piece_length_mm ?? 0)}? Они исчезнут из остатков.`;
    case 'cut':
      return `Отменить резку ${code ?? 'заготовки'}? Она вернётся на склад целой, куски будут отменены.`;
    case 'product_receive':
      return `Отменить приход: ${productName(target)} −${amount(target.quantity, target.details?.unit ?? 'шт')} со склада?`;
    case 'product_issue':
      return `Вернуть на склад: ${productName(target)} +${amount(target.quantity, target.details?.unit ?? 'шт')}?`;
    case 'scrap':
      return `Вернуть ${code ?? 'заготовку'} из отходов на склад?`;
    case 'use':
      return `Вернуть ${code ?? 'заготовку'} на склад?`;
    case 'assemble':
      return `Отменить всю сборку №${target.details?.assembly_id ?? '?'}? Все её резки и товары вернутся на склад.`;
    case 'import':
      return 'Отменить весь приход по документу? Все его заготовки и товары уйдут из остатков, документ можно будет принять заново.';
    default:
      return 'Отменить это действие?';
  }
};

/**
 * The label of the button that undoes the whole action. When some parts were
 * undone already (`partly`), the button takes back the rest: `left` parts.
 */
export const undoAllLabel = (event, { partly = false, left = 0 } = {}) => {
  switch (event.action) {
    case 'assemble':
      return partly ? 'Отменить остальное в сборке' : 'Отменить всю сборку';
    case 'import':
      return partly ? 'Отменить остальное в документе' : 'Отменить весь документ';
    case 'receive':
      if (partly) return `Отменить остальные (${left} шт.)`;
      return event.quantity > 1 ? `Отменить весь приход (${event.quantity} шт.)` : 'Отменить';
    default:
      return 'Отменить';
  }
};

/** Was the action just made, so it is the one the page has just reported? */
export const isFresh = (event, now = Date.now(), seconds = 120) =>
  Boolean(event?.created_at) && now - Date.parse(event.created_at) <= seconds * 1000;

/** Local time of the day, "14:05". */
export const timeOf = (iso) =>
  new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });

/** Many pieces of a receipt are folded so the list stays short. */
export const FOLD_PARTS_OVER = 6;

// Actions the server can undo (app/repo/undo.py, UNDOABLE)
const UNDOABLE = new Set(['receive', 'cut', 'use', 'scrap', 'assemble', 'product_receive', 'product_issue', 'import']);

/**
 * Worth a button in the journal: an undoable entry not undone yet. The use and
 * scrap written by a cut go with the cut, so they have no button of their own.
 */
export const canOfferUndo = (event) =>
  UNDOABLE.has(event.action) &&
  !event.undone_at &&
  !(['use', 'scrap'].includes(event.action) && event.cut_operation_id);

/**
 * Why the whole action cannot be undone. When its parts can be undone one by
 * one, say so rather than repeat what the blocked part already tells.
 */
export const wholeBlockText = (action) => {
  const { blocked, parts, state } = action;
  if (!blocked || state === 'undone' || blocked.code === 'undone') return '';
  const personal = blocked.code === 'not_yours' || blocked.code === 'not_today';
  if (parts.length > 0 && !personal) return blockText({ code: 'parts_blocked' });
  return blockText(blocked);
};
