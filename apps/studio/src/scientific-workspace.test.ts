import { afterEach, expect, test, vi } from 'vitest';
import { configureScientificDocuments, openStudyScientific } from './scientific-workspace';

const open = vi.hoisted(() => vi.fn(async () => true));
vi.mock('./scientific-document', () => ({ openStudyScientific: open }));
afterEach(() => { vi.unstubAllGlobals(); open.mockClear(); });

test('a delayed viewer only opens the original resource in the same Project generation and tab', async () => {
  const dataset = {activeWorkspaceView: 'first'};
  vi.stubGlobal('document', {body:{dataset}});
  let generation = 1, project = 'original';
  configureScientificDocuments({
    prepare: async () => {}, transport: () => { throw Error('unused'); },
    currentProject: () => project,
    openingGuard: () => { const owner = generation; return () => owner === generation; },
  });
  const view = {resource:{day:project, id:'result', version:7, picture:null}, title:'Cells', zoom:1, pan:[.5,.5] as [number, number]};
  const switched = openStudyScientific(view);
  dataset.activeWorkspaceView = 'next';
  await expect(switched).rejects.toThrow('original Project');
  const revisited = openStudyScientific(view);
  generation++;
  await expect(revisited).rejects.toThrow('original Project');
  project = 'different';
  await expect(openStudyScientific(view)).rejects.toThrow('original Project');
  expect(open).not.toHaveBeenCalled();
  project = 'original';
  await expect(openStudyScientific(view)).resolves.toBe(true);
  expect(open).toHaveBeenCalledExactlyOnceWith(view, undefined);
});
