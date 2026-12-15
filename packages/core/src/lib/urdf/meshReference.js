// A robot description's mesh reference and the file it names in the files the page holds: the engine's
// `cad._engine.mesh_uri` (and `cad.urdf._source`'s `classify_mesh_uri`) over a file set instead of a computer's
// folders. A file of the set is named by its path in it, `/`-separated (`urdf/arm.urdf`, `meshes/base.stl`, or an
// absolute `/opt/arm/base.stl` where the set holds one by that name); a relative reference is beside its
// description, `..` collapsed (one that climbs out of the set names no file of it). As on a computer that is not
// Windows, a drive path (`C:/x`) is a relative path and a `file:` URI on another host names no local file.
//
// `package://NAME/REST` is REST in package NAME: the folder the page was told it is (`packages`, NAME to its folder
// in the set, as `cad inspect --packages NAME=PATH` is told it), else the nearest folder at or above the
// description named NAME or holding a `package.xml` that names it, as the engine finds one; never above it.

import { parseXml, pyRepr, stripped } from './pyForms.js';

/** Python's `urlsplit` so far as a mesh reference needs it: its scheme (lower case), netloc and path. */
export function splitUrl(reference) {
  const text = String(reference).replace(/[\t\r\n]/g, '');
  const scheme = /^([A-Za-z][A-Za-z0-9+.-]*):/.exec(text);
  let rest = text, found = '';
  if (scheme) { found = scheme[1].toLowerCase(); rest = text.slice(scheme[0].length); }
  let netloc = '';
  if (rest.startsWith('//')) {
    const end = rest.slice(2).search(/[/?#]/);
    netloc = end < 0 ? rest.slice(2) : rest.slice(2, 2 + end);
    rest = end < 0 ? '' : rest.slice(2 + end);
  }
  const path = rest.split(/[?#]/)[0];
  return { scheme: found, netloc, path };
}

/** Python's `unquote`: `%XX` runs decoded as UTF-8, any it cannot decode as they are. */
export function unquote(text) {
  return String(text).replace(/(?:%[0-9A-Fa-f]{2})+/g, (run) => {
    const bytes = Uint8Array.from(run.match(/%../g), part => Number.parseInt(part.slice(1), 16));
    return new TextDecoder().decode(bytes);
  });
}

/** `mesh_uri.scheme`: the URI scheme a reference is spelt with, "" for a path (a drive letter is no scheme). */
export function referenceScheme(reference) {
  const found = splitUrl(reference).scheme;
  return found.length > 1 ? found : '';
}

/** `mesh_uri.local_path`: the path a reference names on this computer, or null (any scheme but `file`, or a
 * `file:` URI on another host). */
export function localPath(reference) {
  const kind = referenceScheme(reference);
  if (!kind) return reference;
  if (kind !== 'file') return null;
  const { netloc, path } = splitUrl(reference);
  return ['', 'localhost'].includes(netloc.toLowerCase()) ? unquote(path) : null;
}

/** `a/./b/../c` as `a/c`; a leading `..` that climbs out of the set is kept (it names no file of it). */
export function normalizePath(path) {
  const text = String(path);
  const absolute = text.startsWith('/');
  const parts = [];
  for (const part of text.split('/')) {
    if (!part || part === '.') continue;
    if (part === '..') {
      if (parts.length && parts[parts.length - 1] !== '..') parts.pop();
      else if (!absolute) parts.push(part);
      continue;
    }
    parts.push(part);
  }
  return `${absolute ? '/' : ''}${parts.join('/')}`;
}

/** The folder a path of the set is in: "" for one at the set's root. */
export function folderOf(path) {
  const at = String(path).lastIndexOf('/');
  return at < 0 ? '' : at === 0 ? '/' : path.slice(0, at);
}

export const joinPath = (folder, rest) => normalizePath(folder ? `${folder}/${rest}` : rest);

/** `PurePosixPath(text).name`. */
export function posixName(text) {
  const parts = String(text).split('/').filter(part => part && part !== '.');
  return parts.length ? parts[parts.length - 1] : '';
}

/** `PurePosixPath(text).suffix`, lower case. */
export function posixSuffix(text) {
  const name = posixName(text);
  const at = name.lastIndexOf('.');
  return at > 0 && at < name.length - 1 ? name.slice(at).toLowerCase() : '';
}

/** A file of the set's name for a person (a finding's): as it is, or `.` for the set's root folder. */
export const displayFolder = folder => folder || '.';

/**
 * `classify_mesh_uri`: `{ kind: 'package' | 'remote' | 'absolute' | 'relative', path?, name?, rest? }`, or a string
 * saying why a `package://` URI is no reference at all.
 */
export function classifyReference(uri) {
  const value = stripped(uri);
  if (referenceScheme(value) === 'package') {
    const { netloc, path } = splitUrl(value);
    const name = unquote(netloc).trim();
    const rest = unquote(path).replace(/^\/+/, '');
    const parts = rest.split('/').filter(part => part && part !== '.');
    if (!name || !parts.length || parts.includes('..')) return `package mesh URI is invalid: ${pyRepr(uri)}`;
    return { kind: 'package', name, rest };
  }
  const local = localPath(value);
  if (local === null) return { kind: 'remote' };
  return local.startsWith('/') ? { kind: 'absolute', path: normalizePath(local) } : { kind: 'relative', path: local };
}

/** The name a ROS package manifest (`package.xml`) gives its package, or null. */
async function packageName(files, manifest) {
  const text = await files.text(manifest);
  if (text === null) return null;
  const root = parseXml(text, files.DOMParser);
  if (root instanceof Error) return null;
  const name = root.children.find(child => child.tag === 'name');
  if (!name) return null;
  return stripped(name.text) || null;
}

/** `mesh_uri.package_root`: package `name`'s folder in the set for a description in `base`, or null. `packages`
 * names a package's folder where the set's own folders do not say it. */
export async function packageRoot(files, name, base) {
  if (files.packages && Object.hasOwn(files.packages, name)) return normalizePath(files.packages[name]);
  for (let folder = base; ; folder = folderOf(folder)) {
    if (posixName(folder) === name) return folder;
    const manifest = folder && folder !== '/' ? `${folder}/package.xml` : `${folder}package.xml`;
    if (await files.exists(manifest) && await packageName(files, manifest) === name) return folder;
    if (!folder || folder === '/') return null;
  }
}

/** `mesh_uri.package_file`: `package://NAME/REST` named by a description in `base`, as the set's path of REST in
 * NAME's folder, or a sentence saying why it names none (`where` names what names it). */
export async function packageFile(files, reference, base, where) {
  const { netloc, path } = splitUrl(reference);
  const name = unquote(netloc).trim(), rest = unquote(path).replace(/^\/+/, '');
  const root = name && rest ? await packageRoot(files, name, base) : null;
  if (root === null) {
    return { refused: `${where} names ${pyRepr(reference)}: no folder named ${pyRepr(name)}, nor one holding a package.xml that `
      + `names it, holds ${displayFolder(base)}, so its package cannot be found. Keep the description inside its `
      + 'package folder, or name the mesh by a path relative to the description' };
  }
  const found = joinPath(root, rest);
  const inside = root === '' ? !found.startsWith('..') && found !== '' : found.startsWith(root === '/' ? '/' : `${root}/`);
  if (!inside) return { refused: `${where} names ${pyRepr(reference)}, which climbs out of its package, ${displayFolder(root)}` };
  return { path: found };
}

/** `urdf_source.mesh_file`: the set's path a mesh reference names for a description in `base`, or null. A reference
 * by an absolute path names the file its host says it names (`files.references`), where it says one. */
export async function meshFile(files, reference, base, where) {
  if (referenceScheme(reference) === 'package') return (await packageFile(files, reference, base, where)).path ?? null;
  const local = localPath(reference);
  if (local === null) return null;
  // (A Windows drive path among them, which the page reads as no absolute path: the host's listing says its file.)
  if (files.references?.has(reference)) return files.references.get(reference);
  return local.startsWith('/') ? normalizePath(local) : joinPath(base, local);
}


/** Why the host left out the file at `path` (`robotFileSet`'s `leftOut`), as a clause of a sentence naming it, or ""
 * for none, or one gone from the disk, which is a missing file. */
export function leftOutClause(files, path) {
  const left = files.leftOut?.get(path);
  if (!left || left.reason === 'gone') return '';
  return `${left.said || `left out (${left.reason})`}, so the viewer does not read it, as a share of the robot would not hold it`;
}
