import { Injectable, Provider } from '@angular/core';
import { map, timer } from 'rxjs';
import { DnsLog, LogsQuery, pageSize } from './admin-logs.model';
import { AdminLogsService } from './admin-logs.service';

// Exemple réservé à la configuration demo. Les lignes restent stables entre deux pages.
function sampleLogs(now: number): DnsLog[] {
  const sources = [
    ['192.0.2.18', 'Personnel', 'cours.campus.example', 'AAAA', null],
    ['192.0.2.35', 'Étudiants', 'publicite.medias.example', 'A', 'Publicités'],
    ['192.0.2.64', 'Bibliothèque', 'bibliotheque.example', 'A', null],
    ['192.0.2.74', 'Invités', 'traceur.actualites.example', 'HTTPS', 'Traceurs'],
    ['192.0.2.29', 'Personnel', 'portail.campus.example', 'A', null],
    ['2001:db8::42', 'Étudiants', 'messagerie.example', 'MX', null],
    ['192.0.2.11', 'Invités', 'collecte.social.example', 'AAAA', 'Confidentialité'],
    ['192.0.2.18', 'Personnel', 'documents.campus.example', 'HTTPS', null],
    ['192.0.2.93', 'Kiosques', 'video.externe.example', 'A', null],
    ['192.0.2.35', 'Étudiants', 'depots.campus.example', 'A', null],
    ['192.0.2.64', 'Bibliothèque', 'catalogue.example', 'AAAA', null],
    ['192.0.2.29', 'Personnel', 'mesure.video.example', 'A', 'Traceurs'],
  ] as const;
  const seconds = [2, 4, 7, 11, 15, 21, 33, 38, 45, 59];
  const size = 137;
  return Array.from({ length: size }, (_, i) => {
    const [client_ip, group_name, domain, qtype, matched_list_name] = sources[i % sources.length];
    const restricted = group_name === 'Kiosques';
    const age = seconds[i] ?? (i - seconds.length + 1) * 4300;
    return {
      id: size - i,
      timestamp: new Date(now - age * 1000).toISOString(),
      client_ip,
      domain,
      qtype,
      group_name,
      matched_list_name,
      action: restricted || matched_list_name ? 'BLOCKED' : 'ALLOWED',
      reason: restricted
        ? 'whitelist:not-allowed'
        : matched_list_name
          ? 'blacklist:' + matched_list_name
          : 'allowed',
    };
  });
}

@Injectable()
export class DemoAdminLogsService extends AdminLogsService {
  readonly demo = true;
  private readonly logs = sampleLogs(Date.now());

  getLogs(query: LogsQuery) {
    return timer(250).pipe(
      map(() => {
        const includes = (value: string, filter: string) =>
          value.toLowerCase().includes(filter.toLowerCase());
        const rows = this.logs.filter(
          (item) =>
            includes(item.client_ip, query.ip) &&
            includes(item.domain, query.domain) &&
            includes(item.group_name, query.group_name) &&
            (!query.action || item.action === query.action) &&
            (!query.from || item.timestamp >= query.from) &&
            (!query.to || item.timestamp < query.to),
        );
        if (query.order === 'asc') rows.reverse();
        return { total: rows.length, items: rows.slice(query.offset, query.offset + pageSize) };
      }),
    );
  }
}

export const adminLogsProvider: Provider = {
  provide: AdminLogsService,
  useClass: DemoAdminLogsService,
};
