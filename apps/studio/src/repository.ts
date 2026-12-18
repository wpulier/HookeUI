type Review = {id: string; text: string};
type Host = Window & {hookeStudioToken?: string; webkit?: {messageHandlers?: {hookeReview?: {
  postMessage(request: Review): Promise<unknown>;
}}}};
type Result = {id: string; actor: string; state: string; tool: string; says: string; revision: string;
  file?: {id: string; revision: number}; filename?: string};
type Link = {recent?: Result[]; session: string; name: string; revision: string; branch: string; agents: string[]};
const endpoint = '/api/agent-repositories';
let answering = false;
function owner() {
  if (typeof window === 'undefined') return;
  const host = window as Host;
  if (!host.hookeStudioToken) return;
  const headers = {'X-Hooke-Studio': host.hookeStudioToken, 'X-MicroscopeMind': 'agent-connections', 'Content-Type':'application/json'};
  return {host, request: async (value?: unknown, session?: string) => {
    const response = await fetch(endpoint + (session ? "?session=" + encodeURIComponent(session) : ""), {headers, cache: 'no-store',
      ...(value ? {method: 'POST', body: JSON.stringify(value)} : {})});
    if (!response.ok) throw new Error('Hooke could not read or update this request. Refresh and try again.');
    return response.json() as Promise<{reviews: Review[]; links: Record<string,Link>}>;
  }};
}

export async function reviewRequests(): Promise<void> {
  const client = owner();
  const bridge = client?.host.webkit?.messageHandlers?.hookeReview;
  if (!client || !bridge || answering) return;
  answering = true;
  try {
    for (;;) {
      const [request] = (await client.request()).reviews;
      if (!request) return;
      await client.request(await bridge.postMessage(request));
    }
  } catch (error) { console.warn('Hooke could not confirm the pending request', error); }
  finally { answering = false; }
}

export function repositorySection(root: HTMLElement, session: string): void {
  const client = owner();
  if (!client) return;
  const panel = document.createElement('details');
  panel.className = 'pf-repository';
  const title = document.createElement('summary');
  title.textContent = 'Connect agents and repository';
  const body = document.createElement('p');
  const action = document.createElement('button');
  action.type = 'button'; action.className = 'quiet';
  const recent = document.createElement('div');
  const resume = document.createElement('button');
  resume.type = 'button'; resume.className = 'quiet'; resume.hidden = true;
  panel.append(title, body, recent, resume, action); root.append(panel);
  let current = 0;
  async function refresh() {
    if (!client) return;
    const ticket = ++current;
    action.disabled = true;
    resume.hidden = true;
    recent.replaceChildren();
    try {
      const response = await client.request(undefined, session);
      if (ticket !== current) return;
      const entry = Object.entries(response.links).find(([, row]) => row.session === session);
      if (entry) {
        const [id, row] = entry;
        title.textContent = 'Connected repository · ' + row.name;
        body.textContent = 'Last seen on ' + row.branch + ' · ' + row.revision.slice(0,10) + ' · Agents with access — ' +
          (row.agents.join(', ') || 'none') + '. Manage access separately in Settings → Connected agents.';
        for (const run of row.recent ?? []) {
          const item = document.createElement('p');
          const label = document.createElement('strong');
          label.textContent = run.tool + ' · ' + run.state;
          const result = document.createElement('span');
          result.textContent = run.actor + ' · ' + run.revision.slice(0, 10) + ' · ' + run.says;
          item.append(label, result);
          if (run.file && run.filename) {
            const link = document.createElement('a');
            link.download = run.filename;
            link.href = '/api/scientific-files/' + encodeURIComponent(run.file.id) + '?' +
              new URLSearchParams({session, revision: String(run.file.revision)});
            link.textContent = 'Download ' + run.filename;
            item.append(link);
          }
          recent.append(item);
        }
        resume.hidden = false;
        resume.textContent = 'Copy handoff prompt';
        resume.onclick = async () => {
          const prompt = 'In this checkout, use your own Claude Code or Codex connection to the bundled Hooke CLI. ' +
            'Run hooke init --project ' + session + ' then hooke history with your agent selector. ' +
            'Summarize the evidence, warnings and what changed since the last run. Ask before rerunning anything.';
          try { await navigator.clipboard.writeText(prompt); resume.textContent = 'Copied'; }
          catch { body.textContent = prompt; }
        };
        action.textContent = 'Disconnect repository';
        action.onclick = async () => {
          if (!window.confirm('Remove the repository shortcut? Project data and agent permissions will stay in place.')) return;
          try { await client.request({id, session, answer:'unlink'}); await refresh(); }
          catch { body.textContent = 'Could not disconnect. Reopen this panel to try again.'; }
        };
      } else {
        title.textContent = 'Connect agents and repository';
        body.textContent = 'Paste this prompt into Claude Code or Codex in your checkout to run scientific tools and compare results.';
        action.textContent = 'Copy setup prompt';
        action.onclick = async () => {
          const prompt = 'Connect this checkout to the existing Hooke Project ' + session +
            '. Use the bundled hooke init --project ' + session + ' with your agent selector. If I named a task, go straight to it. Otherwise show me what I can run locally with hooke doctor. Ask before installing anything.';
          try { await navigator.clipboard.writeText(prompt); action.textContent = 'Copied'; }
          catch { body.textContent = prompt; }
        };
      }
      action.disabled = false;
    } catch { if (ticket !== current) return; body.textContent = 'Could not read repository links. Reopen to retry.'; }
  }
  panel.ontoggle = () => { if (panel.open) void refresh(); };
  void refresh();
}
