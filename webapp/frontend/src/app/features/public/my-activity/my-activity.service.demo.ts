import { Injectable } from '@angular/core';
import { map, Observable, timer } from 'rxjs';
import { ActivityResponse, PersonalActivity, toActivity } from './activity.model';

// Données réservées à la configuration Angular « demo ».
const domains = [
  'portail.campus.example',
  'cours.campus.example',
  'cdn.medias.example',
  'publicite.medias.example',
  'webmail.campus.example',
  'bibliotheque.example',
  'api.agenda.example',
  'images.campus.example',
  'traceur.actualites.example',
  'docs.reseau.example',
  'messagerie.example',
  'actualites.example',
] as const;

@Injectable({ providedIn: 'root' })
export class MyActivityService {
  readonly demo = true;
  private readonly logs: ActivityResponse['logs'][number][] = [];
  private nextId = 0;

  getActivity(): Observable<PersonalActivity | null> {
    return timer(350).pipe(
      map(() => {
        const now = Date.now();
        const logs = this.logs;
        // À l’actualisation, les requêtes précédentes gardent leur horodatage.
        const additions = logs.length ? 1 : 64;
        for (let offset = additions - 1; offset >= 0; offset--) {
          const id = this.nextId++;
          const domain = domains[id % domains.length];
          logs.unshift({
            timestamp: new Date(now - offset * 47000).toISOString(),
            domain,
            qtype: ['A', 'AAAA', 'HTTPS', 'A', 'MX'][id % 5],
            action:
              domain.startsWith('publicite.') || domain.startsWith('traceur.')
                ? 'BLOCKED'
                : 'ALLOWED',
          });
        }
        if (logs.length > 100) logs.pop();
        const blocked = logs.filter((log) => log.action === 'BLOCKED').length;
        return toActivity({
          client_ip: '192.0.2.42',
          group_name: 'Étudiants',
          group_mode: 'blacklist',
          total: logs.length,
          allowed: logs.length - blocked,
          blocked,
          logs,
        });
      }),
    );
  }
}
