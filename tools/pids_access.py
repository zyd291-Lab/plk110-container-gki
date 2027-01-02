"""Inventory split-controller source references in the patched kernel checkout.

This is a lexical tripwire. The pinned tree and reviewed file digests cover
multiline helpers and lifetime paths that cannot be checked by a grep alone.
"""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

TREE = 'b34ba95b87be27e889c4e90818ed9b638347f226'
REVIEWED = {
    'include/linux/cgroup.h': 'edd8319fa22455520f34c953b59cdde01df615a7a0ab34bddebad6a5c7b6fefc',
    'include/linux/cgroup-defs.h': 'ceaef9c29dc8406edf9b7244019371f3f42dd5539c6285e383d0745d4d7be8b9',
    'kernel/cgroup/cgroup.c': '5a187cfea9c6273682d8876d25d9d295c60d866ea8cf3aec49f33cd257844e44',
    'kernel/cgroup/cgroup-v1.c': '1bf3cedb34a8b2b51a2777d142eb3f422aa5dc4117dbe6f4af427e13cec23909',
    'kernel/cgroup/pids.c': '0626267ac2ee31f8c19fa0dcbca2b54d9dbbb1dd4686f56e1bb9b2e0c074f977',
}
# The debug controller is excluded separately by verify-profile.py.
KNOWN = {
    'kernel/cgroup/cpuset.c': ['cpuset_cgrp_id', 'cpuset_cgrp_id'],
    'kernel/sched/core.c': ['cpu_cgrp_id'],
    'kernel/cgroup/debug.c': ['ss->id', 'ss->id'],
}
INDEX = re.compile(r'\b(?:subsys|nr_dying_subsys|e_cset_node|e_csets)\s*\[([^]]*)\]')


def inventory(root, paths):
    found = {}
    for path in paths:
        if path.startswith('tools/') or path in REVIEWED:
            continue
        text = (root / path).read_text(errors='replace')
        text = re.sub(r'/\*.*?\*/|//[^\n]*', ' ', text, flags=re.S)
        slots = INDEX.findall(text)
        if slots and path not in ('drivers/soc/samsung/exynos-asv.c', 'drivers/soc/samsung/exynos-asv.h',
                                  'drivers/soc/samsung/exynos5422-asv.c'):
            found[path] = slots
    if found != KNOWN:
        raise ValueError(f'review direct array references: {found}')
    return found


PRIVATE = {**REVIEWED,
    'include/linux/cgroup-defs.h': 'df502d55c8cb3850489f77e55756ed0cc342cae0a41300b1997134e2e950335c',
    'kernel/cgroup/cgroup-v1.c': '3c6e8f1e93c473ab3cd89aa48db713743af1154380397651e484a6d161e59eed',
    'kernel/cgroup/cgroup.c': 'c8d0718a56cc3d92573e109545f1a3da8a39451964c14b389b5777c4efb8cc60',
}


def check(root, reviewed=REVIEWED):
    def git(*args):
        return subprocess.check_output(['git', '-C', root, *args], text=True)

    if git('rev-parse', 'HEAD^{tree}').strip() != TREE:
        raise ValueError('unreviewed kernel tree')
    for path, expected in reviewed.items():
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != expected:
            raise ValueError('re-audit split storage and lifetime: ' + path)
    paths = git('grep', '--untracked', '-IlzE', r'\b(subsys|nr_dying_subsys|e_cset_node|e_csets)\b',
                '--', '*.c', '*.h', '*.rs').rstrip('\0').split('\0')
    print('PIDS direct index inventory (includes disabled debug.c):', inventory(root, paths))


if __name__ == '__main__':
    check(Path(sys.argv[1]), PRIVATE if sys.argv[2:] in (['ct11priv'], ['ct11fit'], ['ct11frame'], ['ct11gki'], ['ct11oki']) else REVIEWED)
