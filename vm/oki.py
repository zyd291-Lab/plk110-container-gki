"""Render-clock fixtures -> the same intent adapter used by cooperative clients."""
from dataclasses import replace
from tools.coloros_scene import snapshot
from tools.render_window import Window
from vm.coloros import nodes


def stream():
    # Seed history from one completed frame. No proc data enters this test.
    for i, (step, elapsed, runtime) in enumerate([('none', 2000, 500), ('input', 3000, 500),
                                                 ('animation', 4000, 500), ('traversal', 4000, 500)]):
        now, cpu = 0, 0
        w = Window(lambda: now*1000, lambda: cpu*1000, lambda: 3)
        prev, curr = [snapshot(nodes(index).__getitem__) for index in (1, 2)]
        if w.begin(prev, 120) != 'hold':
            raise ValueError('history seed')
        now, cpu = 5000, 1500
        if w.finish(prev) != 'hold':
            raise ValueError('seed end')
        now = 8333
        w.begin(curr, 120)
        if step != 'none':
            w.mark(step)
        now += elapsed
        cpu += runtime
        yield w.sample(curr)
        if i == 1:
            yield w.sample(replace(curr, hmbird=True))
        elif i == 2:
            now += 5000
            yield w.sample(curr)
        elif i == 3:
            yield w.sample(replace(curr, top=False))
        else:
            yield w.finish(curr)


if __name__ == '__main__':
    print('\n'.join(stream()))
