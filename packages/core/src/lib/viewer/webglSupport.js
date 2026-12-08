const WEBGL_CONTEXT_ERROR_PATTERN = /(?:error creating webgl context|webgl context could not be created|failed to create webgl|webgl is not supported)/i;
const SOFTWARE_WEBGL_RENDERER_PATTERN = /(?:swiftshader|llvmpipe|softpipe|software rasterizer|lavapipe)/i;

export function runtimeErrorMessage(error) {
  return error instanceof Error ? error.message : String(error || "");
}

export function isWebGlContextCreationError(error) {
  return WEBGL_CONTEXT_ERROR_PATTERN.test(runtimeErrorMessage(error));
}

// A context the browser hands over already lost: WebKit's, when its GPU process cannot make one (short of memory,
// or restarting), on which three's renderer fails as it reads the context's precision (`getShaderPrecisionFormat`
// answers null). Not a browser without WebGL: the same page has one again once the GPU recovers.
const CONTEXT_LOST_ERROR = "WebGlContextLostError";

/** The error for a renderer that could not be made because its context was lost as it was made (`cause`: three's). */
export function webGlContextLostError(cause) {
  const error = new Error("The WebGL context was lost as the viewer created it.", { cause });
  error.name = CONTEXT_LOST_ERROR;
  return error;
}

export function isWebGlContextLostError(error) {
  return error?.name === CONTEXT_LOST_ERROR;
}

export function isSoftwareWebGlRenderer(renderer) {
  const context = renderer?.getContext?.();
  if (!context) {
    return false;
  }

  let rendererName = "";
  try {
    const debugInfo = context.getExtension?.("WEBGL_debug_renderer_info");
    const rendererParameter = debugInfo?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER;
    rendererName = String(context.getParameter?.(rendererParameter) || "");
  } catch {
    return false;
  }
  return SOFTWARE_WEBGL_RENDERER_PATTERN.test(rendererName);
}

// The card shows an alert's `recovery` under its message, and files its `details` with a report: what
// the renderer said, and the browser or app the view runs in (an agent app's names it), which is most
// of what tells one WebGL failure from another.
function runtimeDetails(message) {
  const agent = String(globalThis.navigator?.userAgent || "");
  return [message, agent && `User agent: ${agent}`].filter(Boolean).join("\n");
}

export function buildRuntimeInitializationAlert(error) {
  const message = runtimeErrorMessage(error).trim();

  if (isWebGlContextLostError(error)) {
    return {
      severity: "error",
      blocking: true,
      summary: "WebGL context lost",
      title: "The 3D view lost its graphics context",
      message: "The browser gave the viewer a WebGL context it had already lost, and did not give it a working one when asked again: the graphics processor is out of memory or restarting.",
      recovery: "Close other tabs and apps that show 3D views, then retry. If it keeps failing, quit and reopen the browser or app this view runs in.",
      reload: true,
      details: runtimeDetails([message, runtimeErrorMessage(error.cause)].filter(Boolean).join("\n"))
    };
  }

  if (isWebGlContextCreationError(error)) {
    return {
      severity: "error",
      blocking: true,
      summary: "WebGL unavailable",
      title: "WebGL is unavailable",
      message: "The viewer needs WebGL to draw 3D models, but the browser or app it runs in could not create a WebGL context.",
      // A Chromium browser or app whose GPU process crashed can keep WebGL off until it restarts.
      recovery: "Quit and reopen the browser or app this view runs in: after a graphics crash, it can keep WebGL off until it restarts. If WebGL stays unavailable, turn on hardware acceleration or update the graphics drivers. In Chrome, chrome://gpu shows WebGL's status.",
      details: runtimeDetails(message)
    };
  }

  return {
    severity: "error",
    blocking: true,
    summary: "Viewer startup failed",
    title: "The viewer could not start",
    message: message || "The 3D renderer failed before the viewer finished starting.",
    recovery: "Reload or reopen the viewer. If it fails again, report it with the details below.",
    details: runtimeDetails(message)
  };
}
