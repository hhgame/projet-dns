import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  computed,
  DestroyRef,
  inject,
  input,
  OnInit,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, EMPTY, finalize, Observable, of, Subject, switchMap, timer } from 'rxjs';
import { Theme } from '../../../../core/theme';
import { Icon } from '../../../../shared/icon/icon';
import { DnsList } from '../admin-lists.model';
import { AdminListsService } from '../admin-lists.service';
import { DomainImport } from './domain-import';
import { DomainPage, domainsPerPage, ListDomain, normalizeDomain } from './domains.model';

@Component({
  selector: 'app-list-domains',
  imports: [Icon, DomainImport],
  templateUrl: './list-domains.html',
  styleUrl: './list-domains.css',
})
export class ListDomains implements OnInit {
  readonly list = input.required<DnsList>();
  readonly changed = output<DnsList>();
  readonly denied = output<HttpErrorResponse>();
  readonly back = output<void>();
  private readonly service = inject(AdminListsService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly reads = new Subject<number>();
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  protected readonly search = signal('');
  protected readonly page = signal(1);
  protected readonly result = signal<DomainPage | null>(null);
  protected readonly pages = computed(() =>
    Math.ceil((this.result()?.total ?? 0) / domainsPerPage),
  );
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly busy = computed(() => this.saving() || this.loading());
  protected readonly readError = signal(false);
  protected readonly message = signal('');
  protected readonly error = signal('');
  protected readonly inputError = signal('');
  protected readonly entry = signal('');
  protected readonly removing = signal<ListDomain | null>(null);
  protected readonly importing = signal(false);

  ngOnInit(): void {
    this.reads
      .pipe(
        switchMap((delay) => {
          this.loading.set(true);
          this.readError.set(false);
          this.removing.set(null);
          this.error.set('');
          const term = this.search().trim();
          const offset = (this.page() - 1) * domainsPerPage;
          const read = (start: number) => this.service.getDomains(this.list().id, term, start);
          return (delay ? timer(delay) : of(0)).pipe(
            switchMap(() => read(offset)),
            switchMap((data) => {
              if (offset > 0 && !data.items.length) {
                this.page.set(1);
                return read(0);
              }
              return of(data);
            }),
            catchError((error: unknown) => {
              this.result.set(null);
              this.readError.set(true);
              this.failure(error, true);
              return EMPTY;
            }),
            finalize(() => this.loading.set(false)),
          );
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((data) => {
        this.result.set(data);
        if (!this.search().trim() && data.total !== this.list().domain_count) {
          this.changed.emit({ ...this.list(), domain_count: data.total });
        }
      });
    this.reads.next(0);
  }

  protected filter(term: string): void {
    this.message.set('');
    this.search.set(term);
    this.page.set(1);
    this.reads.next(term ? 250 : 0);
  }

  protected goTo(page: number): void {
    if (this.busy() || page < 1 || page > this.pages()) return;
    this.page.set(page);
    this.reads.next(0);
  }

  protected retry(): void {
    this.reads.next(0);
  }

  protected add(): void {
    if (this.busy() || this.readError()) return;
    this.removing.set(null);
    const value = this.entry().trim();
    const name = normalizeDomain(value);
    this.error.set('');
    this.message.set('');
    if (!name) {
      this.inputError.set(
        'Saisissez un nom de domaine valide, sans URL, espace ni caractère générique.',
      );
      return;
    }
    if (this.result()?.items.some((row) => row.domain === name)) {
      this.inputError.set('Ce domaine appartient déjà à cette liste.');
      return;
    }
    this.inputError.set('');
    this.write(this.service.addDomain(this.list().id, value), () => {
      this.entry.set('');
      this.page.set(1);
      this.search.set('');
      this.message.set(`Domaine « ${value} » ajouté.`);
    });
  }

  protected remove(): void {
    const row = this.removing();
    if (!row || this.busy()) return;
    this.write(this.service.removeDomain(this.list().id, row.id), () => {
      if (this.page() > 1 && this.result()?.items.length === 1) this.page.update((n) => n - 1);
      this.message.set(`Domaine « ${row.domain} » retiré.`);
    });
  }

  protected imported(updated: DnsList): void {
    this.importing.set(false);
    this.changed.emit(updated);
    this.entry.set('');
    this.inputError.set('');
    this.search.set('');
    this.page.set(1);
    this.message.set(
      `Import terminé. ${this.count(updated.domain_count)} ${updated.domain_count === 1 ? 'domaine importé' : 'domaines importés'} dans « ${updated.name} ».`,
    );
    this.reads.next(0);
  }

  private write(operation: Observable<DnsList>, success: () => void): void {
    this.saving.set(true);
    this.error.set('');
    this.message.set('');
    this.inputError.set('');
    operation
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (updated) => {
          this.changed.emit(updated);
          success();
          this.reads.next(0);
        },
        error: (error: unknown) => this.failure(error, false),
      });
  }

  private failure(error: unknown, reading: boolean): void {
    const status = error instanceof HttpErrorResponse ? error.status : 0;
    if (error instanceof HttpErrorResponse && (status === 401 || status === 403)) {
      this.denied.emit(error);
    } else if (reading) {
      this.error.set('Impossible de charger les domaines de cette liste.');
    } else if (status === 409 && !this.removing()) {
      this.inputError.set('Ce domaine appartient déjà à cette liste.');
    } else if (status === 422 && !this.removing()) {
      this.inputError.set('Le serveur a refusé ce nom de domaine. Vérifiez la saisie.');
    } else {
      this.removing.set(null);
      this.error.set(
        status === 404
          ? 'La liste ou le domaine n’existe plus.'
          : 'La modification n’a pas pu être confirmée. Actualisez les domaines.',
      );
    }
  }
}
