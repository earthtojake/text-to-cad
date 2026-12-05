/** An export the page refuses to write, in one line: `status` 400 for a format it does not write, 422 for a document
 * the view core refuses. */
export class ExportRequestError extends Error {
  /** @param {string} message @param {number} status */
  constructor(message, status) { super(message); this.name = 'ExportRequestError'; this.status = status; }
}
