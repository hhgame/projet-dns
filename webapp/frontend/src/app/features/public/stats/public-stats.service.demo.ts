import { Injectable } from '@angular/core';
import { map, Observable, timer } from 'rxjs';
import { PublicStats, toPublicStats } from './public-stats.model';

// Remplace le service HTTP uniquement pour la configuration Angular « demo ».
@Injectable({ providedIn: 'root' })
export class PublicStatsService {
  readonly demo = true;
  private refreshes = 0;

  getStats(): Observable<PublicStats | null> {
    return timer(400).pipe(
      map(() => {
        const step = this.refreshes++;
        const allowed = 106487 + step * 173;
        const blocked = 18345 + step * 27;
        return toPublicStats({
          total: allowed + blocked,
          allowed,
          blocked,
          active_lists: 8,
          total_domains: 362814,
        });
      }),
    );
  }
}
