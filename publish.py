"""Tests, pushes and deploys what is committed on main, then checks that the live page matches. Stops at the first problem. Needs the vercel command, signed in, and site/ linked to its project.

With --tested it skips the tests, for a workflow that ran them in a job without the keys.
"""
import shutil, subprocess, sys, time, urllib.request
from pathlib import Path

import build_site

HERE = Path(__file__).parent
SITE, LIVE = HERE / 'site', 'https://silksong-pickups.vercel.app'


def run(*command, cwd=HERE):
    return subprocess.run([shutil.which(command[0]) or command[0], *command[1:]], cwd=cwd, check=True, capture_output=True, encoding='utf-8').stdout.strip()


def differing():
    """Published files that the live site serves differently."""
    out = []
    for name in build_site.PAGE:
        with urllib.request.urlopen(f'{LIVE}/{name}') as reply:
            if reply.read() != (SITE / name).read_bytes():
                out.append(name)
    return out


def main():
    if run('git', 'branch', '--show-current') != 'main' or run('git', 'status', '--porcelain', '--untracked-files=no'):
        raise SystemExit('Publish from main, with everything committed.')
    run('git', 'fetch', 'origin', 'main')
    if run('git', 'rev-list', 'HEAD..origin/main'):
        raise SystemExit('GitHub has commits that this folder lacks. Pull them first.')
    if '--tested' not in sys.argv:
        print('Testing', flush=True)
        run(sys.executable, '-B', '-m', 'unittest')
    build_site.build(SITE)
    run('git', 'push', 'origin', 'main')
    print('Deploying', flush=True)
    run('vercel', 'deploy', '--prod', '--yes', '--non-interactive', cwd=SITE)
    for _ in range(10):
        if not (wrong := differing()):
            return print(f'{LIVE} is up to date.')
        time.sleep(3)
    raise SystemExit(f'Deployed, but the live site still differs in: {", ".join(wrong)}')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as e:
        raise SystemExit(f'{" ".join(map(str, e.cmd))} failed:\n{e.stdout}\n{e.stderr}')
