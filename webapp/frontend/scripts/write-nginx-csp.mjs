import { readFile, writeFile } from 'node:fs/promises';

const outputPath = process.argv[2] ?? '/tmp/nginx-csp.conf';
const index = await readFile('dist/frontend/browser/index.html', 'utf8');
const policy = index.match(/<meta http-equiv="Content-Security-Policy" content="([^"]+)"/)?.[1];
const scriptDirective = policy?.split(';').find((directive) => directive.trim().startsWith('script-src '));
const scriptSources = scriptDirective?.trim().split(/\s+/).slice(1)
  .filter((source) => source === "'strict-dynamic'" || source === "'self'" || /^'sha(?:256|384|512)-[^']+'$/.test(source));

if (!scriptSources?.some((source) => source.startsWith("'sha")) || !scriptSources.includes("'strict-dynamic'")) {
  throw new Error('Angular production CSP must provide script hashes and strict-dynamic');
}
if (!scriptSources.includes("'self'")) {
  scriptSources.push("'self'");
}

const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src ${scriptSources.join(' ')}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "base-uri 'self'",
  "object-src 'none'",
  "frame-ancestors 'none'",
  "form-action 'self'",
].join('; ');

await writeFile(
  outputPath,
  `add_header Content-Security-Policy "${contentSecurityPolicy};" always;\n`,
);
