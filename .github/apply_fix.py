"""Applies a patch from the fixing job, if it only edits files that fixes may touch. Usage: python .github/apply_fix.py fix.patch"""
import subprocess, sys
from pathlib import Path

ALLOWED = {'data.json', 'gates.json', 'climbs.json', 'index.html', 'logic.js', 'save.js', 'tracker.py', 'test_logic.py', 'test_tracker.py'}


def git(*arguments):
    return subprocess.run(['git', *arguments], check=True, capture_output=True, encoding='utf-8').stdout


def refusal(patch):
    """Why the patch must not be applied, or None."""
    if not Path(patch).stat().st_size:
        return 'the patch is empty'
    # With -z, a renamed file's names stand alone, without the counts and tabs that lead an edited one
    changes = [line.split('\t')[-1] for line in git('apply', '--numstat', '-z', patch).split('\0')]
    if other := sorted(set(changes) - ALLOWED - {''}):
        return f'it touches {", ".join(other)}'
    if extra := git('apply', '--summary', patch).strip():  # created, deleted or renamed files, and links
        return f'it does more than edit: {extra}'


if __name__ == '__main__':
    if why := refusal(sys.argv[1]):
        raise SystemExit(f'Refused: {why}')
    git('apply', sys.argv[1])
    print(git('diff', '--stat'))
