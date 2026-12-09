import { cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { fieldReader, useFieldScene } from '../../../dist/renderers/field/useFieldScene.js';
// What gsl writes of a ball whose radius is a slider, as the engine's field route answers it.
import BALL from './__fixtures__/ball.gsl.field.json';

// A GSL model's reader under the document hook, over a stand-in engine of one model: its field read from the engine's
// field route, each texture by its name, the payload told before the scene is built, and a version of the model that
// compiles to the field on screen drawn as it is.

const signal = new AbortController().signal;

function model({ field = undefined as unknown, version = 'v1' } = {}) {
  const asked: string[] = [];
  const document = { id: 'ball', kind: 'gsl', name: 'ball.gsl', version, files: [{ name: 'ball.gsl', size: 40, version }],
    read: async () => new Uint8Array(),
    ...(field === undefined ? {
      field: {
        async payload({ etag = '' } = {}) { asked.push(`field ${etag}`); return etag === BALL.key ? { unchanged: true } : BALL; },
        async texture(name: string) { asked.push(`texture ${name}`); return new ArrayBuffer(2); },
      },
    } : field ? { field } : {}) };
  return { document, asked };
}

afterEach(() => { cleanup(); });

it('a field is read from its engine, then built into the scene that marches it; the payload is told before the scene is built', async () => {
  const { document, asked } = model();
  const told: unknown[] = [];
  const value = await fieldReader({ onPayload: payload => told.push(payload) })(document as never, { previous: [], previousDocuments: [], signal, onProgress() {} });
  expect(told).toEqual([BALL]);
  expect(value.payload).toBe(BALL);
  expect(value.scene.parameters.map((slider: { name: string }) => slider.name)).toEqual(BALL.sliders.map((slider: { name: string }) => slider.name));
  expect(asked).toEqual(['field ', ...(BALL.textures || []).map((texture: { name: string }) => `texture ${texture.name}`)]);
  // Read again with the field on screen: asked by its key, and the engine's word that it is unchanged draws it as it is.
  const again = await fieldReader()(document as never, { previous: [value], previousDocuments: [document as never], signal, onProgress() {} });
  expect(again).toBe(value);
  expect(asked.at(-1)).toBe(`field ${BALL.key}`);
  value.scene.dispose();
});

it('a host whose documents carry no field (a hosted service\'s) says so, and nothing is drawn', async () => {
  const { document } = model({ field: null });
  await expect(fieldReader()(document as never, { previous: [], previousDocuments: [], signal, onProgress() {} }))
    .rejects.toThrow(/ball\.gsl is drawn from the field its engine compiles of it, and this host compiles none/);
});

it('the hook draws the model\'s field, its sliders read with it; a device that cannot draw it reads nothing', async () => {
  const { document, asked } = model();
  const documents = { open: async () => document };
  const { result } = renderHook(() => useFieldScene({ documents: documents as never, file: '/models/ball.gsl' }));
  await waitFor(() => expect(result.current.scene).not.toBeNull());
  expect(result.current.payload).toBe(BALL);
  const off = renderHook(() => useFieldScene({ documents: documents as never, file: '/models/ball.gsl', enabled: false }));
  expect([off.result.current.scene, off.result.current.payload]).toEqual([null, null]);
  expect(asked.filter(each => each.startsWith('field'))).toHaveLength(1);
});
