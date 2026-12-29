import { LogRow } from './admin-logs.model';

function csvField(value: string): string {
  // Neutraliser les débuts de formule, y compris après des espaces ou des caractères invisibles.
  const text = value.replace(/[\p{Cc}\p{Cf}\u2028\u2029]/gu, ' ').trim();
  const prefix = /^[=+@＝＋＠－-]/u.test(text) ? "'" : '';
  return '"' + prefix + text.replaceAll('"', '""') + '"';
}

export function logsCsv(rows: readonly LogRow[]): string {
  const fields = [
    [
      'Date',
      'Heure',
      'Adresse IP',
      'Domaine',
      'Type DNS',
      'Groupe',
      'Décision',
      'Liste de blocage',
    ],
    ...rows.map((r) => [r.date, r.time, r.ip, r.domain, r.type, r.group, r.decision, r.list]),
  ];
  return '\uFEFF' + fields.map((row) => row.map(csvField).join(';')).join('\r\n') + '\r\n';
}

export function downloadLogs(rows: readonly LogRow[]): void {
  const blob = new Blob([logsCsv(rows)], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = 'vigie-journaux-dns.csv';
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
