// The KiCad reader's Worker (`plotWorkerClient.js` starts it): one request at a time, a board's or a schematic's files
// as bytes in, the plot payload out, or the reader's refusal. Each file is decoded here as the engine read it, UTF-8
// with nothing replaced (a byte that is no UTF-8 refuses the file, saying so) and a byte-order mark kept as the text's
// first character, as Python's `read_text(encoding="utf-8")` keeps it.
import { decodeKicadFile, plotKicadFiles } from "./plotFiles.js";

self.addEventListener("message", (event) => {
  const message = event.data || {};
  if (message.type !== "plot") return;
  try {
    const payload = plotKicadFiles(message.request, decodeKicadFile);
    self.postMessage({ id: message.id, ok: true, payload });
  } catch (error) {
    self.postMessage({ id: message.id, ok: false, error: { name: error?.name || "Error", message: error instanceof Error ? error.message : String(error) } });
  }
});
