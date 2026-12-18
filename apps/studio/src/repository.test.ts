import {afterEach, expect, test, vi} from 'vitest';
import {repositorySection, reviewRequests} from './repository';
import {TestElement, syntheticDOM} from './workspace-windows.test-support';

afterEach(() => { vi.unstubAllGlobals(); });

function replies(...data: unknown[]) {
  const send = vi.fn(async (_path: string, _options: RequestInit) => ({ok:true, json:async () => data.shift()}));
  vi.stubGlobal('fetch', send);
  return send;
}

test('a browser and a page without the owner token cannot answer a review', async () => {
  const send = replies();
  vi.stubGlobal('window', {hookeStudioToken: 'test'});
  await reviewRequests();
  vi.stubGlobal('window', {webkit:{messageHandlers:{hookeReview:{postMessage:vi.fn()}}}});
  await reviewRequests();
  expect(send).not.toHaveBeenCalled();
});

test('concurrent notices show one native review and relay only its signed answer', async () => {
  const item = {id: '1'.repeat(32), text:'Check this exact request'};
  const signed = {id:item.id, answer:'decline', signature:'native-signature'};
  const postMessage = vi.fn(async () => signed);
  vi.stubGlobal('window', {hookeStudioToken:'test', webkit:{messageHandlers:{hookeReview:{postMessage}}}});
  const send = replies({reviews:[item]}, {ok:true}, {reviews:[]});
  await Promise.all([reviewRequests(), reviewRequests()]);
  expect(postMessage).toHaveBeenCalledExactlyOnceWith(item);
  expect(send).toHaveBeenCalledTimes(3);
  expect(send.mock.calls[1][1]).toMatchObject({
    headers:{'X-Hooke-Studio':'test', 'X-MicroscopeMind':'agent-connections'},
    method:'POST', body:JSON.stringify(signed),
  });
});

test('Project repository details belong to the selected session', async () => {
  vi.stubGlobal('document', syntheticDOM().document);
  vi.stubGlobal('window', {hookeStudioToken:'test'});
  const row = {recent:[{id:'op1', actor:'Codex',state:'succeeded',tool:'cell-eval2', says:'Six metrics',revision:'ab'.repeat(20),
    file:{id:'evidence',revision:1},filename:'comparison.md'}], name:'lab/plate',session:'p1',revision:'ab'.repeat(20),branch:'main',agents:['Claude Code','Codex']};
  replies({links:{a:row,b:{...row,session:'p2',name:'another/private'}}});
  const host = new TestElement('section');
  repositorySection(host as unknown as HTMLElement,'p1');
  await vi.waitFor(() => expect(host.textContent).toContain('lab/plate'));
  expect(host.textContent).toContain('Claude Code, Codex');
  expect(host.textContent).not.toContain('another/private');
  expect(host.textContent).toContain('Six metrics');
  expect(host.textContent).toContain('Download comparison.md');
  expect(host.textContent).toContain('Copy handoff prompt');
  expect(host.textContent).toContain('Disconnect repository');
});
