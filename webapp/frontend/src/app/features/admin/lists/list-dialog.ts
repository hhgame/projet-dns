import {
  AfterViewInit,
  Component,
  ElementRef,
  input,
  inject,
  OnDestroy,
  OnInit,
  output,
  viewChild,
} from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Icon } from '../../../shared/icon/icon';
import { DnsList, ListFields, ListType, remoteUrl, SourceType } from './admin-lists.model';

export type ListDialogState =
  { kind: 'create'; item: null } | { kind: 'edit' | 'delete'; item: DnsList };

@Component({
  selector: 'app-list-dialog',
  imports: [ReactiveFormsModule, Icon],
  templateUrl: './list-dialog.html',
  styleUrl: './list-dialog.css',
})
export class ListDialog implements OnInit, AfterViewInit, OnDestroy {
  readonly state = input.required<ListDialogState>();
  readonly lists = input.required<readonly DnsList[]>();
  readonly busy = input.required<boolean>();
  readonly error = input.required<string>();
  readonly dismissed = output<void>();
  readonly saved = output<ListFields>();
  readonly confirmed = output<void>();
  private readonly modal = viewChild.required<ElementRef<HTMLDialogElement>>('modal');
  private readonly fb = inject(FormBuilder).nonNullable;
  protected readonly form = this.fb.group(
    {
      name: ['', [Validators.required, Validators.pattern(/\S/)]],
      list_type: this.fb.control<ListType>('blacklist'),
      source_type: this.fb.control<SourceType>('local'),
      source_url: '',
      enabled: true,
    },
    {
      validators: (group) =>
        group.value.source_type === 'remote' && !remoteUrl(group.value.source_url.trim())
          ? { remoteUrl: true }
          : null,
    },
  );
  protected readonly fields = this.form.controls;

  ngOnInit(): void {
    const item = this.state().item;
    this.fields.name.addValidators((control) => {
      const name = control.value.trim();
      return this.lists().some((other) => other.id !== item?.id && other.name === name)
        ? { duplicate: true }
        : null;
    });
    if (item) {
      this.form.reset({ ...item, source_url: item.source_url ?? '' });
    }
  }

  ngAfterViewInit(): void {
    this.modal().nativeElement.showModal();
  }

  ngOnDestroy(): void {
    this.modal().nativeElement.close();
  }

  protected cancel(): void {
    if (!this.busy()) this.dismissed.emit();
  }

  protected submit(): void {
    if (this.busy()) return;
    this.form.markAllAsTouched();
    if (this.form.invalid) {
      const field = this.fields.name.invalid ? '#list-name' : '#source-url';
      this.modal().nativeElement.querySelector<HTMLInputElement>(field)?.focus();
      return;
    }
    const { name, list_type, source_type, source_url, enabled } = this.form.getRawValue();
    this.saved.emit({
      name: name.trim(),
      list_type,
      source_type,
      enabled,
      source_url: source_type === 'remote' ? source_url.trim() : null,
    });
  }
}
