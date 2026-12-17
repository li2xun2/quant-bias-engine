#!/usr/bin/env node
/**
 * Open-Source License Redline Auditor
 * Enforces docs/WEB_COCKPIT_SPEC.md Section 2:
 * Strictly NO GPL / AGPL / SSPL / LGPL dependencies in direct or transitive trees.
 */
import fs from 'node:fs';
import path from 'node:path';

const FORBIDDEN = [/(^|[^A-Z])(A?GPL|L?GPL|SSPL)\b/i];
const root = path.resolve(process.cwd(), 'node_modules');

function scanDir(dir, violations, counts) {
  if (!fs.existsSync(dir)) return;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
    const full = path.join(dir, entry.name);
    if (entry.name.startsWith('@')) {
      scanDir(full, violations, counts);
      continue;
    }
    const pkgFile = path.join(full, 'package.json');
    if (fs.existsSync(pkgFile)) {
      try {
        const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'));
        const lic = typeof pkg.license === 'string'
          ? pkg.license
          : (pkg.license?.type || (Array.isArray(pkg.licenses) ? pkg.licenses.map((l) => l.type).join(' OR ') : 'UNKNOWN'));
        counts.set(lic, (counts.get(lic) || 0) + 1);
        if (FORBIDDEN.some((re) => re.test(lic))) {
          violations.push({ name: pkg.name, version: pkg.version, license: lic });
        }
      } catch {
        // ignore unreadable package.json
      }
    }
    const nested = path.join(full, 'node_modules');
    if (fs.existsSync(nested)) scanDir(nested, violations, counts);
  }
}

const violations = [];
const counts = new Map();
scanDir(root, violations, counts);

console.log('License Summary:');
for (const [lic, cnt] of [...counts.entries()].sort((a, b) => b[1] - a[1])) {
  console.log(`  ${String(cnt).padStart(4)}  ${lic}`);
}

if (violations.length > 0) {
  console.error('\nFAILED: Forbidden copyleft licenses detected:');
  for (const v of violations) {
    console.error(`  - ${v.name}@${v.version}: ${v.license}`);
  }
  process.exit(1);
}
console.log('\nPASS: Zero GPL/AGPL/SSPL/LGPL dependencies detected.');
