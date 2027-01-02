"""Public CT11FIT checks. No device data or vendor modules on the runner."""
import hashlib
import json
from pathlib import Path
from tools.embedded import ROOTS, SCHED, digest, summarize
from tools.merge_guard import digest as canonical_digest

# OnePlusOSS SM8850 (4c03af1d6d46): cpu/sched_ext/hmbird_II/hmbird_II.c,
# hmbird_II_freqgov.c, hmbird_kfunc.c. Check the common side, not the module.
FEATURES = ('SCHED_CLASS_EXT', 'ANDROID_VENDOR_HOOKS', 'BPF_SYSCALL', 'BPF_JIT',
            'DEBUG_INFO_BTF', 'DEBUG_INFO_BTF_MODULES', 'CPU_FREQ', 'ENERGY_MODEL',
            'UCLAMP_TASK', 'UCLAMP_TASK_GROUP')
HOOKS = ('task_should_scx', 'scx_ops_consider_migration', 'scx_fix_prev_slice',
         'scx_enabled', 'scx_ops_enable_state', 'dup_task_struct',
         'scx_task_switch_finish', 'scx_set_cpus_allowed', 'scx_restore_flags')


def check_sched(folder):
    config = set((folder / 'kernel.config').read_text().splitlines())
    exports = {name for _, name, owner, *_ in map(str.split, (folder / 'vmlinux.symvers').read_text().splitlines())
               if owner == 'vmlinux'}
    required = {'register_btf_kfunc_id_set', 'cpufreq_register_governor', 'cpufreq_add_update_util_hook'}
    required.update('__tracepoint_android_vh_' + name for name in HOOKS)
    missing = ({'CONFIG_' + k + '=y' for k in FEATURES} - config) | (required - exports)
    if missing:
        raise ValueError('missing SM8850 scheduling requirements: ' + ', '.join(sorted(missing)))
    print('HMBird II prerequisites:', len(FEATURES), 'config flags and', len(required), 'exports (names only)')


if __name__ == '__main__':
    check_sched(Path('dist'))
    image = Path('dist/Image').read_bytes()
    shapes = summarize(image)
    print('by-value shapes:', len(shapes), digest(shapes))
    # CT11P shapes with the original CT10IP freezer.
    if len(shapes) != 51 or digest(shapes) != 'e6b3872df316819d03ce954ca50f0fb4b84a12fe871bf41a5da387c00580786b':
        raise ValueError('unexpected embedded layout')
    if Path('dist/profile.txt').read_text().strip() in ('ct11frame', 'ct11gki', 'ct11oki'):
        # Public CT11FIT reference from guest 53279555772 (includes 14 sched types).
        shapes = summarize(image, ROOTS + list(SCHED))
        if len(shapes) != 65 or canonical_digest(shapes) != '0b772f19bdb6d30aaf81923eaca803bd0b869b6da0f54c12e2078460f5b6c651':
            raise ValueError('frame profile differs from the CT11FIT reference')
        print('CT11FIT by-value layouts: 65/65')
    Path('work/layouts.json').write_text(json.dumps(dict(image=hashlib.sha256(image).hexdigest(), shapes=shapes)))
