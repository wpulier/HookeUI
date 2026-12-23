import type { ModelsPage } from './modelspage';
import type { CapabilitiesWire } from './protocol';

type Page = Pick<ModelsPage, 'show' | 'hide' | 'update' | 'openedFrom' | 'sessionChanged' | 'addModel'>;

/** Model readiness stays live before the user ever visits Models. First entry may
 * race a route change. Apply only the latest selection and never reopen a closed page. */
export class ModelsRoute {
  private page?: Page;
  private wire?: CapabilitiesWire;
  private task?: string;
  private target: string | null = null;
  private visible = false;
  private pendingAdd = false;
  private loading = false;
  private readonly root: HTMLElement;
  private readonly load: () => Promise<Page>;

  constructor(root: HTMLElement, load: () => Promise<Page>) {
    this.root = root;
    this.load = load;
  }

  update(wire: CapabilitiesWire) {
    if (this.page) this.page.update(wire);
    else this.wire = wire;
  }

  openedFrom(task: string) {
    if (this.page) this.page.openedFrom(task);
    else this.task = task;
  }

  sessionChanged() { this.page?.sessionChanged(); }

  // The header is usable before the Models chunk arrives. Keep its most recent
  // action only for this opening, including a retry after a failed import.
  addModel() {
    if (!this.visible) return;
    if (this.page) this.page.addModel();
    else this.pendingAdd = true;
  }

  hide() {
    this.visible = false;
    this.pendingAdd = false;
    this.task = undefined;
    this.page?.hide();
  }

  show(id: string | null) {
    this.visible = true;
    if (this.target !== id) this.pendingAdd = false;
    this.target = id;
    if (this.page) return this.page.show(id);
    if (this.loading) return;
    this.loading = true;
    this.root.textContent = 'Opening Models…';
    void this.load().then(page => {
      this.root.replaceChildren();
      this.page = page;
      if (this.wire) page.update(this.wire);
      this.wire = undefined;
      if (this.task) page.openedFrom(this.task);
      this.task = undefined;
      if (this.visible) page.show(this.target);
      if (this.pendingAdd) page.addModel();
      this.pendingAdd = false;
    }, () => {
      if (!this.visible) return;
      const retry = document.createElement('button');
      retry.textContent = 'Retry opening Models';
      retry.onclick = () => { if (this.visible) this.show(this.target); };
      this.root.replaceChildren(retry);
    }).finally(() => { this.loading = false; });
  }
}
