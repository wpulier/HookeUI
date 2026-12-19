/** Local navigation only. No model execution, provider requests, or live feed subscriptions.
 * Resolve the current destinations on entry and before activation, so a closed Tab or a
 * Project switch while the dialog is up can't dispatch an old action. */
export interface Destination {
  id: string;
  name: string;
  kind: 'Project' | 'Tab' | 'Workspace';
  keywords?: string;
  open: () => void;
}

export function destinationsMatching(items: Destination[], query: string): Destination[] {
  const words = query.toLowerCase().trim().split(/\s+/);
  return items.filter(item => {
    const text = [item.name, item.kind, item.keywords].join(' ').toLowerCase();
    return words.every(word => text.includes(word));
  }).sort((a, b) => Number(b.name.toLowerCase().startsWith(words[0])) - Number(a.name.toLowerCase().startsWith(words[0])));
}

export function workspaceSearch(destinations: () => Destination[]) {
  const dialog = document.createElement('dialog');
  dialog.className = 'workspace-search';
  dialog.setAttribute('aria-label', 'Search workspace');
  const header = document.createElement('div');
  const field = document.createElement('input');
  field.type = 'text';
  field.autocomplete = 'off';
  field.autofocus = true;
  field.placeholder = 'Find a Project, tab or action';
  field.setAttribute('aria-label', field.placeholder);
  const close = document.createElement('button');
  close.type = 'button';
  close.textContent = 'Esc';
  close.setAttribute('aria-label', 'Close search');
  close.onclick = () => dialog.close();
  const list = document.createElement('section');
  list.setAttribute('aria-label', 'Matches');
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  header.append(field, close);
  dialog.append(header, list, status);

  let items: Destination[] = [];
  function render() {
    const matches = destinationsMatching(items, field.value);
    const rows = matches.slice(0, 50).map(item => {
      const row = document.createElement('button');
      row.type = 'button';
      const name = document.createElement('span');
      name.textContent = item.name;
      const kind = document.createElement('small');
      kind.textContent = item.kind;
      row.append(name, kind);
      row.onclick = event => {
        // The originating click would otherwise dismiss the menu it just opened.
        event.stopPropagation();
        const fresh = destinations();
        const target = fresh.find(entry => entry.id === item.id);
        if (!target) {
          items = fresh;
          render();
          status.textContent = 'That destination closed. Choose another.';
          field.focus();
          return;
        }
        dialog.close();
        target.open();
      };
      return row;
    });
    list.replaceChildren(...rows);
    list.scrollTop = 0;
    status.textContent = !matches.length ? 'No matches. Try another name.'
      : matches.length > rows.length ? 'Showing the first 50 matches. Type more to narrow the list.'
      : '↑ ↓   Navigate       ↵   Open';
  }
  field.oninput = render;
  dialog.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.isComposing) return;
    const rows = [...list.querySelectorAll('button')];
    if (event.key === 'Enter' && event.target === field) {
      event.preventDefault();
      rows[0]?.click();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const index = rows.indexOf(event.target as HTMLButtonElement);
      const next = event.key === 'ArrowDown' ? index + 1 : index < 0 ? rows.length - 1 : index - 1;
      (rows[next] ?? field).focus();
    }
  });
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.onclose = () => {
    if (dialog.open) return;
    items = [];
    list.replaceChildren();
    field.value = '';
  };
  return () => {
    if (document.querySelector('dialog[open]')) return;
    if (!dialog.isConnected) document.body.append(dialog);
    items = destinations();
    field.value = '';
    render();
    dialog.showModal();
    field.focus();
  };
}
