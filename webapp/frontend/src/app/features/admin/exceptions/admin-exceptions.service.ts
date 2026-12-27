import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, forkJoin, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminListsService, LocalSessionError } from '../lists/admin-lists.service';
import {
  DnsException,
  ExceptionData,
  ExceptionFields,
  readException,
  readExceptions,
  validId,
} from './admin-exceptions.model';

export abstract class AdminExceptionsService {
  abstract readonly demo: boolean;
  abstract load(): Observable<ExceptionData>;
  abstract create(fields: ExceptionFields): Observable<DnsException>;
  abstract update(id: number, change: Partial<ExceptionFields>): Observable<DnsException>;
  abstract remove(id: number): Observable<void>;
}

@Injectable()
export class HttpAdminExceptionsService extends AdminExceptionsService {
  readonly demo = false;
  private readonly auth = inject(AuthService);
  private readonly http = inject(HttpClient);
  private readonly lists = inject(AdminListsService);
  private readonly url = '/api/admin/exceptions';

  load() {
    return forkJoin({
      exceptions: this.request<DnsException[]>('GET').pipe(map(readExceptions)),
      lists: this.lists.getLists(),
    });
  }

  create(fields: ExceptionFields) {
    return this.request<DnsException>('POST', undefined, fields).pipe(
      map((item) => readException(item)),
    );
  }

  update(id: number, change: Partial<ExceptionFields>) {
    return this.request<DnsException>('PATCH', id, change).pipe(
      map((item) => readException(item, id)),
    );
  }

  remove(id: number) {
    return this.request<void>('DELETE', id);
  }

  private request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
    id?: number,
    body?: Partial<ExceptionFields>,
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
        return throwError(() => new Error('Identifiant d’exception invalide.'));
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
