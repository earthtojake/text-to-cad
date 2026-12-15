import { createElement } from "react";
import { documentTypeIdOfName } from "@cad/core/lib/fileFormats.js";
import type { DocumentTypeId, DocumentTypeView, FileMetadata, FileRendererDefinition, PreparedDocument, RendererRegistration } from "./types.js";

/**
 * Whether `file` is of one of `types`: its path's extension or its name's is one of theirs, the registry's
 * (a document no computer holds is named by its id, its own file's name saying what it is).
 */
export function fileIsOf(types: readonly DocumentTypeId[], file: Pick<FileMetadata, "path" | "name">): boolean {
  return [file.path, file.name].some((name) => types.includes(documentTypeIdOfName(name)));
}

/**
 * Preserve the pairing between one renderer's loader and its prepared payload. A document type's view
 * (`DocumentTypeView`) names its types, and its registration takes the files of them; any other renderer says
 * what it takes itself (`matches`).
 */
export function defineFileRenderer<T>(definition: FileRendererDefinition<T> | DocumentTypeView<T>): RendererRegistration {
  const view = "types" in definition ? definition : null;
  return {
    id: definition.id,
    priority: definition.priority,
    matches: view ? (file) => fileIsOf(view.types, file) : (definition as FileRendererDefinition<T>).matches,
    fallback: view ? undefined : (definition as FileRendererDefinition<T>).fallback,
    ...(view ? { types: view.types, features: view.features, icon: view.icon, icons: view.icons, picture: view.picture } : {}),
    async prepare(context) {
      context.signal.throwIfAborted();
      let prepared: PreparedDocument<T> | undefined;
      let discarded = false;
      const dispose = () => { const owned = prepared; prepared = undefined; owned?.dispose?.(); };
      let onAbort = () => {};
      const aborted = new Promise<never>((_, reject) => {
        onAbort = () => { discarded = true; dispose(); reject(context.signal.reason); };
        context.signal.addEventListener("abort", onAbort, { once: true });
      });
      try {
        const [module, document] = await Promise.race([Promise.all([
          Promise.resolve().then(() => { context.signal.throwIfAborted(); return definition.load(); }),
          Promise.resolve().then(() => { context.signal.throwIfAborted(); return definition.prepare(context); }).then((result) => {
            if (discarded || context.signal.aborted) result.dispose?.();
            else prepared = result;
            return result;
          }),
        ]), aborted]);
        context.signal.throwIfAborted();
        const { default: Component } = module;
        return {
          Component: (props) => createElement(Component, { ...props, data: document.data }),
          dispose,
        };
      } catch (error) {
        discarded = true;
        dispose();
        throw error;
      } finally { context.signal.removeEventListener("abort", onAbort); }
    },
  };
}

export function validateRenderers(renderers: readonly RendererRegistration[]): void {
  const ids = new Set<string>();
  for (const renderer of renderers) {
    if (!renderer.id || ids.has(renderer.id)) throw new Error(`Duplicate or empty file renderer ID: "${renderer.id}".`);
    ids.add(renderer.id);
    if (!Number.isFinite(renderer.priority)) throw new Error(`Renderer "${renderer.id}" has an invalid priority.`);
  }
  if (renderers.filter((renderer) => renderer.fallback).length > 1) {
    throw new Error("Register at most one explicit fallback file renderer.");
  }
}

export function selectRenderer(renderers: readonly RendererRegistration[], file: FileMetadata): RendererRegistration {
  validateRenderers(renderers);
  const matches = renderers.filter((renderer) => !renderer.fallback && renderer.matches(file))
    .sort((left, right) => right.priority - left.priority);
  const first = matches[0];
  const second = matches[1];
  if (first && second && first.priority === second.priority) {
    throw new Error(`Ambiguous file renderers for "${file.path}": "${first.id}" and "${second.id}" both have priority ${first.priority}.`);
  }
  const selected = first ?? renderers.find((renderer) => renderer.fallback);
  if (!selected) throw new Error(`No registered renderer supports "${file.path}".`);
  return selected;
}
