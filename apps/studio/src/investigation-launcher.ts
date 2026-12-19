import './investigation-launcher.css';
import { tabMark } from './tab-marks';
import {LIGHT_MY_CELLS_URL, type ResearchStarter} from './research-starter';
import onionDiagram from './investigation-launcher-onion.svg';
import rosetteDiagram from './investigation-launcher-rosette.svg';
import cellsDiagram from './investigation-launcher-cells.svg';

export function repoPrompt(channel: 'stable' | 'beta'): string {
  const app = channel === 'beta' ? 'HookeUI Beta' : 'HookeUI';
  return `Connect this checkout to the open ${app} app on my Mac. Use "/Applications/${app}.app/Contents/Helpers/hooke" with --agent claude-code or --agent codex for your own client. Run start here once. I will click Connect. Use normal command approval if needed. Stop if denied. Leave Git unchanged. If I named inputs, use start followed by the matching local analyze or compare command. Otherwise let start run InstanSeg on the included CC0 image. Report the measured result, limitations and saved operation ID.`;
}

export type ProjectStart = 'files' | 'library' | 'feed' | 'example' | 'blank' | 'microscope';
type ActionResult = Promise<unknown> | void;
export interface LauncherActions {
  talk?(): ActionResult;
  start(kind: ProjectStart): ActionResult;
  microscope(): Promise<{status:'setup'|'unavailable'|'demo'|'connected'; name?:string; controls?:string[]}>;
  openProject(): ActionResult;
  openRecent(id: string): ActionResult;
  dropFiles(files: File[]): ActionResult;
  previewResearch(url: string, signal?: AbortSignal): Promise<ResearchStarter>;
  createResearch(brief: ResearchStarter): ActionResult;
}
interface RecentProject {id: string; name: string; lastUsed?: string; thumb?: string | null}

const investigations = [
  {id: 'light-my-cells-2', title: 'Light My Cells 2', kind: 'Research challenge', status: 'Start Project',
    question: 'Can we predict what would fluoresce from an unlabeled image of a cell?', artwork: cellsDiagram},
  {id: 'onion-root', title: 'Prepared onion root tip', kind: 'Teaching lab microscope', status: 'Coming soon',
    question: 'Which cells might be dividing?', artwork: onionDiagram},
  {id: 'rosette', title: 'Rosette Nebula', kind: 'Remote telescope', status: 'Coming soon',
    question: 'Which exposures would bring out the faint outer gas?', artwork: rosetteDiagram},
] as const;
const instruments = [
  {id: 'own-microscope', title: 'Connect your microscope', description: 'A supported motorized microscope could focus, move between fields, and capture images for this Project. The instrument and its calibration would determine the controls.'},
  {id: 'own-telescope', title: 'Connect your telescope', description: 'Plan an observation on your own telescope, review the target and exposure sequence, and retain the captured frames in this Project.'},
  {id: 'remote-microscope', title: 'Use a remote microscope', description: 'Choose a specimen at a participating lab and review the fields to capture during your reserved session.'},
  {id: 'remote-telescope', title: 'Use a remote telescope', description: 'Choose an observatory and a target, review the requested exposures, and bring the returned frames into this Project.'},
] as const;

function element<K extends keyof HTMLElementTagNameMap>(tag: K, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function button(label: string, action: () => void, className = 'inv-button') {
  const control = element('button', label, className);
  control.type = 'button';
  control.addEventListener('click', action);
  return control;
}

function labeled(label: string, field: HTMLInputElement | HTMLTextAreaElement) {
  const wrapper = element('label', '', 'inv-field');
  wrapper.append(element('span', label), field);
  return wrapper;
}

/** One owner of the launcher's transient UI. Browsing, including research previews, does not start a Project. */
export class InvestigationLauncher {
  readonly root = element('section', '', 'investigation-launcher');
  readonly assistantHost = element('div', '', 'inv-assistant');
  readonly more = element('details', '', 'inv-more');
  private readonly recent = element('nav', '', 'inv-recent');
  private readonly url = element('input');
  private readonly status = element('p', '', 'inv-status');
  private readonly cards = new Map<string, HTMLButtonElement>();
  private recentRows: readonly RecentProject[] = [];
  private preview?: HTMLDialogElement;
  private reader?: AbortController;
  private workingBrief?: () => Omit<ResearchStarter, 'receipt' | 'status'> & {status: ResearchStarter['status'] | 'loading'};
  private opening = 0;
  private busy = false;

  private readonly actions: LauncherActions;

  constructor(actions: LauncherActions) {
    this.actions = actions;
    const header = element('header', '', 'inv-header');
    const open = this.actionButton('open-project', 'Open Project…');
    const blank = this.actionButton('blank', 'New Project');
    blank.append(tabMark('plus'));
    blank.title = 'Start a blank Project';
    header.append(blank, open);
    // Starting the microphone is a direct user choice, never a launcher assistant action.
    if (actions.talk) {
      const talk = button('Talk to Hooke', () => void this.run(actions.talk!), 'inv-talk');
      talk.title = 'Start a new Project with voice';
      header.append(talk);
    }

    const practical = element('section', '', 'inv-practical');
    const work = element('div', '', 'inv-start');
    const dropHint = element('p', 'Drop images, videos or research files anywhere here', 'inv-secondary');
    const ways = element('div', '', 'inv-ways');
    const quickStarts = [
      ['files', 'Open files'], ['library', 'Choose from Library'], ['feed', 'Start a live feed'],
      ['example', 'Try an example'],
    ] as const;
    const marks = {files: 'folder', library: 'picture', feed: 'camera', example: 'eyepiece'} as const;
    for (const [id, label] of quickStarts) {
      const action = this.actionButton(id, label);
      action.append(tabMark(marks[id]));
      ways.append(action);
    }
    work.append(ways, dropHint);

    const form = element('form', '', 'inv-link');
    this.url.type = 'url';
    this.url.placeholder = 'https://…';
    this.url.required = true;
    this.url.id = 'inv-research-url';
    const label = element('label', 'Paste a challenge or research link');
    label.htmlFor = this.url.id;
    const row = element('div', '', 'inv-link-row');
    const read = element('button', 'Preview', 'inv-button'); read.type = 'submit';
    row.append(this.url, read);
    form.append(label, row);
    form.addEventListener('submit', event => {event.preventDefault(); void this.readLink(this.url.value, read);});
    practical.append(work);

    const explore = element('section', '', 'inv-explore');
    const previews = element('details', '', 'inv-previews');
    previews.append(element('summary', 'Upcoming investigations and instruments'));
    const starts = element('div', '', 'inv-available');
    starts.append(form);
    const collection = element('div', '', 'inv-collection');
    for (const item of investigations) {
      const card = this.actionButton(item.id, '', 'inv-card');
      const artwork = element('img', '', 'inv-art'); artwork.src = item.artwork; artwork.alt = '';
      const body = element('span', '', 'inv-card-body');
      const meta = element('span', '', 'inv-meta');
      meta.append(element('span', item.kind), element('span', item.status, item.status === 'Start Project' ? 'inv-live' : 'inv-soon'));
      body.append(meta, element('strong', item.title), element('span', item.question, 'inv-question'));
      card.append(artwork, body);
      if (item.status === 'Start Project') starts.append(card);
      else collection.append(card);
    }
    explore.append(collection);

    const devices = element('section', '', 'inv-devices');
    const choices = element('div', '', 'inv-instruments');
    for (const instrument of instruments) {
      const choice = this.actionButton(instrument.id, instrument.title);
      choice.append(element('span', instrument.id === 'own-microscope' ? 'Check connection' : 'Coming soon', 'inv-soon'));
      if (instrument.id === 'own-microscope') starts.append(choice);
      else choices.append(choice);
    }
    devices.append(choices);
    this.recent.setAttribute('aria-label', 'Recent Projects');
    this.recent.hidden = true;
    this.status.setAttribute('role', 'status');
    this.root.append(header, this.status, this.assistantHost, practical, this.recent);
    this.more.append(element('summary', 'More ways to start'), starts);
    const channel = typeof window !== 'undefined' && (window as Window & {hookeAgentChannel?: string}).hookeAgentChannel;
    if (channel === 'beta' || channel === 'stable') {
      const repo = element('section', '', 'inv-repository');
      const info = element('div');
      info.append(element('h2', 'Working in a Git repo?'),
        element('p', 'Paste the prompt into Claude Code or Codex in your repo. Confirm the connection here. No blank Project needed.', 'inv-secondary'));
      const copy = element('button', 'Copy setup prompt', 'inv-button');
      copy.type = 'button';
      const manual = element('textarea');
      manual.readOnly = true;
      manual.hidden = true;
      manual.setAttribute('aria-label', 'Setup prompt for your agent');
      manual.value = repoPrompt(channel);
      copy.onclick = async () => {
        try { await navigator.clipboard.writeText(manual.value); copy.textContent = 'Copied'; }
        catch { manual.hidden = false; manual.focus(); manual.select(); copy.textContent = 'Select prompt'; }
      };
      repo.append(info, copy, manual);
      this.more.append(repo);
    }
    previews.append(explore, devices);
    this.more.append(previews);
    this.root.append(this.more);
    this.root.addEventListener('dragover', event => {
      if (event.dataTransfer?.types.includes('Files')) {
        event.preventDefault(); event.stopPropagation(); event.dataTransfer.dropEffect = 'copy';
        this.root.classList.add('inv-dragging');
      }
    });
    this.root.addEventListener('dragleave', event => {
      if (!this.root.contains(event.relatedTarget as Node | null)) this.root.classList.remove('inv-dragging');
    });
    this.root.addEventListener('drop', event => {
      this.root.classList.remove('inv-dragging');
      const files = Array.from(event.dataTransfer?.files ?? []);
      if (!files.length) return;
      event.preventDefault(); event.stopPropagation();
      if (!this.preview) void this.run(() => actions.dropFiles(files));
    });
  }

  private actionButton(id: string, title: string, className?: string) {
    const control = button(title, () => {void this.activate(id);}, className);
    control.dataset.starter = id;
    this.cards.set(id, control);
    return control;
  }

  setRecent(rows: readonly RecentProject[]) {
    const visible = rows.slice(0, 8);
    if (visible.length === this.recentRows.length && visible.every((row, index) =>
      row.id === this.recentRows[index].id && row.name === this.recentRows[index].name &&
      row.lastUsed === this.recentRows[index].lastUsed)) return;
    for (const row of this.recentRows) this.cards.delete('recent:' + row.id);
    this.recentRows = visible.map(({id, name, lastUsed}) => ({id, name, lastUsed}));
    this.recent.hidden = !visible.length;
    const links = visible.map(row => {
      const link = this.actionButton('recent:' + row.id, '', 'inv-recent-link');
      const sameName = visible.filter(other => other.name === row.name);
      const number = /^(\d{4}-\d\d-\d\d)(?:\.(\d+))?$/.exec(row.id);
      const detail = number ? number[1].slice(5).replace('-', '/') + '  № ' + (number[2] || 1) : row.id;
      const hint = sameName.length > 1 ? ' · ' + detail : '';
      link.append(tabMark('folder'), element('span', row.name + hint, 'inv-project-name'),
        element('span', row.lastUsed || '', 'inv-project-time'), tabMark('right'));
      link.title = row.name + (row.lastUsed ? ' · Last opened ' + row.lastUsed : '') + ' · ' + row.id;
      return link;
    });
    const expanded = this.recent.querySelector('details')?.open ?? false;
    this.recent.replaceChildren(element('h2', 'Recent Projects'), ...links.slice(0, 3));
    if (links.length > 3) {
      const more = element('details', '', 'inv-more-recent');
      const list = element('div');
      list.append(...links.slice(3));
      more.append(element('summary', (links.length - 3) + ' more'), list);
      more.open = expanded;
      this.recent.append(more);
    }
  }

  reset() {
    this.opening++;
    this.reader?.abort();
    this.preview?.close();
    this.workingBrief = undefined;
    this.busy = false;
    this.url.value = '';
    this.more.open = false;
    this.status.textContent = '';
    this.root.classList.remove('inv-dragging');
  }

  assistantChoices(): Record<string, string> {
    if (this.busy) return {};
    if (this.preview) {
      const choices: Record<string, string> = {'close-preview': 'Close preview'};
      if (this.preview.querySelector('.inv-preview-form')) choices['create-research'] = 'Create Project with the reviewed brief';
      return choices;
    }
    const choices: Record<string, string> = {'research-link': 'Paste a challenge or research link'};
    for (const [id, control] of this.cards) choices[id] = control.textContent ?? id;
    for (const item of investigations) choices[item.id] = [item.title, item.kind, item.status, item.question].join(' · ');
    for (const item of instruments) choices[item.id] = item.title + (item.id === 'own-microscope' ? ' · Check connection' : ' · Coming soon');
    return choices;
  }

  /** The assistant dispatches the same starter IDs as the buttons. */
  async activate(id: string) {
    if (this.busy) return;
    if (this.preview) {
      if (id === 'close-preview') this.preview.close();
      if (id === 'create-research') this.preview.querySelector<HTMLFormElement>('.inv-preview-form')?.requestSubmit();
      return;
    }
    if (id === 'research-link') { this.more.open = true; this.url.focus(); return; }
    if (id === 'light-my-cells-2') return this.readLink(LIGHT_MY_CELLS_URL, this.cards.get(id)!);
    if (id === 'own-microscope') {
      const dialog=this.dialog('Connect your microscope', 'Local instrument', this.cards.get(id)!);
      const status=element('p', 'Checking the microscope bridge…');
      status.setAttribute('role','status'); dialog.append(status);
      const check = async () => {
        status.textContent='Checking the microscope bridge…';
        const instrument=await this.actions.microscope().catch(()=>({status:'unavailable' as const, name:'', controls:[]}));
        if (!dialog.open) return;
        if (instrument.status==='connected' || instrument.status==='demo') {
          const label=instrument.status==='demo' ? 'Simulated microscope' : 'Connected microscope';
          status.textContent=label+' · '+instrument.name+'. Reported controls: '+(instrument.controls?.join(', ')||'none')+'. Opening a Project does not move the instrument.';
          const start=button('Start Project', async ()=>{
            if (this.busy) return;
            this.busy=true; start.disabled=true;
            const close=dialog.querySelector('button')!; close.disabled=true;
            try { await this.actions.start('microscope'); dialog.close(); }
            catch (error) { status.textContent=error instanceof Error ? error.message : 'Could not open this Project.'; }
            finally { this.busy=false; start.disabled=false; close.disabled=false; }
          }); dialog.append(start);
        } else {
          status.textContent=instrument.status==='setup'
            ? 'No microscope bridge is configured. Connect a calibrated OpenFlexure microscope or a Micro-Manager rig and enable its local bridge. For camera images alone, choose Start a live feed.'
            : 'The configured microscope did not answer. Check its power, connection and local bridge.';
          if (instrument.status==='setup' && !dialog.querySelector('details')) {
            const setup=element('details'); setup.append(element('summary','Local bridge setup'),
              element('p','For a source installation, run make scope-setup. Start Hooke with SCOPE_BACKEND=mm and SCOPE_CONFIG pointing to your rig configuration, or use SCOPE_BACKEND=openflexure with its server address and measured XY and Z calibration.'),
              element('p','To explore the controls without hardware, start with make start SCOPE_BACKEND=mm-demo.'));
            dialog.append(setup);
          }
          const retry=button('Check again',()=>{retry.remove();void check();});dialog.append(retry);
        }
      }; await check(); return;
    }
    const instrument = instruments.find(item => item.id === id);
    if (instrument) { this.showComingSoon(id, instrument.title, [instrument.description]); return; }
    if (id === 'onion-root') {
      this.showComingSoon(id, 'Prepared onion root tip', [
        'Review a scan of six adjacent fields on the lab’s mounted root tip. Each original image would keep its position, scale, and focus settings.',
        'Inspect the cells Hooke flags as possibly dividing. If the slide is still mounted and its position can be recovered, revisit one cell at several focus depths.',
      ]);
      return;
    }
    if (id === 'rosette') {
      this.showComingSoon(id, 'Rosette Nebula', [
        'Choose a telescope and frame the nebula, then review the proposed filters, exposure times, and observing window.',
        'Once the observatory completes the request, inspect its original exposures beside the combined image in your Project.',
      ]);
      return;
    }
    if (id === 'open-project') return this.run(() => this.actions.openProject());
    if (id.startsWith('recent:')) {
      const project = this.recentRows.find(row => 'recent:' + row.id === id);
      if (project) await this.run(() => this.actions.openRecent(project.id));
      return;
    }
    if (id === 'files' || id === 'feed' || id === 'library' || id === 'example' || id === 'blank') {
      await this.run(() => this.actions.start(id));
    }
  }

  researchContext() { return this.workingBrief?.() ?? null; }

  private async run(action: () => ActionResult) {
    if (this.busy) return;
    const opening = this.opening;
    this.busy = true;
    this.status.textContent = '';
    try { await action(); }
    catch (error) {
      if (this.opening === opening) this.status.textContent = error instanceof Error ? error.message : 'Could not open this Project. Try again.';
    } finally { if (this.opening === opening) this.busy = false; }
  }

  private dialog(title: string, label: string, opener: HTMLElement) {
    const dialog = element('dialog', '', 'inv-dialog');
    const heading = element('h2', title);
    heading.id = 'inv-preview-title';
    dialog.setAttribute('aria-labelledby', heading.id);
    const close = button('Close', () => dialog.close());
    const header = element('header');
    header.append(element('span', label, 'inv-eyebrow'), close);
    dialog.append(header, heading);
    this.preview = dialog;
    dialog.addEventListener('keydown', event => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      if (!this.busy) dialog.close();
    });
    dialog.addEventListener('cancel', event => { if (this.busy) event.preventDefault(); });
    dialog.addEventListener('close', () => {
      if (dialog.contains(this.assistantHost)) this.status.after(this.assistantHost);
      if (this.preview === dialog) {
        this.preview = undefined;
        this.workingBrief = undefined;
        this.reader?.abort();
      }
      dialog.remove();
      if (opener.isConnected && !this.root.closest('[hidden]')) {
        if (this.more.contains(opener)) this.more.open = true;
        opener.focus();
      }
    }, {once: true});
    this.root.append(dialog);
    dialog.showModal();
    return dialog;
  }

  private showComingSoon(id: string, title: string, paragraphs: string[]) {
    const dialog = this.dialog(title, 'Coming soon', this.cards.get(id)!);
    dialog.append(...paragraphs.map(paragraph => element('p', paragraph)));
  }

  private async readLink(input: string, opener: HTMLElement) {
    if (this.busy || this.preview) return;
    let url: URL;
    try {
      url = new URL(input.trim());
      if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password) throw Error();
    } catch {
      this.status.textContent = 'Enter a public http or https URL without sign-in details.';
      this.url.focus(); return;
    }
    const dialog = this.dialog('Research brief', 'New Project', opener);
    const body = element('div', '', 'inv-preview-body');
    const status = element('p', 'Reading the source…', 'inv-secondary');
    status.setAttribute('role', 'status');
    body.append(status);
    this.workingBrief = () => ({source: url.href, title: '', question: '', context: '', original: '', status: 'loading'});
    dialog.append(body, this.assistantHost);
    const reader = new AbortController(); this.reader = reader;
    try {
      const brief = await this.actions.previewResearch(url.href, reader.signal);
      if (reader.signal.aborted || !dialog.open) return;
      this.renderBrief(dialog, body, brief);
    } catch (error) {
      if (reader.signal.aborted || !dialog.open) return;
      status.textContent = error instanceof Error ? error.message : 'The research preview could not be loaded. Close and try again.';
    }
  }

  private renderBrief(dialog: HTMLDialogElement, body: HTMLElement, brief: ResearchStarter) {
    const form = element('form', '', 'inv-preview-form');
    const source = element('p', brief.source, 'inv-source');
    const title = element('input'); title.value = brief.title; title.required = true; title.maxLength = 80;
    const question = element('textarea'); question.value = brief.question; question.rows = 2; question.maxLength = 800;
    question.placeholder = 'What would you like to find out?';
    const context = element('textarea'); context.value = brief.context; context.rows = 3; context.maxLength = 2500;
    context.placeholder = 'Add what you want to investigate.';
    this.workingBrief = () => ({
      status: brief.status, title: title.value, original: brief.original, source: brief.source,
      question: question.value, context: context.value,
    });
    form.append(source, labeled('Project title', title), labeled('Research question', question));
    if (brief.original) {
      const details = element('details', '', 'inv-original');
      details.append(element('summary', 'Original brief'), element('p', brief.original));
      form.append(details);
    }
    if (brief.status === 'unreadable') {
      form.append(element('p', 'The page could not be read. Paste a brief below, or create the Project with the link alone.', 'inv-secondary'));
    }
    const notes = element('details', '', 'inv-original');
    notes.append(element('summary', 'Working brief'), context);
    context.setAttribute('aria-label', 'Working brief');
    notes.open = brief.status === 'unreadable';
    form.append(notes);
    const errorMessage = element('p', '', 'inv-status'); errorMessage.setAttribute('role', 'status');
    const submit = element('button', 'Create Project', 'inv-button inv-primary'); submit.type = 'submit';
    form.append(errorMessage, submit);
    body.replaceChildren(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!title.value.trim() || this.preview !== dialog || this.busy) return;
      const opening = this.opening;
      this.busy = true; submit.disabled = true;
      const close = dialog.querySelector('header button') as HTMLButtonElement | null;
      if (close) close.disabled = true;
      try {
        await this.actions.createResearch({...brief, title: title.value.trim(), question: question.value.trim(), context: context.value.trim()});
        if (this.preview === dialog) dialog.close();
      } catch (error) {
        errorMessage.textContent = error instanceof Error ? error.message : 'The Project could not be created. Try again.';
      } finally {
        if (this.opening === opening) this.busy = false;
        submit.disabled = false;
        if (close) close.disabled = false;
      }
    });
  }
}
