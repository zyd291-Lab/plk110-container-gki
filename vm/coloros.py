"""Make a strict, synthetic ColorOS replay for the diskless guest only."""
from tools import coloros_scene as c


def nodes(seq):
    return {c.GAME: 'game_pid=42 child_num=0 ui_assist_num=0',
            '/proc/42/stat': '42 (test ) scene) S ' + '0 ' * 18 + '123',
            '/proc/42/cgroup': '2:cpu:/top-app\n0::/uid', c.GROUP: 'tid=7 tgid=42 state=1',
            c.SCX: 'disabled', c.HB: '0', c.CFBT: '0', c.EVENT: f'{seq}:0:2:0',
            c.GOV.format(0): 'walt', c.GOV.format(6): 'walt'}


def replay():
    seq = 0
    render = c.Render((42, 123), 165, 10_000_000, 2000)
    for change in ({c.HB: '1'}, {c.CFBT: '1'}, {'/proc/42/cgroup': '2:cpu:/background'},
                   {c.GAME: 'game_pid=-1'}, {c.EVENT: '500:0:3:0'}, {c.EVENT: '501:0:1:3'},
                   {c.EVENT: 'malformed'}, {}):
        bridge = c.Bridge()
        for i in range(3):
            seq += 1
            files = nodes(seq)
            if i == 2:
                files.update(change)
            state = c.snapshot(files.__getitem__)
            cmd = bridge.step(state, render, 18_000_000 if i == 2 and not change else 12_000_000)
            if cmd != ('hold', 'frame 165 2000 2 2000', 'restore')[i]:
                raise ValueError('unexpected scene intent')
            if i:
                yield cmd


if __name__ == '__main__':
    print('\n'.join(replay()))
