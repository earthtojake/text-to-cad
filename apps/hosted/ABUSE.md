# Abuse handling

How an operator handles a report of something shared on cad.fun. The rules people are held to are the service's
`/acceptable-use` page (`site/pages/rules.ts`); how the service is built is
[docs/design/hosted.md](../../docs/design/hosted.md).

What is built is mail to one address and the suspension of an account, set by hand. What the rules page promises
beyond that is listed under **Not built yet**, below: until it is built, the operator does it by the steps here.

## Where reports come from

Mail to `contact@cad.fun` (`ABUSE_ADDRESS`, `site/pages/page.ts` and `cad_fun/auth/accounts.py`): reports, copyright
notices, contested removals, anything else. Receiving that mail is set up outside the service. A document shared on
the service is reached by its link, `https://cad.fun/p/<id>`: the id is the document's.

## What an operator can do

The operator acts with the AWS CLI, with credentials for the stage's account and region, on the stage's accounts table:

```bash
STAGE=production                           # or staging
TABLE="$(aws cloudformation describe-stacks --stack-name "cad-fun-$STAGE" \
  --query "Stacks[0].Outputs[?OutputKey=='AccountsTable'].OutputValue" --output text)"
ACCOUNT='<account>'                        # the document's owner: its item in the documents table names it
```

**Suspend an account.** Its `suspended` (when) and `suspended_reason` (the one line it is told, 200 characters at most):

```bash
aws dynamodb update-item --table-name "$TABLE" --key "{\"id\": {\"S\": \"$ACCOUNT\"}}" \
  --condition-expression 'attribute_exists(email)' \
  --update-expression 'SET suspended = :now, suspended_reason = :why' \
  --expression-attribute-values "{\":now\": {\"N\": \"$(date +%s)\"}, \":why\": {\"S\": \"Breaks the acceptable use rules\"}}"
```

From then, every credential of the account is refused: its personal tokens and the apps and computers signed in with
it answer `403 suspended` with "This account is suspended: <reason>. To contest it, write to contact@cad.fun." (the
MCP server, `401`), its browser sessions sign in no one, and its event sockets are refused; signing in again ends on a
page that says the same, with no session. Every document it shared answers a visitor as one that is not there, its
page and its reads alike. It cannot publish, upload, change or delete anything, nor
delete itself (that is the browser's, which signs in no one). Nothing is deleted.

**Lift it:** `--update-expression 'REMOVE suspended, suspended_reason'` (no values). Everything comes back as it was.

**Delete an account by hand**, as its owner's deletion does: mark it, and the sweeper deletes everything of it, its
credentials refused from the mark (**Deletion and the sweep** in the design). The hourly sweep takes it within the hour:

```bash
aws dynamodb update-item --table-name "$TABLE" --key "{\"id\": {\"S\": \"$ACCOUNT\"}}" \
  --condition-expression 'attribute_exists(email) AND attribute_not_exists(deleting)' \
  --update-expression 'SET deleting = :now, sweep_queue = :due, sweep_due = :now' \
  --expression-attribute-values "{\":now\": {\"N\": \"$(date +%s)\"}, \":due\": {\"S\": \"due\"}}"
```

Never while preservation is due (below): a deletion cannot be undone.

## Triage

1. Read the report and look at the document: who owns it, and what else they share. Look only as far as needed to
   decide.
2. Decide by the reason:
   - **CSAM**: the steps below, at once.
   - **Malware or phishing**: suspend the account once confirmed.
   - **Copyright**: act on a notice that holds what `/acceptable-use` lists; tell the owner (their account's email)
     what it names, ask them to stop sharing it, and suspend where they do not; they may send a counter-notice.
     Restore after a valid counter-notice unless the sender says within 10 to 14 business days that they have sued.
     Suspend an account that infringes repeatedly.
   - **Harassment or personal data, other illegal content**: as copyright: ask, then suspend; suspend at once for
     severe cases.
   - **Nothing wrong**: no action.
3. Answer the reporter if they gave an address and it helps; never tell them who owns the document.
4. A contested suspension (mail to the abuse address): review it afresh; lift what was wrong, and say so.

Keep a record of each report and what was done (what was seen and decided, never the content itself) in the
operator's own records: the service keeps none.

## Timelines to aim for

| What | Aim |
|---|---|
| Apparent CSAM | Removed and reported to NCMEC the same day it is seen |
| Malware, phishing, credible threats | Within 24 hours |
| Copyright notices | Within 2 business days |
| Everything else, and contested removals | Within 7 days |

## What to preserve

- Keep the document and its account in place: a suspension keeps the owner from deleting anything. Do not delete the
  account while preservation is due.
- Copy out what must last (a legal hold, a CyberTipline report number) to the operator's own records.

## Child sexual abuse material

1. **Do not view more than needed** to judge it apparent CSAM. Do not download, copy, forward or screenshot it, and do
   not show it to anyone but those who must report it.
2. **Preserve and remove**: suspend the account (reason "Breaks the acceptable use rules"), which takes every document
   it shared from its visitors and keeps the owner from deleting it; keep the file and the account as they are: US law
   requires the provider to preserve what it reports (18 U.S.C. 2258A(h): a year from the report).
3. **Report** to NCMEC's CyberTipline (report.cybertip.org) as soon as reasonably possible: the document's link and
   id, the account's id and email, when it was shared, and how it came to light. Note the report's number.
4. **Record** what was done and the report's number in the operator's own records for as long as preservation lasts.
5. After preservation ends, or as law enforcement directs, delete the account (above).

## Not built yet

What `/acceptable-use` and this procedure would have, which the service does not do yet:

- **The report form and the Report link.** The rules page says anyone can report "by the Report link on its page, or
  the report form" (`/report`): neither exists; mail is the one way.
- **A takedown of one document.** The rules say a share that breaks them is taken down, its link stopping for good and
  the same document not shared again. Today the operator can only suspend the whole account; a document taken out of
  view alone, kept for preservation and refused if shared again (by its bytes too), is not built.
- **The operator's routes and records.** Reports, takedowns and actions kept by the service (and their year's
  retention) are not built; nor is a command to suspend, lift or delete: the AWS CLI does it, above.
