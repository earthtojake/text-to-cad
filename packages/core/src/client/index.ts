export { createCadClient, createViewCoreAt, cadApiUrl, isMissingFileError, libraryRow, VIEW_CORE_PATH } from "./client.js";
export { createHttpPromptFiles } from "./promptFiles.js";
export { encodeBase64 } from "./base64.js";
export { crashOf, createCrashReporter, scriptFileOf } from "./crash.js";
export * from "./origin.js";
export type * from "./types.js";
export { requestViewerJson, ViewerRequestError, serverErrorMessage, isEngineGone, isEngineRefused } from "./request.js";

export { createHttpCadResourceProvider, cadResourceCacheKey } from './resources.js';
export { openKernelFile } from './kernelFile.js';
export { FILES_ORIGIN, openFilesDocument, openLocalDocument, LOCAL_DOCUMENT_KINDS } from './localFiles.js';
export { engineKernelDocument } from './engineDocument.js';
export { kicadDocument, KICAD_KINDS } from './kicadDocument.js';
export { robotDocument, ROBOT_KINDS } from './robotDocument.js';
export { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';
export { deriveShareBits, isShareSecret, openShare, openShareFiles, readShareAddress,
  SHARE_DAMAGED, SHARE_FORMAT, SHARE_ID_PATTERN, SHARE_PREFETCH, SHARE_UNAVAILABLE, SHARE_UNSUPPORTED } from './share.js';

export { createViewCoreExports, VIEW_CORE_EXPORTS } from './viewcore.js';

export * from './exports.js';
