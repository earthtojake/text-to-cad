import { type ReactNode } from 'react';
import { EmptyState, StatusAction } from '@cad/ui/navigation';
import { translateIn } from '@cad/ui/i18n';
import { SHARE_DAMAGED, SHARE_UNSUPPORTED } from '@cad/core/client';
import { SHARE_GONE } from './host/hosted.js';

/** A share's page that is no view: the app's status screen, alone on the page (`docs/viewer-ux.md`). */
function SharePage({ state, children }: { state: string; children: ReactNode }) {
  const asking = state === 'ask' || state === 'deleting';
  return <div role={asking ? undefined : 'alert'} className="fixed inset-0 overflow-hidden bg-background" data-share-state={state}>{children}</div>;
}

/** Whose page did not open: a hosted share's (`hosted.share`) or an account's own file's (`hosted.document`). */
export type ShareWords = 'hosted.share' | 'hosted.document';

// What each page says of each failure, by its strings' keys: a hosted share is deleted and never expires; an account's
// own file is the person's, who pushes or builds it again.
const WORDS: Record<ShareWords, { gone: [string, string]; damaged: [string, string]; unsupported: string; failed: string }> = {
  'hosted.share': { gone: ['hosted.share.gone.title', 'hosted.share.gone.detail'], damaged: ['share.damaged.title', 'share.damaged.detail'],
    unsupported: 'share.unsupported.title', failed: 'share.failed.title' },
  'hosted.document': { gone: ['hosted.document.gone.title', 'hosted.document.gone.detail'],
    damaged: ['hosted.document.damaged.title', 'hosted.document.damaged.detail'], unsupported: 'hosted.document.unsupported.title',
    failed: 'hosted.document.failed.title' },
};

/**
 * Why a shared model's view did not open, in the person's terms: it is gone (the service has none: a share
 * deleted; an account's file deleted, or not the account's the browser is signed in to), its link is damaged (its
 * manifest is not one, or a file is not what it says), it is in a form this viewer does not read, or anything else (no network, a refusal, a pack
 * that did not come), which may pass, with Retry. `words`: whose page it is.
 */
export function ShareFailed({ error, locale, onRetry, words = 'hosted.share' }: { error: unknown; locale: string; onRetry: () => void; words?: ShareWords }) {
  const say = (key: string) => translateIn(locale, key);
  const keys = WORDS[words];
  const code = (error as { code?: string } | null)?.code;
  const detail = error instanceof Error ? error.message : String(error);
  if (code === SHARE_GONE) return <SharePage state="gone"><EmptyState title={say(keys.gone[0])} description={say(keys.gone[1])} /></SharePage>;
  if (code === SHARE_DAMAGED) {
    return <SharePage state="damaged"><EmptyState title={say(keys.damaged[0])} description={say(keys.damaged[1])} /></SharePage>;
  }
  if (code === SHARE_UNSUPPORTED) return <SharePage state="unsupported"><EmptyState title={say(keys.unsupported)} description={detail} /></SharePage>;
  return <SharePage state="failed"><EmptyState title={say(keys.failed)} description={detail}
    action={<StatusAction onClick={onRetry}>{say('share.retry')}</StatusAction>} /></SharePage>;
}
