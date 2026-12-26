import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowUp, ChevronLeft, ChevronRight, FileText, Loader2, Plus, X } from "lucide-react";
import { Button } from "../primitives/button.jsx";
import { ScrollArea } from "../primitives/scroll-area.jsx";
import { Textarea } from "../primitives/textarea.jsx";
import { useI18n } from "../i18n/index.js";
import { ageLabel } from "../lib/age.js";
import { DEFAULT_PANEL_WIDTH, PANEL_HEAD_ROW } from "../file-viewer/panelToggles.js";
import { autoGrowTextarea, chatDisplayName, chatLastUsed, deriveProjectModels, handleComposerKeyDown, referenceLabel, renderChatMessage, scrollToBottom, sortChatsByLastUsed, stripInternal, toEpochSeconds } from "./chatThread.jsx";
import { Questionnaire } from "./Questionnaire.jsx";

const messageOf = (failure) => failure instanceof Error ? failure.message : String(failure);

const MAX_IMAGE_SIDE = 2048;

export function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

/**
 * Decode an image file in the browser and re-encode it as JPEG, capped at
 * 2048 px on the longest side (dimensions unchanged when already smaller).
 * @param {Blob} file  The image file to convert.
 * @returns {Promise<{ blob: Blob, dataBase64: string }>} The converted JPEG blob and its base64.
 * @throws When the image cannot be decoded, drawn, or encoded as JPEG.
 */
export async function convertImageToJpeg(file) {
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function" || typeof Image === "undefined" || typeof document === "undefined") {
    throw new Error("Image conversion is not available in this environment");
  }
  const probe = document.createElement("canvas");
  if (typeof probe.getContext !== "function" || !probe.getContext("2d")) {
    throw new Error("Canvas 2D is not available");
  }
  const objectUrl = URL.createObjectURL(file);
  try {
    const img = new Image();
    if (typeof img.decode === "function") {
      img.src = objectUrl;
      await img.decode();
    } else {
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error("Image could not be decoded"));
        img.src = objectUrl;
      });
    }
    const width = img.naturalWidth;
    const height = img.naturalHeight;
    if (!width || !height) throw new Error("Image has no dimensions");
    const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(width, height));
    const targetWidth = Math.max(1, Math.round(width * scale));
    const targetHeight = Math.max(1, Math.round(height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = targetWidth;
    canvas.height = targetHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas 2D is not available");
    ctx.drawImage(img, 0, 0, targetWidth, targetHeight);
    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob((result) => result ? resolve(result) : reject(new Error("JPEG encoding failed")), "image/jpeg", 0.9);
    });
    return { blob, dataBase64: arrayBufferToBase64(await blob.arrayBuffer()) };
  } finally {
    if (URL.revokeObjectURL) URL.revokeObjectURL(objectUrl);
  }
}

const TOP_FADE = "linear-gradient(to top, black 55%, transparent)";
const fadeStyle = (faded) => faded ? { maskImage: TOP_FADE, WebkitMaskImage: TOP_FADE } : undefined;
const isFaded = (element) => Boolean(element) && element.scrollTop > 0 && element.scrollHeight > element.clientHeight;

/**
 * Project mode's overlay: a left models panel docked beside the viewport and
 * a borderless bottom-centred chat window over it. Models are derived from
 * the `listChats` payload directly (full messages included), and the most
 * recent one auto-loads on project entry. The chat window has two screens:
 * home (previous chats, most-recently-used first, with a new-chat prompt
 * box) and chat (thread + composer). There is no header: the chat title
 * fades with the rest of the log, and the back button sits in the prompt
 * row at the left of the prompt box, which stays always visible. The log
 * reveal handlers live on the whole window, so focusing the prompt box
 * reveals the log too. The home list is full opacity on
 * entry and only fades once the window is neither hovered nor focused,
 * revealing again on hover or focus; the prompt box is the new-chat
 * composer on home and the chat composer in chat view. Selected elements
 * show as reference chips above the textarea (like Quick Edit) and go in
 * the sent message as `Selected: <label>` lines. A `tool_result` with an `id`
 * loads that document through `onOpenDocument` in place.
 * `references` / `referenceChips` / `nameReference` / `onClearReferences`: the
 * current selection from the renderer (FileViewer's `onReferencesChange`),
 * shown as chips above the textarea and sent as `Selected:` lines;
 * `onClearReferences` clears the selection after a successful send or a
 * chip's X.
 * @typedef {object} AgentChatWindowProps
 * @property {object} source  The agent source (listChats/createChat/runChat…).
 * @property {object} project  The project the window is for.
 * @property {(id: string) => void} [onOpenDocument]
 * @property {(id: string) => string | undefined} [nameFor]
 * @property {readonly import("@cad/core/prompt").PromptReference[]} [references]
 * @property {readonly { key: string, label: string, onRemove?: () => void }[] | null} [referenceChips]
 * @property {((reference: import("@cad/core/prompt").PromptReference) => string | { name?: string, words?: string, kind?: string }) | null} [nameReference]
 * @property {(() => void) | null} [onClearReferences]
 * @param {AgentChatWindowProps} props */
export function AgentChatWindow({ source, project, onOpenDocument, nameFor, references = [], referenceChips = null, nameReference = null, onClearReferences = null }) {
  const { t, locale } = useI18n();
  const [chats, setChats] = useState([]);
  const [chat, setChat] = useState(null);
  const [view, setView] = useState("home");
  const [draft, setDraft] = useState("");
  const [attachments, setAttachments] = useState([]);
  const fileInputRef = useRef(null);
  const attachmentsRef = useRef([]);
  useEffect(() => { attachmentsRef.current = attachments; }, [attachments]);
  useEffect(() => () => { attachmentsRef.current.forEach(attachment => {
    if (attachment.previewUrl && typeof URL !== "undefined" && URL.revokeObjectURL) URL.revokeObjectURL(attachment.previewUrl);
  }); }, []);
  const clearAttachments = useCallback(() => {
    attachmentsRef.current.forEach(attachment => {
      if (attachment.previewUrl && typeof URL !== "undefined" && URL.revokeObjectURL) URL.revokeObjectURL(attachment.previewUrl);
    });
    setAttachments([]);
  }, []);
  const revokePreview = (attachment) => {
    if (attachment?.previewUrl && typeof URL !== "undefined" && URL.revokeObjectURL) URL.revokeObjectURL(attachment.previewUrl);
  };
  const addFiles = useCallback(async (files) => {
    const list = [...(files ?? [])];
    if (!list.length) return;
    const room = 4 - attachmentsRef.current.length;
    if (room <= 0) { setError(t("agent.attachmentsTooMany")); return; }
    if (list.length > room) setError(t("agent.attachmentsTooMany"));
    const accepted = [];
    for (const file of list.slice(0, room)) {
      try {
        if (file.type?.startsWith("image/")) {
          try {
            const converted = await convertImageToJpeg(file);
            accepted.push({ id: `${file.name}:${file.size}:${accepted.length}`, name: file.name, kind: "image",
              mime: "image/jpeg", dataBase64: converted.dataBase64,
              previewUrl: typeof URL !== "undefined" && URL.createObjectURL ? URL.createObjectURL(converted.blob) : undefined });
          } catch {
            // Undecodable in the browser: keep the raw bytes; the backend normalizer is the backstop.
            const buffer = new Uint8Array(await file.arrayBuffer());
            accepted.push({ id: `${file.name}:${file.size}:${accepted.length}`, name: file.name, kind: "image",
              mime: file.type, dataBase64: arrayBufferToBase64(buffer),
              previewUrl: typeof URL !== "undefined" && URL.createObjectURL ? URL.createObjectURL(file) : undefined });
          }
        } else {
          accepted.push({ id: `${file.name}:${file.size}:${accepted.length}`, name: file.name, kind: "text",
            text: await file.text() });
        }
      } catch { /* an unreadable file is skipped */ }
    }
    if (accepted.length) setAttachments(previous => [...previous, ...accepted].slice(0, 4));
  }, [t]);
  const removeAttachment = (id) => {
    const target = attachmentsRef.current.find(attachment => attachment.id === id);
    revokePreview(target);
    setAttachments(previous => previous.filter(attachment => attachment.id !== id));
  };
  const handlePaste = (event) => {
    const files = [];
    const clipboard = event.clipboardData;
    if (clipboard?.files?.length) files.push(...clipboard.files);
    for (const item of clipboard?.items ?? []) {
      if (item.kind === "file") { const file = item.getAsFile(); if (file) files.push(file); }
    }
    const images = files.filter(file => file.type?.startsWith("image/"));
    if (!images.length) return;
    event.preventDefault();
    void addFiles(images);
  };
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const [questionnaire, setQuestionnaire] = useState(null);
  const dismissedQuestionsRef = useRef(null);
  const [error, setError] = useState("");
  const [panelOpen, setPanelOpen] = useState(undefined);
  const [logHovered, setLogHovered] = useState(false);
  const [logFocused, setLogFocused] = useState(false);
  const [logDismissed, setLogDismissed] = useState(false);
  const [homeFaded, setHomeFaded] = useState(false);
  const [threadFaded, setThreadFaded] = useState(false);
  const logHoveredRef = useRef(false);
  const logFocusedRef = useRef(false);
  const chatWindowRef = useRef(null);
  const composerRef = useRef(null);
  const homeListRef = useRef(null);
  const threadViewportRef = useRef(null);
  const previousChatId = useRef(null);
  const previousView = useRef(view);
  const current = useRef(source);
  current.current = source;
  const autoLoadedFor = useRef(null);
  const projectId = project?.id;

  useEffect(() => {
    setChats([]); setChat(null); setView("home"); setPanelOpen(undefined);
    setQuestionnaire(null); dismissedQuestionsRef.current = null;
    logHoveredRef.current = false; setLogHovered(false);
    logFocusedRef.current = false; setLogFocused(false);
    setLogDismissed(false);
    clearAttachments();
    autoLoadedFor.current = null; setError("");
  }, [projectId, clearAttachments]);

  useEffect(() => {
    if (!projectId) return;
    let live = true;
    current.current.listChats(projectId).then(list => {
      if (!live) return;
      setChats(list ?? []);
    }).catch(failure => { if (live) setError(messageOf(failure)); });
    return () => { live = false; };
  }, [projectId]);

  // Pointer-down outside the window (e.g. on the 3D canvas, which never
  // moves DOM focus) dismisses the log, as if hovered and focused both ended.
  useEffect(() => {
    if (typeof document === "undefined") return undefined;
    const onPointerDown = (event) => {
      const root = chatWindowRef.current;
      if (!root || root.contains(event.target)) return;
      logHoveredRef.current = false; setLogHovered(false);
      logFocusedRef.current = false; setLogFocused(false);
      setLogDismissed(true);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, []);

  // Composer height follows the draft, shrinking back to one row when cleared on send.
  useEffect(() => { autoGrowTextarea(composerRef.current); }, [draft]);

  // Always show the newest content: instant when a chat or view opens, smooth
  // as new messages stream in. The thread covers streaming appends, the
  // pending bubble and send completion; the home list covers new chats.
  useEffect(() => {
    if (view !== "home") { previousView.current = view; return; }
    const instant = previousView.current !== view;
    previousView.current = view;
    scrollToBottom(homeListRef.current, instant ? "auto" : "smooth");
  }, [view, chats]);
  useEffect(() => {
    if (view !== "chat") return;
    const instant = previousChatId.current !== chat?.id;
    previousChatId.current = chat?.id;
    scrollToBottom(threadViewportRef.current, instant ? "auto" : "smooth");
  }, [view, chat, pending]);

  const updateHomeFade = useCallback((element) => {
    const faded = isFaded(element);
    setHomeFaded(previous => previous === faded ? previous : faded);
  }, []);
  const updateThreadFade = useCallback((element) => {
    const faded = isFaded(element);
    setThreadFaded(previous => previous === faded ? previous : faded);
  }, []);

  // Reset on view switch; the content effects below re-evaluate after render.
  useEffect(() => { setHomeFaded(false); setThreadFaded(false); }, [view]);

  // Re-evaluate after content changes (layout/scroll may not fire onScroll).
  useEffect(() => {
    if (view !== "home") return;
    const frame = requestAnimationFrame(() => updateHomeFade(homeListRef.current));
    return () => cancelAnimationFrame(frame);
  }, [view, chats, updateHomeFade]);
  useEffect(() => {
    if (view !== "chat") return;
    const frame = requestAnimationFrame(() => updateThreadFade(threadViewportRef.current));
    return () => cancelAnimationFrame(frame);
  }, [view, chat, pending, updateThreadFade]);

  const models = deriveProjectModels(chats, nameFor);
  const modelsOpen = panelOpen ?? false;

  // Auto-load the most recent model once per project entry.
  useEffect(() => {
    if (!projectId || autoLoadedFor.current === projectId || !models.length) return;
    autoLoadedFor.current = projectId;
    onOpenDocument?.(models[0].id);
  }, [projectId, models, onOpenDocument]);

  const showPendingQuestions = (loaded) => {
    const pendingQuestions = loaded?.pending;
    if (pendingQuestions?.questions?.length && dismissedQuestionsRef.current !== pendingQuestions.toolCallId) {
      setQuestionnaire({ toolCallId: pendingQuestions.toolCallId, questions: pendingQuestions.questions });
    }
  };

  const selectChat = (id) => {
    current.current.getChat(id).then(loaded => {
      setChat(loaded);
      showPendingQuestions(loaded);
      setChats(previous => previous.some(candidate => candidate?.id === id)
        ? previous.map(candidate => candidate?.id === id ? loaded : candidate) : [...previous, loaded]);
      setView("chat");
    }).catch(failure => setError(messageOf(failure)));
  };

  const upsertMessage = useCallback((message) => {
    setChat(previous => {
      if (!previous) return previous;
      const messages = previous.messages ?? [];
      const index = messages.findIndex(candidate => candidate?.id === message.id);
      const next = index >= 0
        ? { ...previous, messages: messages.map((candidate, i) => i === index ? { ...candidate, ...message } : candidate) }
        : { ...previous, messages: [...messages, message] };
      setChats(all => all.some(candidate => candidate?.id === next.id)
        ? all.map(candidate => candidate?.id === next.id ? next : candidate) : [...all, next]);
      return next;
    });
  }, []);

  const failPending = useCallback((failure) => {
    setPending(previous => previous ? { ...previous, status: "failed" } : previous);
    setError(messageOf(failure));
    composerRef.current?.focus();
  }, []);

  const openResult = useCallback((result) => {
    if (result && typeof result === "object" && result.id) onOpenDocument?.(result.id);
  }, [onOpenDocument]);

  // Shared SSE handler for runs and answer-resumes. Returns true on `done`.
  // A `questions` event pauses the run: the questionnaire replaces the
  // composer until the user answers (or dismisses it).
  const handleStreamEvent = useCallback((type, data, { fromAnswer = false } = {}) => {
    if (type === "accepted") {
      setPending(previous => previous ? { ...previous, status: "accepted" } : previous);
    } else if (type === "assistant") {
      upsertMessage({ id: data.id, role: "assistant", content: data.content });
    } else if (type === "tool_call") {
      upsertMessage({ id: `toolcall-${data.id}`, role: "tool", content: "", toolCallId: data.id, toolName: data.name });
    } else if (type === "tool_result") {
      upsertMessage({ id: `toolcall-${data.id}`, role: "tool", content: JSON.stringify(stripInternal(data.result ?? {})),
        toolCallId: data.id, toolName: data.name, ...(data.attachment ? { attachments: [data.attachment] } : {}) });
      openResult(data.result);
    } else if (type === "questions") {
      dismissedQuestionsRef.current = null;
      setQuestionnaire({ toolCallId: data.id, questions: data.questions });
    } else if (type === "error") {
      if (fromAnswer) { setQuestionnaire(null); setError(data.message || t("agent.sendFailed")); }
      else failPending(new Error(data.message || t("agent.sendFailed")));
    } else if (type === "done") {
      setChat(data.chat);
      setChats(previous => previous.some(candidate => candidate?.id === data.chat.id)
        ? previous.map(candidate => candidate?.id === data.chat.id ? data.chat : candidate) : [...previous, data.chat]);
      setPending(null);
      setDraft("");
      clearAttachments();
      setQuestionnaire(null);
      showPendingQuestions(data.chat);
      return true;
    }
    return false;
  }, [clearAttachments, failPending, openResult, t, upsertMessage]);

  const sendTo = useCallback(async (chatId, content, sendAttachments = []) => {
    if (!chatId || (!content && !sendAttachments.length) || busy) return false;
    // Block the whole prompt UI (textarea, attach, send, attachment ×) from
    // the moment sending starts — including the LLM preflight below — not
    // only once the run itself is underway.
    setBusy(true);
    if (current.current.llm?.load) {
      try {
        const config = await current.current.llm.load();
        if (!config?.baseURL || !config?.model) {
          setError(t("agent.llmNotConfigured"));
          composerRef.current?.focus();
          setBusy(false);
          return false;
        }
      } catch (failure) { setError(messageOf(failure)); composerRef.current?.focus(); setBusy(false); return false; }
    }
    let succeeded = false;
    const pendingId = `pending-${Date.now()}`;
    setPending({ id: pendingId, content, status: "pending" });
    setBusy(true); setError("");
    let sawEvent = false;
    let paused = false;
    try {
      if (current.current.runChatStream) {
        await current.current.runChatStream(chatId, content, ...(sendAttachments.length ? [sendAttachments] : []), (type, data) => {
          sawEvent = true;
          if (type === "questions") { paused = true; setPending(null); }
          if (handleStreamEvent(type, data)) succeeded = true;
        });
        if (!paused) setPending(previous => previous && previous.status !== "failed" ? { ...previous, status: "failed" } : previous);
        if (!sawEvent) throw new Error(t("agent.sendFailed"));
      } else {
        const updated = await current.current.runChat(chatId, content, ...(sendAttachments.length ? [sendAttachments] : []));
        setChat(updated);
        setChats(previous => previous.some(candidate => candidate?.id === updated.id)
          ? previous.map(candidate => candidate?.id === updated.id ? updated : candidate) : [...previous, updated]);
        setPending(null);
        setDraft("");
        clearAttachments();
        succeeded = true;
        for (const message of updated.messages ?? []) {
          if (message.role !== "tool") continue;
          try { const result = JSON.parse(message.content); openResult(result); } catch { /* not a document result */ }
        }
      }
    } catch (failure) {
      if (sawEvent) { failPending(failure); }
      else if (current.current.runChatStream && current.current.runChat) {
        try {
          const updated = await current.current.runChat(chatId, content, ...(sendAttachments.length ? [sendAttachments] : []));
          setChat(updated);
          setChats(previous => previous.some(candidate => candidate?.id === updated.id)
            ? previous.map(candidate => candidate?.id === updated.id ? updated : candidate) : [...previous, updated]);
          setPending(null);
          setDraft("");
          clearAttachments();
          succeeded = true;
        } catch (fallbackFailure) { failPending(fallbackFailure); }
      } else {
        failPending(failure);
      }
    } finally { setBusy(false); }
    return succeeded;
  }, [busy, clearAttachments, failPending, handleStreamEvent, openResult, t, upsertMessage]);

  const submitAnswers = useCallback(async (answers) => {
    if (!chat || busy) return false;
    setBusy(true); setError("");
    let succeeded = false;
    let sawEvent = false;
    try {
      if (current.current.answerChatStream) {
        await current.current.answerChatStream(chat.id, answers, (type, data) => {
          sawEvent = true;
          if (handleStreamEvent(type, data, { fromAnswer: true })) succeeded = true;
        });
        if (!sawEvent) throw new Error(t("agent.sendFailed"));
      } else if (current.current.answerChat) {
        const updated = await current.current.answerChat(chat.id, answers);
        setChat(updated);
        setChats(previous => previous.some(candidate => candidate?.id === updated.id)
          ? previous.map(candidate => candidate?.id === updated.id ? updated : candidate) : [...previous, updated]);
        setQuestionnaire(null);
        showPendingQuestions(updated);
        succeeded = true;
      } else {
        setError(t("agent.sendFailed"));
      }
    } catch (failure) {
      if (!sawEvent && current.current.answerChatStream && current.current.answerChat) {
        try {
          const updated = await current.current.answerChat(chat.id, answers);
          setChat(updated);
          setChats(previous => previous.some(candidate => candidate?.id === updated.id)
            ? previous.map(candidate => candidate?.id === updated.id ? updated : candidate) : [...previous, updated]);
          setQuestionnaire(null);
          showPendingQuestions(updated);
          succeeded = true;
        } catch (fallbackFailure) { setError(messageOf(fallbackFailure)); }
      } else {
        setError(messageOf(failure));
      }
    } finally { setBusy(false); }
    return succeeded;
  }, [busy, chat, handleStreamEvent, t]);

  // The selection, as lines the agent can read, ahead of what the user wrote.
  const withReferences = (content) => {
    const selected = references ?? [];
    if (!selected.length) return content;
    return [...selected.map(reference => `Selected: ${referenceLabel(reference, nameReference)}`), "", content].join("\n");
  };
  const submit = async () => {
    const content = draft.trim();
    if ((!content && !attachments.length) || busy || questionnaire) return;
    const sent = content ? withReferences(content) : withReferences("").trimEnd();
    const wireAttachments = attachments.map(attachment => attachment.kind === "image"
      ? { name: attachment.name, kind: "image", mime: attachment.mime, dataBase64: attachment.dataBase64 }
      : { name: attachment.name, kind: "text", text: attachment.text });
    if (view !== "chat" || !chat) {
      // Home prompt: create a new chat, then send this message in it.
      // Busy from here so attachments/textarea stay blocked while the
      // chat is being created, not just once sendTo runs.
      if (!projectId) return;
      setBusy(true);
      setError("");
      let created;
      try { created = await current.current.createChat(projectId); }
      catch (failure) { setError(messageOf(failure)); setBusy(false); return; }
      setChats(previous => [...previous, created]);
      setChat(created);
      setView("chat");
      if (await sendTo(created.id, sent, wireAttachments)) onClearReferences?.();
      return;
    }
    if (await sendTo(chat.id, sent, wireAttachments)) onClearReferences?.();
  };

  const dateLabel = (candidate) => {
    const used = chatLastUsed(candidate);
    if (used !== null) {
      const age = ageLabel(used, Date.now(), t, locale);
      if (age) return age;
    }
    const raw = toEpochSeconds(candidate?.updated) ?? toEpochSeconds(candidate?.created);
    return raw !== null ? new Date(raw * 1000).toLocaleDateString(locale) : "";
  };

  // The log is visible while the window is hovered or focused, or until it
  // has been dismissed. Dismissal needs both: mouse-leave while focused (and
  // blur while hovered) must not hide the log under the cursor / prompt box.
  const logHandlers = {
    onMouseEnter: () => { logHoveredRef.current = true; setLogHovered(true); setLogDismissed(false); },
    onMouseLeave: () => { logHoveredRef.current = false; setLogHovered(false); if (!logFocusedRef.current) setLogDismissed(true); },
    onFocus: () => { logFocusedRef.current = true; setLogFocused(true); setLogDismissed(false); },
    onBlur: (event) => {
      if (event.currentTarget.contains(event.relatedTarget)) return;
      logFocusedRef.current = false; setLogFocused(false);
      if (!logHoveredRef.current) setLogDismissed(true);
    },
  };
  // Chat-view thread and home list: fade only once dismissed (clicked away); home starts visible.
  const logClass = `transition-opacity duration-200 ${logHovered || logFocused || !logDismissed ? "opacity-100" : "opacity-0 pointer-events-none"}`;
  const goHome = () => { setQuestionnaire(null); dismissedQuestionsRef.current = null; setLogDismissed(false); setView("home"); };
  // While a questionnaire is open the loop is paused on its answers, so the
  // composer is blocked exactly as while busy.
  const composerBlocked = busy || Boolean(questionnaire);
  // Reference chips above the textarea: the renderer's chips when it
  // described the selection, else one per reference, labelled via
  // `nameReference` / the reference itself. An X drops that chip, or the
  // whole selection where the chip has no removal of its own.
  const chips = useMemo(() => {
    if (referenceChips?.length) return referenceChips.map(chip => ({ key: chip.key, label: chip.label, onRemove: chip.onRemove }));
    return (references ?? []).map((reference, index) => ({
      key: `reference:${index}`, label: referenceLabel(reference, nameReference),
      onRemove: null,
    }));
  }, [referenceChips, references, nameReference]);

  return <>
    {modelsOpen ? <aside aria-label={t("agent.models")} data-agent-models-panel=""
      className="absolute inset-y-0 left-0 z-30 flex min-h-0 flex-col border-r border-border bg-background text-ui"
      style={{ width: DEFAULT_PANEL_WIDTH }}>
      <div className="flex shrink-0 items-center justify-between px-3" style={{ height: PANEL_HEAD_ROW }}>
        <h2 className="truncate text-ui font-medium">{t("agent.models")}</h2>
        <Button type="button" variant="ghost" size="icon-xs" className="size-control shrink-0"
          aria-label={t("agent.hideModels")} aria-expanded="true" onClick={() => setPanelOpen(false)}>
          <ChevronLeft className="size-4" aria-hidden="true" />
        </Button>
      </div>
      <div className="h-px shrink-0 bg-border" />
      <nav className="min-h-0 flex-1 overflow-y-auto py-1">
        {models.map(model => <button key={model.id} type="button" data-agent-model={model.id}
          className="flex w-full items-center px-3 py-1.5 text-left text-ui hover:bg-accent hover:text-accent-foreground"
          onClick={() => onOpenDocument?.(model.id)}>{model.name}</button>)}
      </nav>
    </aside> : <Button type="button" variant="ghost" size="icon-xs"
      className="absolute top-2 left-2 z-30 size-control border border-border bg-background/90 shadow backdrop-blur"
      aria-label={t("agent.showModels")} aria-expanded="false" onClick={() => setPanelOpen(true)}>
      <ChevronRight className="size-4" aria-hidden="true" />
    </Button>}

    <div ref={chatWindowRef} data-agent-chat="" aria-label={t("agent.title")} {...logHandlers}
      className="pointer-events-auto absolute bottom-4 left-1/2 z-30 flex w-[min(720px,92%)] -translate-x-1/2 flex-col gap-2">
      {/* The prompt row below stays always visible (the anchor that reveals
          the log); only the home list and the thread fade, via logClass. */}
      <div data-agent-chat-log="" className="opacity-100">
        {view === "home" ? <div ref={homeListRef} data-agent-home-list="" className={`${logClass} flex max-h-64 flex-col gap-1 overflow-y-auto px-1 py-2`}
          onScroll={(event) => updateHomeFade(event.currentTarget)}
          style={fadeStyle(homeFaded)}>
          {sortChatsByLastUsed(chats).map(candidate => {
            const label = dateLabel(candidate);
            return <button key={candidate.id} type="button" data-agent-chat-row={candidate.id}
              className="flex items-baseline gap-3 rounded-md bg-background/80 px-2.5 py-1.5 text-left text-ui backdrop-blur hover:bg-accent"
              onClick={() => selectChat(candidate.id)}>
              <span className="min-w-0 flex-1 truncate">{chatDisplayName(candidate, t("agent.chatTitle"))}</span>
              {label ? <span className="shrink-0 text-xs text-muted-foreground">{label}</span> : null}
            </button>;
          })}
          {!chats.length ? <p className="px-2.5 py-1.5 text-muted-foreground">{t("agent.noChats")}</p> : null}
          {error && !busy ? <p role="alert" className="px-2.5 text-xs text-destructive">{error}</p> : null}
        </div> : <>
          <div data-agent-thread-fade="" className={logClass}>
          <ScrollArea className="min-h-0 max-h-64" data-agent-thread="" viewportRef={threadViewportRef}
            viewportProps={{ onScroll: (event) => updateThreadFade(event.currentTarget) }}
            style={fadeStyle(threadFaded)}>
            <div className="flex flex-col gap-2 px-3 py-3">
              {(chat?.messages ?? []).map(renderChatMessage)}
              {pending ? <div key={pending.id} data-pending={pending.status}
                className={`max-w-[85%] self-end whitespace-pre-wrap rounded-md px-2.5 py-1.5 text-primary-foreground ${pending.status === "failed" ? "bg-destructive opacity-80" : "bg-primary opacity-70"}`}>
                {pending.content}
                {pending.status === "pending" ? <span className="block text-xs opacity-80">{t("agent.sending")}</span> : null}
                {pending.status === "failed" ? <span className="block text-xs">{t("agent.sendFailed")}</span> : null}
              </div> : null}
              {!chat?.messages?.length && !pending ? <p className="text-muted-foreground">{t("agent.emptyThread")}</p> : null}
              {busy ? <div className="flex items-center gap-1.5 text-xs text-muted-foreground" role="status">
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />{t("agent.working")}
              </div> : null}
              {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
            </div>
          </ScrollArea>
          </div>
        </>}
      </div>
      {view === "chat" && questionnaire ? <Questionnaire key={questionnaire.toolCallId}
        questions={questionnaire.questions} busy={busy}
        onSubmit={answers => void submitAnswers(answers)}
        onClose={() => { dismissedQuestionsRef.current = questionnaire.toolCallId; setQuestionnaire(null); }} />
      : null}
      <form className="shrink-0" onSubmit={event => { event.preventDefault(); void submit(); }}>
        <div data-agent-prompt-row="" className="flex items-end gap-1 rounded-[calc(var(--cad-radius-control)+6px)] border border-border bg-background/90 p-[5px] backdrop-blur transition-[border-color,box-shadow,background-color] focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/20">
          {view === "chat" ? <Button type="button" variant="ghost" size="icon-xs" className="size-control shrink-0"
            aria-label={t("agent.backToChats")} onClick={goHome}>
            <ArrowLeft className="size-4" aria-hidden="true" />
          </Button> : null}
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            {chips.length ? <div data-agent-reference-chips="" className="flex min-w-0 flex-wrap items-center gap-1 pl-1">
              {chips.map(chip => <span key={chip.key} data-agent-reference-chip={chip.key}
                className="inline-flex max-w-full items-center gap-0.5 rounded-md border border-border bg-muted px-1.5 py-0.5 text-xs">
                <span className="min-w-0 truncate">{chip.label}</span>
                <button type="button" className="shrink-0 rounded-sm text-muted-foreground hover:text-foreground"
                  aria-label={t("chip.remove", { name: chip.label })}
                  onClick={() => { if (chip.onRemove) chip.onRemove(); else onClearReferences?.(); }}>
                  <X className="size-3" aria-hidden="true" />
                </button>
              </span>)}
            </div> : null}
            {attachments.length ? <div data-agent-attachments="" className="flex min-w-0 flex-wrap items-center gap-1 pl-1">
              {attachments.map(attachment => <span key={attachment.id} data-agent-attachment={attachment.name}
                className="inline-flex max-w-full items-center gap-1 rounded-md border border-border bg-muted px-1 py-0.5 text-xs">
                {attachment.kind === "image" && attachment.previewUrl
                  ? <img src={attachment.previewUrl} alt={attachment.name} className="h-10 w-10 rounded object-cover" />
                  : <><FileText className="size-4 shrink-0" aria-hidden="true" /><span className="min-w-0 truncate">{attachment.name}</span></>}
                <button type="button" disabled={composerBlocked} className="shrink-0 rounded-sm text-muted-foreground hover:text-foreground disabled:cursor-default disabled:opacity-40 disabled:hover:text-muted-foreground"
                  aria-label={t("chip.remove", { name: attachment.name })}
                  onClick={() => removeAttachment(attachment.id)}>
                  <X className="size-3" aria-hidden="true" />
                </button>
              </span>)}
            </div> : null}
            <Textarea ref={composerRef} value={draft} onChange={event => setDraft(event.target.value)} onPaste={handlePaste}
              onKeyDown={event => handleComposerKeyDown(event, () => void submit())} disabled={composerBlocked}
              placeholder={t("agent.ask")}
              aria-label={t("agent.ask")} rows={1}
              className="min-h-[max(2rem,var(--cad-control))] w-full resize-none border-0 px-1.5 py-1.5 text-ui shadow-none focus-visible:ring-0" />
          </div>
          <input ref={fileInputRef} type="file" multiple hidden aria-label={t("agent.attachFiles")}
            accept="image/*,.txt,.md,.json,.csv,.py,.js,.ts,.tsx,.jsx,.yaml,.yml,.log,.html,.css"
            onChange={event => { void addFiles(event.target.files); event.target.value = ""; }} />
          <Button type="button" variant="ghost" size="icon-xs" className="size-control shrink-0"
            aria-label={t("agent.attachFiles")} disabled={composerBlocked}
            onClick={() => fileInputRef.current?.click()}>
            <Plus className="size-4" aria-hidden="true" />
          </Button>
          <Button type="submit" variant="default" size="icon-sm" className="size-control shrink-0"
            aria-label={t("agent.send")} disabled={(!draft.trim() && !attachments.length) || composerBlocked}>
            {busy ? <Loader2 className="size-glyph-sm animate-spin" aria-hidden="true" /> : <ArrowUp className="size-glyph-sm" aria-hidden="true" />}
          </Button>
        </div>
      </form>
    </div>
  </>;
}
