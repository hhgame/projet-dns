import { HttpErrorResponse } from '@angular/common/http';
import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  Injector,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import { DnsList, ListChange, ListFields, remoteUrl } from './admin-lists.model';
import { AdminListsService, LocalSessionError } from './admin-lists.service';
import { ListDomains } from './domains/list-domains';
import { ListDialog, ListDialogState } from './list-dialog';

@Component({
  selector: 'app-admin-lists',
  imports: [Icon, ListDialog, ListDomains],
  templateUrl: './admin-lists.html',
  styleUrls: ['./admin-lists.css', './lists-table.css'],
})
export class AdminLists implements OnInit {
  private readonly service = inject(AdminListsService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  protected readonly selected = signal<DnsList | null>(null);
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly lists = signal<readonly DnsList[]>([]);
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly loadError = signal('');
  protected readonly actionError = signal('');
  protected readonly notice = signal('');
  protected readonly dialog = signal<ListDialogState | null>(null);
  protected readonly search = signal('');
  protected readonly type = signal('');
  protected readonly status = signal('');
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  protected readonly activeCount = computed(
    () => this.lists().filter((item) => item.enabled).length,
  );
  protected readonly visible = computed(() => {
    const term = this.search().trim().toLowerCase();
    return this.lists().filter(
      (item) =>
        (!this.type() || item.list_type === this.type()) &&
        (!this.status() || item.enabled === (this.status() === 'enabled')) &&
        (!term ||
          item.name.toLowerCase().includes(term) ||
          this.source(item).toLowerCase().includes(term)),
    );
  });

  ngOnInit(): void {
    this.load();
  }

  protected source(item: DnsList): string {
    if (item.source_type === 'local') return 'Locale';
    return remoteUrl(item.source_url ?? '')?.host ?? 'Distante';
  }

  protected load(): void {
    if (this.loading() || this.saving()) return;
    this.loading.set(true);
    this.loadError.set('');
    this.actionError.set('');
    this.notice.set('');
    this.service
      .getLists()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (items) => this.lists.set(items),
        error: (error: unknown) => this.handleError(error, true),
      });
  }

  protected selectList(item: DnsList | null): void {
    const previousId = this.selected()?.id;
    this.selected.set(item);
    this.notice.set('');
    this.actionError.set('');
    afterNextRender(
      () => {
        const root = this.host.nativeElement;
        const target = item ? null : root.querySelector<HTMLElement>('#domains-' + previousId);
        (target ?? root.querySelector<HTMLElement>('h1'))?.focus();
      },
      { injector: this.injector },
    );
  }

  protected syncList(updated: DnsList): void {
    this.selected.set(updated);
    this.lists.update((items) => items.map((item) => (item.id === updated.id ? updated : item)));
    if (!this.visible().some((item) => item.id === updated.id)) this.clearFilters();
  }

  protected accessDenied(error: HttpErrorResponse): void {
    this.selected.set(null);
    this.handleError(error, true);
  }

  protected clearFilters(): void {
    this.search.set('');
    this.type.set('');
    this.status.set('');
  }

  protected show(state: ListDialogState | null): void {
    if (this.saving() || this.loading()) return;
    this.notice.set('');
    this.actionError.set('');
    this.dialog.set(state);
  }

  protected save(fields: ListFields): void {
    const state = this.dialog();
    if (!state || state.kind === 'delete') return;
    if (state.kind === 'create') {
      this.mutate(this.service.create(fields), (item) => {
        this.lists.update((items) => [item, ...items]);
        this.clearFilters();
        return `Liste « ${item.name} » créée.`;
      });
    } else {
      this.update(state.item, fields);
    }
  }

  protected toggle(item: DnsList): void {
    this.update(item, { enabled: !item.enabled });
  }

  protected remove(): void {
    const state = this.dialog();
    if (state?.kind !== 'delete') return;
    const { id, name } = state.item;
    this.mutate(this.service.remove(id), () => {
      this.lists.update((items) => items.filter((item) => item.id !== id));
      return `Liste « ${name} » supprimée.`;
    });
  }

  private update(item: DnsList, change: ListChange): void {
    this.mutate(this.service.update(item.id, change), (updated) => {
      this.lists.update((items) => items.map((row) => (row.id === item.id ? updated : row)));
      const action = 'name' in change ? 'modifiée' : updated.enabled ? 'activée' : 'désactivée';
      return `Liste « ${updated.name} » ${action}.`;
    });
  }

  private mutate<T>(operation: Observable<T>, apply: (data: T) => string): void {
    if (this.saving() || this.loading() || this.loadError()) return;
    this.saving.set(true);
    this.actionError.set('');
    this.notice.set('');
    operation
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (data) => {
          this.notice.set(apply(data));
          this.dialog.set(null);
        },
        error: (error: unknown) => this.handleError(error, false),
      });
  }

  private handleError(error: unknown, reading: boolean): void {
    const status = error instanceof HttpErrorResponse ? error.status : 0;
    if (reading || status === 401 || status === 403 || status === 404) {
      this.dialog.set(null);
      this.lists.set([]);
      if (status === 401) {
        this.auth.endSession();
        return;
      }
      if (error instanceof LocalSessionError) {
        this.loadError.set(
          'La connexion locale ne donne pas accès aux listes réelles. Utilisez le mode démonstration pour essayer cette page.',
        );
      } else if (status === 403) {
        this.loadError.set('Vous n’avez pas les droits nécessaires pour gérer les listes.');
      } else if (!reading && status === 404) {
        this.loadError.set('Cette liste n’existe plus. Actualisez les listes.');
      } else {
        this.loadError.set('Impossible de charger les listes. Réessayez dans quelques instants.');
      }
      return;
    }
    const messages: Record<number, string> = {
      409: 'Cette modification entre en conflit avec une liste existante. Vérifiez le nom ou actualisez les listes.',
      422: 'Les informations de la liste sont invalides. Vérifiez les champs.',
    };
    this.actionError.set(
      messages[status] ??
        'L’opération n’a pas pu être confirmée. Actualisez les listes avant de réessayer.',
    );
  }
}
