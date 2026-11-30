import { expect, it, vi } from 'vitest';
import { displaySections, shownAsGroup, viewGroups3d } from '../../../../dist/renderers/kit/shell/DisplaySettings.js';

// How the parts baked from a GSL concept are shown, as a group of Display's card (`DisplaySettings.jsx`), which the
// assembly's view hands the shell as `displayShownAs` (`XbfRenderer.jsx`).
const MODES = { value: 'solid', options: [{ value: 'solid' }, { value: 'shaded' }], onChange: () => {} };
const BASE = { mode: MODES, projection: { value: 'orthographic', onChange: () => {} }, grid: { value: false, onChange: () => {} },
  background: { value: 'light', onChange: () => {} } };

it('ends the picture\'s rows with Show as: Exact and Concept, where the model has parts baked from a concept', () => {
  const groups = viewGroups3d({ ...BASE, shownAs: { value: 'exact', onChange: () => {} } });
  expect(groups.map((group: any) => group.id)).toEqual(['projection', 'display', 'background', 'grid', 'shownAs']);
  const [camera, picture] = displaySections(groups);
  expect(camera.map((row: any) => row.id)).toEqual(['projection']);
  expect(picture.map((row: any) => row.id)).toEqual(['display', 'background', 'grid', 'shownAs']);
  const row = picture.at(-1);
  expect([row.kind, row.label, row.value, row.options.map((option: any) => [option.value, option.label])])
    .toEqual(['select', 'Show as', 'exact', [['exact', 'Exact'], ['concept', 'Concept']]]);
});

it('is not in the card of a model with no baked part', () => {
  expect(viewGroups3d(BASE).some((group: any) => group.id === 'shownAs')).toBe(false);
  expect(shownAsGroup(null)).toBeNull();
});

it('asks for the other way only, and puts neither forward while the baked parts differ', () => {
  const onChange = vi.fn();
  const group = shownAsGroup({ value: 'exact', onChange })!;
  group.onChange('exact');
  expect(onChange).not.toHaveBeenCalled();
  group.onChange('concept');
  expect(onChange.mock.calls).toEqual([['concept']]);
  // No reset: it is the model's, not the file's, so Reset leaves it alone.
  expect(group.reset).toBeUndefined();
  expect(shownAsGroup({ value: '', onChange })!.options.map((option: any) => option.value)).not.toContain('');
});
