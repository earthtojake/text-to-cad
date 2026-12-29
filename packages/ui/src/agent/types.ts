/** A Agent project. `files` is kept by the backend; the UI does not read or write it. */
export interface AgentProject {
  id: string;
  name: string;
  files: string[];
  created?: number;
  updated?: number;
  chatCount?: number;
}

/** A chat in a project, as `listChats` shows it. The endpoint returns full
 *  chats, so `messages` (and `created`) are present when available. */
export interface AgentChatSummary {
  id: string;
  title?: string;
  messages?: AgentMessage[];
  created?: number;
  updated?: number;
}

/** An attachment to a user message: an image sent as a data URL, or a text
 *  file inlined into the message. */
export interface AgentAttachment {
  name: string;
  kind: "image" | "text";
  mime?: string;
  dataBase64?: string;
  text?: string;
}

/** One message in a chat thread. Tool messages carry the tool's name and call id. */
export interface AgentMessage {
  id: string;
  role: string;
  content: string;
  attachments?: AgentAttachment[];
  toolCalls?: unknown[];
  toolCallId?: string;
  toolName?: string;
  created?: number;
}

/** A chat with its message thread. */
export interface AgentChat {
  id: string;
  title?: string;
  created?: number;
  updated?: number;
  messages?: AgentMessage[];
}

/** One event of a streamed run (`POST /api/v1/agent/chats/<id>/run/stream`). */
export type AgentChatEvent =
  | { type: "accepted"; chatId: string }
  | { type: "assistant"; id: string; content: string }
  | { type: "tool_call"; id: string; name: string }
  | { type: "tool_result"; id: string; name: string; result: unknown }
  | { type: "error"; message: string }
  | { type: "done"; chat: AgentChat };

/** The LLM config as the host loads it: never the API key itself, only whether one is stored. */
export interface AgentLlmConfig {
  baseURL: string;
  model: string;
  temperature?: number | null;
  maxTokens?: number | null;
  hasApiKey: boolean;
}

/**
 * The host's Agent backend, through its API. The web host wraps its
 * `/api/v1/agent` client; the home's Projects section, the floating chat
 * window and Settings' Agent section use only this, so no Agent state
 * lives in local storage.
 */
export interface AgentSource {
  listProjects(): Promise<AgentProject[]>;
  createProject(name: string, files?: string[]): Promise<AgentProject>;
  updateProject?(id: string, change: { files?: string[] }): Promise<AgentProject>;
  listChats(projectId: string): Promise<AgentChatSummary[]>;
  createChat(projectId: string, title?: string): Promise<AgentChat>;
  getChat(id: string): Promise<AgentChat>;
  runChat(id: string, content: string, attachments?: AgentAttachment[]): Promise<AgentChat>;
  /** Stream a run, calling `onEvent` per SSE event. Absent, `runChat` is used. */
  runChatStream?(id: string, content: string, attachments: AgentAttachment[] | undefined, onEvent: (type: string, data: any) => void): Promise<void>;
  /** Answer a paused chat's pending follow-up questions and resume the loop. */
  answerChat?(id: string, answers: { questionId: string; answer: string }[]): Promise<AgentChat>;
  /** Stream a resume after answering, calling `onEvent` per SSE event. */
  answerChatStream?(id: string, answers: { questionId: string; answer: string }[], onEvent: (type: string, data: any) => void): Promise<void>;
  agentRoot?(): Promise<{ root: string }>;
  browseAgent?(path: string): Promise<unknown>;
  /** Settings' Agent section; absent, there is no such section. */
  llm?: {
    load(): Promise<AgentLlmConfig>;
    save(config: Record<string, unknown>): Promise<unknown>;
    /** Ping the saved config for the Settings test button. */
    test?(): Promise<unknown>;
  };
}

/** The project on screen, where project mode is entered. */
export interface AgentProjectInfo {
  id: string;
  name: string;
}
