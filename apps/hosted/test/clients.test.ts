import { describe, expect, it } from "vitest";

import { clientKey } from "../src/http";
import { api, form } from "./browser";

describe("a client", () => {
  it("is an IPv4 address itself, an IPv6 one by its /64, and unknown for what is no address", () => {
    for (const [address, client] of [
      ["203.0.113.7", "203.0.113.7"],
      ["2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"],
      ["2001:0DB8:0001:0002::ffff", "2001:db8:1:2::/64"],
      ["2001:db8:1:2::", "2001:db8:1:2::/64"],
      ["2001:db8::1", "2001:db8:0:0::/64"],
      ["2001:db8:0:0:1::", "2001:db8:0:0::/64"],
      ["::1", "0:0:0:0::/64"],
      ["::", "0:0:0:0::/64"],
      ["::ffff:198.51.100.9", "198.51.100.9"],
      ["::FFFF:c633:6409", "198.51.100.9"],
      ["64:ff9b::198.51.100.9", "64:ff9b:0:0::/64"],
      [" 203.0.113.7 ", "203.0.113.7"],
    ]) {
      expect(clientKey(address), address).toBe(client);
    }
    for (const garbage of ["", "unknown", "203.0.113", "203.0.113.256", "203.0.113.07", "1:2:3:4:5:6:7", "1:2:3:4:5:6:7:8:9",
      "1::2::3", ":1:2:3:4:5:6:7", "1:2:3:4:5:6:7:", "12345::1", "::1.2.3.4:5", "1.2.3.4::", "g::1", "fe80::1%eth0",
      "1:2:3:4:5:6:7::8"]) {
      expect(clientKey(garbage), garbage).toBe("unknown");
    }
  });

  it("is counted as one by the limits, whichever address of its /64 a request comes from", async () => {
    const network = `2001:db8:${crypto.randomUUID().slice(0, 4)}:${crypto.randomUUID().slice(0, 4)}`;
    for (let started = 1; started <= 10; started += 1) {
      const flow = form({ client_id: "cad-cli" });
      const from = { ...flow.headers, "CF-Connecting-IP": `${network}::${started.toString(16)}` };
      expect((await api("/oauth/device", { ...flow, headers: from })).status).toBe(200);
    }
    const flow = form({ client_id: "cad-cli" });
    const refused = await api("/oauth/device", { ...flow, headers: { ...flow.headers, "CF-Connecting-IP": `${network}:1:2:3:4` } });
    expect(refused.status).toBe(429);
  });
});
