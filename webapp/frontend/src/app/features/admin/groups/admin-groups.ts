import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import { LocalSessionError } from '../lists/admin-lists.service';
import { AdminGroupsService } from './admin-groups.service';
import { DefaultGroupError, GroupData, GroupDraft, emptyWhitelist } from './admin-groups.model';
import { GroupDialog, GroupDialogState } from './group-dialog';

@Component({
  selector: 'app-admin-groups',
  imports: [Icon, GroupDialog],
  templateUrl: './admin-groups.html',
  styleUrls: ['../lists/admin-lists.css', './admin-groups.css'],
})
export class AdminGroups implements OnInit {
  private readonly service = inject(AdminGroupsService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly emptyWhitelist = emptyWhitelist;
  protected readonly data = signal<GroupData>({ groups: [], catalog: [] });
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly loadError = signal('');
  protected readonly actionError = signal('');
  protected readonly notice = signal('');
  protected readonly dialog = signal<GroupDialogState | null>(null);
  protected readonly term = signal('');
  protected readonly mode = signal('');
  protected readonly visible = computed(() => {
    const term = this.term().trim().toLowerCase();
    return this.data().groups.filter(
      (g) =>
        (!this.mode() || this.mode() === g.mode) &&
        (!term ||
          g.name.toLowerCase().includes(term) ||
          g.lists.some((l) => l.name.toLowerCase().includes(term))),
    );
  });

  ngOnInit() {
    this.load();
  }

  protected reset() {
    this.term.set('');
    this.mode.set('');
  }

  protected load() {
    if (this.loading() || this.saving()) return;
    this.actionError.set('');
    this.notice.set('');
    this.refresh();
  }

  private refresh() {
    this.loading.set(true);
    this.loadError.set('');
    this.service
      .load()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (data) => this.data.set(data),
        error: (err: unknown) => {
          this.data.set({ groups: [], catalog: [] });
          if (this.denied(err)) return;
          if (err instanceof LocalSessionError)
            this.loadError.set(
              'Utilisez le mode démonstration pour essayer cette page avec une session locale.',
            );
          else if (err instanceof DefaultGroupError)
            this.loadError.set(
              'Configuration invalide. Un seul groupe par défaut doit être défini. Faites vérifier la configuration du serveur.',
            );
          else
            this.loadError.set(
              'Impossible de charger les groupes et leurs listes. Réessayez dans quelques instants.',
            );
        },
      });
  }

  private denied(err: unknown): boolean {
    if (!(err instanceof HttpErrorResponse) || ![401, 403].includes(err.status)) return false;
    this.data.set({ groups: [], catalog: [] });
    this.loadError.set('Vous n’avez pas les droits nécessaires pour gérer les groupes.');
    if (err.status === 401) this.auth.endSession();
    return true;
  }

  protected show(state: GroupDialogState | null) {
    if (
      this.saving() ||
      this.loading() ||
      (state?.kind === 'delete' && state.item.is_default) ||
      (state?.kind === 'promote' && (state.item.is_default || emptyWhitelist(state.item)))
    )
      return;
    this.actionError.set('');
    this.notice.set('');
    this.dialog.set(state);
  }

  protected save(draft: GroupDraft) {
    const state = this.dialog();
    if (!state || (state.kind !== 'create' && state.kind !== 'edit')) return;
    this.write(
      this.service.save(state.item, draft),
      state.kind === 'create' ? 'Groupe créé.' : 'Groupe modifié.',
    );
  }

  protected confirm() {
    const state = this.dialog();
    if (!state?.item || state.item.is_default) return;
    const group = state.item;
    if (state.kind === 'delete') this.write(this.service.remove(group.id), 'Groupe supprimé.');
    if (state.kind === 'promote' && !emptyWhitelist(group))
      this.write(
        this.service.update(group.id, { is_default: true }),
        '« ' + group.name + ' » est désormais le groupe par défaut.',
      );
  }

  private write(operation: Observable<unknown>, message: string) {
    if (this.saving() || this.loading()) return;
    this.saving.set(true);
    operation
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: () => {
          this.dialog.set(null);
          this.notice.set(message);
          this.reset();
          this.refresh();
        },
        error: (err: unknown) => {
          const kind = this.dialog()?.kind;
          this.dialog.set(null);
          if (this.denied(err)) return;
          const status = err instanceof HttpErrorResponse ? err.status : 0;
          const messages: Record<number, string> = {
            404: 'Le groupe ou une liste n’existe plus.',
            409:
              kind === 'delete'
                ? 'Suppression refusée. Le groupe est utilisé par des clients ou défini par défaut.'
                : 'Conflit de configuration. Vérifiez le nom, le mode et la présence d’une whitelist active non vide pour un groupe en service.',
            422: 'Le serveur a refusé le nom, le mode ou une association.',
          };
          this.actionError.set(
            (messages[status] ?? 'L’opération n’a pas pu être confirmée.') +
              (kind === 'create' || kind === 'edit'
                ? ' Certaines modifications ont pu être enregistrées. Vérifiez les groupes avant de réessayer.'
                : ''),
          );
          this.refresh();
        },
      });
  }
}
