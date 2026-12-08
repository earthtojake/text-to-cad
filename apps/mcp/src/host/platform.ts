/**
 * The keyboard's system as the page itself sees it: `darwin` (⌘), `win32` or `linux` (Ctrl). The view uses the engine's
 * own `platform` where it names one, and this where it does not (a hosted service has no machine of the viewer's).
 */
export const keyboardPlatform = (): 'darwin' | 'win32' | 'linux' =>
  /Mac|iPhone|iPad/.test(navigator.platform) ? 'darwin' : /Win/.test(navigator.platform) ? 'win32' : 'linux';
