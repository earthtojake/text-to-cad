# Vendors

The first half is the contract a vendor adapter builds against, which is
`src/vendor.ts` in words. The second half is the status of each vendor: its
documented API, its terms and what was verified.

## The contract

`src/vendors/index.ts` exports one thing the core reads:

```ts
import type { Vendor } from "../vendor.js";
export const vendors: readonly Vendor[] = [sendcutsend, digikey /* ... */];
```

Each adapter is one file, `src/vendors/<id>.ts`, that exports a `Vendor` built
with `defineVendor`. The types and their comments in `src/vendor.ts` are the
reference. The rules the types cannot express:

1. **A method exists only if a documented API backs it.** Put the docs URL in
   `access.docs`. No reverse-engineered endpoints and no estimates. A price
   that did not come from the vendor must never appear in a `Quote`. Reading
   a vendor's website belongs in a browser adapter, not here: see
   [BROWSER-ADAPTERS.md](BROWSER-ADAPTERS.md).
2. **No public API means `access.kind: "manual"` and no methods.** The core
   answers quote requests for such a vendor with a handoff link built from
   `quoteUrl`. The registry throws at startup if a manual vendor defines a
   network method, so this cannot be skipped by accident. A browser adapter
   in `src/browser/vendors/` with the same id turns the vendor into
   `access.kind: "browser"` at startup; the file here stays as it is.
3. **Credentials come from `ctx.env` only**, and every variable an adapter
   needs is named in `access.env`. The core checks they are set before it
   calls the adapter, so adapters do not handle the missing case. Name them
   `FAB_<VENDOR>_<THING>`, such as `FAB_DIGIKEY_CLIENT_ID`.
4. **All HTTP goes through `ctx.fetch` with `ctx.signal`.** `fetchJson` in
   `src/http.ts` does both and maps HTTP failures to `VendorError`. It returns
   `unknown`: parse the body with a zod schema before using it.
5. **Throw `VendorError` for anything the caller can act on.** Use
   `"unsupported"` when the vendor cannot make the part as asked.
6. **No adapter may spend money or commit to an order.** Creating a
   quote is fine. Creating a cart, a draft order or a payment is not. fab
   has no ordering operation.
7. **`capabilities` is static and quoted from a public page**, with `source`
   and `retrieved`. Set `maxSizeMm` only when one envelope holds for every
   process listed. If the vendor serves a live catalog, also implement
   `getCapabilities`.

### What the core does for you

- Resolves and validates the file, and gives you `PartFile` with `read()`.
- Skips vendors whose `capabilities.fileFormats` does not include the file.
- Reports missing credentials, timeouts and `VendorError` as structured
  results.
- Stamps each quote with the vendor id and the time it was fetched.

### Tests with recorded fixtures

`src/testing/replay.ts` gives a `fetch` that replays a JSON fixture:

```ts
import { fixtureFetch } from "../../src/testing/replay.js";

const http = await fixtureFetch("test/fixtures/digikey/search-resistor.json", {
  secrets: [process.env.FAB_DIGIKEY_CLIENT_ID, process.env.FAB_DIGIKEY_CLIENT_SECRET],
});
const parts = await digikey.searchParts!(
  { query: "10k 0603", limit: 5 },
  { env, fetch: http.fetch, signal: AbortSignal.timeout(5000) },
);
await http.done();
```

Run with `FAB_RECORD=1` and real credentials to record. Request headers are
not stored and the listed secrets are scrubbed. A fixture must be a real
recorded response, or a response copied from the vendor's own documentation
with the docs URL in the fixture's `recorded` field. Do not invent one.

`test/contract.test.ts` runs against the real `vendors` array and checks ids,
URLs, dates and rule 2.

## Status

Checked 2026-12-14. Manual means no public customer API was located for this workflow. Restricted rows include partner programs and incomplete public contracts. “Unknown” means the cited materials did not establish a quota or other detail. It never implies unlimited use. Methods are the implemented subset. Environment names below have the prefix `FAB_`.

| Vendor | Access and authentication | Documented operations or manual route | Limits and terms | Methods and environment |
|---|---|---|---|---|
| SendCutSend | Manual. [CAD add-ins](https://sendcutsend.com/add-ins/) | [Sheet cutting and quote](https://sendcutsend.com/services/sheet-cutting/) | No API quota. [Design submission terms](https://sendcutsend.com/terms-of-service/) | Handoff |
| Digital Metal | Manual. [Markforged acquisition](https://investors.markforged.com/sec-filings/all-sec-filings/content/0000950170-22-012627/0000950170-22-012627.pdf) | [PX100 binder jet equipment](https://web-objects.markforged.com/craft/common/PX100_Brochure.pdf) | No service API or service terms verified | Skipped. Equipment specifications do not establish a parts service |
| McMaster-Carr | [Approved customers](https://www.mcmaster.com/help/api/), client certificate and credentials → token | POST /v1/login, GET /v1/products/{partNumber} and /price for subscribed products. No documented keyword search | Subscription and CAD bandwidth caps, numbers unknown. [Terms](https://www.mcmaster.com/termsandconditions) | Catalog link only. No subscription changes |
| Xometry | Manual | [CNC milling and quoting](https://www.xometry.com/capabilities/cnc-machining-service/cnc-milling-service/) | No API quota. [Agreement prohibits scraping](https://www.xometry.com/service-agreement/) | Handoff |
| Protolabs | Manual | [Interactive quote](https://www.protolabs.com/help-center/pricing-and-payment-options/) | No API quota. [Regional site terms](https://www.protolabs.com/en-gb/legal-notices/) | Handoff |
| PCBWay | [Partner approval](https://www.pcbway.com/api_cooperation.html), credential scheme unknown | [POST /api/Pcb/PcbQuotation](https://api-partner.pcbway.com/Help/Api/POST-api-Pcb-PcbQuotation) uses PCB parameters | Unknown. Contact PCBWay for partner terms | Handoff. No STEP/STL/DXF price contract verified |
| JLCPCB | [Application and developer app](https://api.jlcpcb.com/), auth details unverified | [API directory](https://api.jlcpcb.com/docs/api-list), PCB and 3D pricing announced, exact request contract unverified | Unknown. [Partner branding restrictions](https://jlcpcb.com/help/article/jlcpcb-online-api-available-now) | Handoff |
| OSH Cut | [Public, no authentication](https://app.oshcut.com/api/docs) | [GET /api/capabilities, GET /api/v2/materials, POST /api/dfm_check](https://app.oshcut.com/api/docs). POST /api/order/quote needs a draft cart, so pricing stays manual | Unknown. [Terms](https://www.oshcut.com/terms-of-service), [tolerance](https://www.oshcut.com/capabilities) | getCapabilities and checkManufacturability with OSHCUT_ALLOW_UPLOAD=1. Use the numeric sheet ID from live capabilities |
| Fictiv | Manual | [CNC turning](https://www.fictiv.com/capabilities/cnc-machining-services/cnc-turning) | No API quota. [Customer responsible for specifications](https://www.fictiv.com/terms) | Handoff |
| Shapeways | [OAuth2 client credentials](https://developers.shapeways.com/quick-start), POST /oauth2/token | GET /materials/v1. POST /models/v1 requires rights and terms assertions. A base price alone cannot verify a quantity total | Unknown. [Developer terms](https://developers.shapeways.com/terms-and-conditions) | getCapabilities with SHAPEWAYS_CLIENT_ID and SHAPEWAYS_CLIENT_SECRET |
| Craftcloud | Public [Swagger](https://swagger.craftcloud3d.com/), access and auth unverified | [POST /v5/price, GET /v5/price/{priceId}](https://api.craftcloud3d.com/api-docs.json) need existing model IDs. No file upload path verified | Unknown. [API use at customer's risk](https://craftcloud3d.com/en/p/terms-and-conditions) | Handoff |
| Sculpteo | Public WebAPI, anonymous [direct upload](https://www.sculpteo.com/en/developer/webapi/upload/direct/). [Partner program](https://pro.sculpteo.com/en/services/api-services/) separate | [GET /en/api/material/list/](https://www.sculpteo.com/en/developer/webapi/query/materials/), POST /en/upload_design/a/3D/, [GET /en/api/design/3D/price_by_uuid/](https://www.sculpteo.com/en/developer/webapi/order/price/) | Unknown. XHR upload implies [terms acceptance](https://www.sculpteo.com/en/terms/) | getCapabilities, quote with SCULPTEO_ACCEPT_TERMS=1 |
| DigiKey | [OAuth2 client credentials](https://developer.digikey.com/documentation), POST /v1/oauth2/token, bearer and X-DIGIKEY-Client-Id | [POST /products/v4/search/keyword](https://developer.digikey.com/products/product-information-v4/productsearch/keywordsearch) | [120/min, 1,000/day](https://developer.digikey.com/tutorials-and-resources/shared-concepts). [Attribute results, no bulk collection or database building](https://developer.digikey.com/api-user-agreement) | searchParts with DIGIKEY_CLIENT_ID and DIGIKEY_CLIENT_SECRET |
| Mouser | [Application approval](https://br.mouser.com/en/api-search/), My Mouser apiKey query parameter | [POST /api/v1/search/keyword](https://api.mouser.com/api/docs/V1), [GET /api/v1/orderhistory/salesOrderNumber](https://my.mouser.com/en/api-orderhistory/) | Search 30/min, 1,000/day, 50 parts/call. History unknown. [Attribute data and preserve links](https://my.mouser.com/en/apiterms/) | searchParts and getOrderStatus with MOUSER_API_KEY enabled for the requested service |

### Capability scope

Entries are examples, not an exhaustive catalog. A vendor may accept different formats and materials for each process. Check the selected combination on its site before uploading. Additional references cover [SendCutSend formats](https://sendcutsend.com/guidelines/laser-cutting/) and [size chart](https://sendcutsend.com/materials/min-max/), [Xometry CAD](https://community.xometry.com/kb/articles/643), [Fictiv CAD](https://www.fictiv.com/help/uploading-and-organizing-parts/what-file-formats-does-fictiv-support), [Protolabs CAD](https://www.protolabs.com/help-center/prodesk/), [Craftcloud formats](https://craftcloud3d.com/en/upload), [JLCPCB Gerbers](https://cart.jlcpcb.com/) and [PCBWay CAD](https://www.pcbway.com/rapid-prototyping/manufacture/).

### Using these adapters

Only enable Sculpteo uploads after reviewing its terms and confirming permission to send the designs. Set `FAB_SCULPTEO_ACCEPT_TERMS=1` for that session. Each quote uploads a new STL in millimetres at scale 1. Sharing, third-party printing and customization are disabled. The vendor can retain files. Use a catalog material ID such as `white_plastic`. The adapter requests USD and reports the returned total without extrapolating. STEP and DXF use manual routes.

Keep distributor results attributed and separate. Verify your application and downstream processing are permitted by each vendor. Keep HTTP logs private, especially Mouser query strings. Treat rate-limit errors as a signal to stop and check the vendor quota.

### Additional API adapters

Use the exact vendor ID in the first column. Prefix every environment variable below with `FAB_`. These are API adapters in `src/vendors`. Browser coverage is tracked separately in [BROWSER-ADAPTERS.md](BROWSER-ADAPTERS.md). Limits are unknown unless stated. Do not log URLs containing keys. Do not assume that a key grants redistribution rights.

| ID | Supported operation and source | Authentication and scope | Restrictions |
|---|---|---|---|
| `arrow` | [GET /itemservice/v4/en/search/token](https://developers.arrow.com/api/index.php/site/page?view=v4isSearchToken) for parts | ARROW_LOGIN and ARROW_API_KEY in query parameters | Up to 25 rows. [No caching of live API data](https://developers.arrow.com/api/index.php/site/page?view=bestPractices) |
| `element14` | [GET /catalog/products](https://partner.element14.com/docs/Product_Search_API_REST__Description) for keywords | ELEMENT14_API_KEY in query. Optional ELEMENT14_STORE is www.newark.com (default) or uk.farnell.com | Standard catalog only. [Account-specific quotas](https://partner.element14.com/terms) |
| `nexar` | [GraphQL supSearch](https://support.nexar.com/support/solutions/articles/101000472564-query-templates) for Octopart parts | NEXAR_CLIENT_ID and NEXAR_CLIENT_SECRET, [OAuth client credentials with supply.domain](https://support.nexar.com/support/solutions/articles/101000434598-setting-up-authorization-in-banana-cake-pop-bcp-ide) | [100 results per query, start at most 1,000](https://support.nexar.com/support/solutions/articles/101000460513-size-limits-imposed-when-searching-for-parts). Plan quotas also apply |
| `tme` | [GET /products/search](https://developers.tme.eu/en/api-doc/v2) v2 | TME_TOKEN and TME_APP_SECRET, [Basic token exchange for bearer](https://developers.tme.eu/en/how-to-start) | 2–40 characters, up to 100 rows per page. Use a v2 token |
| `adafruit` | [GET /api/products](https://www.adafruit.com/products_api) followed by local filtering | Public endpoint. Set ADAFRUIT_APPROVED=1 only with permission for this use and ADAFRUIT_CONTACT to a contact email | Credit Adafruit. No images, prices or stock returned. Hourly in-memory cache, 5 requests/min maximum across deployments |
| `traceparts` | [GET /v2/Search/PartNumber/Availability](https://developers.traceparts.com/reference/get_v2-search-partnumber-availability) for one exact part number | TRACEPARTS_TENANT_UID and TRACEPARTS_API_KEY for [POST /v2/RequestToken](https://developers.traceparts.com/reference/post_v2-requesttoken), plus TRACEPARTS_CATALOG for supplier label | [Application review](https://developers.traceparts.com/docs/requesting-apikey). CAD catalog match only. Manufacturer left blank when absent |
| `macrofab` | [GET /api/v2/order/{order_id}](https://apidocs.macrofab.com/reference/get_api-v2-order-order-id) for status | MACROFAB_API_KEY in X-MacroFab-API-Key per operation schema | Returns only matching ID and status, excluding the BOM and customer fields |
| `slant3d` | [GET /filaments and GET /orders/{publicOrderId}](https://slant3dapi.com/v2/api/openapi.json) | SLANT3D_API_KEY as bearer. Use a SLANT_ order ID | POST on that order path charges payment. Only GET is implemented. The file pricing endpoint returns an estimate, excluded from quotes |
| `materialise` | [GET /v1/technologies](https://api.onsite.materialise.com/documentation/v1/swagger.json) for OnSite process and material pairs | MATERIALISE_CLIENT_ID and MATERIALISE_CLIENT_SECRET, OAuth client credentials with API scope | No model or product creation. A material string alone does not select a finishing, color and service tier |

### Integration gaps

* **OSH Park** documents [POST /import.json](https://docs.oshpark.com/tips%2Btricks/api/). The response contains an upload token and URL. It cannot supply a price or DFM verdict. The [developer overview](https://oshpark.com/developer) links to resource and session pages that returned 404 during review. Use the Gerber ZIP handoff.
* **MISUMI** describes a [Japanese ERP integration](https://www.misumi.co.jp/news/press_260630) and [US punchout](https://us.misumi-ec.com/service/eprocurement/). Neither provides a self-service search contract. The meviy CAD workflow is separate.
* **LCSC** requires [approval](https://www.lcsc.com/agent/). Its [agent operations](https://www.lcsc.com/agent/list?urlKey=list) include GET /rest/api/agent/product/v1/keywordsearch with [signed headers](https://www.lcsc.com/agent/authentication). The [quota table](https://www.lcsc.com/agent/basic-rules?urlKey=basic-rules) lists 200 searches/min and 10,000/day subject to account limits. The [older API](https://www.lcsc.com/docs/openapi/index.html) uses a different path and signing scheme. The production response fields could not be verified, so neither protocol is called.
* **PARTcommunity** has [listed API services](https://status.cadenas.de/), but no verified public query and response contract for engineering part search. **PROTIQ** documents [merchant credentials](https://www.protiq.com/marketplaceapi/doc/) for sellers. **AISLER** documents a [design import](https://community.aisler.net/t/quick-and-secure-import-using-aisler-push-for-cli/5527). Neither establishes a buyer quote response.
* **Amazon** has separate [Business procurement](https://docs.business.amazon.com/docs/product-search-api-overview) and [Creators](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/onboarding/register-for-creators-api) programs. Verify program eligibility, attribution and permitted downstream use first.

## Engineering sourcing directory

Reviewed 2026-12-14. The 100 entries include distinct workflows and historical services. Site names link to evidence or the relevant storefront. Region identifies a primary market or operating base, not shipping eligibility. Listings do not imply endorsement, API permission or a shipped adapter. Hubs appears once under its current name. Distinct workflows at the same supplier have separate rows.

* **Public** means documented developer access, sometimes with an account, subscription or key. **Restricted** includes application-only, merchant, partner and punchout programs. Some expose only an integration, with no general product search. **None** means no documented customer-facing API found for the listed task. A printer-control SDK or an unrelated cloud service does not count.
* **Yes** means an automated price for at least one supported configuration. **Mixed** means some requests need review or the automated scope is unclear. **RFQ** requires a response. **Catalog** shows SKU or stock-cut prices. **Compare** aggregates offers. **Library**, **Equipment** and **Legacy** are not part quotation routes.
* **Guest** indicates published pricing or an explicitly guest-facing flow. **Account** identifies an account-based workflow. **Varies** covers customer pricing and regional differences. **?** means the login point could not be verified. For libraries this refers to downloading. No authenticated browser sessions were used.

### Browser quote candidates

These are research leads for the browser adapter. Check current terms and upload consent first. A site offering interactive pricing does not grant automation permission. Stop on login challenges, terms acceptance, carts, payment or requests for human review. Record the exact configuration, currency and quantity shown. Never convert a lead time, example price or RFQ acknowledgment into a quote.

| Priority and input | Candidate entry points | What to check |
|---|---|---|
| Guest comparison | [Craftcloud](https://craftcloud3d.com/en/upload), [MacroFab](https://www.macrofab.com/lp/competitive-advantage) | CAD vs PCB package and BOM. Distinguish vendor prices and shipping |
| Board dimensions before files | [AISLER](https://community.aisler.net/t/get-instant-quotes-with-our-pcb-price-calculator/5539), [Eurocircuits](https://www.eurocircuits.com/user-guides/visualizer-user-guides/pcb-calculator-user-guide/), [NextPCB](https://www.nextpcb.com/pcb-quote), [JLCPCB](https://cart.jlcpcb.com/) | Treat configuration-only results as provisional. Verify stackup, quantity and options |
| Sheet CAD | [SendCutSend](https://app.sendcutsend.com/customer), [Ponoko](https://www.ponoko.com/pricing), [LaserBoost](https://www.laserboost.com/en/create?custom=1), [Komacut](https://www.komacut.com/), [Fabworks](https://www.fabworks.com/services/laser-cutting), [Protocase](https://www.protocase.com/price-and-order/instant-quoter/) | Confirm units, thickness and finish. OSH Cut requires a draft cart for API pricing, so keep its manual handoff |
| Solid CAD | [meviy](https://meviy-eu.com/quick-start/), [JLCCNC](https://jlccnc.com/), [Xometry](https://www.xometry.com/), [RapidDirect](https://www.rapiddirect.com/), [Weerg](https://www.weerg.com/) | Check STEP revision, selected alloy, tolerances and lead time. Observe account gates and site restrictions |
| Additional candidates | See **Yes** rows below for printing, PCB and sheet services | Validate the specific process before adding support. Exclude RFQ, catalog and library rows from automated part quotes |

### Sheet cutting, laser and waterjet

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [SendCutSend](https://sendcutsend.com/services/sheet-cutting/) | Laser, waterjet, routing | None | Yes | [Account](https://store.sendcutsend.com/policies/terms-of-service) | US |
| [OSH Cut](https://www.oshcut.com/) | Sheet and tube laser, bending | Public | Yes | Guest | US |
| [Ponoko](https://www.ponoko.com/pricing) | Laser cutting | None | Yes | ? | US |
| [Big Blue Saw](https://investors.xometry.com/static-files/cc0a61f0-1f04-4827-8ad5-0072117294eb#page=16) | Waterjet and laser, acquired by Xometry | None | Legacy | — | US |
| [LaserBoost](https://www.laserboost.com/en/create?custom=1) | Laser cutting, bending | None | Yes | [Guest](https://www.laserboost.com/en/user/login) | Spain |
| [eMachineShop](https://www.emachineshop.com/faq/) | Sheet, CNC and 3D parts | None | Yes | ? | US |
| [Protocase](https://www.protocase.com/price-and-order/instant-quoter/) | Enclosures, panels and brackets | None | Yes | ? | Canada |
| [Fabworks](https://www.fabworks.com/services/laser-cutting) | Laser cutting and sheet DFM | None | Yes | ? | US |

### CNC, molding and 3D printing

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [Xometry](https://www.xometry.com/release-notes/) | CNC, printing, sheet, molding | None | Yes | [Account](https://community.xometry.com/kb/articles/686-how-do-i-get-a-manufacturing-quote-how-do-i-see-costs-and-lead-times) | US / EU |
| [Protolabs](https://www.protolabs.com/help-center/pricing-and-payment-options/) | CNC, molding, printing | None | Mixed | [Account](https://www.protolabs.com/en-gb/automated-design-analysis/) | US / EU |
| [Fictiv](https://www.fictiv.com/help/getting-a-quote/how-do-i-add-finishing-to-my-parts) | CNC and finishes, printing | None | Yes | Account | US / global |
| [Hubs (Protolabs Network)](https://www.hubs.com/help-center/how-to-get-a-quote/) | CNC, printing, sheet, molding | None | Yes | Account | NL / global |
| [Quickparts](https://quickparts.com/technical-faqs/) | QuickQuote printing and prototypes | None | Yes | [Account](https://quickparts.com/technical-faqs/) | US / EU |
| [RapidDirect](https://www.rapiddirect.com/news/sheet-metal-instant-quote-and-new-homepage/) | CNC and sheet pricing | None | Yes | ? | China |
| [JLC3DP](https://jlc3dp.com/3d-printing/stereolithography) | Resin and other printing | [Restricted](https://jlc3dp.com/help/article/jlc3dp-api) | Yes | [Account](https://jlc3dp.com/help/article/how-to-place-a-3d-printing-order) | China |
| [JLCCNC](https://jlccnc.com/) | CNC milling and turning | None | Yes | [?](https://jlccnc.com/help/article/how-to-place-cnc-orders) | China |
| [PCBWay CNC](https://www.pcbway.com/rapid-prototyping/cnc-faq.html) | CNC and 3D printing | [Restricted](https://api-partner.pcbway.com/Help) | Mixed | ? | China |
| [Craftcloud](https://craftcloud3d.com/en/p/your-benefits) | 3D printing comparison | [Restricted](https://swagger.craftcloud3d.com/) | Yes | Guest | Germany / global |
| [Treatstock](https://jp.treatstock.com/?lang=en) | Printing and local suppliers | [Restricted](https://www.treatstock.com/help/article/113-become-an-api-partner) | Yes | ? | Global |
| [Shapeways](https://www.shapeways.com/getting-started/make-anything/welcome) | 3D printing | [Public](https://developers.shapeways.com/quick-start) | Yes | Account | NL / US |
| [Sculpteo](https://pro.sculpteo.com/en/terms/) | Polymer printing | [Public](https://www.sculpteo.com/en/developer/webapi/) | Yes | Account | France / US |
| [i.materialise](https://onsite.helpjuice.com/en_US/can-i-still-access-my-imaterialise-account-and-models-after-the-platform-closure) | Closed October 31, 2025. See Materialise OnSite | None | Legacy | — | Belgium |
| [Slant 3D](https://www.slant3d.com/) | FDM print farm | [Public](https://www.slant3d.com/faq) | Yes | ? | US |
| [Weerg](https://www.weerg.com/offers-and-deals) | CNC and printing | None | Yes | Account | Italy |
| [Geomiq](https://geomiq.com/frequently-asked-questions/) | CNC and sheet | None | Mixed | [Account](https://geomiq.com/frequently-asked-questions/) | UK |
| [Komacut](https://www.komacut.com/), [Fabworks](https://www.fabworks.com/services/laser-cutting), [Protocase](https://www.protocase.com/price-and-order/instant-quoter/) | Sheet laser and forming | None | Yes | ? | China |
| [Get It Made](https://get-it-made.co.uk/fact-sheet) | CNC, molding, prototypes | None | RFQ | ? | UK |
| [RapidMade](https://rapidmade.com/rapidmade-blog/2020/11/25/how-to-use-rapidmades-3d-printing-instant-quote-tool) | 3D printing | None | Yes | Account | US |
| [Star Rapid](https://productflo.io/manufacturers/star-rapid) | CNC, molds and prototyping | None | RFQ | ? | China |
| [HLH Prototypes](https://www.hlhprototypes.com/about/faqs/) | Machining, tooling and prototyping | None | RFQ | ? | China |
| [PROTIQ](https://www.protiq.com/en/how-protiq-works/) | Additive manufacturing marketplace | [Restricted](https://www.protiq.com/marketplaceapi/doc/) | Yes | ? | Germany |
| [Materialise OnSite](https://www.materialise.com/en/industrial/3d-printing-services/online-3d-printing) | Industrial printing | [Restricted](https://api.onsite.materialise.com/documentation/index.html) | Yes | Account | Belgium / EU |
| [MISUMI meviy](https://meviy-eu.com/quick-start/) | Sheet and machined custom parts | None | Yes | Account | Japan / EU / US |
| [Factorem](https://www.factorem.co/pricing) | CNC and manufacturing network | None | Mixed | ? | Singapore |
| [igus](https://www.igus.com/custom-parts-services/rapid-prototyping) | Printed polymer prototypes and [CNC](https://www.igus.com/custom-parts-services/subtractive-manufacturing/cnc-service) | None | Yes | ? | Germany / global |
| [MFG.com](https://knowledge.mfg.com/how-do-i-create-an-rfq) | Machining and fabrication marketplace | None | RFQ | Account | US / global |

### Metal additive manufacturing

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [Digital Metal](https://web-objects.markforged.com/craft/common/PX100_Brochure.pdf) | Binder jet equipment, Markforged acquisition | None | Equipment | — | Sweden |
| [Desktop Metal](https://www.desktopmetal.com/press/desktop-metal-launches-workflow-management-system-for-additive-fabrication-shops-at-rapid-tct-2019) | Metal printer systems, historical product page | None | Equipment | — | US |
| [Markforged](https://3d.markforged.com/request-a-quote) | Industrial printers and materials | None | Equipment | — | US |
| [i3D MFG](https://www.i3dmfg.com/request-quote/) | Direct metal laser sintering | None | RFQ | ? | US |
| [Sintavia](https://sintavia.com/lab-services/) | Aerospace metal AM, material qualification | None | RFQ | ? | US |

### PCB fabrication and assembly

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [JLCPCB](https://cart.jlcpcb.com/) | Boards, assembly, stencils | [Restricted](https://api.jlcpcb.com/) | Yes | Guest calculator | China |
| [PCBWay](https://www.pcbway.com/helpcenter/Findproducts/How_do_i_place_a_pcb_order_.html) | Board fab and assembly | [Restricted](https://api-partner.pcbway.com/Help) | Yes | ? | China |
| [OSH Park](https://docs.oshpark.com/services/two-layer/) | Prototype boards | [Public](https://oshpark.com/developer) | Yes | ? | US |
| [AISLER](https://community.aisler.net/t/get-instant-quotes-with-our-pcb-price-calculator/5539) | PCB and assembly | [Restricted](https://community.aisler.net/t/quick-and-secure-import-using-aisler-push-for-cli/5527) | Yes | ? | Germany |
| [Eurocircuits](https://www.eurocircuits.com/user-guides/visualizer-user-guides/pcb-calculator-user-guide/) | Bare PCB calculator and assembly | None | Yes | ? | EU |
| [MacroFab](https://www.macrofab.com/lp/competitive-advantage) | PCBA and BOM costing | [Public](https://apidocs.macrofab.com/reference/get_api-v4-orders) | Yes | Guest | North America |
| [Seeed Fusion](https://www.seeedstudio.com/fusion_pcb.html) | PCB and assembly | None | Yes | ? | China |
| [NextPCB](https://www.nextpcb.com/pcb-quote) | Prototype and production PCBs | None | Yes | ? | China |
| [Advanced Circuits (AdvancedPCB)](https://www.advancedpcb.com/en-us/quoting/) | Rigid and flex boards | None | Yes | Account | US |
| [Bay Area Circuits](https://bayareacircuits.com/) | Quick-turn boards and DFM | None | Yes | ? | US |
| [Tempo Automation](https://www.tempoautomation.com/) | Prototype PCBA, [bankruptcy filing](https://www.inforuptcy.com/browse-filings/delaware-bankruptcy-court/1%3A23-bk-11970/bankruptcy-case-tempo-automation-inc), intake unverified | None | Legacy | ? | US |
| [PCBGOGO](https://www.pcbgogo.com/orderguide.html) | Gerber and PCB pricing | None | Yes | Account | China |
| [PCB Train](https://www.pcbtrain.co.uk/why-choose-pcb-train/heritage/) | PCB and assembly | None | Yes | ? | UK |
| [PCBShopper](https://pcbshopper.com/) | Board cost comparison | None | Compare | Guest | Global |
| [Elecrow](https://static-cdn.elecrow.com/pcb-manufacturing.html) | PCB fabrication and assembly | None | Yes | ? | China |
| [ALLPCB](https://www.allpcb.com/online_pcb_quote_new.html) | Quick-turn PCB fabrication | [Restricted](https://www.allpcb.com/PartnerProgram.html) | Yes | ? | China |

### Industrial parts and electronics

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [McMaster-Carr](https://www.mcmaster.com/) | Hardware, stock, bearings | [Restricted](https://www.mcmaster.com/help/api/) | Catalog | Guest | US |
| [MISUMI](https://us.misumi-ec.com/vona2/detail/110302679970/?HissuCode=PACK-MSSFS5-8-YBM) | Configurable mechanical components | [Restricted](https://www.misumi.co.jp/news/press_260630) | Catalog | Varies | Japan / global |
| [Grainger](https://www.grainger.com/product/SEMS-Screw-External-Tooth-1PWY9) | MRO and fasteners | [Restricted](https://www.grainger.com/content/eProcurementCertification) | Catalog | Varies | US |
| [MSC Industrial](https://www1.mscdirect.com/CGI/NNSRIT2?PMPXNO=1976877&PMT4NO=0) | Tools, fasteners and MRO | [Restricted](https://www.mscdirect.com/solutions/eprocurement) | Catalog | Varies | US |
| [Fastenal](https://www.fastenal.com/product?fsi=1&query=screws) | Fasteners and shop supplies | [Restricted](https://www.fastenal.com/content/documents/web/government/contracts/Punch-Out%20Instructions%20for%20eQuote.pdf#page=1) | Catalog | Varies | North America |
| [Bolt Depot](https://boltdepot.com/BrowseList?Units=US) | Fasteners | None | Catalog | Guest | US |
| [Accu](https://www.accu.co.uk/pozi-countersunk-wood-screws/770994-TFST04016) | Precision fasteners | None | Catalog | Guest | UK |
| [Zoro](https://www.zoro.com/boltsandnutscom-10-x-4-in-steel-flat-head-phillips-drive-25-pk-10d400dspbh2y-25/i/G914427884/) | Tools and supplies | None | Catalog | Guest | US |
| [DigiKey](https://www.digikey.com/) | Semiconductors and components | [Public](https://developer.digikey.com/documentation) | Catalog | Guest | US / global |
| [Mouser](https://www.mouser.com/) | Electronics and connectors | [Restricted](https://br.mouser.com/en/api-search/) | Catalog | Guest | US / global |
| [Arrow](https://www.arrow.com/en/products/sen-14709/sparkfun-electronics.html) | Electronic components | [Restricted](https://developers.arrow.com/api/index.php/site/page?view=gettingStarted) | Catalog | Varies | US / global |
| [Newark / Farnell / element14](https://www.newark.com/quick-order) | Electronics, tools, test equipment | [Public](https://partner.element14.com/docs/Product_Search_API_REST__Description) | Catalog | Guest | US / UK / global |
| [LCSC](https://www.lcsc.com/) | Electronic components | [Restricted](https://www.lcsc.com/agent/) | Catalog | Guest | China |
| [Octopart / Nexar](https://octopart.com/es/electronic-parts/passive-components) | Distributor search and stock | [Public](https://support.nexar.com/support/solutions/articles/101000470421-working-with-octopart-s-supply-data) | Compare | Guest | Global |
| [TME](https://www.tme.eu/en/katalog/semiconductors_112140/) | Components and automation | [Public](https://developers.tme.eu/en/api-doc/v2) | Catalog | Guest | Poland / global |
| [RS](https://us.rs-online.com/electronic-components/) | Industrial electronics and MRO | [Restricted, nonproduction docs only](https://api-portal.nonprod.rs-online.com/product/12511) | Catalog | Varies | UK / global |
| [Adafruit](https://www.adafruit.com/category/54) | Breakouts, kits and sensors | [Public, reuse restricted](https://www.adafruit.com/products_api) | Catalog | Guest | US |
| [SparkFun](https://www.sparkfun.com/components.html) | Boards and modules | None | Catalog | Guest | US |
| [Pololu](https://www.pololu.com/product/952) | Robotics, motors and drivers | None | Catalog | Guest | US |
| [ServoCity](https://www.servocity.com/batteries/) | Robotics parts and servos | None | Catalog | Guest | US |
| [goBILDA](https://www.gobilda.com/battery-chargers) | Modular robotics hardware | None | Catalog | Guest | US |
| [Amazon](https://docs.business.amazon.com/docs/product-search-api-overview) | Marketplace and Business procurement | [Restricted](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/onboarding/register-for-creators-api) | Catalog | Varies | Global |
| [Festo](https://ftp.festo.com/Public/PNEUMATIC/SOFTWARE_SERVICE/Documentation/2023/EN/INFO_EN.PDF#page=11) | Pneumatics and industrial automation | None | Catalog | Varies | Germany / global |
| [SDP/SI](https://sdp-si.com/products/best-sellers.php) | Gears, timing components and shafts | None | Catalog | ? | US |
| [Swagelok](https://socal.swagelok.com/en/resources/shop-products) | Fluid fittings, tubing and valves | None | Catalog | Account | US / global |
| [Sherline](https://www.sherline.com/product-category/replacement-parts/page/4/) | Mill and lathe replacement parts | None | Catalog | Guest | US |

### Raw materials

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [OnlineMetals](https://www.onlinemetals.com/en/buy/sheet-plate) | Cut-to-size metal and plastic | None | Catalog | Guest | US |
| [Metals Depot](https://www.metalsdepot.com/steel-products/steel-expanded-metal/) | Metal shapes and sheet | None | Catalog | Guest | US |
| [Speedy Metals](https://speedymetals.com/showproduct.aspx?productid=2409) | Plate and cut lengths | None | Catalog | Guest | US |
| [TAP Plastics](https://www.tapplastics.com/product/plastics/cut_to_size_plastic/abs_sheets/524) | Custom plastic sheet | None | Catalog | Guest | US |
| [ePlastics](https://www.eplastics.com/sheets/pvc/foam-board) | Plastic sheet and foam board | None | Catalog | Guest | US |
| [Inventables](https://www.inventables.com/products/white-acrylic-sheet) | Acrylic and CNC supplies | None | Catalog | Guest | US |
| [Alro](https://www.alro.com/divGeneral/aboutus.aspx) | Metals and plastics stock | None | Catalog | ? | US |
| [MatterHackers](https://www.matterhackers.com/store/c/browse-by-filament-material/PLA) | 3D printer filament | None | Catalog | Guest | US |

### CAD and electronic design libraries

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [TraceParts](https://info.traceparts.com/designers/engineers-and-designers/) | Supplier CAD search | [Restricted](https://developers.traceparts.com/reference/developer-hub) | Library | Account | Global |
| [3D ContentCentral](https://www.3dcontentcentral.com/) | Supplier and user CAD | None | Library | Account | Global |
| [GrabCAD](https://help.grabcad.com/article/122-what-is-the-grabcad-community?locale=en) | Community models | None | Library | Account | Global |
| [PARTcommunity / CADENAS](https://webassistants.partcommunity.com/23d-libs/smc_jp_assistant/gui/help/help_english.html) | Configurable supplier CAD | [Restricted](https://status.cadenas.de/) | Library | Account | Germany / global |
| [SnapEDA / SnapMagic Search](https://www.snapeda.com/questions/question/to-download-cad-step-models-any-charges-from-sna-2/) | Symbols, footprints and STEP | [Restricted](https://www.snapeda.com/get-api/) | Library | Account | Global |
| [Ultra Librarian](https://cad.ultralibrarian.com/orcad/Home/Part?partUuid=f63c62a5-bfef-11eb-9033-0a34d6323d74) | EDA components and models | None | Library | Account | Global |

### China sourcing

| Site | Processes or products | API | Browser price | Login | Region |
|---|---|---|---|---|---|
| [Alibaba.com](https://seller.alibaba.com/rfq) | B2B listings and supplier RFQ | [Restricted](https://openapi.alibaba.com/doc/doc.htm) | Catalog + RFQ | Varies | China / global |
| [1688](https://www.alibabagroup.com/en-US/about-alibaba-businesses-1941299332078632960) | Domestic wholesale | [Restricted](https://open.1688.com/) | Catalog + RFQ | Varies | China |
| [Made-in-China](https://www.made-in-china.com/special/activity/sourcingwithRFQ_5) | Supplier discovery and RFQ | None | Catalog + RFQ | Varies | China / global |
