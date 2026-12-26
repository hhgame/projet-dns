import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { DnsList, ListChange, ListFields, readList, readLists } from './admin-lists.model';

export abstract class AdminListsService {
  abstract readonly demo: boolean;
  abstract getLists(): Observable<readonly DnsList[]>;
  abstract create(fields: ListFields): Observable<DnsList>;
  abstract update(id: number, change: ListChange): Observable<DnsList>;
  abstract remove(id: number): Observable<void>;
}

export class LocalSessionError extends Error {}

@Injectable()
export class HttpAdminListsService extends AdminListsService {
  readonly demo = false;
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly url = '/api/admin/lists';

  getLists() {
    return this.request<DnsList[] | null>('GET').pipe(map(readLists));
  }

  create(fields: ListFields) {
    return this.request<DnsList>('POST', undefined, fields).pipe(map((item) => readList(item)));
  }

  update(id: number, change: ListChange) {
    return this.request<DnsList>('PATCH', id, change).pipe(map((item) => readList(item, id)));
  }

  remove(id: number) {
    return this.request<void>('DELETE', id);
  }

  private request<T>(method: 'GET' | 'POST' | 'PATCH' | 'DELETE', id?: number, body?: ListChange) {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token) {
        return throwError(() =>
          this.auth.hasAdminAccess()
            ? new LocalSessionError()
            : new HttpErrorResponse({ status: 401 }),
        );
      }
      const single = method === 'PATCH' || method === 'DELETE';
      if (single && (id === undefined || !Number.isSafeInteger(id) || id < 1)) {
        return throwError(() => new Error('Identifiant de liste invalide.'));
      }
      return this.http.request<T>(method, single ? this.url + '/' + id : this.url, {
        body,
        headers: { Authorization: `Bearer ${token}` },
        cache: 'no-store',
        timeout: 10000,
      });
    });
  }
}
