// Per GPU device (`studioEnvironmentCacheFor`: every view of the shared device draws from one, so the
// editor can prepare what Preview will show), else per viewport: at most one preparing worker
// and three owned PMREM textures.
// No model geometry crosses the worker boundary. Rotation/exposure do not
// change the cache key; size/fill/quality do.
export function createStudioEnvironmentCache({ maxEntries = 3 } = {}) {
  const entries = new Map();
  // Whether a worker here could not prepare one (a browser that gives a worker no WebGL context, or a lost one):
  // the page prepares them itself from then on.
  let worker = null, disposed = false, pending = null, workerFailed = false;
  function stop(error) {
    worker?.terminate(); worker = null;
    pending?.reject(error); pending = null;
  }
  function pixels(configuration, size, signal) {
    return new Promise((resolve, reject) => {
      const abort = () => stop(new DOMException('Superseded view update', 'AbortError'));
      function finish(error, result) {
        signal?.removeEventListener('abort', abort);
        pending = null;
        error ? reject(error) : resolve(result);
      }
      pending = { reject: error => finish(error) };
      try {
        worker ??= new Worker(new URL('./studioEnvironment.worker.js', import.meta.url), { type: 'module' });
        worker.onmessage = ({ data }) => {
          // An inactive file tab must not retain a second WebGL context.
          worker?.terminate(); worker = null;
          data.error ? finish(new Error(data.error)) : finish(null, data);
        };
        worker.onerror = event => stop(new Error(event.message || 'Preview preparation failed'));
        worker.onmessageerror = () => stop(new Error('Invalid studio preparation response'));
        signal?.addEventListener('abort', abort, { once: true });
        if (signal?.aborted) { abort(); return; }
        worker.postMessage({ configuration, size });
      } catch (error) { stop(error); }
    });
  }
  return {
    get(key) {
      const resource = entries.get(key);
      if (resource) { entries.delete(key); entries.set(key, resource); }
      return resource;
    },
    owns(resource) { return entries.get(resource?.identity) === resource; },
    async prepare(studio, renderer, configuration, size, signal, pinned) {
      if (disposed) throw new Error('Viewer closed');
      const identity = studio.environmentResourceIdentity(configuration, { size });
      if (entries.has(identity)) return entries.get(identity);
      let resource;
      let read = null;
      if (typeof OffscreenCanvas !== 'undefined' && typeof Worker !== 'undefined' && !workerFailed) {
        try {
          read = await pixels(configuration, size, signal);
        } catch (error) {
          if (signal?.aborted || error?.name === 'AbortError' || disposed) throw error;
          workerFailed = true;
        }
        signal?.throwIfAborted();
      }
      // Compatibility path for browsers without worker WebGL, or whose worker could not prepare one. Still runs
      // after the settings paint, but PMREM itself is synchronous there.
      resource = read ? studio.environmentResourceFromPixels(renderer, identity, read)
        : studio.createEnvironmentResource(renderer, configuration, { size });
      if (disposed || signal?.aborted) { resource.dispose(); throw new DOMException('Viewer closed', 'AbortError'); }
      entries.set(identity, resource);
      for (const [key, cached] of entries) {
        if (entries.size <= maxEntries) break;
        if (cached === pinned || cached === resource) continue;
        entries.delete(key); cached.dispose();
      }
      return resource;
    },
    dispose() {
      disposed = true; stop(new Error('Viewer closed'));
      for (const resource of entries.values()) resource.dispose();
      entries.clear();
    },
  };
}

/**
 * The cache a runtime prepares and draws studio environments from: its GPU device's, shared by
 * every view of it and released with the device, or, for a renderer of its own, the runtime's.
 */
export function studioEnvironmentCacheFor(runtime) {
  const device = runtime?.renderer?.sharedDevice;
  if (device) {
    device.studioEnvironmentCache ??= createStudioEnvironmentCache();
    device.onDispose ??= () => device.studioEnvironmentCache?.dispose();
    return (runtime.studioEnvironmentCache = device.studioEnvironmentCache);
  }
  return (runtime.studioEnvironmentCache ??= createStudioEnvironmentCache());
}
