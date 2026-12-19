// Who may press which button (item 9). The server checks the same rules and
// refuses with 403; here they only decide which buttons a worker sees.
// The admin may do anything. A worker cancels a cut or corrects a length only
// for their own cut or receipt of today, as with "Мои действия" (repo/undo.py).
// Pure functions, tested in permissions.test.js.

export const isAdminUser = (user) => user?.role === 'admin';

// The server sends times in UTC, some without an offset: read those as UTC too
const asUtc = (text) => new Date(/(Z|[+-]\d\d:?\d\d)$/i.test(text) ? text : `${text}Z`);

/** Local midnight of the day `now` falls on. */
export const localDayStart = (now = new Date()) => {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  return start;
};

/** The admin always; a worker only for what they did themselves today. */
export const mayChange = (user, ownerId, createdAt, now = new Date()) => {
  if (isAdminUser(user)) return true;
  if (!user || ownerId == null || !createdAt) return false;
  return ownerId === user.id && asUtc(createdAt) >= localDayStart(now);
};

/** "Длина" on a piece: the one who received it, on the same day. */
export const mayCorrectLength = (user, item, now = new Date()) =>
  mayChange(user, item.created_by?.id, item.created_at, now);

/** "Отменить резку" on a cut piece: the one who cut it, on the same day. */
export const mayCancelCut = (user, item, now = new Date()) => mayChange(user, item.cut_by_id, item.cut_at, now);
