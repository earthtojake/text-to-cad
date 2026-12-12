import { copyFile, mkdir } from 'node:fs/promises';

// The one-line installer, served as texttocad.dev/install.sh and www.texttocad.dev/install.ps1 (and at the same paths
// of cad.fun), and the program both download from beside themselves, /install.py: the repository's files
// (scripts/install/, the one source, which carries no release) copied into public/ as the site builds. The copies
// are build output, ignored by Git; the hosted service's deploy puts them as plain text kept five minutes
// (apps/hosted/site.mjs), and its distribution answers them at texttocad.dev's addresses for good, where every other
// path of those hosts is sent on to cad.fun. They hand the agent apps to PyPI's newest cad, so a production deploy
// first asks that cad whether it has the command they hand over to (scripts/release/newest_cad.py, run by
// deploy-docs.yml), and deploys nothing where it has not.
const source = new URL('../../../scripts/install/', import.meta.url);
const target = new URL('../public/', import.meta.url);
await mkdir(target, { recursive: true });
for (const name of ['install.sh', 'install.ps1', 'install.py']) {
  await copyFile(new URL(name, source), new URL(name, target));
}
console.log('Copied scripts/install/install.sh, install.ps1 and install.py into public/.');
