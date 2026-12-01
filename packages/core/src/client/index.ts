export { createCadClient, cadApiUrl, isMissingFileError, libraryRow } from "./client.js";
export { createViewCoreAt, VIEW_CORE_PATH } from "../lib/xbf/viewCore.js";
export { createEngineDocuments, DOCUMENT_MISSING, DOCUMENT_MOVED, DOCUMENTS } from "./engineDocuments.js";
export { createEventStream, ENGINE_EVENTS, STREAM_RETRY_MS } from "./eventStream.js";
export { createFileCache, FILE_CACHE_BYTES } from "./fileCache.js";
export { createHttpPromptFiles } from "./promptFiles.js";
export { encodeBase64 } from "./base64.js";
export { crashOf, createCrashReporter, scriptFileOf } from "./crash.js";
export * from "../lib/origin.js";
export type * from "./types.js";
export { requestViewerJson, ViewerRequestError, serverErrorMessage, isEngineGone, isEngineRefused } from "./request.js";

export { createHttpCadResourceProvider, cadResourceCacheKey } from '../lib/resources.js';
export { FILES_ORIGIN, openFilesDocument, openLocalDocument, LOCAL_DOCUMENT_KINDS } from './localFiles.js';
export { kicadDocument, KICAD_KINDS } from './kicadDocument.js';
export { robotDocument, ROBOT_KINDS } from './robotDocument.js';
export { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';
export { deriveShareBits, isShareSecret, openShare, openShareFiles, readShareAddress,
  SHARE_DAMAGED, SHARE_FORMAT, SHARE_ID_PATTERN, SHARE_PREFETCH, SHARE_UNAVAILABLE, SHARE_UNSUPPORTED } from './share.js';

export { createViewCoreExports, VIEW_CORE_EXPORTS } from './viewcore.js';

export * from './exports.js';
