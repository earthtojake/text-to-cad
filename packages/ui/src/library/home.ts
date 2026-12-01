import { useEffect, useRef, useState } from "react";
import type { HomePlace, HomeProject, HomeRead, HomeRow, Workspace } from "@cad/core/client";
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
export interface PlaceRead { place: HomePlace | null; words: string; read: HomeRead | null; failed: boolean; error: string }

/**
 * One place of the home on screen (`place`; null for none), read through the workspace as it is shown and again only
 * when its revision moves (the place's `home` event) or the engine comes back; with words (`q`), its search, asked once
 * typing rests (`wait` ms), the last answer winning, and read again as its place moves. The same answer twice is not
 * news; until the first answer of a new place or search, the one before stays.
 */
export function usePlace(workspace: Workspace | null | undefined, place: HomePlace | null, { q = "", wait = 0 }: { q?: string; wait?: number } = {}): PlaceRead {
  const words = q.trim();
  const [state, setState] = useState<PlaceRead>({ place: null, words: "", read: null, failed: false, error: "" });
  const asked = useRef(0);
  useEffect(() => {
    if (!workspace || !place) return undefined;
    let live = true;
    const ask = () => {
      const turn = ++asked.current;
      void workspace.home(place, words ? { q: words } : {}).then(read => {
        if (!live || turn !== asked.current) return;
        setState(previous => previous.place === place && previous.words === words && !previous.failed && previous.read
          && JSON.stringify(previous.read) === JSON.stringify(read) ? previous : { place, words, read, failed: false, error: "" });
      }, (failure: unknown) => {
        if (!live || turn !== asked.current) return;
        setState(previous => ({ place, words, read: previous.place === place && previous.words === words ? previous.read : null, failed: true,
          error: failure instanceof Error ? failure.message : String(failure) }));
      });
    };
    const first = words && wait ? setTimeout(ask, wait) : null;
    if (!first) ask();
    const stop = workspace.watch({ places: [place] }, change => {
      if ((change.type === "home" && change.place === place) || (change.type === "connection" && change.connected)) ask();
    });
    return () => { live = false; if (first) clearTimeout(first); stop(); };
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
 * Import, with the engine's computer's chooser where it has one (`capabilities.pick`): a file chosen is shown
 * (`show(path)`), a folder opened as a project; where one chooser takes either (`pickAny`, a Mac's), that one. Each
 * answers null when the person cancels.
 */
export function importer(workspace: Workspace, show: (path: string) => Promise<void> | void) {
  const project = async (folder: string): Promise<ImportedProject> => ({ ...await workspace.projects.add(folder), folder });
  return {
    async file(): Promise<string | null> {
      const path = await workspace.pick("file");
      if (path) await show(path);
      return path;
    },
    async folder(start?: string): Promise<ImportedProject | null> {
      const folder = await workspace.pick("folder", { start: start ?? null });
      return folder ? project(folder) : null;
    },
    async any(): Promise<ImportedFileOrProject | null> {
      const chosen = await workspace.pick("any");
      if (!chosen) return null;
      if (!chosen.folder) { await show(chosen.path); return { file: chosen.path }; }
      return project(chosen.path);
    },
  };
}
