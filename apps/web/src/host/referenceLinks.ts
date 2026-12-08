import type { PromptContext } from '@cad/core/prompt';

/** Keep the model's signed page address unchanged, varying only its selection fragment. */
export async function referenceLinks(context: PromptContext): Promise<string[]> {
  const documents = new Map<string, Set<string>>();
  for (const part of context.parts) {
    if (part.kind !== 'reference' || part.reference.resource.kind !== 'cad-model' ||
        part.reference.target.kind !== 'cad-selector') continue;
    const id = part.reference.resource.path;
    const refs = documents.get(id) || new Set<string>();
    for (const ref of part.reference.target.selectors) refs.add(ref);
    documents.set(id, refs);
  }
  if (!documents.size) return [];
  // Use the viewer's existing authenticated signed-link endpoint, not a separate registry.
  const answer = await fetch('/api/v1/local/link', { cache: 'no-store' });
  if (!answer.ok) return [];
  const { link } = await answer.json() as { link?: string };
  if (!link) return [];
  const rows: string[] = [];
  for (const [id, refs] of documents) {
    const base = window.location.origin + '/' + id + '?token=' + encodeURIComponent(link);
    rows.push('view: ' + base);
    for (const ref of refs) {
      // Match Python urllib.parse.quote(..., safe=''), including Markdown delimiters.
      const selector = encodeURIComponent(ref).replace(/[!'()*]/g,
        character => '%' + character.charCodeAt(0).toString(16).toUpperCase());
      rows.push(ref + ' -> #select=' + selector);
    }
  }
  return rows;
}
