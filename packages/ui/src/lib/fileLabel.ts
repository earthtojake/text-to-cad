/**
 * A file's name as the viewer labels it to a person: a model, an `.xbf` (any case), by its name alone ("bracket"),
 * as an app names its own documents; any other file by its whole name ("bracket.step"). A name that is only the
 * extension keeps it. Only a label: a path, a key, a download's name and what an agent reads keep the real name.
 */
export function fileLabel(name: string): string {
  const text = String(name ?? "");
  return text.length > 4 && /\.xbf$/i.test(text) ? text.slice(0, -4) : text;
}

/**
 * The labels of one list a person sees (`names`, its files'): each its `fileLabel`, except where two different names
 * would read alike ("bracket" beside "bracket.xbf"), which keep their whole names.
 */
export function fileLabels(names: Iterable<string>): (name: string) => string {
  const alike = new Map<string, Set<string>>();
  for (const name of names) {
    const label = fileLabel(name);
    alike.set(label, (alike.get(label) ?? new Set()).add(String(name ?? "")));
  }
  return name => {
    const label = fileLabel(name);
    return (alike.get(label)?.size ?? 0) > 1 ? String(name ?? "") : label;
  };
}
