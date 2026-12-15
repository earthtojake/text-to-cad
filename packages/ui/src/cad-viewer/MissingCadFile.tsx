import { useEffect, useRef, type ReactNode } from 'react';
import type { CadEventsPort } from '@cad/core/client';
import { EmptyState } from '../file-viewer/navigation/index.js';
import { useI18n } from '../i18n/index.js';

/**
 * A document that is not there (yet). Where its backend hears its engine's events (`events`), the document is watched
 * by the id the view names it by, and once its file is there again -- a build wrote it, or it was put back -- the view
 * opens it, once for each version of it: `reload` is the host's. A name the engine does not know is not watched for.
 * `title` is the host's translation of "File does not exist", else the surrounding language's.
 */
export function MissingCadFile({ file, events, reload, action, title, description }: {
  file: string; events?: CadEventsPort | null; reload?: () => void; action?: ReactNode; title?: string;
  /** What to say in place of the file's path: why a document named by its id is not known. */
  description?: string;
}) {
  const { t } = useI18n();
  const latest = useRef(reload);
  latest.current = reload;
  useEffect(() => {
    if (!events || !file) return undefined;
    let reloaded = '';
    return events.subscribe({ documents: [file] }, ({ event, data }) => {
      if (event !== 'document' || data?.id !== file || data.gone === true || typeof data.version !== 'string') return;
      if (reloaded === data.version) return;
      reloaded = data.version;
      latest.current?.();
    });
  }, [events, file]);
  return <EmptyState title={title ?? t("file.missing")} description={description ?? file} action={action} />;
}
