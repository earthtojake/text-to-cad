import { useState } from "react";
import { Check, ChevronRight, FileText, Loader2, XCircle } from "lucide-react";
import { useI18n } from "../i18n/index.js";

/** Scroll a container to its bottom. Sets scrollTop as well as calling scrollTo,
 *  so the position is applied even where scrollTo is a no-op stub. */
export function scrollToBottom(element, behavior = "smooth") {
  if (!element) return;
  element.scrollTop = element.scrollHeight;
  if (typeof element.scrollTo === "function") {
    element.scrollTo({ top: element.scrollHeight, behavior });
  }
}

/** Most rows a composer textarea grows to before scrolling internally. */
export const COMPOSER_MAX_ROWS = 8;

/** Grow a composer textarea to fit its content, capped at COMPOSER_MAX_ROWS rows.
 *  Resetting to "auto" first measures the unclipped height, so clearing the draft
 *  shrinks it back to one row. */
export function autoGrowTextarea(textarea) {
  if (!textarea) return;
  const lineHeight = Number.parseFloat(getComputedStyle(textarea).lineHeight) || 24;
  textarea.style.height = "auto";
  const maxHeight = COMPOSER_MAX_ROWS * lineHeight;
  textarea.style.height = `${Math.min(Math.max(textarea.scrollHeight, lineHeight), maxHeight)}px`;
  textarea.style.overflowY = textarea.scrollHeight > maxHeight ? "auto" : "hidden";
}

/** Composer key handling: plain Enter submits (preventing the form's implicit
 *  submit, so the form handler never double-sends); Shift+Enter keeps its
 *  default newline. */
export function handleComposerKeyDown(event, submit) {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    submit();
  }
}

export function stripInternal(value) {
  if (Array.isArray(value)) return value.map(stripInternal);
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(Object.entries(value)
      .filter(([key]) => key !== "view" && key !== "token")
      .map(([key, item]) => [key, stripInternal(item)]));
  }
  return value;
}

export function ToolMessage({ message }) {
  const { t } = useI18n();
  const [expanded, setExpanded] = useState(false);
  const name = message.toolName || t("agent.tool");
  const running = !message.content;
  let result = null;
  let parseError = false;
  if (message.content) {
    try { result = stripInternal(JSON.parse(message.content)); } catch { parseError = true; }
  }
  const failed = Boolean(result && typeof result === "object" && !Array.isArray(result) && result.error);
  const screenshot = (message.attachments ?? []).find(attachment => attachment?.kind === "image" && attachment.dataBase64);
  return <div key={message.id} className="max-w-[85%] min-w-0 self-start rounded-md border border-border bg-muted px-2.5 py-1.5">
    {screenshot ? <img src={`data:${screenshot.mime || "image/png"};base64,${screenshot.dataBase64}`}
      alt={screenshot.name} className="mb-1.5 h-24 rounded object-contain" /> : null}
    <button type="button" className="flex w-full items-center gap-1.5 text-left text-xs font-medium" aria-expanded={expanded}
      disabled={running} onClick={() => setExpanded(previous => !previous)}>
      {running ? <Loader2 className="size-3.5 shrink-0 animate-spin" aria-hidden="true" />
        : failed ? <XCircle className="size-3.5 shrink-0 text-destructive" aria-hidden="true" />
        : <Check className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />}
      <span className="min-w-0 truncate">{name}</span>
      {!running ? <ChevronRight className={`size-3.5 shrink-0 transition-transform ${expanded ? "rotate-90" : ""}`} aria-hidden="true" /> : null}
    </button>
    {expanded && !running ? <pre aria-label={t("agent.toolDetails")}
      className="mt-1.5 max-h-48 overflow-auto rounded border border-border bg-background p-2 font-mono text-xs break-words whitespace-pre-wrap">
      {parseError ? message.content : JSON.stringify(stripInternal(result), null, 2)}
    </pre> : null}
  </div>;
}

export function renderChatMessage(message) {
  if (message.role === "user") {
    const attachments = Array.isArray(message.attachments) ? message.attachments : [];
    if (!attachments.length) {
      return <div key={message.id} className="max-w-[85%] self-end whitespace-pre-wrap rounded-md bg-primary px-2.5 py-1.5 text-primary-foreground">{message.content}</div>;
    }
    const images = attachments.filter(attachment => attachment?.kind === "image" && attachment.dataBase64);
    const texts = attachments.filter(attachment => attachment?.kind === "text");
    return <div key={message.id} className="max-w-[85%] self-end whitespace-pre-wrap rounded-md bg-primary px-2.5 py-1.5 text-primary-foreground">
      {images.length ? <div className="flex flex-wrap gap-1.5">{images.map((attachment, index) => (
        <img key={`${attachment.name}:${index}`} src={`data:${attachment.mime || "image/png"};base64,${attachment.dataBase64}`}
          alt={attachment.name} className="h-16 w-16 rounded object-cover" />
      ))}</div> : null}
      {message.content ? <div className={images.length ? "mt-1.5" : ""}>{message.content}</div> : null}
      {texts.length ? <div className={`flex flex-wrap gap-1 ${images.length || message.content ? "mt-1.5" : ""}`}>{texts.map((attachment, index) => (
        <span key={`${attachment.name}:${index}`} data-agent-attachment-chip={attachment.name}
          className="inline-flex items-center gap-1 rounded-md bg-primary-foreground/15 px-1.5 py-0.5 text-xs">
          <FileText className="size-3 shrink-0" aria-hidden="true" />{attachment.name}
        </span>
      ))}</div> : null}
    </div>;
  }
  if (message.role === "assistant") {
    if (!message.content?.trim()) return null;
    return <div key={message.id} className="max-w-[85%] self-start whitespace-pre-wrap break-words rounded-md bg-secondary px-2.5 py-1.5 text-secondary-foreground">{message.content}</div>;
  }
  if (message.role === "tool") return <ToolMessage key={message.id} message={message} />;
  return <div key={message.id} className="max-w-[85%] min-w-0 self-start whitespace-pre-wrap break-words rounded-md border border-border bg-muted px-2.5 py-1.5">{message.content}</div>;
}

/** A short label for a selected reference: its own `label`, else `nameReference`'s
 *  name (a string, or a compact name's `name`/`words`), else its selectors, its
 *  resource path, or its JSON. Used for Agent's reference chips and the
 *  `Selected:` lines sent with a message. */
export function referenceLabel(reference, nameReference) {
  if (!reference || typeof reference !== "object") return String(reference ?? "");
  if (typeof reference.label === "string" && reference.label.trim()) return reference.label;
  if (typeof nameReference === "function") {
    try {
      const named = nameReference(reference);
      if (typeof named === "string" && named.trim()) return named;
      if (named && typeof named === "object") {
        if (typeof named.name === "string" && named.name.trim()) return named.name;
        if (typeof named.words === "string" && named.words.trim()) return named.words;
      }
    } catch { /* fall through to the structural fallback */ }
  }
  const target = reference.target;
  if (target?.kind === "cad-selector" && Array.isArray(target.selectors) && target.selectors.length) return target.selectors.join(", ");
  if (target?.kind === "text-range") return `lines ${target.start?.line != null ? target.start.line + 1 : "?"}–${target.end?.line != null ? target.end.line + 1 : "?"}`;
  const resource = reference.resource;
  if (typeof resource?.path === "string" && resource.path) return resource.path;
  if (typeof resource?.url === "string" && resource.url) return resource.url;
  try { return JSON.stringify(reference); } catch { return "selection"; }
}

/** Epoch seconds for a timestamp given in seconds or milliseconds, else null. */
export function toEpochSeconds(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return Math.abs(value) >= 1e12 ? value / 1000 : value;
}

/** A chat's last-used time in epoch seconds: its last message's `created`,
 *  falling back to the chat's own `created`/`updated`. */
export function chatLastUsed(chat) {
  const messages = chat?.messages ?? [];
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const used = toEpochSeconds(messages[i]?.created);
    if (used !== null) return used;
  }
  return toEpochSeconds(chat?.created) ?? toEpochSeconds(chat?.updated) ?? null;
}

/** A chat's display name: its title, else its first user message (truncated). */
export function chatDisplayName(chat, fallback) {
  if (chat?.title?.trim()) return chat.title;
  const firstUser = (chat?.messages ?? []).find(message => message.role === "user" && message.content?.trim());
  if (firstUser) return firstUser.content.trim().slice(0, 80);
  return fallback;
}

/** Chats most-recently-used first: by last message `created`, falling back to
 *  chat `created`/`updated`. Chats with no time keep their given order. */
export function sortChatsByLastUsed(chats) {
  return (chats ?? []).map((chat, index) => ({ chat, index, used: chatLastUsed(chat) }))
    .sort((a, b) => (b.used ?? -Infinity) - (a.used ?? -Infinity) || a.index - b.index)
    .map(entry => entry.chat);
}

/** Models built/opened in a project, from tool_result `id`s across its chats.
 *  Deduped by id, most-recent first. Derived directly from the `listChats`
 *  payload, which already includes full messages, so a failed/absent
 *  per-chat `getChat` never loses a model. Chats are ordered by last use
 *  (falling back to the given order) and each chat's messages newest first.
 *  `nameFor` labels an id by its document name when the catalog gives one,
 *  else the tool result's name, else the id's short form. */
export function deriveProjectModels(chats, nameFor) {
  const seen = new Set();
  const models = [];
  const resultOf = (message) => {
    if (message.result && typeof message.result === "object" && message.result.id) return message.result;
    if (typeof message.content === "string" && message.content) {
      try { return JSON.parse(message.content); } catch { return null; }
    }
    if (message.content && typeof message.content === "object" && message.content.id) return message.content;
    return null;
  };
  for (const chat of sortChatsByLastUsed(chats)) {
    const messages = [...(chat.messages ?? [])].reverse();
    for (const message of messages) {
      if (message.role !== "tool") continue;
      const result = resultOf(message);
      if (!result || typeof result !== "object" || !result.id) continue;
      if (seen.has(result.id)) continue;
      seen.add(result.id);
      models.push({ id: result.id, name: nameFor?.(result.id) || result.name || String(result.id).slice(0, 8) });
    }
  }
  return models;
}
