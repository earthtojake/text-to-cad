import { createContext } from "react";

/**
 * What a list of files draws for a file of each document type, by the type's id: what the views that draw the types
 * say (`icon`, and `icons` where one type's differs), read from the registrations a viewer is given. The viewer puts
 * it up for everything under it (`TypeIconsContext`); a list drawn outside one has no type's icon, and draws the
 * document's.
 *
 * @param {readonly { types?: readonly string[], icon?: string, icons?: Readonly<Record<string, string>> }[]} renderers
 * @returns {(type: string) => string | null}
 */
export function typeIconsOf(renderers) {
  const icons = Object.fromEntries((renderers || []).flatMap((renderer) =>
    (renderer.types || []).map((type) => [type, renderer.icons?.[type] || renderer.icon || null])));
  return (type) => icons[type] || null;
}

/** The icons of the viewer above (`typeIconsOf`); null outside one. */
export const TypeIconsContext = createContext(/** @type {((type: string) => string | null) | null} */ (null));
