// Même retrait des caractères d'espacement externes que str.strip() dans FastAPI.
export function trimUsername(value: string): string {
  return value.replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu, '');
}

export function normalizeUsername(value: string): string | null {
  const username = trimUsername(value);
  // Vérifier l'ASCII avant la conversion, notamment pour le symbole Kelvin.
  return /^[a-zA-Z0-9._-]{3,64}$/.test(username) ? username.toLowerCase() : null;
}

export function validPassword(value: string): boolean {
  // String.length compte les unités UTF-16. Un substitut isolé n'est pas un caractère Unicode.
  return value.length >= 8 && value.length <= 128 && !/[\uD800-\uDFFF]/u.test(value);
}
