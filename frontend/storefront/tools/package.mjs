import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, copyFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const out = new URL("../dist/", import.meta.url);
mkdirSync(out, {recursive: true});
for (const name of readdirSync(new URL("licenses/", out))) {
  copyFileSync(new URL(`licenses/${name}`, out), new URL(`../theme/assets/${name}`, import.meta.url));
}
const script = `
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
with ZipFile('dist/orfate-theme.zip', 'w', ZIP_DEFLATED) as archive:
    for file in sorted(Path('theme').rglob('*')):
        if file.is_file():
            archive.write(file, file.relative_to('theme').as_posix())
print('dist/orfate-theme.zip')
`;
const result = spawnSync("python", ["-c", script], {cwd:root, stdio:"inherit"});
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
