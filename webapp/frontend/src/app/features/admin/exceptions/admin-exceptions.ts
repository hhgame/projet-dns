import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import { LocalSessionError } from '../lists/admin-lists.service';
import { DnsList } from '../lists/admin-lists.model';
import { normalizeDomain } from '../lists/domains/domains.model';
import { DnsException, ExceptionFields } from './admin-exceptions.model';
import { AdminExceptionsService } from './admin-exceptions.service';
import { ExceptionDialog, ExceptionDialogState } from './exception-dialog';

@Component({
  selector: 'app-admin-exceptions',
  imports: [Icon, ExceptionDialog],
  templateUrl: './admin-exceptions.html',
  styleUrls: ['../lists/admin-lists.css', './admin-exceptions.css'],
})
export class AdminExceptions implements OnInit {
  private readonly service = inject(AdminExceptionsService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly loadError = signal('');
  protected readonly actionError = signal('');
  protected readonly notice = signal('');
  protected readonly dialog = signal<ExceptionDialogState | null>(null);
  protected readonly items = signal<readonly DnsException[]>([]);
  protected readonly blacklists = signal<readonly DnsList[]>([]);
  protected readonly byId = computed(
    () => new Map(this.blacklists().map((list) => [list.id, list])),
  );
  protected readonly term = signal('');
  protected readonly scope = signal('');
  protected readonly listFilter = signal('');
  protected readonly visible = computed(() => {
    const term = this.term().trim().toLowerCase();
    const normalized = term && normalizeDomain(term);
    const id = this.listFilter();
    const scope = this.scope();
    return this.items().filter((item) => {
      if (scope === 'global' && item.list_id !== null) return false;
      if (scope === 'specific' && item.list_id === null) return false;
      if (id && item.list_id !== Number(id)) return false;
      return (
        !term ||
        item.domain.includes(term) ||
        (!!normalized && item.domain.includes(normalized)) ||
        (item.list_id !== null && this.byId().get(item.list_id)?.name.toLowerCase().includes(term))
      );
    });
  });

  ngOnInit() {
    this.load();
  }

  protected load() {
    if (this.loading() || this.saving()) return;
    this.loading.set(true);
    this.loadError.set('');
    this.actionError.set('');
    this.notice.set('');
    this.service
      .load()
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: ({ exceptions, lists }) => {
          this.blacklists.set(lists.filter((l) => l.list_type === 'blacklist'));
          this.items.set(exceptions);
          if (!this.byId().has(Number(this.listFilter()))) this.listFilter.set('');
        },
        error: (err: unknown) => this.failure(err, true),
      });
  }

  protected reset() {
    this.term.set('');
    this.scope.set('');
    this.listFilter.set('');
  }

  protected show(state: ExceptionDialogState | null) {
    if (this.saving() || this.loading()) return;
    this.dialog.set(state);
    this.actionError.set('');
    this.notice.set('');
  }

  protected save(fields: ExceptionFields) {
    const state = this.dialog();
    if (!state || state.kind === 'delete') return;
    if (state.kind === 'create') {
      this.write(this.service.create(fields), (item) => {
        this.items.update((rows) => [...rows, item]);
        this.reset();
        return 'Exception créée pour « ' + item.domain + ' ».';
      });
    } else {
      const old = state.item;
      const change = {
        ...(old.domain !== fields.domain ? { domain: fields.domain } : {}),
        ...(old.list_id !== fields.list_id ? { list_id: fields.list_id } : {}),
      };
      this.write(this.service.update(old.id, change), (item) => {
        this.items.update((rows) => rows.map((row) => (row.id === item.id ? item : row)));
        if (!this.visible().includes(item)) this.reset();
        return 'Exception modifiée pour « ' + item.domain + ' ».';
      });
    }
  }

  protected remove() {
    const state = this.dialog();
    if (state?.kind !== 'delete') return;
    this.write(this.service.remove(state.item.id), () => {
      this.items.update((rows) => rows.filter((i) => i.id !== state.item.id));
      return 'Exception supprimée pour « ' + state.item.domain + ' ».';
    });
  }

  private write<T>(operation: Observable<T>, apply: (result: T) => string) {
    if (this.saving() || this.loading()) return;
    this.saving.set(true);
    this.actionError.set('');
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
        error: (err: unknown) => this.failure(err, false),
      });
  }

  private failure(err: unknown, reading: boolean) {
    const status = err instanceof HttpErrorResponse ? err.status : 0;
    if (reading || [401, 403, 404].includes(status)) {
      this.items.set([]);
      this.blacklists.set([]);
      this.dialog.set(null);
      if (status === 401) {
        this.auth.endSession();
        return;
      }
      if (err instanceof LocalSessionError) {
        this.loadError.set(
          'Utilisez le mode démonstration pour essayer cette page avec une session locale.',
        );
      } else if (status === 403) {
        this.loadError.set('Vous n’avez pas les droits nécessaires pour gérer les exceptions.');
      } else if (!reading && status === 404) {
        this.loadError.set('L’exception ou sa blacklist n’existe plus. Actualisez les données.');
      } else {
        this.loadError.set(
          'Impossible de charger les exceptions et les listes. Réessayez dans quelques instants.',
        );
      }
      return;
    }
    const messages: Record<number, string> = {
      409: 'Une exception existe déjà pour ce domaine et cette portée.',
      422: 'Le domaine ou la portée a été refusé. Vérifiez le nom et la blacklist.',
    };
    this.actionError.set(
      messages[status] ??
        'La modification n’a pas pu être confirmée. Actualisez les exceptions avant de réessayer.',
    );
  }
}
