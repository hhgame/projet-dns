import { ListType } from '../admin-lists.model';

export const domainsPerPage = 10;

export interface ListDomain {
  readonly id: number;
  readonly domain: string;
}

export interface DomainPage {
  readonly items: readonly ListDomain[];
  readonly total: number;
}

export interface ImportGroup {
  readonly id: number;
  readonly name: string;
  readonly mode: ListType;
}

export interface ImportIssue {
  readonly line: number | null;
  readonly code: 'invalid_domain' | 'invalid_encoding';
}

export interface ImportPreview {
  readonly valid_count: number;
  readonly duplicate_count: number;
  readonly error_count: number;
  readonly sample: readonly string[];
  readonly errors: readonly ImportIssue[];
  readonly groups: readonly ImportGroup[];
}

function count(value: number): boolean {
  return Number.isSafeInteger(value) && value >= 0;
}

const labelPattern = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

function canonical(name: string): boolean {
  return (
    typeof name === 'string' &&
    name.length <= 253 &&
    name.split('.').every((label) => labelPattern.test(label))
  );
}

// Prévalidation de la saisie et simulation. Le serveur applique le codec IDNA du proxy.
export function normalizeDomain(input: string): string | null {
  let name = input.trim().replace(/\.+$/, '').toLowerCase();
  if (/[^\x00-\x7f]/.test(name)) {
    name = name.normalize('NFKC').replace(/[。｡]/g, '.').replaceAll('ß', 'ss').replaceAll('ς', 'σ');
    if (/[\s/\\:?#@%\[\]]/.test(name)) return null;
    // Le suffixe évite que l’analyseur URL réinterprète un dernier label numérique en IPv4.
    try {
      const host = new URL('http://' + name + '.example').hostname;
      if (!host.endsWith('.example')) return null;
      name = host.slice(0, -8);
    } catch {
      return null;
    }
  }
  return canonical(name) ? name : null;
}

export function readDomainPage(page: DomainPage, offset: number): DomainPage {
  if (
    !page ||
    !count(page.total) ||
    !Array.isArray(page.items) ||
    page.items.length !== Math.min(domainsPerPage, Math.max(0, page.total - offset)) ||
    !page.items.every((item) => item && count(item.id) && item.id > 0 && canonical(item.domain)) ||
    new Set(page.items.map((item) => item.id)).size !== page.items.length ||
    new Set(page.items.map((item) => item.domain)).size !== page.items.length
  )
    throw new Error('Page de domaines invalide.');
  return page;
}

export function readImportPreview(preview: ImportPreview, type: ListType): ImportPreview {
  if (
    !preview ||
    ![preview.valid_count, preview.duplicate_count, preview.error_count].every(count) ||
    !Array.isArray(preview.sample) ||
    !preview.sample.every(canonical) ||
    preview.sample.length > preview.valid_count ||
    (!!preview.valid_count && !preview.sample.length) ||
    !Array.isArray(preview.errors) ||
    preview.errors.length > preview.error_count ||
    (!!preview.error_count && !preview.errors.length) ||
    !preview.errors.every(
      (error) =>
        error &&
        (error.code === 'invalid_encoding' ||
          (error.code === 'invalid_domain' && Number.isSafeInteger(error.line) && error.line > 0)),
    ) ||
    !Array.isArray(preview.groups) ||
    !preview.groups.every(
      (group) =>
        group &&
        count(group.id) &&
        group.id > 0 &&
        typeof group.name === 'string' &&
        group.name.trim() &&
        group.mode === type,
    ) ||
    new Set(preview.groups.map((group) => group.id)).size !== preview.groups.length
  )
    throw new Error('Aperçu d’import invalide.');
  return preview;
}
