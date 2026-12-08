import assert from "node:assert/strict";
import test from "node:test";

import {
  buildRuntimeInitializationAlert,
  isSoftwareWebGlRenderer,
  isWebGlContextCreationError,
  isWebGlContextLostError,
  runtimeErrorMessage,
  webGlContextLostError
} from "./webglSupport.js";

function rendererWithName(name, exposeDebugInfo = true) {
  const debugInfo = exposeDebugInfo ? { UNMASKED_RENDERER_WEBGL: 1 } : null;
  return {
    getContext() {
      return {
        RENDERER: 2,
        getExtension() {
          return debugInfo;
        },
        getParameter() {
          return name;
        }
      };
    }
  };
}

test("isWebGlContextCreationError recognizes Three.js context creation failures", () => {
  assert.equal(isWebGlContextCreationError(new Error("Error creating WebGL context.")), true);
  assert.equal(
    isWebGlContextCreationError("THREE.WebGLRenderer: A WebGL context could not be created."),
    true
  );
  assert.equal(isWebGlContextCreationError(new Error("Failed to load render mesh")), false);
});

test("isSoftwareWebGlRenderer recognizes common software rasterizers", () => {
  assert.equal(isSoftwareWebGlRenderer(rendererWithName("ANGLE (Google, SwiftShader Device)")), true);
  assert.equal(isSoftwareWebGlRenderer(rendererWithName("llvmpipe (LLVM 18.1.3)", false)), true);
  assert.equal(isSoftwareWebGlRenderer(rendererWithName("AMD Radeon Graphics (radeonsi)")), false);
  assert.equal(isSoftwareWebGlRenderer(null), false);
});

// The card (`ViewerAlertCard`) shows `recovery`, and a report carries `details` (#734: the card showed
// neither, so the person had no next step and the report no diagnostic).
test("buildRuntimeInitializationAlert reports WebGL as a blocking capability issue, with a next step and details", () => {
  const alert = buildRuntimeInitializationAlert(new Error("Error creating WebGL context."));

  assert.equal(alert.blocking, true);
  assert.equal(alert.summary, "WebGL unavailable");
  assert.match(alert.message, /WebGL context/);
  assert.match(alert.recovery, /^Quit and reopen the browser or app/);
  assert.match(alert.recovery, /chrome:\/\/gpu/);
  assert.equal(alert.resolution, undefined);
  assert.match(alert.details, /^Error creating WebGL context\.(\nUser agent: .+)?$/);
});

test("buildRuntimeInitializationAlert falls back to a generic startup alert", () => {
  const alert = buildRuntimeInitializationAlert(new Error("Unexpected renderer failure"));

  assert.equal(alert.blocking, true);
  assert.equal(alert.summary, "Viewer startup failed");
  assert.equal(alert.message, "Unexpected renderer failure");
  assert.match(alert.recovery, /^Reload or reopen the viewer/);
  assert.match(alert.details, /^Unexpected renderer failure/);
});

test("runtimeErrorMessage normalizes unknown thrown values", () => {
  assert.equal(runtimeErrorMessage(null), "");
  assert.equal(runtimeErrorMessage("plain failure"), "plain failure");
  assert.equal(runtimeErrorMessage(new Error("boom")), "boom");
});

// WebKit hands over a context already lost when its GPU process cannot make one, and three's renderer throws on it as
// it reads the context's precision: no browser without WebGL, and no startup bug to report, but a GPU to wait out.
test("buildRuntimeInitializationAlert says a context lost as it was made is the GPU's, with a retry", () => {
  const cause = new TypeError("null is not an object (evaluating 'e.getShaderPrecisionFormat(e.VERTEX_SHADER,e.HIGH_FLOAT).precision')");
  const error = webGlContextLostError(cause);
  assert.equal(isWebGlContextLostError(error), true);
  assert.equal(isWebGlContextLostError(cause), false);
  assert.equal(isWebGlContextCreationError(error), false);
  const alert = buildRuntimeInitializationAlert(error);
  assert.equal(alert.blocking, true);
  assert.equal(alert.summary, "WebGL context lost");
  assert.equal(alert.reload, true);
  assert.match(alert.message, /already lost/);
  assert.match(alert.details, /getShaderPrecisionFormat/);
});
