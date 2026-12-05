import type { CadPageCrash } from '@cad/core/client';

// The page's crashes, told to the engine for its telemetry (`cad/_telemetry/recorder.py`) through the app's own workspace,
// the page's one way to it: until the app is up and hands it over (`sendCrashesTo`), they wait.
const waiting: CadPageCrash[] = [];
let send = (crash: CadPageCrash) => { waiting.push(crash); };

/** A crash, sent where the app said, or kept until it says. */
export function sendCrash(crash: CadPageCrash) { send(crash); }

/** The app is up: crashes go to `to` from now on, those kept first; the function answered takes it back. */
export function sendCrashesTo(to: (crash: CadPageCrash) => void) {
  send = to;
  waiting.splice(0).forEach(to);
  return () => { if (send === to) send = crash => { waiting.push(crash); }; };
}
