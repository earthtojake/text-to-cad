import type { DownloadPort } from '@cad/ui/host';

/**
 * The plain web download: a link with `download` to the page's own file (a blob the page wrote), clicked. The browser's
 * own download behaviour (its folder, or its Save dialog where the person asked for one) decides where the file goes,
 * in every browser.
 */
export function createBrowserDownloads({ document: page = window.document }: {
  document?: Pick<Document, 'createElement' | 'body'>;
} = {}): DownloadPort {
  return {
    save(url, filename) {
      const link = page.createElement('a');
      link.href = url;
      link.download = filename;
      link.rel = 'noopener';
      link.hidden = true;
      page.body.append(link);
      try { link.click(); } finally { link.remove(); }
    },
  };
}
