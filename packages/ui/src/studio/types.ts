/** A Studio project. `files` is kept by the backend; the UI does not read or write it. */
export interface StudioProject {
  id: string;
  name: string;
  files: string[];
  created?: number;
  updated?: number;
  chatCount?: number;
}

/** A chat in a project, as `listChats` shows it. The endpoint returns full
 *  chats, so `messages` (and `created`) are present when available. */
export interface StudioChatSummary {
  id: string;
  title?: string;
  messages?: StudioMessage[];
  created?: number;
  updated?: number;
}

/** An attachment to a user message: an image sent as a data URL, or a text
 *  file inlined into the message. */
export interface StudioAttachment {
  name: string;
  kind: "image" | "text";
  mime?: string;
  dataBase64?: string;
  text?: string;
}

/** One message in a chat thread. Tool messages carry the tool's name and call id. */
export interface StudioMessage {
  id: string;
  role: string;
  content: string;
  attachments?: StudioAttachment[];
  toolCalls?: unknown[];
  toolCallId?: string;
  toolName?: string;
  created?: number;
}

/** A chat with its message thread. */
export interface StudioChat {
  id: string;
  title?: string;
  created?: number;
  updated?: number;
  messages?: StudioMessage[];
}

/** One event of a streamed run (`POST /api/v1/studio/chats/<id>/run/stream`). */
export type StudioChatEvent =
  | { type: "accepted"; chatId: string }
  | { type: "assistant"; id: string; content: string }
  | { type: "tool_call"; id: string; name: string }
  | { type: "tool_result"; id: string; name: string; result: unknown }
  | { type: "error"; message: string }
  | { type: "done"; chat: StudioChat };

/** The LLM config as the host loads it: never the API key itself, only whether one is stored. */
export interface StudioLlmConfig {
  baseURL: string;
  model: string;
  temperature?: number | null;
  maxTokens?: number | null;
  hasApiKey: boolean;
}

/**
 * The host's Studio backend, through its API. The web host wraps its
 * `/api/v1/studio` client; the home's Projects section, the floating chat
 * window and Settings' Studio section use only this, so no Studio state
 * lives in local storage.
 */
export interface StudioSource {
  listProjects(): Promise<StudioProject[]>;
  createProject(name: string, files?: string[]): Promise<StudioProject>;
  updateProject?(id: string, change: { files?: string[] }): Promise<StudioProject>;
  listChats(projectId: string): Promise<StudioChatSummary[]>;
  createChat(projectId: string, title?: string): Promise<StudioChat>;
  getChat(id: string): Promise<StudioChat>;
  runChat(id: string, content: string, attachments?: StudioAttachment[]): Promise<StudioChat>;
  /** Stream a run, calling `onEvent` per SSE event. Absent, `runChat` is used. */
  runChatStream?(id: string, content: string, attachments: StudioAttachment[] | undefined, onEvent: (type: string, data: any) => void): Promise<void>;
  studioRoot?(): Promise<{ root: string }>;
  browseStudio?(path: string): Promise<unknown>;
  /** Settings' Studio section; absent, there is no such section. */
  llm?: {
    load(): Promise<StudioLlmConfig>;
    save(config: Record<string, unknown>): Promise<unknown>;
    /** Ping the saved config for the Settings test button. */
    test?(): Promise<unknown>;
  };
}

/** The project on screen, where project mode is entered. */
export interface StudioProjectInfo {
  id: string;
  name: string;
}
