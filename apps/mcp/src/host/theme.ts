import type { Bridge, HostContext } from './bridge';

// The document's appearance follows the host's theme (its class the styles compile against, the property native
// controls read) until the app is up: then the app's (`@cad/ui/shell`'s `useAppearance`: the person's Light or Dark
// over the host's System) is the one that sets it, and a host's context that changes after -- its theme, its insets,
// its size -- never undoes the person's choice.
let following: (() => void) | null = null;

function applyHostTheme(context: HostContext) {
  const dark = context.theme === 'dark';
  document.documentElement.classList.toggle('dark', dark);
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light';
}

/** The page's notices, before the app is up, in the host's theme, as it changes. */
export function followHostTheme(bridge: Pick<Bridge, 'hostContext' | 'onHostContext'>) {
  following?.();
  applyHostTheme(bridge.hostContext);
  following = bridge.onHostContext(applyHostTheme);
}

/** The app is up: its appearance is the document's from now on. */
export function stopFollowingHostTheme() {
  following?.();
  following = null;
}
