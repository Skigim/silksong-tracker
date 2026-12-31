"""Checks which GitHub issues may be worked on without asking. Run with: python -m unittest"""
import unittest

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


if __name__ == '__main__':
    unittest.main()
