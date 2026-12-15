/**
 * Open in new tab (`ViewerHost.navigation.openBeside`, `kind: "tab"`): a target's own address (`hrefOf`: a document's,
 * by its id, or a place on the home), in a new tab of this browser. The address is this origin's, so the page's session
 * cookie admits the tab, as it does a download (`downloads.ts`); it carries the page's link too, where the address has
 * one. The tab is opened as the browser opens any: nothing here takes the keyboard to it or back.
 *
 * @param {{ hrefOf(target: object): string | null, page?: Pick<Window, "open"> & { location: Pick<Location, "href"> } }} options
 * @returns {(target: { document: string } | { home: object }) => void}
 */
export function createNewTabOpener({ hrefOf, page = window }) {
  return target => {
    const address = hrefOf(target);
    if (address) page.open(new URL(address, page.location.href).href, "_blank", "noopener");
  };
}
