// Cutting for stock (pages/CutPage.jsx): pieces cut ahead of time, every one of
// them goes back to stock with a new number. Cutting for a job is done in an
// assembly. The page keeps its list in the same draft shape as an assembly
// (assemblyDraft.js), so the pipes are picked the same way. Pure functions.

import { addCut, newDraft } from './assemblyDraft.js';

/** An empty list; `preferredId` is the pipe the worker came to cut (the "Резать" button on the stock page). */
export const stockDraft = (preferredId = null) => ({
  ...newDraft(),
  chosen: Number.isInteger(preferredId) && preferredId > 0 ? [preferredId] : [],
});

/** Add pieces of one length; they always go to stock. */
export const addStockPieces = (draft, materialId, length_mm, quantity) =>
  addCut(draft, { material_id: materialId, length_mm, quantity, used: false });

/** Body of POST /cuts/batch: exactly the cuts of the plan on screen, every piece to stock. */
export const batchRequest = (plan, draft) => ({
  cuts: plan.materials.flatMap((m) =>
    m.cuts.map((cut) => ({
      source_item_id: cut.item.id,
      pieces: cut.pieces.map((p) => ({ length_mm: p.length_mm, used: false })),
    })),
  ),
  ...(draft.missing.length > 0 && { missing_item_ids: draft.missing.map((m) => m.id) }),
});

/** How many pipes the plan cuts. */
export const cutsCount = (plan) => plan?.materials.reduce((sum, m) => sum + m.cuts.length, 0) ?? 0;

/** The job as kept in the list of recent cuts (recentCuts.js): one entry per piece. */
export const toRecentPieces = (draft) =>
  draft.cuts.flatMap((line) => Array.from({ length: line.quantity }, () => ({ length_mm: line.length_mm, used: false })));

/**
 * A recent job back into a list: equal lengths become one line. Jobs saved
 * before this page cut only for stock may hold pieces "used": they go to stock now.
 */
export const fromRecent = (entry) =>
  entry.pieces.reduce((draft, piece) => addStockPieces(draft, entry.material_id, piece.length_mm, 1), stockDraft());

// Server messages a worker may see here, in Russian
export const cutErrorText = (message) => {
  if (!message) return '';
  // Before "cannot be cut": this message has those words too
  if (message.startsWith('A piece marked as missing'))
    return 'Заготовка отмечена как «нет на месте», но стоит в раскрое. Раскрой пересчитан — проверьте его.';
  if (message.includes('refresh the plan') || message.includes('cannot be cut'))
    return 'Пока вы выбирали, одну из заготовок уже взяли. Раскрой пересчитан — проверьте его и нажмите ещё раз.';
  if (message.startsWith('Pieces do not fit')) return 'Куски не помещаются в заготовку. Раскрой пересчитан — проверьте его.';
  if (message === 'Stock item not found') return 'Одной из отмеченных заготовок больше нет в базе. Уберите её из списка «Нет на месте».';
  if (message.startsWith('Too many pieces')) return 'Слишком много кусков: не больше 200.';
  return message;
};
