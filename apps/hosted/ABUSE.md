# Abuse handling

How an operator handles a report of something shared on cad.fun. The rules people are held to are the service's
`/acceptable-use` page (`site/pages/rules.ts`); how the service is built is
[docs/design/hosted.md](../../docs/design/hosted.md) (**Moderation**).

## Where reports come from

- **The report form**, `/report`, which anyone can use with no account: a shared document's page opens it from its
  ⋯ menu (Report), its link filled in, and every front page's footer links to it. A report names the document's link,
  why (a closed list: `illegal`, `copyright`, `malware`, `harassment`, `csam`, `other`), the reporter's own words
  (2,000 characters at most) and, where they give one, their address. The form answers the same whatever the link
  names, so a reporter learns nothing about the document or its owner. The service keeps each report a year.
- **Mail** to `contact@cad.fun` (`ABUSE_ADDRESS`, `site/pages/page.ts` and `cad_fun/auth/accounts.py`): reports,
  copyright notices, contested removals, anything else. Receiving that mail is set up outside the service.

A new report reaches the operator by mail through the stage's SNS topic (the stack's `ReportsTopic`), which mails the
address given as `--reports-to` at deploy (the stack's `ReportsTo`; SNS asks that address once to confirm). The topic
mails a report only where its link names a document that is there and shared, once a day a document, and 50 a day at
most, the 50th saying it is the day's last; every report is kept whether or not it was mailed, so `reports` (below)
lists them all. The mail and `reports` name the document by its own link, built from its id, never the link the
reporter typed, and the commands print what a reporter typed with control characters escaped. The form takes 5
reports an hour from an address and is never closed by the day's total, so no one can fill it to silence everyone
else.

The service answers at most the stage's rate (50 requests a second) for everyone together: anyone at that rate stops
the API, the report form included, and only a per-address rule at the edge closes that, which is a firewall's
standing cost (AWS WAF's rate rule, about $6 a month a stage); the owner decides on the firewall. Until then, mail to
`contact@cad.fun` still reaches the operator.

A document shared on the service is reached by its link, `https://cad.fun/p/<id>`: the id is the document's.

## What an operator can do

Every act is a command of the deploy script, run with AWS credentials for the stage's account and region; no route of
the service reaches any of it. Each command that changes something records the act, with the AWS identity that ran
it (`sts get-caller-identity`'s ARN), when, and why; `actions` lists them. Records are kept a year.

```bash
STAGE=production   # or staging
python3 scripts/deploy/hosted_aws.py reports --stage $STAGE [--most N]       # the newest reports
python3 scripts/deploy/hosted_aws.py reports --stage $STAGE --show <report>  # one, with its document's state now
python3 scripts/deploy/hosted_aws.py takedown --stage $STAGE --document <id|link> --reason <reason> [--report <report>]
python3 scripts/deploy/hosted_aws.py restore --stage $STAGE --document <id|link>
python3 scripts/deploy/hosted_aws.py suspend --stage $STAGE --account <account> --reason "Breaks the acceptable use rules"
python3 scripts/deploy/hosted_aws.py unsuspend --stage $STAGE --account <account>
python3 scripts/deploy/hosted_aws.py actions --stage $STAGE [--most N]       # what operators did
```

**Take a document down.** Its share ends and it is marked taken down, in one change its page hears. Only for `csam`
and `illegal`, the reasons the law asks what was taken down to be preserved for, are its files first copied under the
bucket's `held/<document>/` (kept a year from the takedown by the bucket's lifecycle, whatever happens to the account);
for any other reason nothing is copied, and the takedown's record keeps only the files' digests, which are what block
them. From then:

- its link works for no one but its owner: a visitor or another account is answered as for a document that is not
  there;
- its owner's home marks it **Taken down**, and its menu's "Why it was taken down…" says the reason and where to
  contest it;
- sharing it again is refused (`403`, `code` `taken_down`), and so is sharing any document, of any account, with any
  of the same files (by their SHA-256 digests), including a new version of it;
- deleting it, or its account, removes nothing from the takedown's record or its held files, where it has any.

**Restore it**, when a takedown was wrong or a counter-notice holds: its files are free again, its held copies (where
any) deleted, and, where it is still there, it is unmarked and shared again as it was.

**Suspend an account**: every credential of it is refused (`403 suspended`, "This account is suspended: <reason>. To
contest it, write to contact@cad.fun."; the MCP server, `401`), its browser sessions sign in no one, its event sockets
are refused, and signing in again ends on a page that says the same. Every document it shared answers a visitor as one
that is not there. It cannot publish, upload, change or delete anything, nor delete itself. Nothing is deleted.
**Unsuspend** brings everything back as it was.

**Delete an account by hand**, as its owner's deletion does: mark it, and the sweeper deletes everything of it within
the hour (**Deletion and the sweep** in the design). There is no command: it is one AWS CLI call, deliberately apart.

```bash
TABLE="$(aws cloudformation describe-stacks --stack-name "cad-fun-$STAGE" \
  --query "Stacks[0].Outputs[?OutputKey=='AccountsTable'].OutputValue" --output text)"
aws dynamodb update-item --table-name "$TABLE" --key '{"id": {"S": "<account>"}}' \
  --condition-expression 'attribute_exists(email) AND attribute_not_exists(deleting)' \
  --update-expression 'SET deleting = :now, sweep_queue = :due, sweep_due = :now' \
  --expression-attribute-values "{\":now\": {\"N\": \"$(date +%s)\"}, \":due\": {\"S\": \"due\"}}"
```

Never while preservation is due (below): a deletion cannot be undone (a takedown's held files and records outlast it).

### What an operator's credentials need

The stack makes a managed policy for it (`cad-fun-<stage>-OperatorPolicy-<suffix>`, its ARN the stack's output
`OperatorPolicy`); attach it to the person or role that runs the commands, and nothing more:

| Permission | On | For |
|---|---|---|
| `cloudformation:DescribeStacks` | the stage's stack | finding its tables and bucket |
| `dynamodb:GetItem`, `PutItem`, `DeleteItem`, `Query`, `BatchGetItem` | the moderation table | reports, takedowns, blocked digests, the record of acts |
| `dynamodb:GetItem`, `UpdateItem`, `PutItem`, `ConditionCheckItem` | the accounts, documents and feed tables | a document unshared and marked, the change in its account's feed, a suspension |
| `s3:GetObject` | `accounts/*/blobs/*` | reading a document's files to hold them |
| `s3:PutObject`, `s3:DeleteObject` | `held/*` | holding them, and deleting them on a restore |

`sts:GetCallerIdentity`, which names who ran a command, needs no permission. Deleting an account by hand needs
`dynamodb:UpdateItem` on the accounts table, which the policy holds.

## Triage

1. Read the report (`reports --show`) and look at the document: who owns it, and what else they share. Look only as
   far as needed to decide.
2. Decide by the reason:
   - **CSAM**: the steps below, at once.
   - **Malware or phishing**: take it down once confirmed; suspend the account where it shares more.
   - **Copyright**: take down what a notice that holds what `/acceptable-use` lists names (`--reason copyright
     --report <report>`); the owner sees it taken down on their home, and may send a counter-notice. Restore after a
     valid counter-notice unless the sender says within 10 to 14 business days that they have sued. Suspend an
     account that infringes repeatedly.
   - **Harassment or personal data, other illegal content**: take it down; suspend at once for severe cases.
   - **Nothing wrong**: no action.
3. Answer the reporter if they gave an address and it helps; never tell them who owns the document.
4. A contested takedown or suspension (mail to the abuse address): review it afresh; restore or lift what was wrong,
   and say so.

## Timelines to aim for

| What | Aim |
|---|---|
| Apparent CSAM | Removed and reported to NCMEC the same day it is seen |
| Malware, phishing, credible threats | Within 24 hours |
| Copyright notices | Within 2 business days |
| Everything else, and contested removals | Within 7 days |

## What is kept, and for how long

| What | Where | Kept |
|---|---|---|
| A report (link, reason, words, the reporter's address where given) | the moderation table | a year |
| An operator's act (what, to what, why, who, when) | the moderation table | a year |
| A takedown (the document, its account, its files' digests, why, who, when) | the moderation table | while it is in force, then a year after it is restored |
| A takedown's files, for `csam` and `illegal` alone | the bucket's `held/<document>/` | a year from the takedown, or until it is restored |

A takedown for `csam` or `illegal` keeps the document's files however the account changes: neither deleting the document
nor its account touches them. A takedown for any other reason keeps no copy of them, only their digests: the terms
promise that deleted content is gone but what the law asks to keep. What must last longer (a legal hold, a CyberTipline
report number) is copied out to the operator's own records.

## Child sexual abuse material

1. **Do not view more than needed** to judge it apparent CSAM. Do not download, copy, forward or screenshot it, and do
   not show it to anyone but those who must report it.
2. **Preserve and remove**: `takedown --reason csam` (its files held, its link dead, its bytes refused everywhere), then
   `suspend` the account (reason "Breaks the acceptable use rules"), which takes every other document it shared from
   its visitors and keeps the owner from deleting anything. US law requires the provider to preserve what it reports
   (18 U.S.C. 2258A(h): a year from the report): the held files and the takedown's record are kept that long.
3. **Report** to NCMEC's CyberTipline (report.cybertip.org) as soon as reasonably possible, by hand: the document's
   link and id, the account's id and email, when it was shared, and how it came to light. Note the report's number.
4. **Record** what was done and the report's number in the operator's own records for as long as preservation lasts.
5. After preservation ends, or as law enforcement directs, delete the account (above).

## Not built yet

- **Copies shared before a takedown.** A takedown refuses its files to every share from then on, but another
  account's document shared earlier with the same bytes stays shared: the service keeps no index from bytes to the
  documents that hold them. The operator finds and takes those down by their reports.
- **Reporting to NCMEC** is by hand (above); the service sends nothing.
- **Mail from the service**: the operator is told by SNS; the reporter and the owner are not mailed (the owner is told
  on their home). Answering either is the operator's own mail.
