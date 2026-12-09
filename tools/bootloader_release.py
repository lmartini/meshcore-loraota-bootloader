#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build and publish verified USB/BLE/LoRa nRF52840 bootloader release assets."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile


def run(*args, capture=False):
    return subprocess.run(list(map(str, args)), check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def clean_commit():
    require(not run('git', 'status', '--porcelain', '--untracked-files=all',
                    '--ignore-submodules=none', capture=True).strip(),
            'Commit/stash source changes and untracked files before release-build.')
    return run('git', 'rev-parse', 'HEAD', capture=True).strip()


def check_tag(tag):
    require(bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', tag)) and '..' not in tag,
            'Set RELEASE_TAG to a version name (letters, digits, dot, underscore, hyphen).')
    run('git', 'check-ref-format', 'refs/tags/' + tag)


BOARDS = {
    'promicro_e22_900m33s': ('6.1.1', 0x26000),
    'nice_nano_e22_900m33s': ('6.1.1', 0x26000),
    'wiscore_rak3401': ('6.1.1', 0x26000),
    'wiscore_rak4631_board': ('6.1.1', 0x26000),
    'xiao_nrf52840_ble_sense': ('7.3.0', 0x27000),
    'seeed_sensecap_solar': ('7.3.0', 0x27000),
}


def build(args, destination):
    require((Path.cwd() / 'src/lora_ota/boot.c').is_file(), 'Run from the bootloader repository root.')
    require(not destination.exists(), f'{destination} already exists; choose a new release tag.')
    commit = clean_commit()
    require(args.board and len(set(args.board)) == len(args.board), 'Empty or duplicate board selection.')
    require(all(b in BOARDS for b in args.board), 'Unsupported release board.')
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._-]*', args.version), 'Invalid bootloader version.')
    require(args.jobs > 0, 'JOBS must be positive.')
    # This ignored customization file could otherwise change unrecorded build inputs.
    require(not Path('Makefile.user').exists(), 'Move Makefile.user aside for reproducible release builds; pass tool paths explicitly.')
    compiler = run(args.cross + 'gcc', '--version', capture=True).splitlines()[0]
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.release-building-', dir=destination.parent))
    try:
        artifacts = []
        sizes = {}
        for board in args.board:
            sd, app_start = BOARDS[board]
            options = [f'BOARD={board}', 'LORA_OTA=1', 'LORA_OTA_BLE=1', 'DEBUG=0',
                       f'GIT_VERSION={args.version}', 'GIT_SUBMODULE_VERSIONS=',
                       f'SD_VERSION={sd}', f'CROSS_COMPILE={args.cross}', f'NRFUTIL={args.nrfutil}']
            folder = Path('_build') / ('build-' + board)
            run(args.make, *options, 'clean')
            require(not folder.exists() or not any(folder.iterdir()), 'Clean left board artifacts; refusing stale firmware.')
            run(args.make, f'-j{args.jobs}', *options, 'all')
            stem = f'{board}_bootloader-{args.version}'
            elf = folder / (stem + '.out')
            run(sys.executable, 'tests/lora_ota/test_svc_vector.py', elf, '--nm', args.cross + 'nm', '--ble',
                '--board', str({'nice_nano_e22_900m33s': 9033, 'promicro_e22_900m33s': 9033, 'wiscore_rak3401': 3401, 'wiscore_rak4631_board': 4631}.get(board, 52840)))
            sizes[board] = run(args.cross + 'size', elf, capture=True).strip()
            outputs = [(f'{stem}_s140_{sd}.zip', 'bootloader-and-softdevice-dfu'),
                       (f'{stem}_s140_{sd}.hex', 'bootloader-and-softdevice-hex'),
                       (f'update-{stem}_nosd.uf2', 'bootloader-only-self-update')]
            for filename, kind in outputs:
                source = folder / filename
                require(source.is_file() and source.stat().st_size > 0, f'Missing/empty {source}')
                target = stage / filename
                shutil.copyfile(source, target)
                artifacts.append({'board': board, 'kind': kind, 'softdevice': sd,
                                  'application_start': hex(app_start), 'file': filename,
                                  'bytes': target.stat().st_size, 'sha256': digest(target)})
        require(clean_commit() == commit, 'Source changed during release build; discard this build.')
        manifest = {'schema': 1, 'tag': args.tag, 'repository': args.repo, 'commit': commit,
                    'built_utc': datetime.now(timezone.utc).isoformat(), 'bootloader_version': args.version,
                    'compiler': compiler, 'lora_ota': True, 'ble_dfu': True, 'debug': False,
                    'size_output': sizes, 'artifacts': artifacts}
        (stage / 'build-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        notes = [f'# {args.tag}', '', f'Source commit: `{commit}`', f'Compiler: {compiler}', '',
                 'nRF52840 bootloaders with USB, BLE DFU and LoRa OTA application reception.',
                 'Built locally from committed source. Compilation is not hardware validation.', '',
                 'ZIP: bootloader + SoftDevice DFU; requires a compatible existing DFU bootloader.',
                 'HEX: bootloader + SoftDevice for wired programming/recovery; no MeshCore application included.',
                 'update-*_nosd.uf2: bootloader self-update only; requires compatible existing UF2 bootloader and SoftDevice.',
                 'Do not send these bootloader assets through the application LoRa OTA sender.',
                 'RAK/ProMicro E22: S140 6.1.1 / application 0x26000. XIAO/Solar: S140 7.3.0 / application 0x27000.',
                 'Use the correct board image and matching application layout. See README.md.', '',
                 '| Board | Asset |', '| --- | --- |']
        notes += [f"| `{a['board']}` | `{a['file']}` |" for a in artifacts]
        notes += ['', 'ELF size reports (text/data/bss; linker enforces flash region limits):', '```']
        notes += list(sizes.values())
        notes += ['```', '', 'Verify downloads with `sha256sum -c SHA256SUMS.txt`.']
        (stage / 'RELEASE_NOTES.md').write_text('\n'.join(notes) + '\n')
        (stage / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(stage.iterdir())))
        stage.rename(destination)
        print(f'Ready: {destination} ({len(artifacts)} bootloader assets). Nothing uploaded.')
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def verify(directory):
    checks = {}
    for line in (directory / 'SHA256SUMS.txt').read_text().splitlines():
        checksum, name = line.split('  ', 1)
        require(re.fullmatch(r'[0-9a-f]{64}', checksum) and
                re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name) and
                name not in checks and name != 'SHA256SUMS.txt', 'Invalid checksum index.')
        checks[name] = checksum
    require({'build-manifest.json', 'RELEASE_NOTES.md'} <= checks.keys(), 'Missing metadata.')
    require({p.name for p in directory.iterdir()} == set(checks) | {'SHA256SUMS.txt'},
            'Unexpected or missing files in release directory.')
    for name, expected in checks.items():
        p = directory / name
        require(p.is_file() and not p.is_symlink() and digest(p) == expected,
                f'Checksum mismatch: {name}')
    manifest = json.loads((directory / 'build-manifest.json').read_text())
    require(manifest['schema'] == 1 and re.fullmatch(r'[0-9a-f]{40,64}', manifest['commit']),
            'Invalid release manifest.')
    require(set(checks) == {'build-manifest.json', 'RELEASE_NOTES.md'} |
            {a['file'] for a in manifest['artifacts']}, 'Manifest asset list mismatch.')
    for a in manifest['artifacts']:
        require(checks[a['file']] == a['sha256'] and
                (directory / a['file']).stat().st_size == a['bytes'], 'Manifest checksum/size mismatch.')
    return manifest


def publish(args, directory):
    manifest = verify(directory)
    require(manifest['tag'] == args.tag and manifest['repository'] == args.repo,
            'Tag/repository does not match the staged release.')
    visibility = run(args.gh, 'repo', 'view', args.repo, '--json', 'visibility',
                     '--jq', '.visibility', capture=True).strip()
    require(visibility == 'PUBLIC', 'Repository must be public for public firmware downloads.')
    def remote_commit():
        ref = json.loads(run(args.gh, 'api', f'repos/{args.repo}/git/ref/tags/{args.tag}', capture=True))['object']
        for _ in range(8):
            if ref['type'] == 'commit':
                return ref['sha']
            require(ref['type'] == 'tag', 'Release ref does not resolve to a commit.')
            ref = json.loads(run(args.gh, 'api', f'repos/{args.repo}/git/tags/{ref["sha"]}', capture=True))['object']
        raise RuntimeError('Excessively nested release tag.')
    require(remote_commit() == manifest['commit'],
            'Push the release tag pointing to the built commit before publishing.')
    # Existing releases are never overwritten. A network failure may leave a
    # draft; the error preserves it for review instead of replacing any assets.
    run(args.gh, 'release', 'create', args.tag, '--repo', args.repo, '--verify-tag',
        '--draft', '--title', args.tag, '--notes-file', directory / 'RELEASE_NOTES.md')
    assets = sorted(directory.iterdir())
    try:
        run(args.gh, 'release', 'upload', args.tag, '--repo', args.repo, *assets)
        with tempfile.TemporaryDirectory(prefix='meshcore-release-verify-') as tmp:
            run(args.gh, 'release', 'download', args.tag, '--repo', args.repo, '--dir', tmp)
            fetched = Path(tmp)
            verify(fetched)
            require({p.name: digest(p) for p in fetched.iterdir()} ==
                    {p.name: digest(p) for p in assets}, 'Uploaded assets differ from local assets.')
        require(remote_commit() == manifest['commit'], 'Remote tag changed during upload.')
        run(args.gh, 'release', 'edit', args.tag, '--repo', args.repo, '--draft=false')
        run(args.gh, 'release', 'view', args.tag, '--repo', args.repo, '--json', 'url', '--jq', '.url')
    except BaseException:
        print('Publication incomplete. Inspect the GitHub release; uploaded assets were not overwritten. '
              'A failed upload/verification leaves a draft. Do not blindly republish.', file=sys.stderr)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['build', 'publish'])
    parser.add_argument('--tag', required=True)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--make', default='make')
    parser.add_argument('--cross', default='arm-none-eabi-')
    parser.add_argument('--nrfutil', default='adafruit-nrfutil')
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--version', default='0.9.2-OTAFIX2.3-BP1.4-LP-1.6')
    parser.add_argument('--board', action='append', default=[])
    parser.add_argument('--gh', default='gh')
    args = parser.parse_args()
    check_tag(args.tag)
    require(bool(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo)), 'Invalid repository.')
    destination = Path(args.directory).expanduser().resolve() / args.tag
    if args.action == 'build':
        root = Path(run('git', 'rev-parse', '--show-toplevel', capture=True).strip()).resolve()
        require(Path.cwd().resolve() == root, 'Run from the repository root.')
        require(root not in destination.parents, 'RELEASE_DIR must be outside the source tree.')
        build(args, destination)
    else:
        publish(args, destination)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, KeyError, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        sys.exit(1)
