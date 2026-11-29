// Turns figma/tokens.json (exported from the Figma variables) into CSS custom properties for the website.
// Run after the design changes:  node figma/build-tokens.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const t = JSON.parse(readFileSync(join(here, 'tokens.json'), 'utf8'));
const name = (k) => '--' + k.replace(/\//g, '-');
const block = (mode) => Object.entries(t.colors).map(([k, v]) => `  ${name(k)}: ${v[mode]};`).join('\n');
const type = t.textStyles.map((s) => {
  const n = '--type-' + s.name.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  return `  ${n}-size: ${s.fontSize}px;\n  ${n}-weight: ${s.fontWeight};\n  ${n}-tracking: ${s.letterSpacing}px;`;
}).join('\n');
const css = `/* Generated from figma/tokens.json by figma/build-tokens.mjs. Do not edit by hand. */
:root {
${block('light')}
${type}
  --font-sans: 'Inter', 'Noto Sans Arabic', system-ui, sans-serif;
  --radius-card: 12px;
  --radius-control: 8px;
}
[data-theme='dark'] {
${block('dark')}
}
`;
writeFileSync(join(here, '..', 'frontend', 'src', 'styles', 'tokens.css'), css);
console.log('wrote frontend/src/styles/tokens.css');
