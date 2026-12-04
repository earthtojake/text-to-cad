import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { I18nProvider } from '../i18n/index.js';
import { ConsentDialog, useAnalyticsConsent, type AnalyticsConsent } from './index.js';

const POLICY = 'https://www.texttocad.dev/privacy-policy';

function Host({ call }: { call: (share?: boolean) => Promise<AnalyticsConsent> }) {
  const { ask } = useAnalyticsConsent(call, 'en');
  return <I18nProvider locale="en"><ConsentDialog open={ask.open} onAnswer={ask.answer} onLater={ask.later} /></I18nProvider>;
}

/** The server's telemetry setting: a read, or an answer kept as the person's choice. */
function server(reason: AnalyticsConsent['reason'], share = false) {
  const kept = { share, reason };
  const call = vi.fn(async (answer?: boolean) => {
    if (answer !== undefined) Object.assign(kept, { share: answer, reason: 'choice' as const });
    return { ...kept, policy: POLICY };
  });
  return { call, kept };
}
const shown = async (call: (share?: boolean) => Promise<AnalyticsConsent>) => {
  render(<Host call={call} />);
  await act(async () => {});
  return screen.queryByRole('dialog');
};

afterEach(cleanup);

it('where nobody has answered, it asks once: what is shared, where to change it, and Share or No thanks', async () => {
  for (const [button, share] of [['Share', true], ['No thanks', false]] as const) {
    const { call, kept } = server('untold');
    const dialog = await shown(call);
    expect(dialog).toBeTruthy();
    expect(screen.getByRole('heading', { name: 'Help improve text-to-cad?' })).toBeTruthy();
    expect(dialog!.textContent).toContain('Your prompts, models and files are never sent.');
    expect(dialog!.textContent).toContain('under Telemetry in the menu');
    expect(screen.getAllByRole('button').map(node => node.textContent)).toEqual(expect.arrayContaining(['No thanks', 'Share']));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: button })); });
    expect(call).toHaveBeenLastCalledWith(share);
    expect(kept).toEqual({ share, reason: 'choice' });
    expect(screen.queryByRole('dialog')).toBeNull();
    // Answered: no view asks again.
    cleanup();
    expect(await shown(call)).toBeNull();
    cleanup();
  }
});

it('Escape answers nothing: telemetry stays off and the next page asks again', async () => {
  const user = userEvent.setup();
  const { call, kept } = server('untold');
  expect(await shown(call)).toBeTruthy();
  await act(async () => { await user.keyboard('{Escape}'); });
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(call).not.toHaveBeenCalledWith(true);
  expect(call).not.toHaveBeenCalledWith(false);
  expect(kept).toEqual({ share: false, reason: 'untold' });
  cleanup();
  expect(await shown(call)).toBeTruthy();
});

it('a choice already kept, or one the environment made, asks nothing', async () => {
  for (const [reason, share] of [['choice', true], ['choice', false], ['environment', false], ['unavailable', false]] as const) {
    const { call } = server(reason, share);
    expect(await shown(call)).toBeNull();
    cleanup();
  }
});
