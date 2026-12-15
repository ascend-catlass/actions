# Reset RDV labels

[中文](../../zh/actions/atomgit-rdv-reset.md) · [English](../../en/actions/atomgit-rdv-reset.md)

`atomgit-rdv-reset`

## What it does

Removes `RDV-SUCC`, `RDV-FAIL` and `RDV-RUNNING` from a pull request.

The labels describe the outcome of one RDV run. Once the PR changes that
outcome no longer applies, so the labels are cleared and the PR goes back to
needing a test.

## When to use it

Dispatched when a PR update has a new diff (`changes.latest_merge_request_diff_id`) or evidence of a changed code commit and carries an RDV label. Changes to only `updated_at` or labels never trigger it, even when top-level `labels` is populated.

## Process

1. Read the PR state and its labels.
2. Stop at once if the PR is closed or merged.
3. Compare the live head with the event target commit. A mismatch or missing live head returns `stale_event` without deleting.
4. Also check the event time when supplied. A later PR `updated_at` returns `stale_event`, protecting labels added to the same commit while queued.
5. Delete present RDV labels, then read the PR back; raise if a label remains.

## Before you start

- GitHub-hosted Linux runner; the Action uses Python 3.12.
- An ATOMGIT_TOKEN that can write PR labels (falls back to GITCODE_TOKEN when empty).
- Only targets cann/catlass.

## Example

```yaml
- uses: ascend-catlass/actions/.github/actions/atomgit-rdv-reset@main
  with:
    pr-number: '123'
    event-sha: '0123456789abcdef0123456789abcdef01234567'
    event-updated-at: '2026-10-28T10:00:00+08:00'
    token: ${{ secrets.ATOMGIT_TOKEN || secrets.GITCODE_TOKEN }}
```

## Inputs

| Input | Required | Default | Description |
| --- | --- | --- | --- |
| `pr-number` | Yes | — | Pull request number in cann/catlass. |
| `event-sha` | No | `""` | Target commit from the triggering event; preferred identity check. |
| `event-updated-at` | No | `""` | Trigger PR update time, ISO 8601 with timezone; required as a conservative fallback when commit is unavailable. |
| `token` | Yes | — | AtomGit token that can write PR labels. |

## Outputs

| Output | Description |
| --- | --- |
| `result` | `removed:<labels>`, `no_rdv_label`, `pr_not_open` or `stale_event`. |

## Notes

Code updates depend on commit identity; a timestamp change alone is not evidence. Event time is the fallback when commit identity is unavailable. Missing both versions or invalid timestamps fail without deleting. The gateway optionally restricts actors through `RDV_RESET_ACTORS`: comma separated, case insensitive, and unrestricted when empty (the default).

Only these three labels are touched. Every delete is verified with a fresh
read so a failed removal is never reported as success.
