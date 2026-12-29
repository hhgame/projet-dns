import { Injectable, Provider } from '@angular/core';
import { map, timer } from 'rxjs';
import { AdminStatsService } from './admin-stats.service';
import { toDashboard } from './admin-stats.model';

// La simulation est chargée avec le fournisseur d’authentification local.
const traffic = [
  25, 16, 11, 9, 8, 12, 21, 43, 76, 91, 83, 105, 69, 61, 87, 97, 80, 72, 50, 39, 55, 42, 37, 27,
];
const denials = [9, 5, 6, 3, 5, 3, 6, 7, 9, 15, 11, 22, 12, 8, 9, 16, 12, 23, 8, 7, 11, 6, 7, 5];

function distribute(total: number, weights: number[]): number[] {
  const sum = weights.reduce((n, weight) => n + weight, 0);
  const values = weights.map((weight) => Math.floor((total * weight) / sum));
  const remainder = total - values.reduce((n, value) => n + value, 0);
  return values.map((value, i) => value + (i < remainder ? 1 : 0));
}

@Injectable()
export class DemoAdminStatsService extends AdminStatsService {
  readonly demo = true;
  private refreshes = 0;

  getStats() {
    return timer(350).pipe(
      map(() => {
        const now = Date.now();
        const step = this.refreshes++;
        const allowed = 106487 + 173 * step;
        const blocked = 18345 + 27 * step;
        const a = distribute(allowed, traffic);
        const b = distribute(blocked, denials);
        const hour = 3600000;
        const firstHour = new Date(now - 24 * hour).getHours();
        const timeline = Array.from({ length: 24 }, (_, i) => {
          const start = new Date(now - (24 - i) * hour);
          const index = (firstHour + i) % 24;
          return { timestamp: start.toISOString(), allowed: a[index], blocked: b[index] };
        });

        return toDashboard({
          total: allowed + blocked,
          allowed,
          blocked,
          total_clients: 126,
          total_groups: 6,
          active_lists: 8,
          timeline,
          top_blocked: [
            { domain: 'publicite.medias.example', hits: 3218 + step },
            { domain: 'traceur.actualites.example', hits: 2456 },
            { domain: 'mesure.video.example', hits: 1892 },
            { domain: 'bannieres.jeux.example', hits: 1259 },
            { domain: 'collecte.social.example', hits: 946 },
          ],
          top_clients: [
            { client_ip: '192.0.2.18', total: 8614 + 8 * step, blocked: 1290 },
            { client_ip: '192.0.2.35', total: 7352, blocked: 1182 },
            { client_ip: '192.0.2.64', total: 6311, blocked: 906 },
            { client_ip: '192.0.2.11', total: 4862, blocked: 773 },
            { client_ip: '192.0.2.29', total: 3921, blocked: 425 },
          ],
          recent_queries: [
            {
              timestamp: new Date(now - 2000).toISOString(),
              client_ip: '192.0.2.18',
              domain: 'cours.campus.example',
              qtype: 'AAAA',
              action: 'ALLOWED',
            },
            {
              timestamp: new Date(now - 4000).toISOString(),
              client_ip: '192.0.2.35',
              domain: 'publicite.medias.example',
              qtype: 'A',
              action: 'BLOCKED',
            },
            {
              timestamp: new Date(now - 7000).toISOString(),
              client_ip: '192.0.2.64',
              domain: 'bibliotheque.example',
              qtype: 'A',
              action: 'ALLOWED',
            },
            {
              timestamp: new Date(now - 11000).toISOString(),
              client_ip: '192.0.2.74',
              domain: 'traceur.actualites.example',
              qtype: 'HTTPS',
              action: 'BLOCKED',
            },
            {
              timestamp: new Date(now - 15000).toISOString(),
              client_ip: '192.0.2.29',
              domain: 'portail.campus.example',
              qtype: 'A',
              action: 'ALLOWED',
            },
          ],
        });
      }),
    );
  }
}

export const adminStatsProvider: Provider = {
  provide: AdminStatsService,
  useClass: DemoAdminStatsService,
};
