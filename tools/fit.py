"""Require the public CT11P shapes with the original CT10IP freezer."""
import hashlib
import json
from pathlib import Path
from tools.embedded import digest, summarize

image = Path('dist/Image').read_bytes()
shapes = summarize(image)
print('by-value shapes:', len(shapes), digest(shapes))
if len(shapes) != 51 or digest(shapes) != 'e6b3872df316819d03ce954ca50f0fb4b84a12fe871bf41a5da387c00580786b':
    raise ValueError('unexpected embedded layout')
Path('work/layouts.json').write_text(json.dumps(dict(image=hashlib.sha256(image).hexdigest(), shapes=shapes)))
