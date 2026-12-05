# Abuse handling

How an operator handles a report of something shared on cad.fun. The rules people are held to are the service's
`/acceptable-use` page (`src/pages/rules.ts`); how it is built is [docs/design/hosted.md](../../docs/design/hosted.md),
"Reports and takedowns".

## Where reports come from

- The report form, `/report`, linked from every share's page. Each report is a row of D1's `reports`: the share's
  id, a reason (`illegal`, `copyright`, `malware`, `harassment`, `other`), the reporter's words, an address to
  answer if they gave one, the time. Nothing of where it came from.
- Mail to `contact@cad.fun`: copyright notices, contested removals, anything else. Receiving that mail is set up
  outside the service.

## The operator's key

The routes below answer only `Authorization: Bearer <ADMIN_TOKEN>`, the Worker's secret (set by hand,
[README.md](README.md), "Set-up, once"); to anything else, and on a Worker where it is unset, every one answers
`404`, as does an address past 60 requests a minute. Keep the key out of shell history:

```bash
read -rs ADMIN_TOKEN && export ADMIN_TOKEN
CAD=https://cad.fun                        # or https://staging.cad.fun
admin() { curl -sS -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" "$@"; }
```

| Do | Command |
|---|---|
| List open reports (`?state=resolved` or `all`) | `admin "$CAD/v1/admin/reports"` |
| See a report, its share and what was done | `admin "$CAD/v1/admin/reports/<report>"` |
| See a share: owner, document, reports, actions | `admin "$CAD/v1/admin/shares/<share>"` |
| Download a share's files (not for CSAM, below) | `admin -o share.zip "$CAD/v1/admin/shares/<share>/zip"` |
| Take a share down | `admin -X POST "$CAD/v1/admin/shares/<share>/takedown" -d '{"report": "<report>", "note": "why"}'` |
| Restore it | `admin -X POST "$CAD/v1/admin/shares/<share>/restore" -d '{"note": "why"}'` |
| See an account | `admin "$CAD/v1/admin/accounts/<account>"` |
| Suspend an account | `admin -X POST "$CAD/v1/admin/accounts/<account>/suspend" -d '{"reason": "one line it is told", "report": "<report>"}'` |
| Lift a suspension | `admin -X POST "$CAD/v1/admin/accounts/<account>/unsuspend" -d '{"note": "why"}'` |
| Resolve a report | `admin -X POST "$CAD/v1/admin/reports/<report>/resolve" -d '{"resolution": "what was done"}'` |

`report` and `note` are optional on every change; give the report wherever there is one. Every change is recorded in
D1's `actions` (what, when, the share or account, the report, the note), kept a year.

What each does:

- **Takedown**: the share's id answers `410 gone` on every read (its page, manifest, packs, zip, a clone, a read
  on a machine, the MCP server's), saying only that it is no longer available, for good. Its owner cannot share the
  document again, nor the same bytes under another file, and is told to write to the abuse address. The share's row
  and pinned revision are kept, so a restore brings it back as it was. An earlier share-service link is deleted from
  its bucket (it cannot be restored) and its id answers `410`.
- **Suspension**: every share of the account answers `410`; its personal tokens, apps and computers are refused
  (`403 suspended`, with the reason, or `401` on the MCP server), its browser sessions sign in nothing, and signing
  in again shows the one-line reason and how to contest it. It cannot publish, upload or build. Nothing is deleted,
  and its owner can no longer delete anything. Lifting it restores all of it; shares taken down stay down. Deleting
  the account's data is a separate action: its owner's (`DELETE /v1/account`, which a suspension blocks), or the
  operator's, by hand (below).

**Deleting an account by hand** does what the owner's deletion does, in its order. First the account's grants, so
no app or computer it signed in acts for it again: they are in KV, not D1, every key under `grant:<account>:` and
`token:<account>:`, and deleting the row alone leaves them working until each lapses, 30 days after its last use.
Then its row in D1, which takes every row of it with it; the sweep erases its files within a day. From
`apps/hosted`, with Wrangler at the deploy's pin (`WRANGLER` in `.github/workflows/deploy-hosted.yml`):

```bash
ACCOUNT='<account>'
DB=cad-fun KV=cad-fun-oauth                # staging: DB=cad-fun-staging KV=cad-fun-staging-oauth
wrangler() { npx --yes wrangler@4.167.0 "$@"; }
KV_ID="$(wrangler kv namespace list | jq -r --arg title "$KV" '.[] | select(.title == $title) | .id')"
for prefix in "token:$ACCOUNT:" "grant:$ACCOUNT:"; do
  wrangler kv key list --namespace-id "$KV_ID" --remote --prefix "$prefix" > keys.json
  wrangler kv bulk delete keys.json --namespace-id "$KV_ID" --remote --force
done
rm keys.json
wrangler d1 execute "$DB" --remote --command "DELETE FROM accounts WHERE id = '$ACCOUNT'"
```

## Triage

1. Read the report and look at the share (`shares/<id>`): who owns it, what else they share, earlier reports.
   Look only as far as needed to decide.
2. Decide by the reason:
   - **CSAM**: the steps below, at once.
   - **Malware or phishing**: take it down once confirmed; suspend where the account exists for it.
   - **Copyright**: act on a notice that holds what `/acceptable-use` lists; take down what it names and tell the
     owner (their account's email), who may send a counter-notice. Restore after a valid counter-notice unless the
     sender says within 10 to 14 business days that they have sued. Suspend an account that infringes repeatedly.
   - **Harassment or personal data, other illegal content**: take it down where it breaks the rules; suspend for
     repeated or severe cases.
   - **Nothing wrong**: no action.
3. Resolve the report saying what was done. Answer the reporter if they gave an address and it helps; never tell
   them who owns the share.
4. A contested removal (mail to the abuse address): review it afresh; restore and lift what was wrong, and say so.

## Timelines to aim for

| What | Aim |
|---|---|
| Apparent CSAM | Removed and reported to NCMEC the same day it is seen |
| Malware, phishing, credible threats | Within 24 hours |
| Copyright notices | Within 2 business days |
| Everything else, and contested removals | Within 7 days |

The form takes 10 reports of one share and 1,000 in all a day; past that it sends people to the abuse address, so
read that mail too.

## What to preserve

- Keep the share and its account in place: a takedown keeps the share's revision, and a suspension keeps the owner
  from deleting anything. Do not delete the account or the file while preservation is due.
- Record in the action's note what was seen and decided, never the content itself.
- A resolved report goes a year after it is resolved, and each action a year after it was made, whatever its report
  (the daily sweep): an action on a report still open goes first. Copy out what must last longer (a legal hold, a
  CyberTipline report number) before the earliest of these, to the operator's own records.

## Child sexual abuse material

1. **Do not view more than needed** to judge it apparent CSAM. Do not download it (no `zip` route), copy, forward or
   screenshot it, and do not show it to anyone but those who must report it.
2. **Preserve**: suspend the account (`suspend`, reason "Breaks the acceptable use rules"), which keeps the owner
   from deleting it, and keep the file and the account as they are: US law requires the provider to preserve what
   it reports (18 U.S.C. 2258A(h): a year from the report).
3. **Report** to NCMEC's CyberTipline (report.cybertip.org) as soon as reasonably possible: the share's link and id,
   the account's id and email, when it was shared, and how it came to light. Note the report's number.
4. **Remove**: take the share down (`takedown`, with the report's id), and every other share of the account found to
   hold such material.
5. **Record**: resolve the report with "CSAM: reported to NCMEC, number <n>; taken down; suspended", and keep the
   number in the operator's own records for as long as preservation lasts.
6. After preservation ends, or as law enforcement directs, delete the account's data (above). Its takedowns stay, so
   the same bytes are shared by no one again.
