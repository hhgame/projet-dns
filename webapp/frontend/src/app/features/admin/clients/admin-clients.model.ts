import { DnsGroup, validId } from '../groups/admin-groups.model';

export interface ClientFields {
  readonly name: string;
  readonly ip_address: string;
  readonly group_id: number;
}

export interface DnsClient extends ClientFields {
  readonly id: number;
}

export interface ClientData {
  readonly clients: readonly DnsClient[];
  readonly groups: readonly DnsGroup[];
}

function ipv4(value: string): boolean {
  const bytes = value.split('.');
  return bytes.length === 4 && bytes.every((b) => /^(0|[1-9]\d{0,2})$/.test(b) && Number(b) <= 255);
}

// L'adresse est un hôte INET. Refuser les préfixes, zones, ports et formes IPv4 abrégées.
export function normalizeIp(raw: string): string | null {
  const value = raw.trim();
  if (!value.includes(':')) return ipv4(value) ? value : null;
  if (!/^[\da-f:.]+$/i.test(value)) return null;
  if (value.includes('.') && !ipv4(value.slice(value.lastIndexOf(':') + 1))) return null;
  try {
    // Le parseur IPv6 natif normalise aussi les zéros et les suffixes IPv4, sans requête réseau.
    return new URL('http://[' + value + ']/').hostname.slice(1, -1);
  } catch {
    return null;
  }
}

export function readClient(item: DnsClient, expectedId?: number): DnsClient {
  if (
    !item ||
    !validId(item.id) ||
    (expectedId !== undefined && item.id !== expectedId) ||
    !validId(item.group_id) ||
    typeof item.name !== 'string' ||
    typeof item.ip_address !== 'string'
  ) {
    throw new Error('Fiche client invalide.');
  }
  const ip_address = normalizeIp(item.ip_address);
  if (!ip_address) throw new Error('Adresse IP invalide.');
  return { ...item, ip_address };
}

export function readClients(data: DnsClient[]): DnsClient[] {
  if (!Array.isArray(data)) throw new Error('Tableau de clients attendu.');
  const clients = data.map((item) => readClient(item));
  if (
    new Set(clients.map((c) => c.id)).size !== clients.length ||
    new Set(clients.map((c) => c.ip_address)).size !== clients.length
  ) {
    throw new Error('Client en double.');
  }
  return clients;
}
