import argparse
import logging
from pathlib import Path
import shlex
import subprocess
import sys
import time


def dropped_path(line):
    raw = line.strip()
    if raw and Path(raw).exists():
        return Path(raw)
    try:
        paths = shlex.split(raw)
    except ValueError:
        paths = []
    if len(paths) != 1 or not paths[0]:
        raise ValueError('Drag one PDF at a time.')
    return Path(paths[0]).expanduser()


def scan(source, output=None):
    if source.is_dir():
        raise ValueError("Choose a PDF file instead of a folder.")
    if not source.is_file():
        raise ValueError(f'Cannot find {source}.')
    target = output or source.with_name(source.stem + '-letterpress.pdf')
    if target.suffix.lower() != '.pdf':
        raise ValueError('Output must end in .pdf.')
    terminal = sys.stderr.isatty()
    active = False

    def update(i, n):
        nonlocal active
        if terminal:
            filled = 20 * i // n if n else 0
            bar = '█' * filled + '░' * (20 - filled)
            count = f'  {i}/{n}' if n else ''
            print(f'\r{bar}{count}', file=sys.stderr, end='', flush=True)
            active = True
        elif i == n or i % 10 == 0:
            print(f'Scanning {i}/{n}', file=sys.stderr)

    if terminal:
        update(0, 0)
    try:
        from document import process
        from pypdf.errors import PdfReadError
        from pypdfium2 import PdfiumError
        logger = logging.getLogger('pypdf')
        level = logger.level
        try:
            logger.setLevel(logging.CRITICAL + 1)
            process(source, target, progress=update)
        except (PdfReadError, PdfiumError) as exc:
            raise ValueError("Couldn’t read this PDF. Try exporting a fresh copy.") from exc
        except PermissionError as exc:
            raise ValueError("Access denied. Try a folder you can write to.") from exc
        finally:
            logger.setLevel(level)
    finally:
        if active:
            print(file=sys.stderr)
    return target


def interactive():
    last = None
    while True:
        prompt = 'Return to show in Finder, or drag another PDF.' if last else 'Drag a PDF here and press Return.'
        try:
            line = input(prompt + '\n› ')
        except EOFError:
            print()
            return 0
        if not line.strip():
            if last:
                try:
                    subprocess.run(['/usr/bin/open', '-R', str(last)], check=True)
                except (OSError, subprocess.CalledProcessError):
                    print(f'Could not open Finder. Saved to {last}', file=sys.stderr)
                    return 1
            return 0
        last = None
        try:
            source = dropped_path(line)
            if not source.is_dir() and source.suffix.lower() != '.pdf':
                raise ValueError('Choose a PDF file.')
            last = scan(source.absolute())
        except FileExistsError:
            print('Output already exists. Rename or move it first.', file=sys.stderr)
        except Exception as exc:
            print(str(exc), file=sys.stderr)
        else:
            print(f'✓ Saved to {last}\n')


def main():
    parser = argparse.ArgumentParser(prog='letterpress', description='Print and scan a PDF locally. The original is never replaced.')
    parser.add_argument('input', nargs='?', type=Path, help='source PDF (omit for guided mode)')
    parser.add_argument('-o', '--output', type=Path, help='new PDF (default: INPUT-letterpress.pdf)')
    parser.add_argument('--version', action='version', version='Letterpress 1.0.0')
    args = parser.parse_args()
    try:
        if args.input is None:
            if args.output or not sys.stdin.isatty():
                parser.error('Provide an input PDF.')
            return interactive()
        start = time.monotonic()
        target = scan(args.input, args.output)
        print(f'{target}  ({target.stat().st_size/1e6:.2f} MB, {time.monotonic()-start:.1f}s)')
        return 0
    except KeyboardInterrupt:
        print('\nCancelled.', file=sys.stderr)
        return 130
    except Exception as exc:
        print(f'letterpress: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
