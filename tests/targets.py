from pathlib import Path
import struct
import sys

from PyInstaller.archive.readers import CArchiveReader


def minimum_version(data, name):
    if data[:4] != b'\xcf\xfa\xed\xfe' or struct.unpack_from('<I', data, 4)[0] != 0x100000c:
        raise SystemExit(f'{name} is not an arm64 Mach-O binary.')
    offset = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, offset)
        if command in (0x32, 0x24):  # LC_BUILD_VERSION or LC_VERSION_MIN_MACOSX
            return struct.unpack_from('<I', data, offset + (12 if command == 0x32 else 8))[0]
        offset += size
    raise SystemExit(f'Cannot determine the minimum macOS version for {name}.')


path = Path(sys.argv[1])
archive = CArchiveReader(str(path))
targets = {'launcher': minimum_version(path.read_bytes(), 'launcher')}
for name, entry in archive.toc.items():
    if entry[-1] == 'b':
        targets[name] = minimum_version(archive.extract(name), name)

name = max(targets, key=targets.get)
version = targets[name]
if version > (13 << 16):
    required = f'{version >> 16}.{(version >> 8) & 255}'
    if version & 255:
        required += f'.{version & 255}'
    raise SystemExit(
        f'{name} requires macOS {required}. Letterpress targets macOS 13.0. '
        'Rebuild with the universal2 Python installer from python.org.'
    )
print(f'Passed macOS 13 compatibility checks for {len(targets)} native binaries')
