// Makes one tidy copy of the database while the game goes on: node server/backup.mjs FROM TO
// Copying the file itself isn't safe: the newest picks are still in the -wal file next to it.
import { renameSync, rmSync, statSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';

const [from, to] = process.argv.slice(2);
if (!from || !to) {
  console.error('Usage: node server/backup.mjs FROM TO');
  process.exit(1);
}
const half = `${to}.part`; // so that TO is always a whole copy
rmSync(half, { force: true });
const db = new DatabaseSync(from, { readOnly: true, timeout: 5000 });
db.prepare('VACUUM INTO ?').run(half);
db.close();
renameSync(half, to);
console.log(`Copied ${from} to ${to}, ${Math.ceil(statSync(to).size / 1024)} KB`);
