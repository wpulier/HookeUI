import { afterEach, expect, test, vi } from 'vitest';
import { chooseWorkspaceFiles } from './file-picker';
import { syntheticDOM } from './workspace-windows.test-support';

afterEach(() => vi.unstubAllGlobals());

function panel() {
  const { document, host } = syntheticDOM();
  const click = vi.fn(() => expect(input.parentElement).toBe(host));
  const input = Object.assign(document.createElement('input'), {
    click, files: [] as File[], type: '', multiple: false, accept: '',
  });
  document.createElement = () => input;
  vi.stubGlobal('document', document);
  return { host, input };
}

test('the file input stays mounted while the native panel is open and delivers one selection', async () => {
  const { host, input } = panel();
  const selected = vi.fn();
  chooseWorkspaceFiles(selected, 'image/*');
  expect(input.click).toHaveBeenCalledOnce();
  expect(input).toMatchObject({ type: 'file', hidden: true, multiple: true, accept: 'image/*' });
  await Promise.resolve();
  expect(input.parentElement).toBe(host);
  const first = new File(['a'], 'sample.png'), second = new File(['b'], 'another.png');
  input.files.push(first, second);
  input.dispatchEvent(new Event('change'));
  input.files.length = 0;
  expect(input.parentElement).toBeNull();
  expect(selected).toHaveBeenCalledExactlyOnceWith([first, second]);
});

test('cancelling the unrestricted Project picker releases it and ignores late events', () => {
  const { input } = panel();
  const selected = vi.fn();
  chooseWorkspaceFiles(selected);
  expect(input.accept).toBe('');
  input.dispatchEvent(new Event('cancel'));
  expect(input.parentElement).toBeNull();
  input.files.push(new File([], 'stale.tiff'));
  input.dispatchEvent(new Event('change'));
  expect(selected).not.toHaveBeenCalled();
});

test('a refused native panel does not leave a hidden control behind', () => {
  const { input } = panel();
  input.click.mockImplementation(() => { throw new Error('No user gesture'); });
  expect(() => chooseWorkspaceFiles(vi.fn())).toThrow('No user gesture');
  expect(input.parentElement).toBeNull();
});
