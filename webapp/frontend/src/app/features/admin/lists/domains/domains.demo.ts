import { HttpErrorResponse } from '@angular/common/http';
import { DnsList } from '../admin-lists.model';
import { initialGroups } from '../../groups/groups.demo';
import {
  domainsPerPage,
  ImportGroup,
  ImportIssue,
  ImportPreview,
  ListDomain,
  normalizeDomain,
} from './domains.model';

function isAddress(field: string): boolean {
  if (field.includes(':')) {
    const [address, scope, extra] = field.split('%');
    if (!/^[\da-f:.]+$/i.test(address) || scope === '' || extra !== undefined) return false;
    try {
      new URL('http://[' + address + ']');
      return true;
    } catch {
      return false;
    }
  }
  const bytes = field.split('.');
  return bytes.length === 4 && bytes.every((b) => /^(0|[1-9]\d{0,2})$/.test(b) && Number(b) <= 255);
}

// Reprend les formats de dns-proxy/import_lists.py pour la démonstration uniquement.
export function parseDomains(bytes: ArrayBuffer) {
  const values = new Set<string>();
  const errors: ImportIssue[] = [];
  let duplicates = 0;
  let errorCount = 0;
  let text: string;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    errors.push({ line: null, code: 'invalid_encoding' });
    return { domains: [], errors, duplicates, errorCount: 1 };
  }

  for (const [index, raw] of text.split(/\r\n?|\n/).entries()) {
    const line = raw.split('#', 1)[0].trim();
    if (!line) continue;
    const fields = line.split(/\s+/);
    if (isAddress(fields[0])) fields.shift();
    for (const field of fields) {
      const name = normalizeDomain(field);
      if (!name) {
        errorCount++;
        if (errors.length < 20) errors.push({ line: index + 1, code: 'invalid_domain' });
      } else if (values.has(name)) {
        duplicates++;
      } else {
        values.add(name);
      }
    }
  }
  return { domains: [...values].sort(), errors, duplicates, errorCount };
}

type ParsedFile = ReturnType<typeof parseDomains>;

export function demoPreview(
  file: ParsedFile,
  list: DnsList,
  groups: readonly ImportGroup[] = initialGroups,
): ImportPreview {
  return {
    sample: file.domains.slice(0, 8),
    valid_count: file.domains.length,
    duplicate_count: file.duplicates,
    error_count: file.errorCount,
    errors: file.errors,
    groups: groups
      .filter((group) => group.mode === list.list_type)
      .map(({ id, name, mode }) => ({ id, name, mode })),
  };
}

export class DemoDomains {
  private entries = new Map<number, ListDomain[]>();
  private nextId = 1;

  private rows(list: DnsList) {
    let rows = this.entries.get(list.id);
    if (!rows) {
      const prefix = list.list_type === 'blacklist' ? 'filtre' : 'service';
      rows = Array.from({ length: list.domain_count }, (_, i) => ({
        id: this.nextId++,
        domain: prefix + '-' + String(i + 1).padStart(5, '0') + '.liste' + list.id + '.example',
      }));
      this.entries.set(list.id, rows);
    }
    return rows;
  }

  page(list: DnsList, search: string, offset: number) {
    const rows = this.rows(list);
    const term = search.trim().toLowerCase();
    const filtered = term ? rows.filter((row) => row.domain.includes(term)) : rows;
    return { total: filtered.length, items: filtered.slice(offset, offset + domainsPerPage) };
  }

  add(list: DnsList, value: string): DnsList {
    const domain = normalizeDomain(value);
    if (!domain) throw new HttpErrorResponse({ status: 422 });
    const rows = this.rows(list);
    if (rows.some((row) => row.domain === domain)) throw new HttpErrorResponse({ status: 409 });
    const index = rows.findIndex((row) => row.domain > domain);
    rows.splice(index < 0 ? rows.length : index, 0, { domain, id: this.nextId++ });
    return { ...list, domain_count: rows.length };
  }

  remove(list: DnsList, id: number): DnsList {
    const rows = this.rows(list);
    const index = rows.findIndex((row) => row.id === id);
    if (index < 0) throw new HttpErrorResponse({ status: 404 });
    rows.splice(index, 1);
    return { ...list, domain_count: rows.length };
  }

  replace(
    list: DnsList,
    file: ParsedFile,
    groupId: number,
    groups: readonly ImportGroup[] = initialGroups,
  ): DnsList {
    if (
      file.errorCount ||
      !file.domains.length ||
      !groups.some((group) => group.id === groupId && group.mode === list.list_type)
    ) {
      throw new HttpErrorResponse({ status: 422 });
    }
    this.entries.set(
      list.id,
      file.domains.map((domain) => ({ domain, id: this.nextId++ })),
    );
    return {
      ...list,
      domain_count: file.domains.length,
      enabled: true,
      source_type: 'local',
      source_url: null,
    };
  }

  forget(id: number) {
    this.entries.delete(id);
  }
}
