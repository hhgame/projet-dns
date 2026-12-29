import { DnsList } from '../admin-lists.model';
import { DemoDomains, demoPreview, parseDomains } from './domains.demo';
import { normalizeDomain, readDomainPage, readImportPreview } from './domains.model';

const list: DnsList = {
  id: 21,
  name: 'Campus',
  enabled: false,
  list_type: 'whitelist',
  source_type: 'remote',
  source_url: 'https://dns.example/campus.txt',
  domain_count: 11,
};

const parse = (input: string) => parseDomains(new TextEncoder().encode(input).buffer);

describe('Domaines et formats du DNS Proxy', () => {
  it('normalise les labels, la casse, les points finaux et les domaines IDNA', () => {
    expect(normalizeDomain('  Münich.Example... ')).toBe('xn--mnich-kva.example');
    expect(normalizeDomain('ÉCOLE.fr')).toBe('xn--cole-9oa.fr');
    expect(normalizeDomain('LAB')).toBe('lab');
    const label = 'a'.repeat(63);
    const longest = [label, label, label, 'a'.repeat(61)].join('.');
    expect(normalizeDomain(longest)).toBe(longest);
    expect(normalizeDomain(longest + 'x')).toBeNull();
    expect(normalizeDomain(label + 'a.net')).toBeNull();
    for (const bad of [
      '',
      '.',
      '-abc.net',
      'a-.net',
      'foo..net',
      '*.org',
      'a_b.fr',
      'a b.fr',
      'https://école.fr',
      'a.fr:80',
      'abc#x',
    ]) {
      expect(normalizeDomain(bad)).toBeNull();
    }
  });

  it('lit le BOM, les commentaires, les espaces et les lignes hosts IPv4 et IPv6 avec alias', () => {
    const file = parse(
      '\uFEFF# commentaire\r\n  \n0.0.0.0\tAds.example. alias.example # suite\r::1 Münich.example ads.EXAMPLE\n127.0.0.1\nxn--mnich-kva.example\n',
    );
    expect(file).toEqual({
      domains: ['ads.example', 'alias.example', 'xn--mnich-kva.example'],
      duplicates: 2,
      errorCount: 0,
      errors: [],
    });
    const result = demoPreview(file, list);
    expect(readImportPreview(result, 'whitelist').valid_count).toBe(3);
    expect(result.groups.every((g) => g.mode === 'whitelist')).toBe(true);
    expect(() => readImportPreview(result, 'blacklist')).toThrow();
  });

  it('rapporte les lignes erronées, limite leurs détails et refuse un encodage invalide', () => {
    const file = parse('# commentaire\nok.example\n' + 'bad_domain.example\n'.repeat(25));
    expect(file.errorCount).toBe(25);
    expect(file.errors).toHaveLength(20);
    expect(file.errors[0]).toEqual({ line: 3, code: 'invalid_domain' });
    expect(parseDomains(new Uint8Array([0xc3, 0x28]).buffer).errors).toEqual([
      { line: null, code: 'invalid_encoding' },
    ]);
  });

  it('isole les listes et refuse tout remplacement vide, partiel ou incompatible', () => {
    const data = new DemoDomains();
    const before = data.page(list, '', 0);
    const other = { ...list, id: 22, domain_count: 0 };
    const valid = parse('b.fr a.fr\nA.fr.');
    expect(() => data.replace(list, parse('# vide'), 2)).toThrow();
    expect(() => data.replace(list, parse('a.fr _bad.fr'), 2)).toThrow();
    expect(() => data.replace(list, valid, 1)).toThrow();
    expect(data.page(list, '', 0)).toEqual(before);
    const updated = data.replace(list, valid, 2);
    expect(updated).toMatchObject({
      domain_count: 2,
      enabled: true,
      source_type: 'local',
      source_url: null,
    });
    expect(data.page(updated, '', 0).items.map((r) => r.domain)).toEqual(['a.fr', 'b.fr']);
    expect(data.page(other, '', 0)).toEqual({ total: 0, items: [] });
    expect(data.add(other, 'B.fr').domain_count).toBe(1);
  });

  it('vérifie les doublons sur toute la liste et limite la suppression à la liste courante', () => {
    const data = new DemoDomains();
    const last = data.page(list, '', 10).items[0];
    expect(() => data.add(list, last.domain.toUpperCase() + '.')).toThrow(
      expect.objectContaining({ status: 409 }),
    );
    expect(data.page(list, '00011', 0)).toEqual({ total: 1, items: [last] });
    expect(() => data.remove({ ...list, id: 22 }, last.id)).toThrow();
    expect(data.remove(list, last.id).domain_count).toBe(10);
    expect(data.page(list, '', 10).items).toHaveLength(0);
    expect(() => readDomainPage({ items: [last, last], total: 2 }, 0)).toThrow();
  });
});
