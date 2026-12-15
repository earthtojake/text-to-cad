/** A small disk cache with a time limit, so a repeated question does not hit a vendor's site again. */
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { z } from "zod";
import type { Env } from "./runtime.js";

const entrySchema = z.object({ storedAt: z.string(), value: z.unknown() });

export interface Cache {
  /** The cached value and when it was stored, or `undefined` when absent or older than `ttlMs`. */
  get(key: readonly unknown[], ttlMs: number): Promise<{ value: unknown; storedAt: string } | undefined>;
  set(key: readonly unknown[], value: unknown): Promise<void>;
}

export function sha256(bytes: Uint8Array | string): string {
  return createHash("sha256").update(bytes).digest("hex");
}

export function createCache(env: Env, now: () => Date = () => new Date()): Cache {
  const dir = join(env["FAB_HOME"] ?? join(homedir(), ".fab"), "cache");
  const pathFor = (key: readonly unknown[]) => join(dir, `${sha256(JSON.stringify(key))}.json`);
  return {
    async get(key, ttlMs) {
      const text = await readFile(pathFor(key), "utf8").catch(() => undefined);
      if (text === undefined) return undefined;
      const entry = entrySchema.safeParse(JSON.parse(text));
      if (!entry.success) return undefined;
      const age = now().getTime() - new Date(entry.data.storedAt).getTime();
      return age >= 0 && age < ttlMs ? { value: entry.data.value, storedAt: entry.data.storedAt } : undefined;
    },
    async set(key, value) {
      await mkdir(dir, { recursive: true });
      await writeFile(pathFor(key), JSON.stringify({ storedAt: now().toISOString(), value }));
    },
  };
}
