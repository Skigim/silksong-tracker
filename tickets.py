"""Prints the GitHub issues that are safe to work on without asking, as JSON. Anyone can open an issue, so only the owner's own count, and those the owner has labelled "approved" and nobody has changed since. Needs the gh command, signed in."""
import json, subprocess

OWNER, REPO = 'Skigim', 'silksong-tracker'
APPROVED, WAITING = 'approved', 'needs owner'
QUERY = '''query($owner: String!, $repo: String!) {repository(owner: $owner, name: $repo) {issues(first: 50, states: OPEN, orderBy: {field: CREATED_AT, direction: ASC}) {nodes {
  number title body lastEditedAt author {login} labels(first: 20) {nodes {name}}
  comments(last: 50) {nodes {body author {login} editor {login}}} editor {login}
  timelineItems(last: 100, itemTypes: [LABELED_EVENT, RENAMED_TITLE_EVENT]) {nodes {__typename
    ... on LabeledEvent {createdAt actor {login} label {name}} ... on RenamedTitleEvent {createdAt}}}}}}}'''


def by_owner(thing, key='author'):
    return (thing[key] or {}).get('login') == OWNER


def ready(issue):
    if WAITING in (labels := [n['name'] for n in issue['labels']['nodes']]):
        return False
    if by_owner(issue):
        return issue['editor'] is None or by_owner(issue, 'editor')
    events = issue['timelineItems']['nodes']
    approvals = [e['createdAt'] for e in events if e['__typename'] == 'LabeledEvent' and e['label']['name'] == APPROVED and by_owner(e, 'actor')]
    changes = [e['createdAt'] for e in events if e['__typename'] == 'RenamedTitleEvent'] + [issue['lastEditedAt'] or '']
    return APPROVED in labels and bool(approvals) and max(changes) < max(approvals)


def tidy(issue):
    """What to work from. Comments by other people are left out."""
    return {'number': issue['number'], 'title': issue['title'], 'body': issue['body'],
            'comments': [c['body'] for c in issue['comments']['nodes'] if by_owner(c) and (c['editor'] is None or by_owner(c, 'editor'))]}


def main():
    out = subprocess.run(['gh', 'api', 'graphql', '-f', f'query={QUERY}', '-f', f'owner={OWNER}', '-f', f'repo={REPO}'], capture_output=True, encoding='utf-8', check=True).stdout
    issues = json.loads(out)['data']['repository']['issues']['nodes']
    mine = [tidy(i) for i in issues if ready(i)]
    print(json.dumps({'ready': mine, 'left for the owner': [i['number'] for i in issues if not ready(i)]}, indent=2))


if __name__ == '__main__':
    main()
