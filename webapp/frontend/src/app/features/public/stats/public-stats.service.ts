import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { map, Observable } from 'rxjs';
import { PublicStats, PublicStatsResponse, toPublicStats } from './public-stats.model';

@Injectable({ providedIn: 'root' })
export class PublicStatsService {
  private readonly http = inject(HttpClient);
  readonly demo = false;

  getStats(): Observable<PublicStats | null> {
    return this.http
      .get<PublicStatsResponse | null>('/api/public/stats', {
        timeout: 10000,
        cache: 'no-store',
      })
      .pipe(map(toPublicStats));
  }
}
