import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { Theme } from '../../../core/theme';
import { Icon } from '../../../shared/icon/icon';
import { LocalSessionError } from '../lists/admin-lists.service';
import { DnsGroup, DefaultGroupError } from '../groups/admin-groups.model';
import { DnsClient, ClientFields, normalizeIp } from './admin-clients.model';
import { AdminClientsService } from './admin-clients.service';
import { ClientDialog, ClientDialogState } from './client-dialog';

@Component({
  selector: 'app-admin-clients',
  imports: [Icon, ClientDialog],
  templateUrl: './admin-clients.html',
  styleUrls: ['../lists/admin-lists.css', './admin-clients.css'],
})
export class AdminClients implements OnInit {
  private readonly service = inject(AdminClientsService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly demo = this.service.demo;
  protected readonly dark = inject(Theme).darkMode;
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly loadError = signal('');
  protected readonly actionError = signal('');
  protected readonly notice = signal('');
  protected readonly dialog = signal<ClientDialogState | null>(null);

  protected readonly items = signal<readonly DnsClient[]>([]);
  protected readonly groups = signal<readonly DnsGroup[]>([]);
  protected readonly byId = computed(() => new Map(this.groups().map((g) => [g.id, g])));
  protected readonly defaultGroup = computed(() => this.groups().find((g) => g.is_default));
  protected readonly term = signal('');
  protected readonly groupFilter = signal('');
  protected readonly visible = computed(() => {
    const term = this.term().trim().toLowerCase();
    const address = normalizeIp(term);
    const id = Number(this.groupFilter());
    return this.items().filter(
      (item) =>
        (!id || item.group_id === id) &&
        (!term ||
          item.name.toLowerCase().includes(term) ||
          item.ip_address.includes(term) ||
          item.ip_address === address ||
          this.byId().get(item.group_id)?.name.toLowerCase().includes(term)),
    );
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
        next: ({ clients, groups }) => {
          this.groups.set(groups);
          this.items.set(clients);
          if (!this.byId().has(Number(this.groupFilter()))) this.groupFilter.set('');
        },
        error: (err: unknown) => this.failure(err, true),
      });
  }

  protected reset() {
    this.term.set('');
    this.groupFilter.set('');
  }

  protected show(state: ClientDialogState | null) {
    if (this.saving() || this.loading()) return;
    this.dialog.set(state);
    this.actionError.set('');
    this.notice.set('');
  }

  protected save(fields: ClientFields) {
    const state = this.dialog();
    if (!state || state.kind === 'delete') return;
    if (state.kind === 'create') {
      this.write(this.service.create(fields), (item) => {
        this.items.update((rows) => [...rows, item]);
        this.reset();
        return 'Client ajouté pour « ' + item.ip_address + ' ».';
      });
    } else {
      const old = state.item;
      const change = {
        ...(old.name !== fields.name ? { name: fields.name } : {}),
        ...(old.ip_address !== fields.ip_address ? { ip_address: fields.ip_address } : {}),
        ...(old.group_id !== fields.group_id ? { group_id: fields.group_id } : {}),
      };
      if (!Object.keys(change).length) {
        this.show(null);
        return;
      }
      this.write(this.service.update(old.id, change), (item) => {
        this.items.update((rows) => rows.map((row) => (row.id === item.id ? item : row)));
        if (!this.visible().includes(item)) this.reset();
        return 'Client modifié pour « ' + item.ip_address + ' ».';
      });
    }
  }

  protected remove() {
    const state = this.dialog();
    if (state?.kind !== 'delete') return;
    this.write(this.service.remove(state.item.id), () => {
      this.items.update((rows) => rows.filter((i) => i.id !== state.item.id));
      return 'Client supprimé pour « ' + state.item.ip_address + ' ».';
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
      this.groups.set([]);
      this.dialog.set(null);
      if (status === 401) {
        this.auth.endSession();
        return;
      }
      if (err instanceof DefaultGroupError) {
        this.loadError.set(
          'Le serveur doit définir un unique groupe par défaut. Vérifiez la configuration des groupes.',
        );
      } else if (err instanceof LocalSessionError) {
        this.loadError.set(
          'Utilisez le mode démonstration pour essayer cette page avec une session locale.',
        );
      } else if (status === 403) {
        this.loadError.set('Vous n’avez pas les droits nécessaires pour gérer les clients.');
      } else if (!reading && status === 404) {
        this.loadError.set('Le client ou son groupe n’existe plus. Actualisez les données.');
      } else {
        this.loadError.set(
          'Impossible de charger les clients et les groupes. Réessayez dans quelques instants.',
        );
      }
      return;
    }
    const messages: Record<number, string> = {
      409: 'Cette adresse IP est déjà enregistrée pour un autre client.',
      422: 'Vérifiez le nom, l’adresse IP et le groupe choisi.',
    };
    this.actionError.set(
      messages[status] ??
        'La modification n’a pas pu être confirmée. Actualisez les clients avant de réessayer.',
    );
  }
}
