/**
 * The command line: arguments in, `core.ts` results out as JSON. No behaviour
 * lives here. There is no command that orders or pays.
 */
import { createRequire } from "node:module";
import { parseArgs, type ParseArgsConfig } from "node:util";
import { createFab, type FabOptions } from "./core.js";
import { InputError } from "./files.js";
import { PROCESSES, type Process, type VendorMethod } from "./vendor.js";

/** `--supports` takes a command's name and means the vendor operation behind it. */
const OPERATION = {
  capabilities: "getCapabilities",
  quote: "quote",
  check: "checkManufacturability",
  search: "searchParts",
  status: "getOrderStatus",
} as const satisfies Record<string, VendorMethod>;
const COMMANDS = Object.keys(OPERATION) as (keyof typeof OPERATION)[];

// fab carries the repository's one release version, stamped into its package.json.
export const VERSION: string = createRequire(import.meta.url)("../package.json").version;

export const USAGE = `fab asks manufacturing vendors what they can make and what a part costs.
It prints JSON. It is quote-only: no command orders or pays.

Usage:
  fab vendors [--process <process>] [--supports <command>]
  fab capabilities <vendor> [--live]
  fab quote <file> [--quantity <n>] [--material <name>] [--process <process>]
            [--finish <name>] [--vendors <id,id,...>]
  fab check <file> --vendor <id> [--material <name>] [--process <process>]
            [--size <x,y,z>]
  fab search <query> [--limit <n>] [--vendors <id,id,...>]
  fab status <vendor> <order-id>
  fab login <vendor>

Commands:
  vendors       List vendors, how each is reached (api, browser, restricted or
                manual), and which variables each still needs. --supports
                keeps the vendors another command works with:
                ${COMMANDS.join(", ")}.
  capabilities  One vendor's processes, materials, file formats and size
                limits, with the page they were read from. --live asks the
                vendor's API for its current catalog.
  quote         Ask vendors to price a part file (STEP, STL, DXF and others).
                One result per vendor, each with a "kind": quote, handoff,
                not-configured, needs-login, skipped or error. Without
                --vendors, every vendor that takes the file type is asked.
  check         Check a part against one vendor: its own DFM API where it has
                one, otherwise its published limits. --size is the bounding
                box in millimetres, needed for STEP and DXF.
  search        Search distributors' catalogs for off-the-shelf parts.
  status        Status and tracking of an order you already placed.
  login         Open a browser window on a vendor's site for you to sign in.

Processes: ${PROCESSES.join(", ")}

A vendor receives a file only after you set its credentials or its consent
switch, such as FAB_SENDCUTSEND_ALLOW_BROWSER=1. "fab vendors" names them.
`;

export interface CliResult {
  /** 0 when the command ran, 2 when it was asked for wrongly. A vendor that gave no price is still 0: the JSON says why. */
  code: number;
  stdout?: string;
  stderr?: string;
}

const json = (value: unknown): CliResult => ({ code: 0, stdout: `${JSON.stringify(value, null, 2)}\n` });

function parse<T extends NonNullable<ParseArgsConfig["options"]>>(args: string[], options: T) {
  try {
    return parseArgs({ args, options, allowPositionals: true, strict: true });
  } catch (error) {
    throw new InputError(error instanceof Error ? error.message : String(error));
  }
}

function oneOf<T extends string>(value: string | undefined, allowed: readonly T[], flag: string): T | undefined {
  if (value === undefined) return undefined;
  if (!allowed.includes(value as T)) throw new InputError(`${flag} must be one of: ${allowed.join(", ")}.`);
  return value as T;
}

function wholeNumber(value: string | undefined, flag: string, fallback: number, max = Number.MAX_SAFE_INTEGER): number {
  if (value === undefined) return fallback;
  const number = Number(value);
  if (!Number.isInteger(number) || number < 1 || number > max) {
    throw new InputError(`${flag} must be a whole number from 1${max === Number.MAX_SAFE_INTEGER ? "" : ` to ${max}`}.`);
  }
  return number;
}

function list(value: string | undefined): string[] | undefined {
  const items = value?.split(",").map((item) => item.trim()).filter(Boolean);
  return items?.length ? items : undefined;
}

function size(value: string | undefined): [number, number, number] | undefined {
  if (value === undefined) return undefined;
  const numbers = value.split(/[,x]/i).map((part) => Number(part.trim()));
  if (numbers.length !== 3 || numbers.some((n) => !Number.isFinite(n) || n <= 0)) {
    throw new InputError('--size takes three positive numbers in millimetres, such as "60,40,3".');
  }
  return numbers as [number, number, number];
}

function exactly(positionals: string[], names: string[], command: string): string[] {
  if (positionals.length !== names.length) {
    throw new InputError(`fab ${command} takes ${names.map((name) => `<${name}>`).join(" ")}. See fab --help.`);
  }
  return positionals;
}

/** Run one command. `login` is not here: it opens a window, so `bin.ts` handles it. */
export async function runCli(argv: readonly string[], options: FabOptions): Promise<CliResult> {
  const [command, ...rest] = argv;
  if (command === undefined || command === "help" || command === "--help" || command === "-h") {
    return { code: command === undefined ? 2 : 0, [command === undefined ? "stderr" : "stdout"]: USAGE };
  }
  if (command === "--version" || command === "-V") return { code: 0, stdout: `${VERSION}\n` };

  try {
    const fab = createFab(options);
    switch (command) {
      case "vendors": {
        const { values, positionals } = parse(rest, { process: { type: "string" }, supports: { type: "string" } });
        exactly(positionals, [], command);
        const process = oneOf<Process>(values.process, PROCESSES, "--process");
        const wanted = oneOf(values.supports, COMMANDS, "--supports");
        return json({ vendors: fab.listVendors({ ...(process && { process }), ...(wanted && { supports: OPERATION[wanted] }) }) });
      }
      case "capabilities": {
        const { values, positionals } = parse(rest, { live: { type: "boolean", default: false } });
        const [vendor] = exactly(positionals, ["vendor"], command);
        return json(await fab.getCapabilities(vendor!, { live: values.live }));
      }
      case "quote": {
        const { values, positionals } = parse(rest, {
          quantity: { type: "string", short: "n" },
          material: { type: "string" },
          process: { type: "string" },
          finish: { type: "string" },
          vendors: { type: "string" },
        });
        const [file] = exactly(positionals, ["file"], command);
        const process = oneOf<Process>(values.process, PROCESSES, "--process");
        const vendors = list(values.vendors);
        return json(
          await fab.getQuotes({
            file: file!,
            quantity: wholeNumber(values.quantity, "--quantity", 1),
            ...(values.material !== undefined && { material: values.material }),
            ...(process && { process }),
            ...(values.finish !== undefined && { finish: values.finish }),
            ...(vendors && { vendors }),
          }),
        );
      }
      case "check": {
        const { values, positionals } = parse(rest, {
          vendor: { type: "string" },
          material: { type: "string" },
          process: { type: "string" },
          size: { type: "string" },
        });
        const [file] = exactly(positionals, ["file"], command);
        if (!values.vendor) throw new InputError("fab check needs --vendor <id>. See fab vendors.");
        const process = oneOf<Process>(values.process, PROCESSES, "--process");
        const sizeMm = size(values.size);
        return json(
          await fab.checkManufacturability({
            file: file!,
            vendor: values.vendor,
            ...(values.material !== undefined && { material: values.material }),
            ...(process && { process }),
            ...(sizeMm && { sizeMm }),
          }),
        );
      }
      case "search": {
        const { values, positionals } = parse(rest, { limit: { type: "string" }, vendors: { type: "string" } });
        const query = positionals.join(" ").trim();
        if (!query) throw new InputError("fab search needs keywords or a part number.");
        const vendors = list(values.vendors);
        return json({
          results: await fab.searchParts({ query, limit: wholeNumber(values.limit, "--limit", 10, 50), ...(vendors && { vendors }) }),
        });
      }
      case "status": {
        const { positionals } = parse(rest, {});
        const [vendor, orderId] = exactly(positionals, ["vendor", "order-id"], command);
        return json(await fab.getOrderStatus({ vendor: vendor!, orderId: orderId! }));
      }
      default:
        throw new InputError(`No command "${command}". See fab --help.`);
    }
  } catch (error) {
    if (error instanceof InputError) return { code: 2, stderr: `fab: ${error.message}\n` };
    throw error;
  }
}
