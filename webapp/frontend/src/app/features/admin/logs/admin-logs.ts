import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { catchError, EMPTY, of, Subject, switchMap, timer } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import {
  dayBoundary,
  LogAction,
  LogOrder,
  LogsPage,
  LogsQuery,
  pageSize,
  logRow,
} from './admin-logs.model';
import { AdminLogsService, SimulatedSessionError } from './admin-logs.service';
import { downloadLogs } from './logs-csv';
import { LogsTable } from './logs-table';

@Component({
  selector: 'app-admin-logs',
  imports: [Icon, ReactiveFormsModule, LogsTable],
  templateUrl: './admin-logs.html',
  styleUrl: './admin-logs.css',
})
export class AdminLogs implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly service = inject(AdminLogsService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly loads = new Subject<number>();
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly filters = inject(FormBuilder).nonNullable.group({
    ip: '',
    domain: '',
    group_name: '',
    action: '' as LogAction | '',
    from: '',
    to: '',
  });
  protected readonly order = signal<LogOrder>('desc');
  protected readonly page = signal(1);
  protected readonly result = signal<LogsPage | null>(null);
  protected readonly rows = computed(() => this.result()?.items.map(logRow) ?? []);
  protected readonly pages = computed(() => Math.ceil((this.result()?.total ?? 0) / pageSize));
  protected readonly offset = computed(() => (this.page() - 1) * pageSize);
  protected readonly updatedAt = signal('');
  protected readonly loading = signal(false);
  protected readonly filtered = signal(false);
  protected readonly invalidPeriod = signal(false);
  protected readonly error = signal('');
  protected readonly exportError = signal(false);
  protected readonly count = new Intl.NumberFormat('fr-FR').format;

  ngOnInit(): void {
    // Chaque saisie annule immédiatement la lecture précédente, même pendant le délai de frappe.
    this.loads
      .pipe(
        switchMap((delay) => {
          this.error.set('');
          this.exportError.set(false);
          const f = this.filters.getRawValue();
          this.filtered.set(Object.values(f).some((value) => value.trim()));
          const invalidDate = [f.from, f.to].some((day) => day && !/^\d{4}-\d{2}-\d{2}$/.test(day));
          this.invalidPeriod.set(invalidDate || (!!f.from && !!f.to && f.from > f.to));
          if (this.invalidPeriod()) {
            this.clearResults();
            return EMPTY;
          }
          this.loading.set(true);
          const query: LogsQuery = {
            offset: this.offset(),
            order: this.order(),
            ip: f.ip.trim(),
            domain: f.domain.trim(),
            group_name: f.group_name.trim(),
            action: f.action,
            from: dayBoundary(f.from),
            to: dayBoundary(f.to, true),
          };
          return (delay ? timer(delay) : of(0)).pipe(
            switchMap(() => this.service.getLogs(query)),
            switchMap((data) => {
              // La rétention des journaux peut avoir supprimé la page demandée.
              if (query.offset && !data.items.length) {
                this.page.set(1);
                return this.service.getLogs({ ...query, offset: 0 });
              }
              return of(data);
            }),
            catchError((error: unknown) => {
              this.handleError(error);
              return EMPTY;
            }),
          );
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((data) => {
        this.result.set(data);
        this.updatedAt.set(new Date().toLocaleTimeString('fr-FR'));
        this.loading.set(false);
      });

    this.filters.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.page.set(1);
      this.loads.next(300);
    });
    this.refresh();
  }

  protected refresh(): void {
    if (!this.loading()) this.loads.next(0);
  }

  protected reset(): void {
    this.filters.reset({}, { emitEvent: false });
    this.page.set(1);
    this.loads.next(0);
  }

  protected sort(): void {
    this.order.update((order) => (order === 'desc' ? 'asc' : 'desc'));
    this.page.set(1);
    this.refresh();
  }

  protected goTo(page: number, results: HTMLElement): void {
    if (this.loading() || page < 1 || page > this.pages()) return;
    this.page.set(page);
    this.refresh();
    results.focus({ preventScroll: true });
    results.scrollIntoView?.({ block: 'start' });
  }

  protected exportPage(): void {
    if (this.loading() || !this.rows().length) return;
    if (!this.auth.hasAdminAccess()) {
      this.clearResults();
      this.auth.endSession();
      return;
    }
    this.exportError.set(false);
    try {
      downloadLogs(this.rows());
    } catch {
      this.exportError.set(true);
    }
  }

  private clearResults(): void {
    this.result.set(null);
    this.updatedAt.set('');
    this.loading.set(false);
  }

  private handleError(error: unknown): void {
    this.clearResults();
    if (error instanceof SimulatedSessionError) {
      this.error.set(
        'La connexion locale ne donne pas accès aux journaux réels. Utilisez le mode démonstration pour consulter les exemples.',
      );
      return;
    }
    const status = error instanceof HttpErrorResponse ? error.status : 0;
    if (status === 401) {
      this.auth.endSession();
      return;
    }
    this.error.set(
      status === 403
        ? 'Vous n’avez pas les droits nécessaires pour consulter les journaux DNS.'
        : 'Impossible de charger les journaux DNS. Réessayez dans quelques instants.',
    );
  }
}
