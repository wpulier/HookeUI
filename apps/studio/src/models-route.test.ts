import { afterEach, expect, test, vi } from 'vitest';
import type { CapabilitiesWire } from './protocol';
import { ModelsRoute } from './models-route';

afterEach(() => vi.unstubAllGlobals());
function route() {
  const page = {show: vi.fn(), addModel: vi.fn(), update: vi.fn(), openedFrom: vi.fn(), hide: vi.fn(), sessionChanged: vi.fn()};
  const load = vi.fn(async () => page);
  const root = {textContent: '', replaceChildren: vi.fn()};
  return {page, load, root, route: new ModelsRoute(root as unknown as HTMLElement, load)};
}

test('readiness alone does not load Models and first entry consumes the latest selection exactly once', async () => {
  const {page, load, route: models} = route();
  models.update({} as CapabilitiesWire);
  models.sessionChanged();
  expect(load).not.toHaveBeenCalled();
  models.openedFrom('segment');
  models.show('first');
  const latest = {models: []} as unknown as CapabilitiesWire;
  models.update(latest);
  models.show('second');
  await Promise.resolve();
  expect(load).toHaveBeenCalledTimes(1);
  expect(page.update).toHaveBeenCalledExactlyOnceWith(latest);
  expect(page.openedFrom).toHaveBeenCalledExactlyOnceWith('segment');
  expect(page.show).toHaveBeenCalledExactlyOnceWith('second');
  models.sessionChanged();
  models.hide();
  models.show(null);
  expect(page.sessionChanged).toHaveBeenCalledOnce();
  expect(page.hide).toHaveBeenCalledOnce();
  expect(page.show).toHaveBeenLastCalledWith(null);
  expect(load).toHaveBeenCalledOnce();
});

test('a late load cannot reopen a closed panel or carry an obsolete task to the next opening', async () => {
  const {page, route: models} = route();
  models.openedFrom('segment');
  models.show('old');
  models.hide();
  await Promise.resolve();
  expect(page.show).not.toHaveBeenCalled();
  models.show('current');
  expect(page.show).toHaveBeenCalledExactlyOnceWith('current');
  expect(page.openedFrom).not.toHaveBeenCalled();
});

test('failed load offers retry with the same target', async () => {
  const {page, load, route: models} = route();
  const retry = {onclick: vi.fn()};
  vi.stubGlobal('document', {createElement: () => retry});
  load.mockRejectedValueOnce(new Error('unavailable'));
  models.show('settings');
  await vi.waitFor(() => expect(retry).toHaveProperty('textContent', 'Retry opening Models'));
  retry.onclick();
  await Promise.resolve();
  expect(load).toHaveBeenCalledTimes(2);
  expect(page.show).toHaveBeenCalledExactlyOnceWith('settings');
});

test('a first click in the Models header survives loading once, then repeated clicks work', async () => {
  const {page, route: models} = route();
  models.show(null);
  models.addModel();
  models.addModel();
  await Promise.resolve();
  expect(page.addModel).toHaveBeenCalledOnce();
  models.addModel();
  expect(page.addModel).toHaveBeenCalledTimes(2);
});

test.each(['close', 'navigate'])('discard a pending Add on %s', async action => {
  const {page, route: models} = route();
  models.show(null);
  models.addModel();
  if (action === 'close') models.hide();
  else models.show('another-model');
  await Promise.resolve();
  expect(page.addModel).not.toHaveBeenCalled();
});
