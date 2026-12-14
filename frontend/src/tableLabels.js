// On a phone a wide table turns into one block per row (App.css, .table-stack),
// and every cell shows its column's heading next to the value. The heading is
// put into the cell's data-label here. Tested in tableLabels.test.js.

/**
 * Headings for the cells of one row: each cell gets the heading of the column
 * it starts in. `spans` are the cells' colSpan values.
 */
export const rowLabels = (headings, spans) => {
  let column = 0;
  return spans.map((span) => {
    const label = headings[column] ?? '';
    column += Math.max(span || 1, 1);
    return label;
  });
};

/** Put the column headings of a <table> into data-label of its body cells. */
export const labelTable = (table) => {
  const headings = [...(table.tHead?.rows[0]?.cells ?? [])].map((th) => th.textContent.trim());
  for (const body of table.tBodies) {
    for (const row of body.rows) {
      const cells = [...row.cells];
      rowLabels(headings, cells.map((cell) => cell.colSpan)).forEach((label, i) => {
        // Write only on a change: the observer in useTableLabels watches the table
        if (label && cells[i].dataset.label !== label) cells[i].dataset.label = label;
        if (!label && 'label' in cells[i].dataset) delete cells[i].dataset.label;
      });
    }
  }
};

/**
 * Callback ref for a <table> (components/Table.jsx): labels the cells now and
 * again whenever rows or texts change. Attribute changes are not watched, so
 * writing data-label does not wake the observer. React 19 calls the returned
 * function when the table goes away.
 */
export const watchTableLabels = (table) => {
  if (!table) return undefined;
  labelTable(table);
  const observer = new MutationObserver(() => labelTable(table));
  observer.observe(table, { childList: true, subtree: true, characterData: true });
  return () => observer.disconnect();
};
