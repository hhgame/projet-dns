import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, forkJoin, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { validId } from '../groups/admin-groups.model';
import { AdminGroupsService } from '../groups/admin-groups.service';
import { LocalSessionError } from '../lists/admin-lists.service';
import {
  DnsClient,
  ClientData,
  ClientFields,
  readClient,
  readClients,
} from './admin-clients.model';

export abstract class AdminClientsService {
  abstract readonly demo: boolean;
  abstract load(): Observable<ClientData>;
  abstract create(fields: ClientFields): Observable<DnsClient>;
  abstract update(id: number, change: Partial<ClientFields>): Observable<DnsClient>;
  abstract remove(id: number): Observable<void>;
}

@Injectable()
export class HttpAdminClientsService extends AdminClientsService {
  readonly demo = false;
  private readonly auth = inject(AuthService);
  private readonly http = inject(HttpClient);
  private readonly groups = inject(AdminGroupsService);
  private readonly url = '/api/admin/clients';

  load() {
    return forkJoin({
      clients: this.request<DnsClient[]>('GET').pipe(map(readClients)),
      groups: this.groups.getGroups(),
    }).pipe(
      map((data) => {
        const ids = new Set(data.groups.map((group) => group.id));
        if (data.clients.some((client) => !ids.has(client.group_id)))
          throw new Error('Groupe du client inconnu.');
        return data;
      }),
    );
  }

  create(fields: ClientFields) {
    return this.request<DnsClient>('POST', undefined, fields).pipe(map((item) => readClient(item)));
  }

  update(id: number, change: Partial<ClientFields>) {
    return this.request<DnsClient>('PATCH', id, change).pipe(map((item) => readClient(item, id)));
  }

  remove(id: number) {
    return this.request<void>('DELETE', id);
  }

  private request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
    id?: number,
    body?: Partial<ClientFields>,
  ) {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token)
        return throwError(() =>
          this.auth.hasAdminAccess()
            ? new LocalSessionError()
            : new HttpErrorResponse({ status: 401 }),
        );
      if ((method === 'PATCH' || method === 'DELETE') && (id === undefined || !validId(id))) {
        return throwError(() => new Error('Identifiant de client invalide.'));
      }
      return this.http.request<T>(method, id === undefined ? this.url : this.url + '/' + id, {
        body,
        headers: { Authorization: `Bearer ${token}` },
        cache: 'no-store',
        timeout: 10000,
      });
    });
  }
}
