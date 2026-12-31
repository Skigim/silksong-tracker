"""Checks which GitHub issues may be worked on without asking, and which patches may be applied. Run with: python -m unittest"""
import subprocess, sys, tempfile, unittest
from pathlib import Path

from tickets import ready, tidy


def issue(author='stranger', labels=(), edited=None, editor=None, events=(), comments=()):
    return {'number': 1, 'title': 't', 'body': 'b', 'author': author and {'login': author}, 'lastEditedAt': edited, 'editor': editor and {'login': editor},
            'labels': {'nodes': [{'name': n} for n in labels]}, 'timelineItems': {'nodes': list(events)}, 'comments': {'nodes': list(comments)}}


def approval(at, actor='Skigim', label='approved'):
    return {'__typename': 'LabeledEvent', 'createdAt': at, 'actor': {'login': actor}, 'label': {'name': label}}


class Tickets(unittest.TestCase):
    def test_owner(self):
        self.assertTrue(ready(issue('Skigim')))
        self.assertTrue(ready(issue('Skigim', edited='2026-01-02', editor='Skigim')))
        self.assertFalse(ready(issue('Skigim', edited='2026-01-02', editor='stranger')))
        self.assertFalse(ready(issue('Skigim', labels=['needs owner'])))

    def test_others_need_approval(self):
        yes = approval('2026-01-02')
        self.assertFalse(ready(issue()))
        self.assertFalse(ready(issue(None)))  # a deleted account
        self.assertTrue(ready(issue(labels=['approved'], events=[yes])))
        self.assertTrue(ready(issue(labels=['approved'], events=[yes], edited='2026-01-01', editor='stranger')))
        self.assertFalse(ready(issue(events=[yes])))  # taken off again
        self.assertFalse(ready(issue(labels=['approved'], events=[approval('2026-01-02', 'stranger')])))
        self.assertFalse(ready(issue(labels=['approved', 'bug'], events=[approval('2026-01-02', label='bug')])))

    def test_changes_undo_approval(self):
        yes, renamed = approval('2026-01-02'), {'__typename': 'RenamedTitleEvent', 'createdAt': '2026-01-03'}
        self.assertFalse(ready(issue(labels=['approved'], events=[yes], edited='2026-01-03', editor='stranger')))
        self.assertFalse(ready(issue(labels=['approved'], events=[yes, renamed])))
        self.assertTrue(ready(issue(labels=['approved'], events=[yes, renamed, approval('2026-01-04')])))

    def test_only_owner_comments_are_read(self):
        said = [{'body': body, 'author': {'login': who}, 'editor': editor and {'login': editor}} for who, body, editor in
                (('Skigim', 'mine', None), ('stranger', 'theirs', None), ('Skigim', 'altered', 'stranger'))]
        self.assertEqual(tidy(issue('Skigim', comments=said))['comments'], ['mine'])


class Patches(unittest.TestCase):
    def apply(self, change):
        """What data.json holds after apply_fix.py takes the patch that a change makes, or None if refused, and what it says."""
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)

            def git(*arguments):
                return subprocess.run(['git', '-c', 'core.autocrlf=false', '-c', 'user.name=t', '-c', 'user.email=t@t', *arguments], cwd=folder, check=True, capture_output=True).stdout

            for file in ('data.json', 'index.html', 'publish.py'):
                (folder / file).write_text('old\n')
            git('init', '--quiet')
            git('add', '.')
            git('commit', '--quiet', '-m', 'start')
            change(folder, git)
            git('add', '--all')
            patch = git('diff', '--cached', '--binary')
            git('reset', '--hard', '--quiet')
            (folder / 'fix.patch').write_bytes(patch)
            done = subprocess.run([sys.executable, '-B', Path(__file__).parent / '.github/apply_fix.py', 'fix.patch'], cwd=folder, capture_output=True, encoding='utf-8')
            return None if done.returncode else (folder / 'data.json').read_text(), done.stderr

    def refused(self, why, change):
        applied, said = self.apply(change)
        self.assertIsNone(applied)
        self.assertIn('Refused: ' + why, said)

    def test_edits(self):
        self.assertEqual(self.apply(lambda d, git: (d / 'data.json').write_text('new\n')), ('new\n', ''))

    def test_refusals(self):
        self.refused('the patch is empty', lambda d, git: None)
        self.refused('it touches publish.py', lambda d, git: [(d / n).write_text('new\n') for n in ('data.json', 'publish.py')])
        self.refused('it touches new.py', lambda d, git: (d / 'new.py').write_text('new\n'))
        self.refused('it touches publish.py', lambda d, git: git('mv', '-f', 'publish.py', 'index.html'))
        self.refused('it does more than edit', lambda d, git: (d / 'data.json').unlink())
        self.refused('it does more than edit', lambda d, git: (d / 'save.js').write_text('new\n'))


if __name__ == '__main__':
    unittest.main()
