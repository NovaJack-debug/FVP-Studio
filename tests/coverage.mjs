import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const file = new URL('../viewer/coverage.js', import.meta.url);
const coverage = runInNewContext(readFileSync(file, 'utf8') + '\ncoverage');
if (!process.argv[2]) throw new Error('Expected local coverage_ref executable');
const rows = execFileSync(process.argv[2], [], {
  encoding: 'utf8', maxBuffer: 4_000_000, timeout: 30_000
}).trim().split(/\r?\n/);
if (rows.length !== 65536) throw new Error('Unexpected result count');
for (let m = 0; m < 65536; ++m) {
  const { stock, sharp } = coverage(Array.from({ length: 16 }, (_, i) => (m >> i) & 1));
  if ([stock, ...sharp].join(' ') !== rows[m]) throw new Error('Mask mismatch ' + m);
}
console.log('PASS 65,536 binary masks with transparent neighbours');
