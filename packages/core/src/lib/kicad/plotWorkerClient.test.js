// The KiCad reader off the page's thread: each plot a request to a Worker of the reader, refused with the reader's own
// PlotError, stopped at its deadline (the Worker ended), and given up on with its signal (the Worker ended too). The
// Workers here are stand-ins of the page's (`createWorker`): one that runs the reader in place, one that never answers.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createKicadPlotter, kicadPlotDeadline, KICAD_PLOT_DEADLINE_MS, KICAD_PLOT_MS_PER_MB, KICAD_PLOT_STOPPED } from './plotWorkerClient.js';
import { decodeKicadFile, plotKicadFiles } from './plotFiles.js';
import { PlotError } from './board.js';

const encode = text => new TextEncoder().encode(text);

/** A Worker as the page's answers: the reader run on each request (`answer: false`, one that never answers). */
class StandIn extends EventTarget {
  static made = [];
  constructor({ answer = true } = {}) { super(); this.answer = answer; this.ended = false; StandIn.made.push(this); }
  postMessage(message, transfer) {
    // The files' bytes are their document's, lent to the page: the Worker is sent a clone, never the buffers themselves.
    assert.equal(transfer, undefined, 'nothing is transferred to the Worker');
    if (!this.answer) return;
    queueMicrotask(() => {
      let data;
      try { data = { id: message.id, ok: true, payload: plotKicadFiles(message.request, decodeKicadFile) }; }
      catch (error) { data = { id: message.id, ok: false, error: { name: error.name, message: error.message } }; }
      this.dispatchEvent(Object.assign(new Event('message'), { data }));
    });
  }
  terminate() { this.ended = true; }
}

const BOARD = encode('(kicad_pcb (version 20240108) (generator "pcbnew") (layers (0 "F.Cu" signal) (31 "B.Cu" signal)))');
const request = (board = BOARD, name = 'tiny.kicad_pcb') => ({ kind: 'kicad_pcb', path: name, files: [[name, board]], sheet: null, index: true });

test('a plot is the reader\'s payload, from a Worker kept for the next request', async () => {
  StandIn.made = [];
  const plotter = createKicadPlotter({ createWorker: () => new StandIn() });
  assert.equal((await plotter.plot(request())).kind, 'board');
  assert.equal((await plotter.plot(request())).kind, 'board');
  assert.deepEqual(StandIn.made.map(worker => worker.ended), [false], 'one Worker, kept');
  plotter.dispose();
  assert.equal(StandIn.made[0].ended, true);
});

test('a board the reader refuses is refused with its PlotError, its words the reader\'s', async () => {
  const plotter = createKicadPlotter({ createWorker: () => new StandIn() });
  await assert.rejects(plotter.plot(request(encode('(kicad_pcb'), 'torn.kicad_pcb')),
    error => error instanceof PlotError && /^torn\.kicad_pcb is not a readable KiCad board/.test(error.message));
  await assert.rejects(plotter.plot(request(new Uint8Array([0x28, 0xff]), 'bytes.kicad_pcb')),
    { name: 'PlotError', message: 'bytes.kicad_pcb is not a readable KiCad board: it is not UTF-8 text' });
  plotter.dispose();
});

test('a reader that never answers is stopped at its deadline: its Worker ended, the next request another\'s', async () => {
  StandIn.made = [];
  let spins = true;
  const plotter = createKicadPlotter({ createWorker: () => new StandIn({ answer: !spins }), deadline: () => 30 });
  const started = Date.now();
  await assert.rejects(plotter.plot(request()), error => error.code === KICAD_PLOT_STOPPED && error.name === 'PlotError'
    && /did not finish within 0 s, so it was stopped/.test(error.message)
    // Its failure record, by which a page's alert says it: what it was doing, and for how long.
    && error.failure.kind === KICAD_PLOT_STOPPED && error.failure.operation === 'plotting' && error.failure.seconds === 0 && error.failure.detail === error.message);
  assert.ok(Date.now() - started >= 25);
  assert.equal(StandIn.made[0].ended, true);
  spins = false;
  assert.equal((await plotter.plot(request())).kind, 'board');
  assert.equal(StandIn.made.length, 2);
  plotter.dispose();
});

test('a request given up on ends its Worker', async () => {
  StandIn.made = [];
  const plotter = createKicadPlotter({ createWorker: () => new StandIn({ answer: false }) });
  const controller = new AbortController();
  const asked = plotter.plot(request(), { signal: controller.signal });
  controller.abort();
  await assert.rejects(asked, { name: 'AbortError' });
  assert.equal(StandIn.made[0].ended, true);
  plotter.dispose();
});

test('the deadline is a minute and two seconds a megabyte more', () => {
  assert.equal(kicadPlotDeadline(0), KICAD_PLOT_DEADLINE_MS);
  assert.equal(kicadPlotDeadline(83 * 2 ** 20), KICAD_PLOT_DEADLINE_MS + 83 * KICAD_PLOT_MS_PER_MB);
  assert.deepEqual([KICAD_PLOT_DEADLINE_MS, KICAD_PLOT_MS_PER_MB], [60_000, 2_000]);
});
