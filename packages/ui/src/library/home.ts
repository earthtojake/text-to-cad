import { useEffect, useRef, useState } from "react";
import type { HomePlace, HomeProject, HomeRead, HomeRow, Workspace } from "@cad/core/client";
import { isEngineUnreachable } from "@cad/core/client";
import type { HomeLocation } from "../host/types.js";

/**
 * The home over a host's `Workspace` (`@cad/core/client`), for every page that has one (the web's, the CAD app's,
 * the harnesses'): a place on screen is ONE read of the engine's (`Workspace.home`), its rows the engine's own row, read
 * again only when its revision moves (`Workspace.watch`) -- never on a timer -- and its Import, a chooser and what came
 * of it. A host gives the workspace and how it shows a document; nothing here is a host's.
 */

/** The engine's name of a place on the home: Recents, Starred, a project's top folder or a folder below it. */
export function placeOf(location: HomeLocation): HomePlace {
  if (location.view === "project") {
    const path = (location.path ?? "").replace(/^\/+|\/+$/g, "");
    return path ? `project/${location.project}/${path}` : `project/${location.project}`;
  }
  return location.view === "pinned" ? "starred" : "recents";
}

/** Whether a row is a document, a file a page opens: a file the engine reads (a folder, and a file of no kind, is none). */
export const isDocument = (row: Pick<HomeRow, "folder" | "kind">) => !row.folder && row.kind !== null;

/** A place's read on screen: the read (null before the first), whether the last one failed, and the words it was asked with. */
/** A place as read: `unreachable` where its last read failed with no backend answering (`isEngineUnreachable`). */
export interface PlaceRead { place: HomePlace | null; words: string; read: HomeRead | null; failed: boolean; error: string; unreachable?: boolean }

/**
 * One place of the home on screen (`place`; null for none), read through the workspace as it is shown, and again only
 * when the engine says a revision of it other than the one of the read on screen (its `home` event): one heard while
 * this place's own read is out is kept, and asked for once that read lands if it is another than what the read
 * answered. With words (`q`), its search, asked once typing rests (`wait` ms), the last answer winning, and asked again
 * as its place moves; the words reach the place's one watch, which lives as long as the place is on screen, by a ref.
 * A read that failed is asked again when any revision of the place is said, when the engine comes back, and when the
 * page is shown again: nothing is asked on a timer. The same answer twice is not news; until the first answer of a
 * new place or search, the one before stays.
 */
export function usePlace(workspace: Workspace | null | undefined, place: HomePlace | null, { q = "", wait = 0 }: { q?: string; wait?: number } = {}): PlaceRead {
  const words = q.trim();
  const [state, setState] = useState<PlaceRead>({ place: null, words: "", read: null, failed: false, error: "" });
  const wordsRef = useRef(words);
  wordsRef.current = words;
  const askRef = useRef<() => void>(() => {});
  useEffect(() => {
    if (!workspace || !place) return undefined;
    let live = true;
    let turn = 0;
    // The place's revision the read on screen is of (a search's: the last one said), whether a read is out, what was
    // said of the place while it was, and whether the last read failed.
    let known: string | null | undefined;
    let reading = false;
    let heard: string | null | undefined;
    let failed = false;
    const ask = () => {
      const mine = ++turn;
      const asked = wordsRef.current;
      reading = true;
      heard = undefined;
      void workspace.home(place, asked ? { q: asked } : {}).then(read => {
        if (!live || mine !== turn) return;
        reading = false;
        failed = false;
        if (!asked) known = read.revision;
        else if (known === undefined && heard !== undefined) known = heard;
        setState(previous => previous.place === place && previous.words === asked && !previous.failed && previous.read
          && JSON.stringify(previous.read) === JSON.stringify(read) ? previous : { place, words: asked, read, failed: false, error: "" });
        if (heard !== undefined && heard !== known) { known = heard; ask(); }
      }, (failure: unknown) => {
        if (!live || mine !== turn) return;
        reading = false;
        failed = true;
        setState(previous => ({ place, words: asked, read: previous.place === place && previous.words === asked ? previous.read : null, failed: true,
          error: failure instanceof Error ? failure.message : String(failure), unreachable: isEngineUnreachable(failure) }));
        if (heard !== undefined) { known = heard; ask(); }
      });
    };
    askRef.current = ask;
    const stop = workspace.watch({ places: [place] }, change => {
      if (change.type === "home" && change.place === place) {
        if (reading) { heard = change.revision; return; }
        if (failed || change.revision !== known) { known = change.revision; ask(); }
      } else if (change.type === "connection" && change.connected && failed && !reading) {
        ask();
      }
    });
    const page = globalThis.document;
    const shown = () => { if (page.visibilityState !== "hidden" && failed && !reading) ask(); };
    page?.addEventListener("visibilitychange", shown);
    return () => { live = false; askRef.current = () => {}; stop(); page?.removeEventListener("visibilitychange", shown); };
  }, [workspace, place]);
  useEffect(() => {
    if (!workspace || !place) return undefined;
    const first = words && wait ? setTimeout(() => askRef.current(), wait) : null;
    if (!first) askRef.current();
    return () => { if (first) clearTimeout(first); };
  }, [workspace, place, words, wait]);
  return state.place === place ? state : { place, words, read: null, failed: false, error: "" };
}

/** What came of Import's Folder: the project the folder chosen is, whether it was made now, and that folder. */
export interface ImportedProject {
  project: Pick<HomeProject, "id" | "name" | "root">;
  /** False: the folder was a project already, or is inside the one answered. */
  made: boolean;
  /** The folder the person chose, `/`-separated. */
  folder: string;
}
/** What came of Import's one chooser of either: a file, which the host has shown, or a folder opened as a project. */
export type ImportedFileOrProject = { file: string } | ImportedProject;

/**
 * Import, with the computer's chooser (`Workspace.computer.pick`; null where the service has none: no Import): a file
 * chosen is shown (`show(path)`), a folder opened as a project where the service keeps projects; where one chooser
 * takes either (`pickAny`, a Mac's), that one. Each answers null when the person cancels.
 */
export function importer(workspace: Workspace, show: (path: string) => Promise<void> | void) {
  const pick = workspace.computer?.pick ?? null;
  const projects = workspace.projects;
  if (!pick) return null;
  const project = projects ? async (folder: string): Promise<ImportedProject> => ({ ...await projects.add(folder), folder }) : null;
  return {
    async file(): Promise<string | null> {
      const path = await pick("file");
      if (path) await show(path);
      return path;
    },
    folder: project ? async (start?: string): Promise<ImportedProject | null> => {
      const folder = await pick("folder", { start: start ?? null });
      return folder ? project(folder) : null;
    } : null,
    any: project && workspace.computer?.pickAny ? async (): Promise<ImportedFileOrProject | null> => {
      const chosen = await pick("any");
      if (!chosen) return null;
      if (!chosen.folder) { await show(chosen.path); return { file: chosen.path }; }
      return project(chosen.path);
    } : null,
  };
}
