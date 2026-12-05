import { cleanup, render, screen } from '@testing-library/react';
import { act } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { MissingCadFile } from '../../dist/cad-viewer/MissingCadFile.js';

beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
const FILE = '/parts/new.step';

/** An events port a test speaks through: what is watched, and an event to every subscriber. */
function port() {
  const subscriptions = new Set<{ watched: unknown; onEvent: (event: { event: string; data: any }) => void }>();
  return {
    subscriptions,
    subscribe(watched: unknown, onEvent: (event: { event: string; data: any }) => void) {
      const entry = { watched, onEvent }; subscriptions.add(entry); return () => { subscriptions.delete(entry); };
    },
    say(event: string, data: unknown) { act(() => { for (const { onEvent } of [...subscriptions]) onEvent({ event, data }); }); },
  };
}

it('a missing document stays missing, watched by its id, and opens once its file is there again, once for each version', () => {
  const reload = vi.fn();
  const events = port();
  render(<MissingCadFile file={ID} events={events} reload={reload} description={FILE} />);
  expect(screen.getByText(FILE)).toBeTruthy();
  expect([...events.subscriptions].map(({ watched }) => watched)).toEqual([{ documents: [ID] }]);
  events.say('document', { id: ID, gone: true });
  events.say('document', { id: 'another', version: 'v1', files: [] });
  expect(reload).not.toHaveBeenCalled();
  events.say('document', { id: ID, version: 'v1', files: [] });
  expect(reload).toHaveBeenCalledTimes(1);
  // The same version of it opens once; another version of it opens again.
  events.say('document', { id: ID, version: 'v1', files: [] });
  expect(reload).toHaveBeenCalledTimes(1);
  events.say('document', { id: ID, version: 'v2', files: [] });
  expect(reload).toHaveBeenCalledTimes(2);
  cleanup();
  expect(events.subscriptions.size, 'nothing watched once it is gone').toBe(0);
});

it('with no events port (a share\'s page) it is the missing-file presentation alone', () => {
  render(<MissingCadFile file={FILE} />);
  expect(screen.getByText('File does not exist')).toBeTruthy();
});
