import { renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import { parsePromptReference } from '@cad/core/prompt';
import { useXbfSelectionChips, xbfCopyText, xbfNodeRefs } from '../../../dist/renderers/xbf/xbfChips.js';
import { presentXbfTree, xbfCoveringIds, xbfReferenceSelections } from '../../../dist/renderers/xbf/xbfTree.js';

// What an engine document's selection copies: the engine's canonical refs, one line each, the file's
// path first -- what `cad model inspect ID REF`, `cad xbf inspect FILE REF` and `select(DOC, REF)` read (cad.engine.refs) -- and
// what a paste of one names. A STEP is an engine document too, and copies the same.

const part = (name: string, prototype: number, instance: number) => ({ name, prototype, instance });
// A palm, a hand of three fingers of one part, a screw whose label holds a slash, and a part whose
// label reads as a face's number.
const structure = {
  name: 'kit', version: '1-1', units: 'mm',
  prototypes: [
    { index: 0, key: 'k-palm', name: 'palm', faceNames: { 3: 'f:palm.body.3;M:palm.relief' }, edgeNames: {} },
    { index: 1, key: 'k-finger', name: 'finger', faceNames: { 1: 'f:finger.body.1' }, edgeNames: {} },
    { index: 2, key: 'k-screw', name: 'screw', faceNames: {}, edgeNames: { 2: 'e:screw.body.2' } },
  ] as any[],
  instances: ['kit/palm', 'kit/hand/finger', 'kit/hand/finger', 'kit/hand/finger', 'kit/M3/M4 screw', 'kit/face 3']
    .map((path, index) => ({ prototype: [0, 1, 1, 1, 2, 2][index], path, matrix: [], color: null })),
  tree: { name: 'kit', children: [
    part('palm', 0, 0),
    { name: 'hand', children: [part('finger', 1, 1), part('finger', 1, 2), part('finger', 1, 3)] },
    part('M3/M4 screw', 2, 4),
    part('face 3', 2, 5),
  ] },
};
const scene = {
  structure,
  describePart: (id: string) => ({ name: id }),
  describeElement: (id: string) => {
    const [, instance, kind, ordinal] = /^i(\d+)\/(face|edge)\/(\d+)$/.exec(id) || [];
    if (!instance) return null;
    const prototype = structure.prototypes[structure.instances[Number(instance)].prototype];
    return { id, kind, ordinal: Number(ordinal), instance: Number(instance), key: prototype.key,
      name: prototype[`${kind}Names`][ordinal] || '', path: structure.instances[Number(instance)].path };
  },
  measureParts: () => null,
};
const tree = presentXbfTree(structure);
const at = (path: string) => ({ kind: 'workspace-file', path });
const copied = (resource: object, ids: string[]) => xbfCopyText({ scene, tree, resource, ids }).split('\n');

it("an .xbf's selection copies the engine's canonical refs: a label, an occurrence path, an element by name or number", () => {
  const resource = at('/work/XBF/kit.xbf');
  expect(copied(resource, ['i0', 'n0.1', 'i2', 'i0/face/3', 'i2/face/1', 'i2/face/7', 'i4/edge/2', 'i5/face/3'])).toEqual([
    '/work/XBF/kit.xbf#palm',
    '/work/XBF/kit.xbf#hand',
    '/work/XBF/kit.xbf#kit/hand/finger.2',
    '/work/XBF/kit.xbf#palm/f:palm.body.3;M:palm.relief',
    '/work/XBF/kit.xbf#kit/hand/finger.2/f:finger.body.1',
    '/work/XBF/kit.xbf#kit/hand/finger.2/face 7',
    '/work/XBF/kit.xbf#"M3/M4 screw"/e:screw.body.2',
    '/work/XBF/kit.xbf#"face 3"/face 3',
  ]);
  // A pasted line is the reference it was copied from, and names the chip that copied it.
  const { result } = renderHook(() => useXbfSelectionChips({ scene, tree, resource, selectedIds: ['i2/face/1', 'i2/face/7'],
    facts: new Map(), onRemove: () => {}, onHover: () => {} }));
  const { chips, references } = result.current;
  expect(references.map((reference: any) => parsePromptReference(`${resource.path}#${reference.target.selectors[0]}`))).toEqual(references);
  expect(chips.map((chip: any) => chip.selectors)).toEqual([['kit/hand/finger.2/f:finger.body.1', 'kit/hand/finger.2/face 7']]);
});

it('a model the engine holds by its id is referenced by that id, in the engine grammar, and its chips copy', () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const resource = { kind: 'cad-model', path: id };
  expect(copied(resource, ['i0', 'i2/face/7'])).toEqual([`${id}#palm`, `${id}#kit/hand/finger.2/face 7`]);
  const { result } = renderHook(() => useXbfSelectionChips({ scene, tree, resource, selectedIds: ['i2/face/7'],
    facts: new Map(), onRemove: () => {}, onHover: () => {} }));
  expect(result.current.references).toEqual([{ resource, target: { kind: 'cad-selector', selectors: ['kit/hand/finger.2/face 7'] } }]);
});

it('a view hides and isolates by the refs Copy Prompt copies, a hidden assembly by its own', () => {
  const resource = at('/work/XBF/kit.xbf');
  const refs = (ids: string[]) => xbfNodeRefs({ scene, tree, resource, ids });
  expect(refs(xbfCoveringIds(tree, ['i3', 'i5', 'i1', 'i2']))).toEqual(['/work/XBF/kit.xbf#hand', '/work/XBF/kit.xbf#"face 3"']);
  expect(refs(xbfCoveringIds(tree, ['i2', 'i0']))).toEqual(copied(resource, ['i0', 'i2']));
  expect(refs(['n0.1', 'i4'])).toEqual(copied(resource, ['n0.1', 'i4']));
  expect(xbfCoveringIds(tree, [])).toEqual([]);
});

it("a STEP is named as an .xbf is: the engine's canonical refs, an unnamed face by its number", () => {
  const step = at('/work/STEP/kit.step');
  expect(copied(step, ['i0', 'n0.1', 'i2', 'i0/face/3', 'i0/face/2', 'i4/edge/2'])).toEqual([
    '/work/STEP/kit.step#palm',
    '/work/STEP/kit.step#hand',
    '/work/STEP/kit.step#kit/hand/finger.2',
    '/work/STEP/kit.step#palm/f:palm.body.3;M:palm.relief',
    '/work/STEP/kit.step#palm/face 2',
    '/work/STEP/kit.step#"M3/M4 screw"/e:screw.body.2',
  ]);
});

// A STEP of one part labelled with spaces, its document named as its part is (`cad <type> inspect`).
const LABEL = 'L bracket 80 x 60 x 6 mm';
const bracketStructure = {
  name: LABEL, version: '1-1', units: 'mm',
  prototypes: [{ index: 0, key: 'k-bracket', name: LABEL, faceNames: { 7: 'f:bracket_body.body_bcndnk~ba6e1714f88b' }, edgeNames: {} }] as any[],
  instances: [{ prototype: 0, path: `${LABEL}/${LABEL}`, matrix: [], color: null }],
  tree: { name: LABEL, children: [part(LABEL, 0, 0)] },
};
const bracketScene = {
  ...scene, structure: bracketStructure,
  describeElement: (id: string) => {
    const [, kind, ordinal] = /^i0\/(face|edge)\/(\d+)$/.exec(id) || [];
    return kind ? { id, kind, ordinal: Number(ordinal), instance: 0, key: 'k-bracket',
      name: (bracketStructure.prototypes[0] as any)[`${kind}Names`][ordinal] || '', path: `${LABEL}/${LABEL}` } : null;
  },
};

it('a one-part STEP labelled with spaces gives a reference for its part, a named face and an unnamed one', () => {
  const resource = at('/work/STEP/bracket.step');
  const bracketTree = presentXbfTree(bracketStructure);
  const { result } = renderHook(() => useXbfSelectionChips({ scene: bracketScene, tree: bracketTree, resource,
    selectedIds: ['i0/face/7'], facts: new Map(), onRemove: () => {}, onHover: () => {} }));
  // One reference, under the label as the engine writes it: whole, its spaces its own.
  expect(result.current.references).toEqual([{ resource, target: { kind: 'cad-selector', selectors: [`${LABEL}/f:bracket_body.body_bcndnk~ba6e1714f88b`] } }]);
  expect(xbfCopyText({ scene: bracketScene, tree: bracketTree, resource, ids: ['i0/face/7', 'i0/face/3', 'i0'] }).split('\n')).toEqual([
    `/work/STEP/bracket.step#${LABEL}/f:bracket_body.body_bcndnk~ba6e1714f88b`,
    `/work/STEP/bracket.step#${LABEL}/face 3`,
    `/work/STEP/bracket.step#${LABEL}/${LABEL}`,
  ]);
  // Each pasted back is the reference it was copied from.
  for (const line of xbfCopyText({ scene: bracketScene, tree: bracketTree, resource, ids: ['i0/face/7', 'i0/face/3'] }).split('\n')) {
    expect(parsePromptReference(line)?.target).toEqual({ kind: 'cad-selector', selectors: [line.slice(line.indexOf('#') + 1)] });
  }
});

it("a chip of a document of one part says its kind and number alone, the page naming the part; one of several parts says its part", () => {
  const resource = at('/work/STEP/bracket.step');
  const one = renderHook(() => useXbfSelectionChips({ scene: bracketScene, tree: presentXbfTree(bracketStructure), resource,
    selectedIds: ['i0/face/7'], facts: new Map(), onRemove: () => {}, onHover: () => {} })).result.current.chips[0] as any;
  expect([one.label, one.compact, one.text]).toEqual([`${LABEL} · face 7`, { kind: 'face', number: '7', words: 'face 7' }, undefined]);
  const several = renderHook(() => useXbfSelectionChips({ scene, tree, resource: at('/work/XBF/kit.xbf'),
    selectedIds: ['i2/face/1', 'i2/face/7'], facts: new Map(), onRemove: () => {}, onHover: () => {} })).result.current.chips[0] as any;
  expect(several.compact).toEqual({ name: 'finger', kind: 'face', count: 2 });
});


it('resolves canonical occurrence links, not ambiguous labels or topology guesses', () => {
  expect(tree.resolveOccurrence('palm')).toBe('i0');
  expect(tree.resolveOccurrence('hand')).toBe('n0.1');
  expect(tree.resolveOccurrence('kit/hand/finger.2')).toBe('i2');
  expect(tree.resolveOccurrence('hand/finger.2')).toBe('i2');
  expect(tree.resolveOccurrence('kit/palm')).toBe('i0');
  expect(tree.resolveOccurrence('"M3/M4 screw"')).toBe('i4');
  expect(tree.resolveOccurrence('finger')).toBeNull();
  expect(tree.resolveOccurrence('palm/face 3')).toBeNull();
  expect(tree.resolveOccurrence('missing')).toBeNull();
  expect(tree.resolveOccurrence('')).toBeNull();
});


it('selects the exact references copied by Quick Edit, including named and ordinal topology', () => {
  const resource = at('/work/XBF/kit.xbf');
  for (const id of ['i0', 'i2', 'i2/face/1', 'i2/face/7', 'i4/edge/2']) {
    const ref = copied(resource, [id])[0].split('#')[1];
    expect(xbfReferenceSelections(tree, scene, ref)).toEqual([id]);
  }
  expect(xbfReferenceSelections(tree, scene, 'finger/face 1')).toBeNull();
  expect(xbfReferenceSelections(tree, scene, 'palm/f:removed.body.1')).toBeNull();
  expect(xbfReferenceSelections(presentXbfTree(bracketStructure), bracketScene, `${LABEL}/f:bracket_body.body_bcndnk~ba6e1714f88b`)).toEqual(['i0/face/7']);
});


it('resolves a comma list atomically, including inherited owners', () => {
  expect(xbfReferenceSelections(tree, scene, 'palm,hand/finger.2')).toEqual(['i0', 'i2']);
  expect(xbfReferenceSelections(tree, scene, 'hand/finger.2/face 1,face 7')).toEqual(['i2/face/1', 'i2/face/7']);
  expect(xbfReferenceSelections(tree, scene, 'palm,finger')).toBeNull();
});
