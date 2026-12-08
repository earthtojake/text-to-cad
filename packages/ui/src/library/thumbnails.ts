import { useEffect, useRef, useSyncExternalStore } from "react";
import type { LiveRegistry } from "../host/liveRegistry.js";

/**
 * A library card's picture, in pixels: the card's own 3:2, at twice the size a card is drawn at on
 * a wide screen, so it stays sharp on a dense one and small enough for the library to keep.
 */
export const THUMBNAIL_SIZE = Object.freeze({ width: 480, height: 320 });

/**
 * A document's picture as the chrome draws it, wherever it does (a home's card, a row of its list, a row of the search):
 * 3:2, on the light viewport's gradient a picture is taken on, in both themes, so its own tokens are the light theme's
 * (`light`: what stands on it, a format's badge or a card's pin, is light too); the kind's glyph, muted, where there is
 * no picture. A row's is the control + 4 tall, with a tile's corners and a hairline edge.
 */
export const PICTURE_CLASS = "light relative grid shrink-0 place-items-center overflow-hidden bg-[linear-gradient(to_bottom,#e9edf3,#cdd4df)] aspect-[3/2] text-muted-foreground";
export const ROW_PICTURE_CLASS = `${PICTURE_CLASS} h-[calc(var(--cad-control)+4px)] rounded-control ring-1 ring-inset ring-border`;

/**
 * Keep a picture of each document a view shows, for a host that keeps them (the home's of a board and a schematic,
 * which the page's own reader draws: `CadViewer`; every other kind's is the engine's own, drawn as it serves a page
 * the document): once the view has settled -- the whole file loaded and
 * drawn -- `save` is handed its picture (`LiveView.thumbnail`: the model framed whole from the default direction at the
 * card's aspect, whatever the person's camera) and the version of its document it is of (the view's own word on what it
 * drew). Once per version of a file per mounted view, so a model rebuilt while it is open is pictured again once its
 * new version is drawn; a failure is left alone, since a picture is a nicety.
 *
 * `file` is the path of the file on screen, as its view names it, and `version` its document's version now: a picture
 * of any other file -- the view moved on before it settled -- is never saved as this one's.
 */
export function useModelThumbnail(live: LiveRegistry, file: string | null, version: string,
  save: (png: Blob, version: string) => Promise<unknown>) {
  const taken = useRef(new Set<string>());
  const latest = useRef(save);
  latest.current = save;
  const controller = useSyncExternalStore(live.subscribe, live.current, live.current);
  useEffect(() => {
    const key = JSON.stringify([file, version]);
    if (!controller || !file || taken.current.has(key)) return;
    let cancelled = false;
    void controller.thumbnail(THUMBNAIL_SIZE).then(png => {
      const state = controller.readState();
      if (cancelled || state.active === false || state.resource?.kind !== "workspace-file" || state.resource?.path !== file) return;
      taken.current.add(key);
      return latest.current(png, state.revision || version);
    }).catch(() => { /* a picture is a nicety */ });
    return () => { cancelled = true; };
  }, [controller, file, version]);
}
