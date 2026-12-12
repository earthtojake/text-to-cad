import { cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { fieldReader, useFieldScene } from '../../../dist/renderers/field/useFieldScene.js';
// What gsl writes of a ball whose radius is a slider, as its backend keeps it: the `field` piece.
import BALL from './__fixtures__/ball.gsl.field.json';

// A GSL model's reader under the document hook, over a stand-in store of one model's pieces: its field read as the
// `field` piece of the document's version, each texture as a `texture` piece by its name, the payload told before the
// scene is built, and a version of the model that compiles to the field on screen drawn as it is.

const signal = new AbortController().signal;
const bytes = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).buffer;

function model({ derived = undefined as unknown, version = 'v1', field = BALL as unknown } = {}) {
  const asked: string[] = [];
  const document = { id: 'ball', kind: 'gsl', name: 'ball.gsl', version, files: [{ name: 'ball.gsl', size: 40, version: 'f1' }],
    read: async () => new Uint8Array(),
    ...(derived === undefined ? {
      derived: {
        name: 'disk', makes: true,
        async read(_producer: string, kind: string, ids: string[]) {
          asked.push(...ids.map(id => `${kind} ${id}`));
          if (field instanceof Error) throw field;
          return ids.map(() => (kind === 'field' ? (field ? bytes(field) : undefined) : new ArrayBuffer(2)));
        },
      },
    } : derived ? { derived } : {}) };
  return { document, asked };
}

afterEach(() => { cleanup(); });

it('a field is read as its document\'s pieces, then built into the scene that marches it; the payload is told before the scene is built', async () => {
  const { document, asked } = model();
  const told: unknown[] = [];
  const value = await fieldReader({ onPayload: payload => told.push(payload) })(document as never, { previous: [], previousDocuments: [], signal, onProgress() {} });
  expect(told).toEqual([BALL]);
  expect(value.payload).toEqual(BALL);
  expect(value.scene.parameters.map((slider: { name: string }) => slider.name)).toEqual(BALL.sliders.map((slider: { name: string }) => slider.name));
  expect(asked).toEqual(['field v1', ...(BALL.textures || []).map((texture: { name: string }) => `texture v1/${texture.name}`)]);
  // Another version that compiles to the field on screen (its key): drawn as it is, no texture read, nothing rebuilt.
  const next = { ...document, version: 'v2' };
  const again = await fieldReader()(next as never, { previous: [value], previousDocuments: [document as never], signal, onProgress() {} });
  expect(again).toBe(value);
  expect(asked.at(-1)).toBe('field v2');
  value.scene.dispose();
});

it('a host whose documents carry no pieces (a hosted service\'s) says so, and nothing is drawn', async () => {
  const { document } = model({ derived: null });
  await expect(fieldReader()(document as never, { previous: [], previousDocuments: [], signal, onProgress() {} }))
    .rejects.toThrow(/ball\.gsl is drawn from the field its backend makes of it, and this host makes none/);
});

it('a model gsl refuses does not compile, in gsl\'s words; a gsl that cannot run here is no word on the model; a version gone is read again', async () => {
  const context = { previous: [], previousDocuments: [], signal, onProgress() {} };
  const refusal = (more: object) => Object.assign(new Error('3:9: undefined identifier: q'), { code: 'view-core-unreadable', status: 422, hint: 'fix the model as gsl says', ...more });
  await expect(fieldReader()(model({ field: refusal({}) }).document as never, context)).rejects.toMatchObject({
    code: 'view-core-unreadable', failure: { kind: 'compile', status: 422, detail: '3:9: undefined identifier: q fix the model as gsl says' } });
  const away = await fieldReader()(model({ field: refusal({ refused: 'gsl_unavailable', integration: 'omega' }) }).document as never, context).catch(error => error);
  expect([away.code, away.refused, away.integration, away.failure.kind]).toEqual([undefined, 'gsl_unavailable', 'omega', 'http']);
  await expect(fieldReader()(model({ field: null }).document as never, context)).rejects.toMatchObject({ code: 'cad-document-moved' });
});

it('the hook draws the model\'s field, its sliders read with it; a device that cannot draw it reads nothing', async () => {
  const { document, asked } = model();
  const documents = { open: async () => document };
  const { result } = renderHook(() => useFieldScene({ documents: documents as never, file: '/models/ball.gsl' }));
  await waitFor(() => expect(result.current.scene).not.toBeNull());
  expect(result.current.payload).toEqual(BALL);
  const off = renderHook(() => useFieldScene({ documents: documents as never, file: '/models/ball.gsl', enabled: false }));
  expect([off.result.current.scene, off.result.current.payload]).toEqual([null, null]);
  expect(asked.filter(each => each.startsWith('field'))).toHaveLength(1);
});
