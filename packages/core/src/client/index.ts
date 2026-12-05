export { createCadClient, isMissingFileError } from "./client.js";
export { createViewCoreAt, VIEW_CORE_PATH } from "../lib/xbf/viewCore.js";
export { createEngineDocuments, DOCUMENT_MISSING, DOCUMENT_MOVED, DOCUMENTS, READ_TIMEOUT_MS } from "./engineDocuments.js";
export { createEventStream, ENGINE_EVENTS, STREAM_RETRY_MS } from "./eventStream.js";
export { createFileCache, FILE_CACHE_BYTES } from "./fileCache.js";
export { createWorkspace } from "./workspace.js";
export { encodeBase64 } from "./base64.js";
export { crashOf, createCrashReporter, listenForCrashes, scriptFileOf } from "./crash.js";
export * from "../lib/origin.js";
export type * from "./types.js";
export { requestViewerJson, ViewerRequestError, serverErrorMessage, isEngineGone, isEngineRefused } from "./request.js";

export { openFilesDocument, openLocalDocument, LOCAL_DOCUMENT_KINDS } from './localFiles.js';
export { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';
export { deriveShareBits, isShareSecret, openShare, openShareFiles, readShareAddress,
  SHARE_DAMAGED, SHARE_FORMAT, SHARE_ID_PATTERN, SHARE_PREFETCH, SHARE_UNAVAILABLE, SHARE_UNSUPPORTED } from './share.js';

export { createViewCoreExports, VIEW_CORE_EXPORTS } from './viewcore.js';
// Experimental, off unless a page asks for it: a share's parameters previewed by building its source in the page.
export { BROWSER_BUILD_BASE, browserBuildRequested, withBrowserBuild } from './browserBuild/index.js';

export * from './exports.js';
