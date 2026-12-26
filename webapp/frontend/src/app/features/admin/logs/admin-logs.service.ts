import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { LogsPage, LogsQuery, pageSize, readPage } from './admin-logs.model';

export abstract class AdminLogsService {
  abstract readonly demo: boolean;
  abstract getLogs(query: LogsQuery): Observable<LogsPage>;
}

export class SimulatedSessionError extends Error {}

@Injectable()
export class HttpAdminLogsService extends AdminLogsService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  readonly demo = false;

  getLogs(query: LogsQuery): Observable<LogsPage> {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token) {
        return throwError(() =>
          this.auth.hasAdminAccess()
            ? new SimulatedSessionError()
            : new HttpErrorResponse({ status: 401 }),
        );
      }
      let params = new HttpParams()
        .set('limit', pageSize)
        .set('offset', query.offset)
        .set('order', query.order);
      for (const key of ['ip', 'domain', 'group_name', 'action', 'from', 'to'] as const) {
        if (query[key]) params = params.set(key, query[key]);
      }
      return this.http
        .get<LogsPage | null>('/api/admin/logs', {
          headers: { Authorization: `Bearer ${token}` },
          params,
          cache: 'no-store',
          timeout: 10000,
        })
        .pipe(map((data) => readPage(data, query.offset)));
    });
  }
}
