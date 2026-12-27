import {
  AfterViewInit,
  Component,
  ElementRef,
  inject,
  input,
  OnDestroy,
  OnInit,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { Icon } from '../../../shared/icon/icon';
import { DnsList } from '../lists/admin-lists.model';
import { normalizeDomain } from '../lists/domains/domains.model';
import { DnsException, ExceptionFields, sameException } from './admin-exceptions.model';

export type ExceptionDialogState =
  { kind: 'create'; item: null } | { kind: 'edit' | 'delete'; item: DnsException };

@Component({
  selector: 'app-exception-dialog',
  imports: [ReactiveFormsModule, Icon],
  templateUrl: './exception-dialog.html',
  styleUrl: '../lists/list-dialog.css',
})
export class ExceptionDialog implements OnInit, AfterViewInit, OnDestroy {
  readonly state = input.required<ExceptionDialogState>();
  readonly blacklists = input.required<readonly DnsList[]>();
  readonly exceptions = input.required<readonly DnsException[]>();
  readonly busy = input.required<boolean>();
  readonly error = input.required<string>();
  readonly saved = output<ExceptionFields>();
  readonly confirmed = output<void>();
  readonly dismissed = output<void>();
  private readonly modal = viewChild.required<ElementRef<HTMLDialogElement>>('modal');
  protected readonly form = inject(FormBuilder).nonNullable.group({ domain: '', scope: '' });
  protected readonly domainError = signal('');
  protected readonly scopeError = signal('');

  ngOnInit() {
    const item = this.state().item;
    if (item)
      this.form.reset({
        domain: item.domain,
        scope: item.list_id === null ? 'global' : String(item.list_id),
      });
  }

  ngAfterViewInit() {
    this.modal().nativeElement.showModal();
  }
  ngOnDestroy() {
    this.modal().nativeElement.close();
  }

  protected cancel() {
    if (!this.busy()) this.dismissed.emit();
  }

  protected target(id: number | null): string {
    if (id === null) return 'toutes les blacklists';
    const list = this.blacklists().find((l) => l.id === id);
    return list ? 'la blacklist « ' + list.name + ' »' : 'la liste n° ' + id;
  }

  protected submit() {
    if (this.busy()) return;
    const { domain, scope } = this.form.getRawValue();
    const name = normalizeDomain(domain);
    const list_id = scope === 'global' ? null : Number(scope);
    const current = this.state().item;
    this.domainError.set('');
    this.scopeError.set('');
    if (!name) {
      this.domainError.set('Saisissez un domaine valide, sans URL, espace ni caractère générique.');
    } else if (list_id !== null && !this.blacklists().some((l) => l.id === list_id)) {
      this.scopeError.set('Choisissez une portée globale ou une blacklist existante.');
    } else if (
      this.exceptions().some(
        (i) => i.id !== current?.id && sameException(i, { domain: name, list_id }),
      )
    ) {
      this.domainError.set('Une exception existe déjà pour ce domaine et cette portée.');
    } else {
      const normalized = { domain: name, list_id };
      if (current && sameException(current, normalized)) this.cancel();
      else this.saved.emit(normalized);
      return;
    }
    const selector = this.domainError() ? '#exception-domain' : '#exception-scope';
    this.modal().nativeElement.querySelector<HTMLElement>(selector)?.focus();
  }
}
