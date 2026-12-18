import { keyForm, sendKey } from './addkey';
import type { CapabilitiesWire, KeyFacts, RoleOption } from './protocol';
import { StudioSheet } from './sheet';

/** Only the selected option can name its missing service. A failed check or a missing download
 * needs its own remedy, even when that provider also has a key. */
export function missingKey(wire: CapabilitiesWire | null, option?: RoleOption): KeyFacts | undefined {
  const step = option?.readiness?.next;
  if (!option || option.available || step?.kind !== 'key' || !step.service) return;
  return Object.values(wire?.setup?.keys ?? {}).find(key => key.service === step.service && !key.present);
}

interface Connection {
  purpose: string;
  opener: HTMLElement | null;
  alternative: string;
  choose: () => void;
  action: string;
  ready: () => boolean;
  proceed: () => void;
}

/** The HTTP response confirms a key was stored. The Studio connection independently confirms
 * model readiness. Only another deliberate click can send a draft or turn on the microphone. */
export function connectModel(key: KeyFacts, next: Connection) {
  const sheet = new StudioSheet('Connect ' + key.short);
  sheet.dialog.classList.add('connect-model');
  const root = document.createElement('div');
  const alternative = document.createElement('button');
  alternative.type = 'button';
  alternative.className = 'connect-other';
  alternative.textContent = next.alternative;
  alternative.onclick = () => { sheet.close(); next.choose(); };
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  status.tabIndex = -1;
  const resume = document.createElement('button');
  resume.type = 'button';
  resume.className = 'mm-control mm-primary connect-continue';
  resume.textContent = next.action;
  let accepted = false;
  let timer: number | undefined;
  function refresh() {
    if (!accepted || !sheet.isOpen()) return;
    const ready = next.ready();
    if (resume.disabled === !ready && status.textContent) return;
    resume.disabled = !ready;
    status.textContent = ready ? key.short + ' accepted your key.' :
      'Key saved. Checking model access…';
    // Key validation and the refreshed role list can arrive in either order. Keep keyboard
    // focus inside the dialog without moving it from someone choosing an alternative.
    if (ready && (document.activeElement === status || document.activeElement === document.body)) resume.focus();
    window.clearTimeout(timer);
    if (!ready) timer = window.setTimeout(() => {
      status.textContent = 'The model is still unavailable. Check its setup or choose another model.';
    }, 5000);
  }
  resume.onclick = () => {
    if (!accepted || !next.ready()) { refresh(); return; }
    sheet.close();
    next.proceed();
  };
  const form = keyForm(key, reply => {
    accepted = reply.state === 'accepted';
    if (accepted) {
      root.replaceChildren(status, resume, alternative);
      document.addEventListener('hooke-assistant-readiness', refresh);
      refresh();
      (resume.disabled ? status : resume).focus();
    } else {
      status.textContent = 'Saved without verification. Check access before using this key.';
      root.replaceChildren(status, alternative);
      alternative.focus();
    }
  }, sendKey, next.purpose);
  root.append(form.element, alternative);
  sheet.onDismiss = () => {
    window.clearTimeout(timer);
    document.removeEventListener('hooke-assistant-readiness', refresh);
    form.dispose();
    root.remove();
  };
  sheet.open(root, next.opener);
  form.focus();
  return sheet;
}
