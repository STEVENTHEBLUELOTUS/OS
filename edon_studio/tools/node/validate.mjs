// Usage: node validate.mjs file.glb [...]  ->  "<file> errors N warnings M" per file (Khronos validator)
import { readFileSync } from 'node:fs';
import { basename } from 'node:path';
import validator from 'gltf-validator';
let bad = 0;
for (const f of process.argv.slice(2)) {
  const r = await validator.validateBytes(new Uint8Array(readFileSync(f)), { maxIssues: 50 });
  const { numErrors: e, numWarnings: w } = r.issues;
  console.log(`${basename(f)} errors ${e} warnings ${w}`);
  // severity 0 error, 1 warning, 2 info, 3 hint (V9.9: every non-error used to print as W)
  for (const m of r.issues.messages.slice(0, 10)) console.log(`  ${'EWIH'[m.severity] ?? '?'} ${m.code} ${m.pointer || ''} ${m.message}`);
  if (e) bad++;
}
process.exit(bad ? 1 : 0);
