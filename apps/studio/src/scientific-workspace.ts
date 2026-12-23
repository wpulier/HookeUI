import type { ScientificTransport } from './screen';
import type { ScientificRecoveryStorage } from './scientific-session-recovery';
import type { ScientificViewPreferences } from './scientific-view-preferences';
import type { StudyRetainedView, StudyOpenOptions } from './workspace-study-restoration';

interface ScientificWorkspace {
  currentProject?(): string;
  openingGuard?(): () => boolean;
  recovery?: ScientificRecoveryStorage;
  drafts?: { storage: Storage; prefix: string };
  prepare(): Promise<void>;
  transport(): ScientificTransport;
  location?(project: string, tab: string): string;
  remember?(project: string, placement: string, resource: StudyRetainedView['resource'],
    settings: ScientificViewPreferences | null): Promise<void>;
}

// Register the connection during boot. Loading viewers must wait for an actual document.
export let scientificWorkspace: ScientificWorkspace | null = null;
export function configureScientificDocuments(value: ScientificWorkspace): void {
  scientificWorkspace = value;
}

export async function openStudyScientific(view: StudyRetainedView, options?: StudyOpenOptions): Promise<boolean> {
  const workspace = scientificWorkspace;
  const current = workspace?.openingGuard?.();
  const tab = document.body.dataset.activeWorkspaceView;
  const viewer = await import('./scientific-document');
  if (workspace !== scientificWorkspace || current?.() === false || tab !== document.body.dataset.activeWorkspaceView ||
      (workspace?.currentProject && workspace.currentProject() !== view.resource.day)) {
    throw new Error('Return to the original Project and tab to open this result.');
  }
  return viewer.openStudyScientific(view, options);
}
