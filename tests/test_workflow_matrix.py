"""Check the dispatch choices against the static profile lists without running Actions."""
import json
from pathlib import Path
import re
import unittest

from vm.source import BUILDS

ROOT = Path(__file__).resolve().parents[1]


def matrix(path, key):
    text = path.read_text()
    choices = re.search(r'^\s+options: \[([^]]+)\]$', text, re.MULTILINE)
    options = [opt.strip() for opt in choices[1].split(',')]
    if len(options) != len(set(options)):
        raise ValueError('duplicate workflow choice')
    block = text.split('      matrix:\n        profile: >-\n', 1)[1]
    block = block.split('\n    runs-on:', 1)[0].split('\n    env:', 1)[0]
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    fallback = "|| fromJSON(format('[\"{0}\"]', inputs." + key + ")) }}"
    if lines.pop() != fallback:
        raise ValueError('unexpected matrix default')
    result = {}
    for line in lines:
        match = re.fullmatch(r"(?:\$\{\{|\|\|) (.+) && fromJSON\('([^']+)'\)", line)
        if not match:
            raise ValueError('each matrix alternative must yield an array')
        profiles = json.loads(match[2])
        if (not isinstance(profiles, list) or not profiles or len(profiles) != len(set(profiles))
                or not all(re.fullmatch('ct[0-9]+[a-z]*', p) for p in profiles)):
            raise ValueError('invalid profile list')
        for item in match[1].strip('()').split(' || '):
            cond = re.fullmatch(r"inputs\." + key + r" == '([a-z0-9]+)'", item)
            if not cond or cond[1] in result or cond[1] not in options:
                raise ValueError('unexpected or duplicate matrix condition')
            result[cond[1]] = profiles
    return set(options) - result.keys(), result


class WorkflowMatrix(unittest.TestCase):
    def test_build_groups(self):
        profiles, groups = matrix(ROOT / '.github/workflows/build.yml', 'profile')
        self.assertEqual(groups['edge'], ['ct11ipvs', 'ct11vlan', 'ct11edge'])
        self.assertEqual(groups['services'], ['ct11set', 'ct11recent', 'ct11svc'])
        self.assertEqual(groups['pidscheck'], ['ct11r', 'ct11p', 'ct11bp'])
        for members in groups.values():
            self.assertTrue(set(members) <= profiles)
        for profile in profiles:
            self.assertTrue((ROOT / 'config' / (profile + '.fragment')).is_file(), profile)

    def test_guest_uses_only_pinned_images(self):
        profiles, groups = matrix(ROOT / '.github/workflows/guest.yml', 'suite')
        self.assertEqual(profiles, BUILDS.keys())
        self.assertCountEqual(groups['all'], BUILDS.keys())
        for members in groups.values():
            self.assertTrue(set(members) <= profiles)
