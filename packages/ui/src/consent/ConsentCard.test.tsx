import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { I18nProvider } from '../i18n/index.js';
import { ConsentCard, useAnalyticsConsent, type AnalyticsConsent } from './index.js';

const POLICY = 'https://www.texttocad.dev/privacy-policy';

function Host({ call, follow }: { call: (share?: boolean) => Promise<AnalyticsConsent>; follow?: () => void }) {
  const { ask } = useAnalyticsConsent(call, 'en');
  return <I18nProvider locale="en">{ask.open ? <ConsentCard policy={ask.policy} onAnswer={ask.answer} follow={follow} /> : null}</I18nProvider>;
}

/** The server's telemetry setting: a read, or an answer kept as the person's choice. */
function server(reason: AnalyticsConsent['reason'], share = false, here = true) {
  const kept = { share, reason };
  const call = vi.fn(async (answer?: boolean) => {
    if (answer !== undefined) Object.assign(kept, { share: answer, reason: 'choice' as const });
    // `ask`: untold, where the server may ask (never in CI or a development install: `analytics.asks`).
    return { ...kept, ask: kept.reason === 'untold' && here, policy: POLICY };
  });
  return { call, kept };
}
const shown = async (call: (share?: boolean) => Promise<AnalyticsConsent>, follow?: () => void) => {
  render(<Host call={call} follow={follow} />);
  await act(async () => {});
  return screen.queryByRole('dialog');
};

afterEach(cleanup);

it("where nobody has answered, it asks: #501's words, the policy's link, and Allow, No thanks or the X", async () => {
  for (const [button, share] of [['Allow', true], ['No thanks', false], ["Close and don't share", false]] as const) {
    const { call, kept } = server('untold');
    const card = await shown(call);
    expect(card).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Allow Analytics' })).toBeTruthy();
    expect(card!.textContent).toContain('We never collect your files, models or prompts.');
    expect(screen.getByRole('link', { name: 'Privacy Policy' }).getAttribute('href')).toBe(POLICY);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: button })); });
    expect(call).toHaveBeenLastCalledWith(share);
    expect(kept).toEqual({ share, reason: 'choice' });
    expect(screen.queryByRole('dialog')).toBeNull();
    // Answered, a yes or a no: no view asks again.
    cleanup();
    expect(await shown(call)).toBeNull();
    cleanup();
  }
});

it('is a card, not a modal: nothing else waits on it, and Escape answers nothing', async () => {
  const { call, kept } = server('untold');
  const card = await shown(call);
  expect(card!.getAttribute('aria-modal')).toBe('false');
  await act(async () => { fireEvent.keyDown(card!, { key: 'Escape' }); });
  expect(screen.queryByRole('dialog')).toBeTruthy();
  expect(call).not.toHaveBeenCalledWith(true);
  expect(call).not.toHaveBeenCalledWith(false);
  expect(kept).toEqual({ share: false, reason: 'untold' });
});

it("the policy's link opens the host's way where the host has one", async () => {
  const follow = vi.fn((event: { preventDefault(): void }) => event.preventDefault());
  const { call } = server('untold');
  await shown(call, follow);
  fireEvent.click(screen.getByRole('link', { name: 'Privacy Policy' }));
  expect(follow).toHaveBeenCalledTimes(1);
});

it('a choice already kept, or one the environment made, asks nothing', async () => {
  for (const [reason, share] of [['choice', true], ['choice', false], ['environment', false], ['unavailable', false]] as const) {
    const { call } = server(reason, share);
    expect(await shown(call)).toBeNull();
    cleanup();
  }
});

it("where the server says not to ask (CI, a development install), nobody has answered and nothing is asked", async () => {
  const { call } = server('untold', false, false);
  expect(await shown(call)).toBeNull();
  // A server from before `ask` (it says only `untold`) asks nothing either: the card never guesses.
  const old = vi.fn(async () => ({ share: false, reason: 'untold' as const, policy: POLICY }));
  cleanup();
  expect(await shown(old)).toBeNull();
});
