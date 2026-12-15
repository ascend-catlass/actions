"""Remove stale RDV labels from a CATLASS pull request after it is updated.

RDV-SUCC / RDV-FAIL / RDV-RUNNING describe the result of one RDV run. Once
the PR is updated that result no longer applies, so the labels are removed
and the PR has to be tested again.

DELETE may answer 204 or an empty body, so every removal is verified with a
follow-up GET rather than trusting the write response.
"""
from datetime import datetime
import os
import re
import sys

from atomgit_api import AtomGitAPI, resolve_token

PROJECT = '/repos/cann/catlass'
RDV_LABELS = ('RDV-SUCC', 'RDV-FAIL', 'RDV-RUNNING')


def label_names(pr):
    """Read label names from a PR response, accepting both shapes."""
    if not isinstance(pr, dict) or not isinstance(pr.get('labels'), list):
        raise ValueError('Invalid AtomGit PR response')
    out = []
    for label in pr['labels']:
        name = label if isinstance(label, str) else (
            label.get('title') or label.get('name')) if isinstance(label, dict) else None
        if isinstance(name, str) and name:
            out.append(name)
    return out


def validate_number(value):
    if (not isinstance(value, str) or not value.isascii()
            or not value.isdecimal() or int(value) <= 0):
        raise ValueError('Invalid PR number')
    return int(value)


def timestamp(value):
    """Require an unambiguous, timezone-aware event/PR version."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing PR updated_at")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("PR updated_at must include a timezone")
    return result


def remove(api, pr_number, event_updated_at="", event_sha=""):
    """Remove RDV labels. Returns a short status string."""
    number = validate_number(pr_number)
    if event_sha and not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", event_sha):
        raise ValueError("Invalid event head commit")
    event_time = timestamp(event_updated_at) if event_updated_at or not event_sha else None
    path = f'{PROJECT}/pulls/{number}'

    pr = api.request('GET', path)
    if not isinstance(pr, dict) or not isinstance(pr.get('state'), str):
        raise ValueError('Invalid AtomGit PR response')
    if pr['state'] not in {'opened', 'open'}:
        return 'pr_not_open'

    # Commit identity detects later pushes; time also protects labels added
    # while this event was queued, even if the head commit did not change.
    if event_sha:
        head = pr.get("head") or {}
        commit = pr.get("last_commit") or {}
        current_sha = (head.get("sha") or commit.get("id") or commit.get("sha")
                       or pr.get("git_commit_no") or pr.get("sha"))
        if not isinstance(current_sha, str) or current_sha.casefold() != event_sha.casefold():
            return "stale_event"
    if event_time is not None and timestamp(pr.get("updated_at")) > event_time:
        return "stale_event"

    present = [name for name in label_names(pr) if name in RDV_LABELS]
    if not present:
        return 'no_rdv_label'

    for name in present:
        api.request('DELETE', f'{path}/labels/{name}')

    # Verify: a failed delete must not look like success.
    remaining = [name for name in label_names(api.request('GET', path))
                 if name in RDV_LABELS]
    if remaining:
        raise RuntimeError('RDV labels still present: ' + ', '.join(remaining))
    return 'removed:' + ','.join(present)


def main():
    status = remove(AtomGitAPI(resolve_token()), os.environ.get('PR_NUMBER', ''),
                    os.environ.get('EVENT_UPDATED_AT', ''),
                    os.environ.get('EVENT_SHA', ''))
    print(status)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
        stream.write(f'result={status}\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        # Avoid dumping request details, which can contain credentials.
        print(f'STOP: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(1)
