// What a page's subscribers watch together, and the ONE place an answer of the engine's events is applied
// (`{ events, cursor, refused? }`: `docs/wire-format.md` of cad's engine), whichever carried it -- the web page's event
// socket (`eventSocket.js`) or the CAD app's sync (`cad_sync`). A carrier asks it what to send (`request`: what the
// subscribers name, less what the engine refused, and the cursor of the last answer for that same watch) and hands it
// each answer (`apply`); the feed hands each event to the subscribers that watch what it is of, once: what is heard
// again unchanged (the current state, said again after what is watched changed or the carrier connected again) is
// not handed on. A name the engine refused (`refused`, `{ kind: 'document' | 'place', name, error }`) is told once to
// the subscribers that name it (a later one at once) and no longer sent while one does; a watch refused whole
// (`{ kind: 'watch', error }`) is told once to every subscriber. What no subscriber watches any more is forgotten, its
// refusal and the cursor too, so whoever watches it again hears it as it is then.

/** What a subscription names, by the kind the engine says a refused name is. */
const KINDS = Object.freeze({ document: 'documents', place: 'places' });
const LISTS = Object.freeze(['documents', 'places']);

/** The thing an event says the state of: one document's files, one place, or the engine's own (its facts, the settings). */
const subjectOf = ({ event, data }) => (event === 'document' ? `document\u0000${String(data?.id)}`
  : event === 'home' ? `home\u0000${String(data?.place)}` : event);
/** What an event is of, as a subscription names it, or null for what every subscriber hears (`engine`, `settings`). */
const namedBy = ({ event, data }) => (event === 'document' ? ['documents', String(data?.id)]
  : event === 'home' ? ['places', String(data?.place)] : null);
const refusedKey = (list, name) => `${list}\u0000${name}`;

/**
 * @param {{ changed?: () => void }} [options] `changed`: told (in a microtask, once for many) whenever what is to be
 *   sent changes: a subscriber came or went. The carrier sends its watch again, or opens or closes, on it.
 */
export function createEventFeed({ changed = () => {} } = {}) {
  /** @type {Set<{ names: Record<string, Set<string>>, onEvent: (event: any) => void }>} */
  const subscribers = new Set();
  // Each subject's last event heard, with its data's text: a change is handed on once.
  const latest = new Map();
  // The names the engine refused, by list and name, and a watch refused whole (`watch`).
  const refused = new Map();
  // The cursor the last answer gave, and the watch it was given for.
  let cursor = null;
  let told = false;

  const hand = (subscriber, event) => { try { subscriber.onEvent(event); } catch { /* the subscriber's own */ } };
  const hears = (subscriber, event) => { const named = namedBy(event); return named === null || subscriber.names[named[0]].has(named[1]); };
  const tell = () => {
    if (told) return;
    told = true;
    queueMicrotask(() => { told = false; changed(); });
  };

  /** Every name the subscribers watch together, refused ones too. */
  function named() {
    const names = { documents: new Set(), places: new Set() };
    for (const subscriber of subscribers) for (const list of LISTS) subscriber.names[list].forEach(name => names[list].add(name));
    return names;
  }

  /** What to send: what the subscribers name less the names refused, sorted; null with no subscriber. */
  function watching() {
    if (!subscribers.size) return null;
    const names = named();
    const sent = list => [...names[list]].filter(name => !refused.has(refusedKey(list, name))).sort();
    return { documents: sent('documents'), places: sent('places') };
  }

  return {
    /** Whether any subscriber listens: a carrier holds nothing open without one. */
    get listening() { return subscribers.size > 0; },
    /**
     * What a carrier sends now: the watch (null with no subscriber) and the cursor of the last answer where it was
     * given for this same watch, else null (the engine then says what each is now).
     */
    request() {
      const watch = watching();
      const key = JSON.stringify(watch);
      return { watch, cursor: watch && cursor?.for === key ? cursor.at : null, key };
    },
    /**
     * An answer of the engine's events, for the watch `key` (`request`'s) it was asked with: its events handed on,
     * each to the subscribers that watch what it is of, once; its cursor kept for that watch; and each refused name
     * told.
     * @param {{ events?: any[], cursor?: string | null, refused?: { kind: string, name?: string, error: string }[] }} answer
     * @param {string} [key]
     */
    apply(answer, key) {
      if (typeof answer?.cursor === 'string' && key !== undefined) cursor = { at: answer.cursor, for: key };
      for (const event of Array.isArray(answer?.events) ? answer.events : []) {
        if (!event || typeof event.event !== 'string') continue;
        const subject = subjectOf(event);
        const said = JSON.stringify(event.data);
        if (latest.get(subject)?.said === said) continue;
        latest.set(subject, { event, said });
        for (const subscriber of [...subscribers]) if (hears(subscriber, event)) hand(subscriber, event);
      }
      for (const { kind, name, error } of Array.isArray(answer?.refused) ? answer.refused : []) {
        const list = KINDS[kind];
        const event = { event: 'refused', data: { kind, ...(name !== undefined ? { name } : {}), error } };
        if (!list || name === undefined) {
          // What is watched, refused as a whole: said once, to everyone.
          if (refused.get('watch')?.data.error === error) continue;
          refused.set('watch', event);
          for (const subscriber of [...subscribers]) hand(subscriber, event);
          continue;
        }
        if (refused.has(refusedKey(list, String(name)))) continue;
        refused.set(refusedKey(list, String(name)), event);
        for (const subscriber of [...subscribers]) if (subscriber.names[list].has(String(name))) hand(subscriber, event);
      }
    },
    /** Something every subscriber hears beside the engine's events: `connection` (`{ connected, refused? }`). */
    say(event) { for (const subscriber of [...subscribers]) hand(subscriber, event); },
    /** @type {import('./types.js').CadEventsPort['subscribe']} */
    subscribe(watched, onEvent) {
      const subscriber = { names: { documents: new Set((watched?.documents || []).map(String)), places: new Set((watched?.places || []).map(String)) },
        onEvent };
      subscribers.add(subscriber);
      // What is known already, at once; what is not comes with the carrier's next answer, which it asks for now.
      const known = [...latest.values()].map(entry => entry.event).filter(event => hears(subscriber, event));
      for (const list of LISTS) for (const name of subscriber.names[list]) {
        const said = refused.get(refusedKey(list, name));
        if (said) known.push(said);
      }
      queueMicrotask(() => { if (subscribers.has(subscriber)) known.forEach(event => hand(subscriber, event)); });
      tell();
      return () => {
        if (!subscribers.delete(subscriber)) return;
        const still = named();
        for (const [subject, { event }] of latest) {
          const of = namedBy(event);
          if (of && !still[of[0]].has(of[1])) latest.delete(subject);
        }
        for (const list of LISTS) for (const name of subscriber.names[list]) if (!still[list].has(name)) refused.delete(refusedKey(list, name));
        if (!subscribers.size) refused.delete('watch');
        // What was forgotten is asked again as it is now: the cursor is of a watch that heard it.
        if (LISTS.some(list => [...subscriber.names[list]].some(name => !still[list].has(name))) || !subscribers.size) cursor = null;
        tell();
      };
    },
    /** Every subscriber gone (the page's end). */
    clear() { subscribers.clear(); latest.clear(); refused.clear(); cursor = null; },
  };
}
