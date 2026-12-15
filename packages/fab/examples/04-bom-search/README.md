# 4. Bought parts: a short BOM at three distributors

Three lines of a bill of materials searched at DigiKey, Mouser and Nexar
(Octopart). Nothing is uploaded: a search sends only the words.

## Run it

Each distributor gives API keys to its own account holders. From
`packages/fab`, after `npm run build`, with the keys you have:

```sh
FAB_DIGIKEY_CLIENT_ID=... FAB_DIGIKEY_CLIENT_SECRET=... \
FAB_MOUSER_API_KEY=... \
FAB_NEXAR_CLIENT_ID=... FAB_NEXAR_CLIENT_SECRET=... \
node examples/04-bom-search/run.mjs
```

## Output

Captured on 2026-12-14 on a computer with **no distributor keys**, so this is
what fab answers without them: which variables each distributor needs, and
no parts. It has not been run with live keys. The adapters are tested against
recorded responses from each API (`test/vendors/`).

```text
U1: need 10

$ fab search NE555P --limit 3 --vendors digikey,mouser,nexar
  digikey  not-configured: Set FAB_DIGIKEY_CLIENT_ID, FAB_DIGIKEY_CLIENT_SECRET to use the DigiKey API.
  mouser   not-configured: Set FAB_MOUSER_API_KEY to use the Mouser API. Enable the relevant Search or Order History API in My Mouser.
  nexar    not-configured: Set FAB_NEXAR_CLIENT_ID, FAB_NEXAR_CLIENT_SECRET to use the Octopart via Nexar API.

C1: need 100

$ fab search "100nF 50V X7R 0603" --limit 3 --vendors digikey,mouser,nexar
  digikey  not-configured: Set FAB_DIGIKEY_CLIENT_ID, FAB_DIGIKEY_CLIENT_SECRET to use the DigiKey API.
  mouser   not-configured: Set FAB_MOUSER_API_KEY to use the Mouser API. Enable the relevant Search or Order History API in My Mouser.
  nexar    not-configured: Set FAB_NEXAR_CLIENT_ID, FAB_NEXAR_CLIENT_SECRET to use the Octopart via Nexar API.

J1: need 10

$ fab search "USB-C receptacle 16 pin" --limit 3 --vendors digikey,mouser,nexar
  digikey  not-configured: Set FAB_DIGIKEY_CLIENT_ID, FAB_DIGIKEY_CLIENT_SECRET to use the DigiKey API.
  mouser   not-configured: Set FAB_MOUSER_API_KEY to use the Mouser API. Enable the relevant Search or Order History API in My Mouser.
  nexar    not-configured: Set FAB_NEXAR_CLIENT_ID, FAB_NEXAR_CLIENT_SECRET to use the Octopart via Nexar API.
```

With a key set, each distributor's row becomes its matching parts: the part
number, stock, the price break that applies at the quantity needed, the
description and the link.
