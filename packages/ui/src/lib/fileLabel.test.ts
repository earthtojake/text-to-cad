import { describe, expect, it } from 'vitest';
import { fileLabel, fileLabels } from './fileLabel.js';
import * as catalog from '../cad-viewer/catalog.js';

describe('fileLabel', () => {
  it('labels a model by its name alone, any case of its extension', () => {
    expect(fileLabel('bracket.xbf')).toBe('bracket');
    expect(fileLabel('Bracket.XBF')).toBe('Bracket');
    expect(fileLabel('gear box.v2.Xbf')).toBe('gear box.v2');
  });

  it('keeps every other kind of file whole, and a name that is only the extension', () => {
    expect(fileLabel('bracket.step')).toBe('bracket.step');
    expect(fileLabel('bracket.xbf.step')).toBe('bracket.xbf.step');
    expect(fileLabel('bracketxbf')).toBe('bracketxbf');
    expect(fileLabel('juno')).toBe('juno');
    expect(fileLabel('.xbf')).toBe('.xbf');
    expect(fileLabel('.XBF')).toBe('.XBF');
    expect(fileLabel('')).toBe('');
  });

  it('is the catalog\'s, for a host that names files', () => {
    expect(catalog.fileLabel).toBe(fileLabel);
    expect(catalog.fileLabels).toBe(fileLabels);
  });
});

describe('fileLabels', () => {
  it('labels a list as fileLabel does where no two labels meet', () => {
    const label = fileLabels(['bracket.xbf', 'bracket.step', 'plate.xbf']);
    expect(['bracket.xbf', 'bracket.step', 'plate.xbf'].map(label)).toEqual(['bracket', 'bracket.step', 'plate']);
  });

  it('keeps whole two different names that would read alike', () => {
    const label = fileLabels(['bracket', 'bracket.xbf', 'plate.xbf']);
    expect(['bracket', 'bracket.xbf', 'plate.xbf'].map(label)).toEqual(['bracket', 'bracket.xbf', 'plate']);
    const cased = fileLabels(['part.xbf', 'part.XBF']);
    expect(['part.xbf', 'part.XBF'].map(cased)).toEqual(['part.xbf', 'part.XBF']);
  });

  it('drops the extension of one name listed twice (two folders\' bracket.xbf)', () => {
    const label = fileLabels(['bracket.xbf', 'bracket.xbf']);
    expect(label('bracket.xbf')).toBe('bracket');
  });
});
