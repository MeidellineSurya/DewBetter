// `npm audit` for the packages the app depends on, failing on any high or critical advisory
// except the ones listed below, each with its reason (docs/security.md, "Scanners").
// npm audit itself can't skip a single advisory: --audit-level only raises the bar for all.
//
// Run from mobile/: node scripts/audit.mjs   (make audit and CI do)

import { execFileSync } from 'node:child_process';

const ALLOWED = {
  // plist: uncontrolled recursion in its binary property-list parser. Only Expo's Xcode tooling
  // uses it (xcode -> simple-plist), on the developer's Mac, to read the project's own generated
  // files; nothing on the phone runs it. The fixed plist 5 is ESM-only, and simple-plist's
  // require() of it breaks `expo prebuild`. Remove when simple-plist or xcode moves to plist 5.
  // Added 2026-12-23.
  'GHSA-rwwr-mcmf-whxp': 'plist, in Expo build tools only',
};
const FAILING = new Set(['high', 'critical']);

function auditReport() {
  try {
    return execFileSync('npm', ['audit', '--omit=dev', '--json'], { encoding: 'utf8' });
  } catch (error) {
    // npm audit exits non-zero when it finds anything; the report is still on stdout.
    if (error.stdout) return error.stdout;
    throw error;
  }
}

// Each advisory once, by its GitHub ID. Packages that only depend on a vulnerable package list
// that package's name instead of an advisory, so they're skipped here.
const advisories = new Map();
for (const [name, vulnerability] of Object.entries(JSON.parse(auditReport()).vulnerabilities)) {
  for (const via of vulnerability.via) {
    if (typeof via === 'object') {
      const id = via.url.split('/').pop();
      advisories.set(id, { name, severity: via.severity, title: via.title });
    }
  }
}

const failing = [];
for (const [id, { name, severity, title }] of advisories) {
  if (!FAILING.has(severity)) continue;
  if (id in ALLOWED) {
    console.log(`allowed  ${severity}  ${name}  ${id}: ${ALLOWED[id]}`);
  } else {
    failing.push(`${severity}  ${name}  ${id}: ${title}`);
  }
}
for (const id of Object.keys(ALLOWED)) {
  if (!advisories.has(id)) console.log(`${id} is no longer reported: remove it from ALLOWED.`);
}

if (failing.length > 0) {
  console.error(`High or critical advisories not on the allowed list:\n${failing.join('\n')}`);
  process.exit(1);
}
console.log(`No high or critical advisories beyond the ${Object.keys(ALLOWED).length} allowed.`);
