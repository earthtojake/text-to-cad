/**
 * Where each Shop product is bought: a card links `/go/<slug>`, and the site redirects it to the
 * product's page on its store (app/redirects.json). A store's address is written once, here, so it can
 * change without touching the page. `/go/` is kept from crawlers (app/robots.ts). A partner link carries
 * `subId1=shop` (impact.com) or `clickref=shop` (Awin), so the network's reports count the Shop's clicks
 * and sales apart from other placements.
 */
export const shopLinks = {
  "bambu-lab-a1-mini": "https://us.store.bambulab.com/products/a1-mini",
  "bambu-lab-a1": "https://us.store.bambulab.com/products/a1",
  "bambu-lab-h2d": "https://us.store.bambulab.com/products/h2d",
  "prusa-mk4s": "https://prusaresearchas.pxf.io/c/8271003/4058788/58548?subId1=shop&u=https%3A%2F%2Fwww.prusa3d.com%2Fproduct%2Foriginal-prusa-mk4s-3d-printer-5%2F",
  "prusa-core-one-l": "https://prusaresearchas.pxf.io/c/8271003/4058788/58548?subId1=shop&u=https%3A%2F%2Fwww.prusa3d.com%2Fproduct%2Fprusa-core-one-l-2%2F",
  "anycubic-kobra-s1-max": "https://store.anycubic.com/products/kobra-s1-max-combo",
  "snapmaker-u1": "https://snapmaker.sjv.io/c/8271003/1346054/16240?subId1=shop&u=https%3A%2F%2Fus.snapmaker.com%2Fproducts%2Fsnapmaker-u1-3d-printer",
  "bambu-lab-p2s": "https://us.store.bambulab.com/products/p2s",
  "prusa-core-one-plus": "https://prusaresearchas.pxf.io/c/8271003/4058788/58548?subId1=shop&u=https%3A%2F%2Fwww.prusa3d.com%2Fproduct%2Fprusa-core-one%2F",
  "creality-k2-plus": "https://www.awin1.com/cread.php?awinmid=97013&awinaffid=3161877&clickref=shop&ued=https%3A%2F%2Fstore.creality.com%2Fproducts%2Fcreality-k2-plus-combo-3d-printer",
  "elegoo-centauri-carbon-2": "https://elegoo.sjv.io/c/8271003/1692726/19663?subId1=shop&u=https%3A%2F%2Fus.elegoo.com%2Fproducts%2Fcentauri-carbon-2-combo",
  "anycubic-kobra-s1": "https://store.anycubic.com/products/kobra-s1-ace-2-pro-combo-3d-printer",
} as const;

export type ShopSlug = keyof typeof shopLinks;

export const SHOP_LINK_PREFIX = "/go/";

export const shopLinkHref = (slug: ShopSlug) => `${SHOP_LINK_PREFIX}${slug}`;
