/**
 * Recorded HTTP fixtures for adapter tests.
 *
 * A fixture is a JSON file holding the exchanges one test makes, in order.
 * Tests replay it by default and touch no network. Run with FAB_RECORD=1
 * and real credentials to call the vendor and rewrite the file.
 *
 * Request headers are never stored, and every value passed in `secrets` is
 * replaced with "REDACTED" wherever it appears before the file is written.
 */
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { z } from "zod";

const exchangeSchema = z.object({
  request: z.object({
    method: z.string(),
    url: z.string(),
    body: z.string().optional(),
  }),
  response: z.object({
    status: z.number().int(),
    headers: z.record(z.string(), z.string()).default({}),
    body: z.string(),
  }),
});
const fixtureSchema = z.object({
  /** When and against what the fixture was recorded. Free text. */
  recorded: z.string(),
  exchanges: z.array(exchangeSchema),
});
export type Exchange = z.infer<typeof exchangeSchema>;
export type Fixture = z.infer<typeof fixtureSchema>;

export interface FixtureFetch {
  fetch: typeof fetch;
  /** Write the fixture when recording. Fail if a replay left exchanges unused. */
  done(): Promise<void>;
}

export interface FixtureOptions {
  /** Secret values to scrub from recorded URLs and bodies. */
  secrets?: readonly (string | undefined)[];
  /** Force a mode. Defaults to recording when FAB_RECORD=1. */
  mode?: "replay" | "record";
}

async function describeRequest(
  input: Parameters<typeof fetch>[0],
  init: RequestInit | undefined,
): Promise<Exchange["request"]> {
  const request = input instanceof Request ? input : undefined;
  const url = request ? request.url : String(input);
  const method = (init?.method ?? request?.method ?? "GET").toUpperCase();
  const raw = init?.body;
  let body: string | undefined;
  if (typeof raw === "string") body = raw;
  else if (raw instanceof URLSearchParams) body = raw.toString();
  else if (raw != null) body = "<binary>";
  return body === undefined ? { method, url } : { method, url, body };
}

function scrubber(secrets: readonly (string | undefined)[]) {
  const values = secrets.filter((s): s is string => typeof s === "string" && s.length >= 4);
  return (text: string) => values.reduce((out, secret) => out.split(secret).join("REDACTED"), text);
}

export async function fixtureFetch(path: string, options: FixtureOptions = {}): Promise<FixtureFetch> {
  const mode = options.mode ?? (process.env["FAB_RECORD"] === "1" ? "record" : "replay");
  return mode === "record" ? record(path, options.secrets ?? []) : replay(path);
}

async function replay(path: string): Promise<FixtureFetch> {
  const fixture = fixtureSchema.parse(JSON.parse(await readFile(path, "utf8")));
  const remaining = [...fixture.exchanges];
  return {
    fetch: async (input, init) => {
      const actual = await describeRequest(input, init);
      const expected = remaining.shift();
      if (!expected) {
        throw new Error(`${path}: unexpected request ${actual.method} ${actual.url}`);
      }
      if (expected.request.method !== actual.method || expected.request.url !== actual.url) {
        throw new Error(
          `${path}: expected ${expected.request.method} ${expected.request.url}, got ${actual.method} ${actual.url}`,
        );
      }
      const { status, headers, body } = expected.response;
      const hasBody = status !== 204 && status !== 304;
      return new Response(hasBody ? body : null, { status, headers });
    },
    done: async () => {
      if (remaining.length > 0) {
        throw new Error(`${path}: ${remaining.length} recorded exchange(s) were never requested`);
      }
    },
  };
}

function record(path: string, secrets: readonly (string | undefined)[]): FixtureFetch {
  const scrub = scrubber(secrets);
  const exchanges: Exchange[] = [];
  return {
    fetch: async (input, init) => {
      const described = await describeRequest(input, init);
      const response = await fetch(input, init);
      const body = await response.clone().text();
      const contentType = response.headers.get("content-type");
      const request: Exchange["request"] = { method: described.method, url: scrub(described.url) };
      if (described.body !== undefined) request.body = scrub(described.body);
      exchanges.push({
        request,
        response: {
          status: response.status,
          headers: contentType ? { "content-type": contentType } : {},
          body: scrub(body),
        },
      });
      return response;
    },
    done: async () => {
      const fixture: Fixture = { recorded: new Date().toISOString().slice(0, 10), exchanges };
      await mkdir(dirname(path), { recursive: true });
      await writeFile(path, `${JSON.stringify(fixture, null, 2)}\n`);
    },
  };
}
