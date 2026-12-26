import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { defer, map, Observable, throwError } from 'rxjs';
import { AuthService } from '../../../core/auth/auth.service';
import { AdminStatsResponse, DashboardStats, toDashboard } from './admin-stats.model';

export abstract class AdminStatsService {
  abstract readonly demo: boolean;
  abstract getStats(): Observable<DashboardStats | null>;
}

@Injectable()
export class HttpAdminStatsService extends AdminStatsService {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  readonly demo = false;

  getStats(): Observable<DashboardStats | null> {
    return defer(() => {
      const token = this.auth.adminToken();
      if (!token) return throwError(() => new HttpErrorResponse({ status: 401 }));

      return this.http
        .get<AdminStatsResponse | null>('/api/admin/stats', {
          headers: { Authorization: `Bearer ${token}` },
          cache: 'no-store',
          timeout: 10000,
        })
        .pipe(map(toDashboard));
    });
  }
}
