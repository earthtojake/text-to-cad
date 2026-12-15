import { EmptyState } from '@cad/ui/navigation';
import { translateIn } from '@cad/ui/i18n';

/**
 * What the page says when a backend answers that is not its own: one that refuses this page's token
 * (`isEngineRefused`: its link was replaced, by `cad server --rotate-token`), or another process on its port. Waiting
 * does not mend it, as it does a backend that is merely away (the navbar's "Not live" mark); the new link is the way
 * back, so the page names it, and offers nothing to press.
 */
export function LinkReplaced({ locale }: { locale: string }) {
  const say = (key: string) => translateIn(locale, key);
  return <div role="alert" className="absolute inset-0 z-50 bg-background">
    <EmptyState title={say('app.engine.linkReplaced')} description={say('app.engine.openNewLink')} />
  </div>;
}
