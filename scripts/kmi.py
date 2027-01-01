"""Derive protected lists from the pinned arm64 GKI manifests, not device data."""
import ast
from pathlib import Path
import re

out = Path('out')
out.mkdir(exist_ok=True)
ns = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(Path('modules.bzl').read_text()).body
      if isinstance(n, ast.Assign) and isinstance(n.value, ast.List)}
mods = set()
for k in ('_COMMON_GKI_MODULES_LIST', '_ARM64_GKI_MODULES_LIST', '_KUNIT_FRAMEWORK_MODULES',
          '_KUNIT_COMMON_MODULES_LIST', '_KUNIT_CLK_MODULES_LIST'):
    mods.update(ns[k])
mods.difference_update(ns['_COMMON_UNPROTECTED_MODULES_LIST'])
assert len(mods) > 60
(out/'protected_module_names_list').write_text(''.join(m.removesuffix('.ko')+'\n' for m in sorted(mods)))
symbols = set()
for f in Path('gki/aarch64/symbols').iterdir():
    if not f.is_file() or f.name == 'type_visibility':
        continue
    for line in f.read_text().splitlines():
        sym = line.split('#')[0].strip()
        if re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.]*', sym):
            symbols.add(sym)
assert len(symbols) > 3000 and 'module_layout' in symbols
(out/'abi_symbollist.raw').write_text(''.join(s+'\n' for s in sorted(symbols)))
print('Protected modules:', len(mods), 'KMI symbols:', len(symbols))
