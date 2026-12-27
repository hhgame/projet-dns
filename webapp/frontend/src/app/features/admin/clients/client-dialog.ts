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
import { DnsGroup } from '../groups/admin-groups.model';
import { DnsClient, ClientFields, normalizeIp } from './admin-clients.model';

export type ClientDialogState =
  { kind: 'create'; item: null } | { kind: 'edit' | 'delete'; item: DnsClient };

@Component({
  selector: 'app-client-dialog',
  imports: [ReactiveFormsModule, Icon],
  templateUrl: './client-dialog.html',
  styleUrl: '../lists/list-dialog.css',
})
export class ClientDialog implements OnInit, AfterViewInit, OnDestroy {
  readonly state = input.required<ClientDialogState>();
  readonly groups = input.required<readonly DnsGroup[]>();
  readonly clients = input.required<readonly DnsClient[]>();
  readonly busy = input.required<boolean>();
  readonly error = input.required<string>();
  readonly saved = output<ClientFields>();
  readonly confirmed = output<void>();
  readonly dismissed = output<void>();
  private readonly modal = viewChild.required<ElementRef<HTMLDialogElement>>('modal');

  protected readonly form = inject(FormBuilder).nonNullable.group({
    name: '',
    ip_address: '',
    group_id: '',
  });
  protected readonly ipError = signal('');
  protected readonly groupError = signal('');
  protected get fallback() {
    return this.groups().find((g) => g.is_default);
  }

  ngOnInit() {
    const current = this.state().item;
    this.form.reset({
      name: current?.name ?? '',
      ip_address: current?.ip_address ?? '',
      group_id: String(current?.group_id ?? this.fallback?.id ?? ''),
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

  protected submit() {
    if (this.busy()) return;
    const values = this.form.getRawValue();
    const ip_address = normalizeIp(values.ip_address);
    const group_id = Number(values.group_id);
    const current = this.state().item;
    this.ipError.set('');
    this.groupError.set('');
    if (!ip_address) {
      this.ipError.set('Saisissez une adresse IPv4 ou IPv6 valide, sans masque ni port.');
    } else if (this.clients().some((c) => c.id !== current?.id && c.ip_address === ip_address)) {
      this.ipError.set('Cette adresse IP est déjà enregistrée pour un autre client.');
    } else if (!this.groups().some((g) => g.id === group_id)) {
      this.groupError.set('Choisissez un groupe existant.');
    } else {
      this.saved.emit({ name: values.name.trim(), ip_address, group_id });
      return;
    }
    const selector = this.ipError() ? '#client-ip' : '#client-group';
    this.modal().nativeElement.querySelector<HTMLElement>(selector)?.focus();
  }
}
