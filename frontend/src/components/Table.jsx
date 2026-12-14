import { watchTableLabels } from '../tableLabels';

/**
 * A data table. On a wide screen it is the usual table; on a phone every row
 * becomes a block where each value is shown with its column's heading
 * (App.css, .table-stack; headings come from tableLabels.js).
 */
export function Table({ className = '', children, ...props }) {
  return (
    <table ref={watchTableLabels} className={`table table-stack ${className}`.trim()} {...props}>
      {children}
    </table>
  );
}
