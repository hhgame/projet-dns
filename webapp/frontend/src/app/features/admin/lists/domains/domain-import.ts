import { HttpErrorResponse } from '@angular/common/http';
import {
  AfterViewInit,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  input,
  OnDestroy,
  output,
  signal,
  viewChild,
  computed,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Subscription } from 'rxjs';
import { Icon } from '../../../../shared/icon/icon';
import { DnsList } from '../admin-lists.model';
import { AdminListsService } from '../admin-lists.service';
import { ImportPreview } from './domains.model';

@Component({
  selector: 'app-domain-import',
  imports: [Icon],
  templateUrl: './domain-import.html',
  styleUrl: './domain-import.css',
})
export class DomainImport implements AfterViewInit, OnDestroy {
  readonly list = input.required<DnsList>();
  readonly imported = output<DnsList>();
  readonly dismissed = output<void>();
  readonly denied = output<HttpErrorResponse>();
  private readonly modal = viewChild.required<ElementRef<HTMLDialogElement>>('modal');
  private readonly service = inject(AdminListsService);
  private readonly destroyRef = inject(DestroyRef);
  private analysis?: Subscription;
  protected file?: File;
  protected readonly demo = this.service.demo;
  protected readonly preview = signal<ImportPreview | null>(null);
  protected readonly selectedGroup = signal(0);
  protected readonly group = computed(() =>
    this.preview()?.groups.find((g) => g.id === this.selectedGroup()),
  );
  protected readonly loading = signal(false);
  protected readonly confirming = signal(false);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly count = new Intl.NumberFormat('fr-FR').format;
  protected readonly ready = computed(() => {
    const data = this.preview();
    return !!data && data.valid_count > 0 && !data.error_count && !!this.group() && !this.saving();
  });

  ngAfterViewInit(): void {
    this.modal().nativeElement.showModal();
  }

  ngOnDestroy(): void {
    this.modal().nativeElement.close();
  }

  protected cancel(): void {
    if (!this.saving()) this.dismissed.emit();
  }

  protected analyze(file: File | undefined): void {
    if (this.saving()) return;
    this.analysis?.unsubscribe();
    this.file = file;
    this.confirming.set(false);
    this.selectedGroup.set(0);
    this.preview.set(null);
    this.error.set('');
    if (!file) return;
    if (!file.size) {
      this.error.set('Le fichier est vide. La liste reste inchangée.');
      return;
    }
    this.loading.set(true);
    this.analysis = this.service
      .previewImport(this.list(), file)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loading.set(false)),
      )
      .subscribe({
        next: (result) => {
          this.preview.set(result);
          if (result.groups.length === 1) this.selectedGroup.set(result.groups[0].id);
        },
        error: (error: unknown) => this.failure(error, false),
      });
  }

  protected replace(): void {
    const group = this.group();
    if (!this.confirming() || !this.file || !group || !this.ready()) return;
    this.saving.set(true);
    this.service
      .replaceDomains(this.list(), this.file, group.id)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.saving.set(false)),
      )
      .subscribe({
        next: (updated) => this.imported.emit(updated),
        error: (error: unknown) => this.failure(error, true),
      });
  }

  private failure(error: unknown, writing: boolean): void {
    if (error instanceof HttpErrorResponse && [401, 403].includes(error.status)) {
      this.denied.emit(error);
      return;
    }
    this.preview.set(null);
    this.confirming.set(false);
    const messages: Record<number, string> = {
      404: 'Cette liste n’existe plus. Revenez aux listes et actualisez.',
      409: 'La liste ou le groupe a changé. Vérifiez la liste avant de recommencer.',
      413: 'Le fichier dépasse la taille acceptée par le serveur.',
      422: 'Le fichier ou le groupe a été refusé. Vérifiez le format et la compatibilité avec la liste.',
    };
    const status = error instanceof HttpErrorResponse ? error.status : 0;
    this.error.set(
      messages[status] ??
        (writing
          ? 'L’import n’a pas pu être confirmé. Actualisez les listes avant de réessayer.'
          : 'Impossible d’analyser le fichier. Sélectionnez à nouveau un fichier texte UTF-8.'),
    );
  }
}
