import assert from 'node:assert/strict';
import { test } from 'node:test';
import { rowsOf, uuidV5 } from './events.mjs';
import { reportOf } from './install.mjs';
import { EVENTS, exceptionOf, missingSettings, posthogStore, READY_TTL_MS, SETTINGS, settingsOf } from './posthog.mjs';

const INSTALL = '8c347ec3-1342-4db5-a19a-491cbc8c59be';
const SESSION = '0b1e6f1a-6a52-4c39-9d43-2f5e0f0b9d11';
// What cadgen sends (cadgen/analytics.py): the CAD app's counts, and the build daemon's.
const BATCH = {
  schema: 3, install: INSTALL, session: SESSION, process: 'app', version: '0.8.0', channel: 'claude-directory', platform: 'darwin',
  arch: 'arm64', client: { name: 'codex-mcp-client', version: '0.159.0' }, presentation: 'tabs',
  events: [
    { name: 'tool', tool: 'cad_show', calls: 3, errors: 1 },
    { name: 'view', calls: 7 },
    { name: 'files', kind: 'step', count: 2 },
  ],
};
const DAEMON = {
  schema: 3, install: INSTALL, session: SESSION, process: 'daemon', version: '0.8.0', channel: 'claude-directory', platform: 'linux',
  arch: 'x86_64',
  events: [
    { name: 'build', kind: 'step', via: 'script', count: 9, failed: 2, crashed: 0, cancelled: 1, cached: 4, seconds: 31.5, longest: 12.2 },
    { name: 'snapshot', kind: 'step', count: 3, failed: 0, seconds: 7.25 },
    { name: 'feature', feature: 'assembly', count: 2 },
    { name: 'health', workers: 2, crashes: 1, recycles: 0, refusals: 0 },
  ],
};
const SETTINGS_EU = { region: 'eu', projectKey: 'phc_project', personalKey: 'phx_personal', projectId: '1234' };

// PostHog over a fetch that keeps what it was asked and answers `status`.
function posthog(status = 200) {
  const asked = [];
  const fetch = async (url, init) => {
    asked.push({ url, method: init.method ?? 'GET', headers: init.headers, body: init.body === undefined ? undefined : JSON.parse(init.body) });
    return new Response('{}', { status });
  };
  return { asked, store: posthogStore(SETTINGS_EU, { fetch }) };
}

test("each of a batch's rows is one PostHog event, under the install id, with the country and no location lookup", async () => {
  const { asked, store } = posthog();
  await store.insert(rowsOf(BATCH), { country: 'DE' });
  const [{ url, method, body }] = asked;
  assert.deepEqual([url, method, body.api_key], ['https://eu.i.posthog.com/batch/', 'POST', 'phc_project']);
  assert.deepEqual(body.batch.map(event => event.event), ['tool_used', 'view_used', 'files_shown']);
  const context = { distinct_id: INSTALL, session: SESSION, $session_id: SESSION, $geoip_disable: true, process: 'app', version: '0.8.0',
    channel: 'claude', app: 'codex', legacy_channel: 'claude-directory', platform: 'darwin', arch: 'arm64', client: 'codex-mcp-client', client_version: '0.159.0',
    presentation: 'tabs', country: 'DE' };
  assert.deepEqual(body.batch.map(event => event.properties), [
    { ...context, tool: 'cad_show', calls: 3, errors: 1 },
    { ...context, calls: 7 },
    { ...context, kind: 'step', count: 2 },
  ]);
});

test("the build daemon's counts are PostHog events of their own, each a window's to add up", async () => {
  const { asked, store } = posthog();
  await store.insert(rowsOf(DAEMON), { country: 'NZ' });
  const { batch } = asked[0].body;
  assert.deepEqual(batch.map(event => event.event), ['models_built', 'snapshots_rendered', 'feature_used', 'daemon_health']);
  const context = { distinct_id: INSTALL, session: SESSION, $session_id: SESSION, $geoip_disable: true, process: 'daemon', version: '0.8.0',
    channel: 'claude', app: 'claude-code', legacy_channel: 'claude-directory', platform: 'linux', arch: 'x86_64', country: 'NZ' };
  const countsOf = event => Object.fromEntries(Object.entries(event).filter(([key]) => key !== 'name'));
  assert.deepEqual(batch.map(event => event.properties), DAEMON.events.map(event => ({ ...context, ...countsOf(event) })));
  assert.deepEqual(Object.keys(EVENTS).sort(), ['arrival', 'build', 'build_failure', 'command', 'control', 'exception', 'feature', 'files',
    'health', 'install', 'install_failure', 'snapshot', 'snapshot_failure', 'tool', 'tool_failure', 'update', 'view']);
  // Schemas before 5 name no batch: PostHog makes up each event's uuid and stamps it as it arrives, as ever.
  assert.ok(batch.every(event => !('uuid' in event) && !('timestamp' in event)));
});

// Schema 5: a named batch, made a minute before the receiver's clock (`NOW`).
const NOW = Date.UTC(2026, 9, 9, 12, 0, 0);
const NAMED = {
  ...DAEMON, schema: 5, batch: '5d0f3c2e-8b1a-4c6e-9f2d-7a3b1e4c5d6f', at: NOW / 1000 - 60,
  events: [
    { name: 'build_failure', kind: 'dxf', via: 'script', reason: 'io_error', count: 2 },
    { name: 'snapshot_failure', kind: 'step', reason: 'browser', count: 1 },
    ...DAEMON.events,
  ],
};
const at = batch => {
  const { asked, store } = posthog(200);
  return store.insert(rowsOf(batch)).then(() => asked[0].body.batch);
};

test("why builds and snapshots failed are PostHog's build_failed and snapshot_failed, by format and reason", async () => {
  const [build, snapshot] = await at(NAMED);
  assert.deepEqual([build.event, build.properties.kind, build.properties.via, build.properties.reason, build.properties.count],
    ['build_failed', 'dxf', 'script', 'io_error', 2]);
  assert.deepEqual([snapshot.event, snapshot.properties.kind, snapshot.properties.reason, snapshot.properties.count],
    ['snapshot_failed', 'step', 'browser', 1]);
  assert.ok(!('id' in build.properties) && !('at' in build.properties) && !('batch' in build.properties));
  assert.ok(!('part' in snapshot.properties), 'a schema before 9 names no part');
  // Schema 9's refusal names the part of the request, to break down by.
  const [refused] = await at({ ...NAMED, schema: 9, process: 'cli', events: [
    { name: 'snapshot_failure', kind: 'model', reason: 'bad_request', part: 'display.mode', count: 3 }] });
  assert.deepEqual([refused.event, refused.properties.kind, refused.properties.reason, refused.properties.part,
    refused.properties.count], ['snapshot_failed', 'model', 'bad_request', 'display.mode', 3]);
});

test("a viewer's controls are PostHog's control_used: uses and seconds on, by control and process, to add up", async () => {
  const controls = {
    ...NAMED, schema: 7, process: 'viewer', client: { name: 'cadgen-viewer', version: '0.8.0' }, presentation: 'browser',
    events: [{ name: 'control', control: 'measure', count: 1, seconds: 240 }, { name: 'control', control: 'display_xray', count: 2, seconds: 0 }],
  };
  const [measure, xray] = await at(controls);
  assert.deepEqual([measure.event, measure.properties.control, measure.properties.count, measure.properties.seconds,
    measure.properties.process], ['control_used', 'measure', 1, 240, 'viewer']);
  assert.deepEqual([xray.event, xray.properties.control, xray.properties.count, xray.properties.seconds], ['control_used', 'display_xray', 2, 0]);
  assert.ok(measure.uuid && measure.timestamp === '2026-10-09T11:59:00.000Z', 'named as every schema 5 on is');
});

test("how a computer got to a version is PostHog's version_arrival: by version, from, route, step, outcome and reason", async () => {
  const [failed, handedOver, served] = await at(JSON.parse(JSON.stringify({ ...NAMED, schema: 11, process: 'cli', channel: undefined, app: 'unknown', events: [
    { name: 'arrival', step: 'setup', route: 'updater', from: '0.11.10', outcome: 'failed', reason: 'network', count: 2 },
    { name: 'arrival', step: 'handover', route: 'updater', from: '0.11.10', outcome: 'gave_up', attempts: 5, count: 1 },
    { name: 'arrival', step: 'serving', route: 'setup', from: 'none', outcome: 'ok', count: 1 },
  ] })));
  const own = event => Object.fromEntries(['step', 'route', 'from', 'outcome', 'reason', 'attempts', 'count']
    .filter(key => key in event.properties).map(key => [key, event.properties[key]]));
  assert.deepEqual([failed.event, handedOver.event, served.event], ['version_arrival', 'version_arrival', 'version_arrival']);
  assert.deepEqual(own(failed), { step: 'setup', route: 'updater', from: '0.11.10', outcome: 'failed', reason: 'network', count: 2 });
  assert.deepEqual(own(handedOver), { step: 'handover', route: 'updater', from: '0.11.10', outcome: 'gave_up', attempts: 5, count: 1 });
  assert.deepEqual(own(served), { step: 'serving', route: 'setup', from: 'none', outcome: 'ok', count: 1 });
  assert.deepEqual([served.properties.version, served.properties.process, served.properties.distinct_id], ['0.8.0', 'cli', INSTALL]);
  assert.ok(!('channel' in served.properties) && !('legacy_channel' in served.properties), 'schema 11 sends no channel, and none is made up');
  assert.equal(served.properties.app, 'unknown');
  assert.ok(served.uuid && served.timestamp, 'named, so a batch sent again counts once');
});

test("each of cad's own updates is PostHog's cad_updated: by version, from, outcome, reason, tries, installer, asked and plugin", async () => {
  const [failed, installed, interrupted] = await at(JSON.parse(JSON.stringify({ ...NAMED, schema: 11, process: 'cli', channel: undefined, app: 'unknown', events: [
    { name: 'update', from: '0.11.12', outcome: 'failed', reason: 'upgrade', tries: 2, installer: 'uv', asked: false, plugin: 'none', count: 1 },
    { name: 'update', from: '0.11.12', outcome: 'installed', tries: 1, installer: 'pipx', asked: true, plugin: 'ok', count: 1 },
    { name: 'update', from: '0.11.12', outcome: 'installed', tries: 1, installer: 'uv', asked: false, plugin: 'underway', count: 1 },
  ] })));
  const own = event => Object.fromEntries(['from', 'outcome', 'reason', 'tries', 'installer', 'asked', 'plugin', 'count']
    .filter(key => key in event.properties).map(key => [key, event.properties[key]]));
  assert.deepEqual([failed.event, installed.event, interrupted.event], ['cad_updated', 'cad_updated', 'cad_updated']);
  assert.deepEqual(own(failed), { from: '0.11.12', outcome: 'failed', reason: 'upgrade', tries: 2, installer: 'uv', asked: false,
    plugin: 'none', count: 1 });
  assert.deepEqual(own(installed), { from: '0.11.12', outcome: 'installed', tries: 1, installer: 'pipx', asked: true, plugin: 'ok',
    count: 1 });
  assert.deepEqual(own(interrupted), { from: '0.11.12', outcome: 'installed', tries: 1, installer: 'uv', asked: false,
    plugin: 'underway', count: 1 }, 'a new attempt began while the install command still ran');
  assert.deepEqual([installed.properties.version, installed.properties.process], ['0.8.0', 'cli']);
  assert.ok(installed.uuid && installed.timestamp, 'named, so a batch sent again counts once');
});

test("from schema 13 cad_updated says why an update did not install a newer cad, and an installed one says nothing of it", async () => {
  const [failed, blocked, installed] = await at(JSON.parse(JSON.stringify({ ...NAMED, schema: 13, process: 'cli', channel: undefined, app: 'unknown', events: [
    { name: 'update', from: '0.11.12', outcome: 'failed', reason: 'upgrade', tries: 2, installer: 'uv', asked: false, plugin: 'none', cause: 'disk_full', count: 1 },
    { name: 'update', from: '0.11.12', outcome: 'blocked', tries: 0, installer: 'pipx', asked: false, plugin: 'none', cause: 'no_installer', count: 1 },
    { name: 'update', from: '0.11.12', outcome: 'installed', tries: 1, installer: 'uv', asked: false, plugin: 'ok', count: 1 },
  ] })));
  assert.deepEqual([failed.event, blocked.event, installed.event], ['cad_updated', 'cad_updated', 'cad_updated']);
  assert.deepEqual([failed.properties.cause, blocked.properties.cause, blocked.properties.outcome, blocked.properties.tries],
    ['disk_full', 'no_installer', 'blocked', 0]);
  assert.ok(!('cause' in installed.properties), 'none is made up');
});

test("a run of the plugin's install is PostHog's plugin_installed, and each app where it failed plugin_app_failed, by that app", async () => {
  const [run, failed] = await at(JSON.parse(JSON.stringify({ ...NAMED, schema: 12, process: 'cli', channel: undefined, app: 'claude-code', events: [
    { name: 'install', by: 'script', outcome: 'ok', logo: 'played', colour: '24bit', seconds: 42, found: 2, failed: 1, count: 1 },
    { name: 'install_failure', app: 'codex', reason: 'timeout', seconds: 30, count: 1 },
  ] })));
  const context = { distinct_id: INSTALL, session: SESSION, $session_id: SESSION, $geoip_disable: true, process: 'cli', version: '0.8.0',
    app: 'claude-code', platform: 'linux', arch: 'x86_64' };
  // Not `install_failed`: that is the install command's own report (`/v1/install`).
  assert.deepEqual([run.event, failed.event], ['plugin_installed', 'plugin_app_failed']);
  assert.deepEqual(run.properties, { ...context, by: 'script', outcome: 'ok', logo: 'played', colour: '24bit', seconds: 42, found: 2,
    failed: 1, count: 1 });
  // The app where the install failed is `plugin_app`; `app` stays the app running cad, as on every event. No status.
  assert.deepEqual(failed.properties, { ...context, plugin_app: 'codex', reason: 'timeout', seconds: 30, count: 1 });
  assert.ok([run, failed].every(event => event.uuid && event.timestamp === '2026-10-09T11:59:00.000Z'),
    'named, so a batch sent again counts once');
});

test("each cad command that ran is PostHog's command_ran: its words, the names of its options, runs and failures to add up", async () => {
  const [plain, checked] = await at(JSON.parse(JSON.stringify({ ...NAMED, schema: 14, process: 'cli', channel: undefined, app: 'codex', events: [
    { name: 'command', command: 'export', flags: '', count: 4, failed: 1 },
    { name: 'command', command: 'kicad drc', flags: '--json,--verbose', count: 1, failed: 0 },
  ] })));
  const context = { distinct_id: INSTALL, session: SESSION, $session_id: SESSION, $geoip_disable: true, process: 'cli', version: '0.8.0',
    app: 'codex', platform: 'linux', arch: 'x86_64' };
  assert.deepEqual([plain.event, checked.event], ['command_ran', 'command_ran']);
  // A command line that gave no option has its flags empty, a value to group by as any other.
  assert.deepEqual(plain.properties, { ...context, command: 'export', flags: '', count: 4, failed: 1 });
  assert.deepEqual(checked.properties, { ...context, command: 'kicad drc', flags: '--json,--verbose', count: 1, failed: 0 });
  assert.ok([plain, checked].every(event => event.uuid && event.timestamp === '2026-10-09T11:59:00.000Z'),
    'named, so a batch sent again counts once');
});

// One report of a failed install (`install.mjs`), as the install command sends it.
const RUN = '3b1f0c52-7a2e-4d0b-9c1e-5f6a7b8c9d0e';
const REPORT = { schema: 1, run: RUN, at: NOW / 1000 - 60, stage: 'cad', outcome: 'failed', code: 2, platform: 'linux', arch: 'x86_64',
  by: 'person', uv: '0.9.7' };

test("a failed install is PostHog's install_failed: under its run's id, no person made of it, the country and no location lookup", async () => {
  const { asked, store } = posthog();
  await store.report(reportOf(REPORT), { country: 'DE' });
  const crash = { ...REPORT, stage: 'script', outcome: 'crashed', code: 1, type: 'KeyError', frames: [{ function: 'main', line: 2560 }, { function: '<module>' }] };
  await store.report(reportOf(crash));
  assert.deepEqual(asked.map(({ url, method, body }) => [url, method, body.api_key, body.batch.length]),
    Array(2).fill(['https://eu.i.posthog.com/batch/', 'POST', 'phc_project', 1]));
  const [failed, crashed] = asked.map(({ body }) => body.batch[0]);
  assert.deepEqual(failed, {
    event: 'install_failed', uuid: uuidV5(`${RUN}/install_failed cad`), timestamp: '2026-10-09T11:59:00.000Z',
    properties: { distinct_id: RUN, $process_person_profile: false, $geoip_disable: true, stage: 'cad', outcome: 'failed', code: 2,
      platform: 'linux', arch: 'x86_64', by: 'person', uv: '0.9.7', country: 'DE' },
  });
  // A crash's type and frames, as sent; where the host could not tell, no country. Never a session, nor an install id.
  assert.deepEqual(crashed.properties, { distinct_id: RUN, $process_person_profile: false, $geoip_disable: true, stage: 'script',
    outcome: 'crashed', code: 1, platform: 'linux', arch: 'x86_64', by: 'person', uv: '0.9.7', type: 'KeyError',
    frames: [{ function: 'main', line: 2560 }, { function: '<module>' }] });
  // Sent again, it is the same event again.
  await store.report(reportOf(REPORT), { country: 'DE' });
  assert.deepEqual(asked[2].body.batch[0], failed);
});

test("a failed install goes to the one project a batch's rows go to, under the same key", async () => {
  const asked = [];
  const fetch = async (url, init) => { asked.push(JSON.parse(init.body).api_key); return new Response('{}'); };
  const env = { POSTHOG_REGION: 'eu', POSTHOG_PROJECT_KEY: 'phc_project', POSTHOG_PERSONAL_KEY: 'phx_personal', POSTHOG_PROJECT_ID: '1234' };
  const store = posthogStore(settingsOf(env), { fetch });
  await store.report(reportOf(REPORT));
  await store.insert(rowsOf(BATCH));
  assert.deepEqual(asked, ['phc_project', 'phc_project']);
});

test('a batch sent again is the same PostHog events, uuid and time alike, so PostHog counts it once', async () => {
  const first = await at(NAMED);
  const again = await at(NAMED); // its answer was lost; sent again, however long after
  assert.deepEqual(again, first);
  assert.ok(first.every(event => event.timestamp === '2026-10-09T11:59:00.000Z'));
  assert.equal(new Set(first.map(event => event.uuid)).size, first.length, 'one uuid per event of a batch');
  // Another batch's events are their own, though they count the same.
  const other = await at({ ...NAMED, batch: 'f1e2d3c4-b5a6-4978-8a1b-2c3d4e5f6a7b' });
  assert.ok(other.every((event, index) => event.uuid !== first[index].uuid));
  // Its time is always the batch's own, whatever the receiver's clock says: a copy keeps its key.
  const old = await at({ ...NAMED, at: NOW / 1000 - 8 * 24 * 3600 });
  assert.ok(old.every(event => event.timestamp === '2026-10-01T12:00:00.000Z'));
});

test('a row id is a UUIDv5, as RFC 9562 makes one', () => {
  // Python's uuid.uuid5(uuid.NAMESPACE_DNS, 'python.org').
  assert.equal(uuidV5('python.org', '6ba7b810-9dad-11d1-80b4-00c04fd430c8'), '886313e1-3b8a-5372-9b90-0c9aee199e5d');
});

test("why a tool's calls failed is PostHog's tool_failed, by tool and reason, to break down and add up", async () => {
  const { asked, store } = posthog();
  // A tool and a reason releases before 0.12 send, read as ever.
  const failure = { name: 'tool_failure', tool: 'cad_screenshot', reason: 'timeout', count: 2 };
  await store.insert(rowsOf({ ...BATCH, schema: 4, events: [failure] }));
  const [event] = asked[0].body.batch;
  assert.equal(event.event, 'tool_failed');
  assert.deepEqual([event.properties.tool, event.properties.reason, event.properties.count, event.properties.process],
    ['cad_screenshot', 'timeout', 2, 'app']);
});

test("a crash is PostHog's $exception: its type and frames, only cadgen's in the app, and no message", async () => {
  const { asked, store } = posthog();
  const frames = [{ file: 'cadgen/mcp/server.py', function: 'Server._call', line: 421 }, { file: '<user>', function: '<user>', line: 0 },
    { file: 'json/decoder.py', function: 'JSONDecoder.decode', line: 345 }];
  await store.insert(rowsOf({ ...BATCH, events: [
    { name: 'exception', where: 'tool', tool: 'cad_show', type: 'KeyError', handled: true, frames, count: 2 },
    { name: 'exception', where: 'build', type: 'WorkerDied', handled: false, status: -11, frames: [], count: 1 },
    { name: 'exception', where: 'build', type: 'WorkerDied', handled: false, status: 0xC0000409, frames: [], count: 1 },
    { name: 'exception', where: 'page', type: 'TypeError', handled: false, count: 1,
      frames: [{ file: 'assets/index-Bx3k2.js', function: 'Kt', line: 1, column: 48213, chunk_id: '0de4d024-c159-4f6d-b15a-cc4ef7a6856d' }] },
  ] }), { country: 'DE' });
  const [tool, worker, fault, page] = asked[0].body.batch;
  assert.deepEqual([tool.event, worker.event, page.event], ['$exception', '$exception', '$exception']);
  assert.deepEqual([tool.properties.where, tool.properties.tool, tool.properties.count, tool.properties.process], ['tool', 'cad_show', 2, 'app']);
  assert.deepEqual(tool.properties.$exception_list, [{
    type: 'KeyError', value: '', mechanism: { type: 'generic', handled: true, synthetic: false },
    stacktrace: { type: 'raw', frames: [
      { platform: 'python', filename: 'cadgen/mcp/server.py', function: 'Server._call', lineno: 421, in_app: true },
      { platform: 'python', filename: '<user>', function: '<user>', in_app: false },
      { platform: 'python', filename: 'json/decoder.py', function: 'JSONDecoder.decode', lineno: 345, in_app: false },
    ] },
  }]);
  // A worker that died shows its exit status, and nothing else; a page's frames are JavaScript's.
  assert.deepEqual(worker.properties.$exception_list, [{ type: 'WorkerDied', value: 'exit status -11',
    mechanism: { type: 'generic', handled: false, synthetic: false } }]);
  // A Windows worker's fault, by its exception code as Windows writes it.
  assert.equal(fault.properties.$exception_list[0].value, 'exit status 0xC0000409');
  // A page's frame names its chunk, by which PostHog finds the source map the release uploaded.
  assert.deepEqual(page.properties.$exception_list[0].stacktrace.frames,
    [{ platform: 'web:javascript', filename: 'assets/index-Bx3k2.js', function: 'Kt', lineno: 1, colno: 48213,
      chunk_id: '0de4d024-c159-4f6d-b15a-cc4ef7a6856d', in_app: true }]);
});

test("a crash of no kernel process carries which failure it was as a property PostHog can group by", async () => {
  const { asked, store } = posthog();
  await store.insert(rowsOf({ ...BATCH, schema: 10, batch: '9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d', at: 1_800_000_000,
    events: [{ name: 'exception', where: 'tool', tool: 'cad_show', type: 'cad.engine.serve.KernelProcessesUnavailable',
      handled: true, frames: [{ file: 'cad/engine/places.py', function: 'kernel', line: 728 }], count: 1, cause: 'network' }] }));
  const [crash] = asked[0].body.batch;
  assert.deepEqual([crash.event, crash.properties.cause, crash.properties.tool], ['$exception', 'network', 'cad_show']);
  assert.equal(crash.properties.$exception_list[0].type, 'cad.engine.serve.KernelProcessesUnavailable');
});

test("a page's frame in a vendor chunk (react, radix, three, lucide) is not in the app: the page's own frame is blamed", async () => {
  const { asked, store } = posthog();
  // The frames as the viewer's build names its chunks and the page reports them (`vendor-<package>-<hash>.js`),
  // one spelled with the folder a build lists them under.
  const frames = [
    { file: 'index-BBBqlHHP.js', function: 'Kt', line: 1, column: 48213, chunk_id: '0de4d024-c159-4f6d-b15a-cc4ef7a6856d' },
    { file: 'vendor-ui-BEAz7hOp.js', function: 'Dn', line: 1, column: 1021, chunk_id: '5c1d8e2f-3a4b-4c6d-8e9f-0a1b2c3d4e5f' },
    { file: 'vendor-react-BmFJxwSH.js', function: 'Wc', line: 1, column: 9000, chunk_id: '6d2e9f30-4b5c-4d7e-9f0a-1b2c3d4e5f60' },
    { file: 'assets/vendor-three-kX55hSI2.js', function: 'Nr', line: 1, column: 77 },
    { file: 'XbfRenderer-9l7eq1L2.js', function: 'draw', line: 1, column: 12 }, // the page's own, whatever its name
    { file: '<user>', function: '<user>' },
  ];
  await store.insert(rowsOf({ ...BATCH, events: [{ name: 'exception', where: 'page', type: 'TypeError', handled: false, count: 1, frames }] }));
  const [{ stacktrace }] = asked[0].body.batch[0].properties.$exception_list;
  assert.deepEqual(stacktrace.frames.map(frame => [frame.filename, frame.in_app]), [
    ['index-BBBqlHHP.js', true], ['vendor-ui-BEAz7hOp.js', false], ['vendor-react-BmFJxwSH.js', false],
    ['assets/vendor-three-kX55hSI2.js', false], ['XbfRenderer-9l7eq1L2.js', true], ['<user>', false],
  ]);
  // A vendor frame keeps its chunk id: PostHog still shows its source, it just is not ours.
  assert.equal(stacktrace.frames[1].chunk_id, '5c1d8e2f-3a4b-4c6d-8e9f-0a1b2c3d4e5f');
});

test('where the host could not tell, an event names no country; what a schema left out, it leaves out', async () => {
  const { asked, store } = posthog();
  // As cadgen 0.7.7 to 0.7.11 send it, over JSON (which leaves out what is undefined): no process, which was
  // always an app's then, and a file by its code, which goes no further.
  const schema1 = JSON.parse(JSON.stringify({ ...BATCH, schema: 1, version: '0.7.11', process: undefined, source: 'store',
    channel: undefined, arch: undefined, client: undefined, presentation: undefined,
    events: [BATCH.events[1], { name: 'file', file: '3f9a1c0be47d2a55', kind: 'step' }] }));
  await store.insert(rowsOf(schema1), { country: null });
  const context = { distinct_id: INSTALL, session: SESSION, $session_id: SESSION, $geoip_disable: true, process: 'app', version: '0.7.11', channel: 'unknown',
    app: 'unknown', legacy_channel: 'unknown', source: 'store', platform: 'darwin' };
  assert.deepEqual(asked[0].body.batch, [
    { event: 'view_used', properties: { ...context, calls: 7 } },
    { event: 'files_shown', properties: { ...context, kind: 'step', count: 1 } },
  ]);
});

test('an opt-out deletes the person and every event sent under the id, with the personal key', async () => {
  const { asked, store } = posthog();
  await store.forget(INSTALL);
  assert.deepEqual(asked, [{
    url: 'https://eu.posthog.com/api/projects/1234/persons/bulk_delete/', method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer phx_personal' },
    body: { distinct_ids: [INSTALL], delete_events: true },
  }]);
});

test("PostHog refusing or failing is the receiver's failure, named by its status alone", async () => {
  for (const status of [400, 401, 500, 503]) {
    const { store } = posthog(status);
    await assert.rejects(store.insert(rowsOf(BATCH), { country: 'DE' }), { code: `posthog_${status}` });
    await assert.rejects(store.report(reportOf(REPORT), { country: 'DE' }), { code: `posthog_${status}` });
    await assert.rejects(store.forget(INSTALL), { code: `posthog_${status}` });
    await assert.rejects(store.ready(), { code: `posthog_${status}` });
  }
});

test('health asks for the project with the personal key, and finds the capture key its own', async () => {
  const { asked, store } = posthog();
  await store.ready();
  assert.deepEqual(asked.map(({ url, method, headers }) => [url, method, headers]),
    [['https://eu.posthog.com/api/projects/1234/', 'GET', { authorization: 'Bearer phx_personal' }]]);
  const project = token => posthogStore(SETTINGS_EU, { fetch: async () => new Response(JSON.stringify({ api_token: token })) });
  await project('phc_project').ready();
  await assert.rejects(project('phc_another').ready(), { code: 'posthog_project_key' });
});

test("health's answer is kept a minute per instance: a burst asks PostHog once, failure or not, then asks again", async () => {
  let at = 0;
  let calls = 0;
  let status = 200;
  const fetch = async () => { calls += 1; return new Response('{}', { status }); };
  const store = posthogStore(SETTINGS_EU, { fetch, now: () => at });
  await Promise.all(Array.from({ length: 20 }, () => store.ready()));
  assert.equal(READY_TTL_MS, 60_000);
  assert.equal(calls, 1);
  at += READY_TTL_MS - 1;
  await store.ready();
  assert.equal(calls, 1);
  at += 1;
  status = 401;
  await assert.rejects(store.ready(), { code: 'posthog_401' });
  await assert.rejects(store.ready(), { code: 'posthog_401' }); // a failure is kept too
  assert.equal(calls, 2);
  at += READY_TTL_MS;
  status = 200;
  await store.ready();
  assert.equal(calls, 3);
});

test('the host names its settings, and health names any missing or not what PostHog takes', () => {
  const env = { POSTHOG_REGION: 'us', POSTHOG_PROJECT_KEY: 'phc_project', POSTHOG_PERSONAL_KEY: 'phx_personal', POSTHOG_PROJECT_ID: '42' };
  assert.deepEqual(missingSettings(env), []);
  assert.deepEqual(settingsOf(env), { region: 'us', projectKey: 'phc_project', personalKey: 'phx_personal', projectId: '42' });
  assert.deepEqual(missingSettings({}), SETTINGS);
  assert.deepEqual(missingSettings({ ...env, POSTHOG_REGION: 'asia', POSTHOG_PROJECT_ID: 'my-project' }), ['POSTHOG_REGION', 'POSTHOG_PROJECT_ID']);
});

test("0.10's frames are ours by package, and 0.8's by the one package it was", () => {
  const row = { where: 'tool', type: 'KeyError', handled: true, frames: [
    { file: 'cad/engine/model.py', function: 'model', line: 1 }, { file: 'cad_server/mcp/server.py', function: 'Server._call', line: 2 },
    { file: 'cadgen/mcp/server.py', function: 'Server._call', line: 3 }, { file: 'cadquery/occ_impl/shapes.py', function: 'f', line: 4 },
    { file: 'build123d/topology.py', function: 'g', line: 5 }, { file: '<user>', function: '<user>', line: 0 }] };
  const [{ stacktrace }] = exceptionOf(row);
  assert.deepEqual(stacktrace.frames.map(frame => frame.in_app), [true, true, true, false, false, false]);
});
