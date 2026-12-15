/** Shared helpers for reading values off a vendor's page. */
import { VendorError } from "../vendor.js";

const SYMBOLS: Readonly<Record<string, string>> = { $: "USD", "US$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "C$": "CAD", "A$": "AUD" };

export interface Money {
  amount: number;
  currency: string;
}

/**
 * Read one price such as "$1,234.56", "US$ 12.30", "12,50 €" or "USD 40".
 * Returns `undefined` when the text holds no price. Never guesses a currency:
 * a bare number is not a price.
 */
export function parseMoney(text: string): Money | undefined {
  const match =
    /(US\$|C\$|A\$|[$€£¥]|\b[A-Z]{3}\b)\s*([0-9][0-9.,]*)/.exec(text) ?? /([0-9][0-9.,]*)\s*(US\$|[$€£¥]|\b[A-Z]{3}\b)/.exec(text);
  if (!match) return undefined;
  const [first, second] = [match[1] ?? "", match[2] ?? ""];
  const [symbol, digits] = /[0-9]/.test(first) ? [second, first] : [first, second];
  const currency = SYMBOLS[symbol] ?? symbol;
  const lastComma = digits.lastIndexOf(",");
  const lastDot = digits.lastIndexOf(".");
  const decimalComma = lastComma > lastDot && digits.length - lastComma - 1 === 2;
  const normal = decimalComma ? digits.replace(/\./g, "").replace(",", ".") : digits.replace(/,/g, "");
  const amount = Number(normal.replace(/\.$/, ""));
  return Number.isFinite(amount) ? { amount, currency } : undefined;
}

/** Read a lead time such as "3 business days", "Ships in 5-7 days" or "2 weeks" as its longest day count. */
export function parseLeadTimeDays(text: string): number | undefined {
  const match = /(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\s*(business\s+|working\s+)?(day|week)s?/i.exec(text);
  if (!match) return undefined;
  const count = Number(match[2] ?? match[1]);
  return match[4]?.toLowerCase() === "week" ? count * 7 : count;
}

/** The page is not what the adapter was written for. Say so instead of returning a wrong number. */
export function siteChanged(vendor: string, what: string): VendorError {
  return new VendorError("vendor-failure", `Could not find ${what} on the ${vendor} page. The site may have changed.`);
}
