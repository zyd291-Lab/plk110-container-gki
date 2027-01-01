#!/usr/bin/env python3
"""Inspect module ABI offline. Never load a module or change a boot image."""
from pathlib import Path
from collections import defaultdict
import sys, struct, tarfile


def versioned(data):
    if data[:6] != b'\x7fELF\x02\x01':
        raise ValueError('Expected ELF64 little endian')
    offset, = struct.unpack_from('<Q',data,40)
    size,count,idx = struct.unpack_from('<3H',data,58)
    def section(i):
        name,at,length = struct.unpack_from('<I20xQQ',data,offset+i*size)
        return name,data[at:at+length]
    table = section(idx)[1]
    sections = {}
    for i in range(count):
        name,part = section(i)
        sections[table[name:].split(b'\0',1)[0]] = part
    if b'__version_ext_names' in sections:
        names = sections[b'__version_ext_names'].rstrip(b'\0').split(b'\0')
        crcs = sections[b'__version_ext_crcs']
        if len(names)*4 != len(crcs):
            raise ValueError('Extended symbol table mismatch')
        return dict(zip(names,struct.unpack(f'<{len(names)}I',crcs)))
    return {name.rstrip(b'\0'):crc for crc,name in struct.iter_unpack('<Q56s',sections[b'__versions'])}


def collect():
    files = 0
    with tarfile.open(mode='r|',fileobj=sys.stdin.buffer) as archive:
        for f in archive:
            if not f.isfile() or not f.name.endswith('.ko'):
                continue
            try:
                symbols = versioned(archive.extractfile(f).read())
            except (KeyError, ValueError, struct.error) as exc:
                print(f.name,exc,file=sys.stderr)
                continue
            files += 1
            for name,crc in symbols.items():
                print(f'{crc:#010x}',name.decode('ascii'),f.name,sep='\t')
    print('Versioned modules:',files,file=sys.stderr)
    if not files:
        sys.exit(1)


def check(device,symvers):
    built = {}
    for line in Path(symvers).read_text().splitlines():
        crc,symbol,source,*_ = line.split()
        if source == 'vmlinux':
            built[symbol] = int(crc,16)
    if 'module_layout' not in built:
        sys.exit('No module_layout in vmlinux symbol table')
    requested = defaultdict(set)
    for line in Path(device).read_text().splitlines():
        crc,symbol,module = line.split('\t')
        requested[symbol,int(crc,16)].add(module)
    if not requested:
        sys.exit('Empty device symbol set')
    mismatch = set()
    unknown = set()
    for (symbol,crc),mods in sorted(requested.items()):
        if symbol not in built:
            unknown.add(symbol)  # May be supplied by a different .ko
        elif crc != built[symbol]:
            print('Mismatch:',symbol,hex(crc),hex(built[symbol]),len(mods),'modules')
            mismatch.update(mods)
    print('Device symbol/CRC pairs:',len(requested),'unresolved names:',len(unknown),
          'modules with confirmed CRC mismatches:',len(mismatch))
    if mismatch:
        sys.exit(2)
    print('No mismatch in compared pairs. Does not prove boot compatibility.')


if __name__ == '__main__':
    if sys.argv[1:] == ['collect']:
        collect()
    elif len(sys.argv)==4 and sys.argv[1]=='check':
        check(*sys.argv[2:])
    else:
        sys.exit('modabi.py collect < modules.tar OR modabi.py check device.tsv vmlinux.symvers')
