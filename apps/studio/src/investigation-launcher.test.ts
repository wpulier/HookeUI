import {afterEach, expect, test, vi} from 'vitest';
import {InvestigationLauncher, type LauncherActions} from './investigation-launcher';
import {LIGHT_MY_CELLS_URL, type ResearchStarter} from './research-starter';
import {syntheticDOM} from './workspace-windows.test-support';

const brief: ResearchStarter = {
  source: LIGHT_MY_CELLS_URL, title: 'Light My Cells 2', question: 'Predict fluorescence?',
  original: 'Published task.', context: 'Inspect a pair.', status: 'featured',
};
function setup(overrides: Partial<LauncherActions> = {}) {
  const dom = syntheticDOM();
  const make = dom.document.createElement;
  dom.document.createElement = tag => {
    const node = make(tag);
    return Object.assign(node, {
      open: false, focus: vi.fn(),
      showModal() { this.open = true; },
      close() { this.open = false; node.dispatchEvent(new Event('close')); },
    });
  };
  vi.stubGlobal('document', dom.document);
  const actions = {microscope:vi.fn().mockResolvedValue({status:"setup"}), start: vi.fn(), openProject: vi.fn(), openRecent: vi.fn(), dropFiles: vi.fn(),
    previewResearch: vi.fn(async () => brief), createResearch: vi.fn(), ...overrides};
  const launcher = new InvestigationLauncher(actions);
  document.body.append(launcher.root);
  return {actions, launcher};
}
afterEach(() => vi.unstubAllGlobals());

test('every start stays reachable, with only advanced options and upcoming items behind disclosures', () => {
  const {launcher, actions} = setup();
  const later = launcher.more.querySelector('details')!;
  expect(launcher.more.open).toBe(false);
  const ids = (node: Element) => Array.from(node.querySelectorAll('button'), b => b.dataset.starter).filter(Boolean);
  expect(ids(later)).toEqual(['onion-root','rosette','own-telescope','remote-microscope','remote-telescope']);
  const available = ids(launcher.root).filter(id => !ids(later).includes(id));
  expect(available).toEqual(['blank','open-project','files','library','feed','example','light-my-cells-2','own-microscope']);
  expect(actions.microscope).not.toHaveBeenCalled();
  expect(actions.start).not.toHaveBeenCalled();
});

test('each unavailable instrument or specimen has only a closable preview', async () => {
  const {actions, launcher} = setup();
  for (const id of ['onion-root', 'rosette', 'own-telescope', 'remote-microscope', 'remote-telescope']) {
    await launcher.activate(id);
    const dialog = launcher.root.querySelector('dialog')!;
    expect(dialog.textContent).toContain('Coming soon');
    expect(dialog.querySelectorAll('button')).toHaveLength(1);
    dialog.close();
  }
  expect(actions.start).not.toHaveBeenCalled();
  expect(actions.previewResearch).not.toHaveBeenCalled();
  expect(actions.createResearch).not.toHaveBeenCalled();
});

test('both challenge entrances review the same source; editing keeps the original, and a double submit creates once', async () => {
  let finish!: () => void;
  const createResearch = vi.fn(() => new Promise<void>(resolve => {finish = resolve;}));
  const {launcher, actions} = setup({createResearch});
  await launcher.activate('light-my-cells-2');
  expect(launcher.researchContext()).toMatchObject({title: brief.title, original: brief.original, status: 'featured'});
  launcher.root.querySelector('dialog')!.close();
  const linkForm = launcher.root.querySelector('form')!;
  linkForm.querySelector('input')!.value = LIGHT_MY_CELLS_URL;
  linkForm.dispatchEvent(new Event('submit', {cancelable: true}));
  await vi.waitFor(() => expect(launcher.researchContext()?.question).toBe(brief.question));
  expect(actions.previewResearch).toHaveBeenCalledTimes(2);
  expect(actions.previewResearch).toHaveBeenLastCalledWith(LIGHT_MY_CELLS_URL, expect.any(AbortSignal));
  const dialog = launcher.root.querySelector('dialog')!;
  expect(dialog.contains(launcher.assistantHost)).toBe(true);
  const form = dialog.querySelector('form')!;
  const context = form.querySelectorAll('textarea')[1];
  context.value = 'My follow-up.';
  form.dispatchEvent(new Event('submit', {cancelable: true}));
  form.dispatchEvent(new Event('submit', {cancelable: true}));
  expect(createResearch).toHaveBeenCalledExactlyOnceWith({...brief, context: 'My follow-up.'});
  finish();
  await vi.waitFor(() => expect(launcher.root.querySelector('dialog')).toBe(null));
  expect(launcher.root.contains(launcher.assistantHost)).toBe(true);
});

test('closing during a slow link preview cannot replace the next instrument preview', async () => {
  let finish!: (result: ResearchStarter) => void;
  const {launcher, actions} = setup({previewResearch: () => new Promise(resolve => {finish = resolve;})});
  const slow = launcher.activate('light-my-cells-2');
  launcher.root.querySelector('dialog')!.close();
  await launcher.activate('rosette');
  finish(brief); await slow;
  expect(launcher.root.querySelector('dialog')!.textContent).toContain('Rosette Nebula');
  expect(launcher.researchContext()).toBe(null);
  expect(actions.createResearch).not.toHaveBeenCalled();
});

test('an unreadable reference can retain the URL alone or a pasted working brief', async () => {
  const blocked: ResearchStarter = {title: 'Paper', source: 'https://sample.test/paper', original: '', context: '', question: '', status: 'unreadable'};
  for (const userText of ['', 'Look at the image pairs.']) {
    const {launcher, actions} = setup({previewResearch: async () => blocked});
    const form = launcher.root.querySelector('form')!;
    form.querySelector('input')!.value = blocked.source;
    form.dispatchEvent(new Event('submit', {cancelable: true}));
    await vi.waitFor(() => expect(launcher.root.textContent).toContain('link alone'));
    const review = launcher.root.querySelector('dialog')!.querySelector('form')!;
    expect(Object.keys(launcher.assistantChoices()).sort()).toEqual(['close-preview', 'create-research']);
    review.querySelectorAll('textarea')[1].value = userText;
    review.dispatchEvent(new Event('submit', {cancelable: true}));
    expect(actions.createResearch).toHaveBeenCalledExactlyOnceWith({...blocked, context: userText});
  }
});


test('the assistant sees a generic page’s excerpt when it has no summary or known question', async () => {
  const source = {source: 'https://example.org/study', title: 'Example study', question: '', context: '',
    original: 'Paired microscopy measurements are described in the source.', status: 'read' as const};
  const {launcher} = setup({previewResearch: async () => source});
  const link = launcher.root.querySelector('form')!;
  link.querySelector('input')!.value = source.source;
  link.dispatchEvent(new Event('submit', {cancelable: true}));
  await vi.waitFor(() => expect(launcher.researchContext()).toMatchObject({source: source.source, original: source.original, status: 'read'}));
  const dialog = launcher.root.querySelector('dialog')!;
  dialog.querySelectorAll('textarea')[1].value = 'Compare two wells.';
  expect(launcher.researchContext()).toMatchObject({original: source.original, context: 'Compare two wells.'});
  dialog.close();
  expect(launcher.researchContext()).toBe(null);
});

test('a local microscope reads its actual connection and requires an explicit Project start', async () => {
  const {launcher,actions} = setup({microscope:async()=>({status:'demo',name:'Micro-Manager',controls:['focus']})});
  await launcher.activate('own-microscope');
  const dialog=launcher.root.querySelector('dialog')!;
  expect(dialog.textContent).toContain('Simulated microscope');
  expect(actions.start).not.toHaveBeenCalled();
  Array.from(dialog.querySelectorAll('button')).find(b=>b.textContent==='Start Project')!.dispatchEvent(new Event('click'));
  expect(actions.start).toHaveBeenCalledWith('microscope');
});

test('uses the exact bundled CLI for the open channel without requiring a blank Project', async () => {
  const {repoPrompt} = await import('./investigation-launcher');
  expect(repoPrompt('beta')).toContain('"/Applications/HookeUI Beta.app/Contents/Helpers/hooke"');
  expect(repoPrompt('stable')).toContain('"/Applications/HookeUI.app/Contents/Helpers/hooke"');
  expect(repoPrompt('beta')).toContain('Run start here once');
  expect(repoPrompt('beta')).toContain('InstanSeg on the included CC0 image');
});

test('Talk is a direct choice only and an assisted research link reveals the field', async () => {
  const talk = vi.fn();
  const {launcher} = setup({talk});
  expect(launcher.assistantChoices()).not.toHaveProperty('talk');
  await launcher.activate('talk');
  expect(talk).not.toHaveBeenCalled();
  await launcher.activate('research-link');
  expect(launcher.more.open).toBe(true);
  Array.from(launcher.root.querySelectorAll('button')).find(b=>b.textContent==='Talk to Hooke')!.dispatchEvent(new Event('click'));
  expect(talk).toHaveBeenCalledOnce();
});

test('same-name recent Projects remain individually identifiable and open by id', async () => {
  const {launcher,actions} = setup();
  launcher.setRecent(['first', 'second'].map(id => ({id,name:'Untitled project',lastUsed:'Today'})));
  const choices = launcher.assistantChoices();
  expect(choices['recent:first']).not.toEqual(choices['recent:second']);
  await launcher.activate('recent:second');
  expect(actions.openRecent).toHaveBeenCalledWith('second');
});
