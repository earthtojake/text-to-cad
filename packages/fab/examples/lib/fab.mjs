// Runs the fab command line the way an agent does, and reads the JSON it prints.
// fab inherits this process's environment, so credentials and consent switches
// are the ones you set on the command line.
import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { relative } from "node:path";
import { fileURLToPath } from "node:url";

const bin = fileURLToPath(new URL("../../dist/bin.js", import.meta.url));

/** A file's path from the folder the example was started in, as it is passed to fab. */
export const shown = (file) => relative(process.cwd(), file);

const quoted = (arg) => (/^[\w./,:=@-]+$/.test(arg) ? arg : `"${arg}"`);

/** Print a fab command, run it, and return what it printed, parsed. */
export function fab(...args) {
  if (!existsSync(bin)) throw new Error("fab is not built. Run: npm run build --workspace @cad/fab");
  const words = args.map(String);
  console.log(`\n$ fab ${words.map(quoted).join(" ")}`);
  return new Promise((resolve, reject) => {
    // Browser vendors take about a minute each and run one at a time.
    execFile(process.execPath, [bin, ...words], { maxBuffer: 64 * 1024 * 1024, timeout: 25 * 60 * 1000 }, (error, stdout, stderr) => {
      if (error) reject(new Error(stderr.trim() || error.message));
      else resolve(JSON.parse(stdout));
    });
  });
}

export const heading = (text) => console.log(`\n${text}\n${"-".repeat(text.length)}`);

const money = (amount, currency) => `${amount.toFixed(2)} ${currency}`;

/** One line per vendor: a price only where the vendor gave one. */
export function printQuotes(results) {
  const quotes = results.filter((r) => r.kind === "quote").sort((a, b) => a.total - b.total);
  for (const q of quotes) {
    const parts = [
      q.vendor.padEnd(12),
      money(q.total, q.currency).padStart(12),
      q.unitPrice === undefined ? "" : `${money(q.unitPrice, q.currency)} each`,
      q.leadTimeDays === undefined ? "" : `${q.leadTimeDays} days`,
      `source: ${q.source}`,
      // A browser quote is kept for an hour, so say when the vendor was actually read.
      `read ${(q.cachedFrom ?? q.retrievedAt).slice(0, 16).replace("T", " ")} UTC`,
    ];
    console.log(`  ${parts.filter(Boolean).join("   ")}`);
    if (q.provisional) console.log(`  ${"".padEnd(12)}   provisional: ${q.provisional}`);
    if (q.excludes?.length) console.log(`  ${"".padEnd(12)}   excludes ${q.excludes.join(", ")}`);
    for (const note of q.notes ?? []) console.log(`  ${"".padEnd(12)}   ${note}`);
  }
  for (const r of results.filter((r) => r.kind !== "quote")) {
    console.log(`  ${r.vendor.padEnd(12)}   ${r.kind}: ${r.message}${r.url ? `  ${r.url}` : ""}`);
  }
}

export function printFindings(report) {
  if (!report.findings) return console.log(`  ${report.kind}: ${report.message}`);
  console.log(`  ${report.verdict} (basis: ${report.basis})`);
  for (const f of report.findings) console.log(`  [${f.severity}] ${f.message}`);
}
