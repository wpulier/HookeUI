import './agent-connections.css';
import { reviewRequests } from './repository';
import { mountProjectAccess } from './agent-project-access';
import { StudioSheet } from './sheet';

/** Outside agents' connections (ADR 0026; services/orchestrator/door/AGENTS.md): the sheet that asks the researcher to
 *  confirm an agent the `hooke` command is connecting, and Settings' list of connected agents with Disconnect. The
 *  server tells open studios about every change (`agent-connections`); the studio also reads the list when it mounts. */

export interface PendingAgent { repoScope?: string; id: string; label: string; kind: string; code: string; at: number; expiresAt: number; state: string }
export interface AgentConnection { id: string; label: string; kind: string; at: number; revokedAt: number | null }
export interface AgentConnectionsState { pending: PendingAgent[]; connections: AgentConnection[]; playbook?: string; channel?: string }
export interface AgentConnectionsMessage extends AgentConnectionsState { type: 'agent-connections' }

/** What the connection sheet needs of StudioSheet (sheet.ts); a test gives its own. */
export interface SheetLike { open(content: HTMLElement): void; close(notify?: boolean): void; onDismiss: () => void }

type NativeConnect = { postMessage(value: unknown): Promise<unknown> };
/** The Mac app asks in its own dialog and signs the answer (packaging/macos main.swift AgentConnect; ADR 0026); a
 *  browser has no such bridge, and only a developer's checkout (HOOKE_DEV_CONFIRM=1) accepts the web sheet's answer. */
function nativeConnect(): NativeConnect | undefined {
  const host = (typeof window === 'undefined' ? undefined : window) as unknown as
    { webkit?: { messageHandlers?: { hookeConnect?: NativeConnect } } } | undefined;
  return host?.webkit?.messageHandlers?.hookeConnect;
}

/** In the Mac app, bring Hooke forward so the researcher sees the confirm (packaging/macos main.swift AgentAttention).
 *  A browser has no such bridge, and nothing happens. */
function attention(): void {
  const host = (typeof window === 'undefined' ? undefined : window) as unknown as
    { webkit?: { messageHandlers?: { hookeAttention?: { postMessage(value: unknown): void } } } } | undefined;
  try { host?.webkit?.messageHandlers?.hookeAttention?.postMessage({ why: 'agent-connect' }); } catch { /* best effort */ }
}

const HEADERS = { 'Content-Type': 'application/json', 'X-MicroscopeMind': 'agent-connections' };

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object';
const str = (v: unknown) => typeof v === 'string';
const num = (v: unknown) => typeof v === 'number' && Number.isFinite(v);

/** The server's list, checked; anything else is unreadable (never an empty list). */
export function parseAgentConnections(value: unknown): AgentConnectionsState {
  if (!isObject(value) || !Array.isArray(value.pending) || !Array.isArray(value.connections)) throw new Error('Connected agents could not be read.');
  const pending = value.pending.map(p => {
    if (!isObject(p) || !str(p.id) || !str(p.label) || !str(p.kind) || !str(p.code) || !num(p.at) || !num(p.expiresAt) || !str(p.state)) throw new Error('Connected agents could not be read.');
    return { ...(str(p.repoScope) ? {repoScope:p.repoScope} : {}), id: p.id, label: p.label, kind: p.kind, code: p.code, at: p.at, expiresAt: p.expiresAt, state: p.state } as PendingAgent;
  });
  const connections = value.connections.map(c => {
    if (!isObject(c) || !str(c.id) || !str(c.label) || !str(c.kind) || !num(c.at) || !(c.revokedAt === null || num(c.revokedAt))) throw new Error('Connected agents could not be read.');
    return { id: c.id, label: c.label, kind: c.kind, at: c.at, revokedAt: c.revokedAt } as AgentConnection;
  });
  // The page an agent follows to connect to this app's channel (door api.playbook); only a hookeui.org page is shown.
  const playbook = str(value.playbook) && /^https:\/\/hookeui\.org\/[\w./-]+\.md$/.test(value.playbook as string)
    ? value.playbook as string : undefined;
  if (value.reviews === true) void reviewRequests();
  return { pending, connections, ...(playbook ? { playbook } : {}), ...(str(value.channel) ? { channel: value.channel as string } : {}) };
}

/** What the confirm sheet says: who asks, the code to match, and what connecting allows, including that what the agent
 *  reads may go to its provider. The name is the agent's own description of itself, never a checked identity. */
export function confirmWords(p: PendingAgent): { title: string; lead: string; access: string[] } {
  return {
    title: `Connect ${p.label} to Hooke?`,
    lead: `An agent on this Mac calling itself ${p.label} asked to connect. Check that it shows the code ${p.code}.`,
    access: [
      'Through Hooke’s agent connection it can see what Hooke can do, and work in your Projects on this Mac: open files, run tools and keep results. What it does is recorded as done by it.',
      'That connection gives it no way to read your keys, change your settings or delete anything.',
      `What it reads may be sent to the company that runs ${p.label}, as anything you share with it is.`,
      'An agent that runs commands on your Mac can already reach your files as any program you run can, so connect only agents you trust. You can disconnect it at any time in Settings → Connected agents.',
    ],
  };
}

// With the time: two connections of one agent on one day (a reconnect) are told apart.
const day = (seconds: number) => new Date(seconds * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });

/** One row of Settings' list. */
export function connectionWords(c: AgentConnection): string {
  return c.revokedAt === null ? `Connected ${day(c.at)}` : `Disconnected ${day(c.revokedAt)}`;
}

async function refusalWords(response: Response, fallback: string): Promise<string> {
  try {
    const value = await response.json();
    if (isObject(value) && str(value.says)) return value.next ? `${value.says} ${String(value.next).replace(/^./, c => c.toUpperCase())}.` : value.says;
  } catch { /* the body wasn't JSON: say the fallback */ }
  return fallback;
}

export class AgentConnections {
  private state: AgentConnectionsState = { pending: [], connections: [] };
  private sheetHost: SheetLike | null = null;
  private bodyHost: HTMLElement | null = null;
  private showing: string | null = null;
  private expiry: ReturnType<typeof setTimeout> | null = null;
  private readonly answered = new Set<string>();
  private section: HTMLElement | null = null;
  private entryStatus: HTMLElement | null = null;
  private readonly dots: HTMLElement[] = [];
  private popover: { root: HTMLElement; close: (refocus: boolean) => void } | null = null;
  private loaded = false;
  private readError = false;
  private copySequence = 0;

  private readonly request: typeof fetch;
  private readonly makeSheet: () => SheetLike;
  /** The Mac app's confirm bridge, when there is one (a test gives its own). */
  native: () => NativeConnect | undefined = nativeConnect;

  constructor(request: typeof fetch = (...args) => fetch(...args), makeSheet: () => SheetLike = () => new StudioSheet('Connect an agent')) {
    this.request = request;
    this.makeSheet = makeSheet;
  }

  /** Made on first use, so importing this module touches no DOM. */
  private get sheet(): SheetLike {
    if (!this.sheetHost) {
      this.sheetHost = this.makeSheet();
      this.sheetHost.onDismiss = () => { this.showing = null; };
    }
    return this.sheetHost;
  }

  private get body(): HTMLElement {
    if (!this.bodyHost) { this.bodyHost = document.createElement('div'); this.bodyHost.className = 'agent-connect'; }
    return this.bodyHost;
  }

  /** A server message or a fresh read. */
  apply(state: AgentConnectionsState): void {
    this.state = state;
    this.loaded = true; this.readError = false;
    this.renderEntry();
    this.renderList();
    const waiting = state.pending.filter(p => p.state === 'pending' && !this.answered.has(p.id));
    if (this.showing && !waiting.some(p => p.id === this.showing)) this.closeSheet();  // answered elsewhere or expired
    if (!this.showing && waiting.length) this.ask(waiting[0]);
  }

  message(message: unknown): void {
    try { this.apply(parseAgentConnections(message)); } catch { /* an unreadable message changes nothing shown */ }
  }

  async refresh(): Promise<void> {
    try {
      const response = await this.request('/api/agent-connections', { cache: 'no-store' });
      if (!response.ok) throw new Error(await refusalWords(response, 'Connected agents could not be read.'));
      this.apply(parseAgentConnections(await response.json()));
    } catch (error) {
      this.readError = true; this.renderEntry(); throw error;
    }
  }

  private closeSheet(): void {
    if (this.expiry) clearTimeout(this.expiry);
    this.expiry = null;
    this.showing = null;
    this.sheetHost?.close(false);
  }

  private ask(p: PendingAgent): void {
    const native = this.native();
    if (native) {
      // The Mac app's own dialog asks and answers; the workspace shows nothing of its own.
      this.answered.add(p.id);
      void native.postMessage({ id: p.id, label: p.label, code: p.code, ...(p.repoScope ? {repoScope:p.repoScope} : {}) }).catch(() => { this.answered.delete(p.id); });
      return;
    }
    const words = confirmWords(p);
    const title = document.createElement('h3'); title.textContent = words.title;
    const lead = document.createElement('p'); lead.textContent = words.lead;
    const code = document.createElement('p'); code.className = 'agent-connect-code'; code.textContent = p.code;
    code.setAttribute('aria-label', `Code ${p.code.split('').join(' ')}`);
    const list = document.createElement('ul');
    for (const line of words.access) { const li = document.createElement('li'); li.textContent = line; list.append(li); }
    const status = document.createElement('p'); status.className = 'agent-connect-status'; status.setAttribute('role', 'status');
    const actions = document.createElement('div'); actions.className = 'agent-connect-actions';
    const decline = document.createElement('button'); decline.type = 'button'; decline.textContent = 'Don’t connect';
    const connect = document.createElement('button'); connect.type = 'button'; connect.className = 'primary'; connect.textContent = 'Connect';
    const send = async (answer: 'connect' | 'decline') => {
      connect.disabled = decline.disabled = true; status.textContent = '';
      try {
        const response = await this.request(`/api/agent-connections/pending/${encodeURIComponent(p.id)}`,
          { method: 'POST', headers: HEADERS, body: JSON.stringify({ answer }) });
        if (!response.ok) throw new Error(await refusalWords(response, 'Hooke could not keep your answer.'));
        this.answered.add(p.id);
        this.closeSheet();
      } catch (error) {
        status.textContent = error instanceof Error ? error.message : 'Hooke could not keep your answer.';
        connect.disabled = decline.disabled = false;
      }
    };
    connect.onclick = () => send('connect');
    decline.onclick = () => send('decline');
    actions.append(decline, connect);
    this.body.replaceChildren(title, lead, code, list, status, actions);
    this.showing = p.id;
    this.sheet.open(this.body);
    attention();
    const left = p.expiresAt * 1000 - Date.now();
    if (this.expiry) clearTimeout(this.expiry);
    this.expiry = setTimeout(() => { if (this.showing === p.id) { this.answered.add(p.id); this.closeSheet(); } }, Math.max(0, left));
  }

  /** A Project entrance, not another connection store or a claim that a client is running. */
  mountEntry(host: HTMLElement, manage: () => void, project: () => string | undefined): void {
    const entry = document.createElement('section'); entry.className = 'agent-project-entry';
    entry.setAttribute('aria-label', 'Continue with your agent');
    const status = document.createElement('p'); status.setAttribute('role', 'status');
    this.entryStatus = status;
    const access = document.createElement('p'); access.className = 'agent-entry-hint';
    access.textContent = 'Project access is managed separately. Work and results stay with their Project.';
    const controls = document.createElement('div'); controls.className = 'agent-entry-actions';
    const manageButton = document.createElement('button'); manageButton.type = 'button';
    manageButton.textContent = 'Manage connections'; manageButton.onclick = manage;
    controls.append(this.setupControl(project), manageButton);
    entry.append(status, access, controls); host.append(entry); this.renderEntry();
  }

  /** The names of the agents connected now (confirmed, not disconnected). */
  connected(): string[] {
    return this.state.connections.filter(c => c.revokedAt === null).map(c => c.label);
  }

  /** A small dot before `anchor` (the Assistant header's ⋯, which holds Connect your own agent…), shown while an agent is
   * connected, named in its tooltip. It says connected (authorized), never that the agent is running now. */
  mountDot(anchor: HTMLElement): HTMLElement {
    const dot = document.createElement('span'); dot.className = 'agent-connected-dot'; dot.setAttribute('role', 'img');
    dot.hidden = true;
    anchor.before(dot);
    this.dots.push(dot);
    this.renderEntry();
    return dot;
  }

  /** The Project entrance (`mountEntry`'s own content: who is connected, Copy setup prompt, Manage connections) as a
   * small popover under `anchor`, from the Assistant header's ⋯ ("Connect your own agent…"). Escape, a click outside or
   * Manage connections closes it; focus goes back to `anchor`. Pressed again while open, it closes. */
  openEntry(anchor: HTMLElement, manage: () => void, project: () => string | undefined): HTMLElement | null {
    if (this.popover) { this.popover.close(true); return null; }
    const root = document.createElement('div'); root.className = 'agent-entry-popover';
    root.setAttribute('role', 'dialog'); root.setAttribute('aria-label', 'Connect your own agent');
    const shut = document.createElement('button'); shut.type = 'button'; shut.className = 'agent-entry-close';
    shut.setAttribute('aria-label', 'Close'); shut.textContent = '×';
    root.append(shut);
    const close = (refocus: boolean) => {
      root.remove(); document.removeEventListener?.('pointerdown', outside, true);
      if (this.popover?.root === root) this.popover = null;
      if (refocus) anchor.focus?.({ preventScroll: true });
    };
    const outside = (event: Event) => { const t = event.target as Node; if (!root.contains(t) && !anchor.contains?.(t)) close(false); };
    shut.onclick = () => close(true);
    this.mountEntry(root, () => { close(false); manage(); }, project);
    root.addEventListener?.('keydown', (event: Event) => {
      if ((event as KeyboardEvent).key !== 'Escape') return;
      event.preventDefault(); event.stopPropagation(); close(true);
    });
    const r = anchor.getBoundingClientRect?.();
    const wide = typeof innerWidth === 'number' ? innerWidth : 1440;
    if (r) { root.style.top = `${Math.round(r.bottom + 6)}px`; root.style.right = `${Math.max(8, Math.round(wide - r.right))}px`; }
    document.body.append(root);
    document.addEventListener?.('pointerdown', outside, true);
    this.popover = { root, close };
    (root.querySelector?.('.agent-entry-actions button') as HTMLButtonElement | null)?.focus?.({ preventScroll: true });
    if (!this.loaded) void this.refresh().catch(() => {}); // its status read now if nothing has been yet
    return root;
  }

  private renderEntry(): void {
    const names = this.connected();
    for (const dot of this.dots) {
      dot.hidden = !names.length;
      const said = names.length ? `Connected to Hooke: ${names.join(', ')}` : '';
      if (dot.title !== said) { dot.title = said; dot.setAttribute('aria-label', said); }
    }
    if (!this.entryStatus) return;
    const live = this.state.connections.filter(c => c.revokedAt === null);
    this.entryStatus.textContent = this.readError ? 'Connection status unavailable. Open Settings to retry.'
      : !this.loaded ? 'Checking agent connections…'
      : live.length ? `Connected to Hooke: ${live.map(c => c.label).join(', ')}`
      : 'Continue with your own agent';
  }

  /** Same setup invitation as the website, using this app channel's returned playbook.
   * Copying sends nothing, grants nothing and never starts another Project. */
  private setupControl(project: () => string | undefined = () => undefined): HTMLElement {
    const group = document.createElement('div'); group.className = 'agent-setup-control';
    const copy = document.createElement('button'); copy.type = 'button'; copy.textContent = 'Copy setup prompt';
    const prompt = document.createElement('textarea'); prompt.readOnly = true; prompt.hidden = true;
    prompt.setAttribute('aria-label', 'Agent setup prompt');
    const status = document.createElement('span'); status.setAttribute('role', 'status');
    copy.onclick = async () => {
      const sequence = ++this.copySequence;
      status.textContent = 'Reading setup instructions…';
      prompt.hidden = true;
      let playbook: string | undefined;
      let channel: string | undefined;
      const id = project();
      // Refresh before copying so an unreadable channel cannot silently choose Stable's instructions.
      try {
        const response = await this.request('/api/agent-connections', { cache: 'no-store' });
        if (!response.ok) throw new Error('unavailable');
        const latest = parseAgentConnections(await response.json());
        playbook = latest.playbook; channel = latest.channel;
      }
      catch { if (sequence === this.copySequence) status.textContent = 'Setup instructions could not be read. Try again.'; return; }
      if (sequence !== this.copySequence) return;
      if (id !== project()) { status.textContent = 'The Project changed. Copy again for the current Project.'; return; }
      if (!playbook) { status.textContent = 'This copy has not supplied setup instructions.'; return; }
      prompt.value = (channel === 'development'
        ? 'Connect me to this running Hooke development checkout. Read docs/testing/agent-connection.md and .agents/skills/hooke/SKILL.md in the checkout. Use its development CLI and configured HOOKE_DOOR_URL. Do not install or switch to Stable or Beta. If the checkout or CLI location is missing, ask for it.'
        : `Connect me to Hooke. Fetch ${playbook} and follow it.`)
        + (id ? ` Continue in my existing Project ${id}. From a research checkout, use hooke init --project ${id} with your own agent selector. Use hooke history to resume. Otherwise check Project access first. Do not create a replacement Project.` : '')
        + ' If I named a task, go straight to it. Otherwise show what I can run locally. Keep results in the Project.';
      try { await navigator.clipboard.writeText(prompt.value); status.textContent = 'Copied. Paste into your agent; nothing has been sent.'; }
      catch { prompt.hidden = false; prompt.focus(); prompt.select(); status.textContent = 'Copy the selected prompt and paste it into your agent.'; }
    };
    group.append(copy, prompt, status); return group;
  }

  /** Settings → Connected agents: each agent with when it connected and Disconnect. */
  mountSettings(settings: HTMLElement): void {
    const section = document.createElement('section'); section.className = 'agent-connections-settings';
    section.setAttribute('aria-label', 'Connected agents');
    this.section = section;
    settings.append(section);
    this.renderList();
    void this.refresh().catch(error => {
      const p = document.createElement('p'); p.setAttribute('role', 'status');
      p.textContent = error instanceof Error ? error.message : 'Connected agents could not be read.';
      section.append(p);
    });
  }

  private renderList(): void {
    const section = this.section;
    if (!section) return;
    const heading = document.createElement('h3'); heading.textContent = 'Connected agents';
    const intro = document.createElement('p');
    intro.className = 'agent-connections-intro';
    intro.textContent = 'Connect your agent, then choose the Projects it can use.';
    const header = document.createElement('div'); header.className = 'agent-connections-header';
    header.append(heading, this.setupControl());
    const about = document.createElement('details'); about.className = 'agent-connections-about';
    const aboutTitle = document.createElement('summary'); aboutTitle.textContent = 'About connections';
    const aboutText = document.createElement('p');
    aboutText.textContent = 'Connected means authorized in this copy of Hooke, not currently running. Each connection keeps its own identity and Project access. Agents and orchestrators need a compatible client; a model name alone is not a connection.';
    about.append(aboutTitle, aboutText);
    const live = this.state.connections.filter(c => c.revokedAt === null);
    const list = document.createElement('ul');
    for (const c of live) {
      const li = document.createElement('li');
      const identity = document.createElement('div'); identity.className = 'agent-identity';
      const actions = document.createElement('div'); actions.className = 'agent-row-actions';
      const name = document.createElement('span'); name.className = 'agent-name'; name.textContent = c.label;
      const when = document.createElement('span'); when.className = 'agent-when'; when.textContent = connectionWords(c);
      const status = document.createElement('span'); status.setAttribute('role', 'status');
      const end = document.createElement('button'); end.type = 'button'; end.textContent = 'Disconnect';
      end.className = 'agent-disconnect';
      end.setAttribute('aria-label', `Disconnect ${c.label}`);
      end.onclick = async () => {
        end.disabled = true; status.textContent = '';
        try {
          const response = await this.request(`/api/agent-connections/${encodeURIComponent(c.id)}/disconnect`, { method: 'POST', headers: HEADERS, body: '{}' });
          if (!response.ok) throw new Error(await refusalWords(response, 'Hooke could not disconnect it.'));
          await this.refresh();
        } catch (error) {
          status.textContent = error instanceof Error ? error.message : 'Hooke could not disconnect it.';
          end.disabled = false;
        }
      };
      const projects = document.createElement('button'); projects.type = 'button'; projects.textContent = 'Project access';
      projects.setAttribute('aria-label', `Project access for ${c.label}`);
      const access = document.createElement('div'); access.className = 'agent-access-slot'; access.hidden = true;
      access.id = `agent-access-${c.id}`;
      projects.setAttribute('aria-controls', access.id); projects.setAttribute('aria-expanded', 'false');
      let mounted = false;
      projects.onclick = () => {
        access.hidden = !access.hidden;
        projects.setAttribute('aria-expanded', String(!access.hidden));
        if (!mounted) { mounted = true; void mountProjectAccess(access, c, this.request); }
      };
      identity.append(name, when); actions.append(projects, end);
      li.append(identity, actions, status, access);
      list.append(li);
    }
    const none = document.createElement('p'); none.className = 'agent-none';
    none.textContent = !this.loaded ? 'Reading connected agents…' : 'No agent is connected. Use Copy setup prompt to connect one to this copy of Hooke.';
    section.replaceChildren(header, intro, live.length ? list : none, about);
  }
}

export const agentConnections = new AgentConnections();
