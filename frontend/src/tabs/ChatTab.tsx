import { useEffect, useRef, useState } from "react";
import type { ComponentPropsWithoutRef, DragEvent, FormEvent, KeyboardEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  ApiRequestError,
  errorText,
  getChat,
  getState,
  getTranscribeStatus,
  sendChat,
  startChat,
  streamChat,
  transcribeVideo,
  uploadVideo,
  type ChatMessage,
  type RunState,
  type TranscriptionStatus,
} from "../api";
import AgentAvatar, {
  AgentWave,
  agentDisplayName,
  agentKeyForName,
} from "../components/AgentAvatar";
import BusySteps, {
  formatElapsed,
  useElapsedSeconds,
} from "../components/BusySteps";
import ConfirmDialog from "../components/ConfirmDialog";
import StatusMessage from "../components/StatusMessage";
import { useToast } from "../components/ToastProvider";
import type { StatusAction } from "../components/StatusMessage";
import { ArrowUpIcon, UploadIcon } from "../icons";

const SUPPORTED_EXTENSIONS = [".mp4", ".mov", ".mkv", ".avi", ".webm"];

const SAVE_STEPS = ["Saving video", "Transcribing", "Starting the chat"];
const TRANSCRIBE_STEPS = ["Transcribing", "Starting the chat"];
const START_STEPS = ["Starting the chat"];

const SETTINGS_ERROR_CODES = new Set(["provider_error", "transcription_failed"]);

type DisplayMessage = ChatMessage & { member?: string | null };
type ConfirmKind = "upload" | "retranscribe" | null;
type Busy = "upload" | "transcribe" | "start" | null;
type BusyMode = "save" | "transcribe" | "start" | null;

interface ChatFailure {
  text: string;
  settings: boolean;
}

interface ChatTabProps {
  active?: boolean;
  refreshVersion?: number;
  onStartedChange?: (started: boolean) => void;
  onOpenSettings?: () => void;
  onOpenPreviews?: () => void;
}

function describeFailure(error: unknown): ChatFailure {
  const settings =
    error instanceof ApiRequestError &&
    (SETTINGS_ERROR_CODES.has(error.code) || error.status === 502);
  return { text: errorText(error), settings };
}

function isSupportedFile(file: File): boolean {
  const name = file.name.toLowerCase();
  return SUPPORTED_EXTENSIONS.some((extension) => name.endsWith(extension));
}

/** Format a turn duration as `Worked for 12.4s` / `Worked for 1m 05s`. */
export function formatWorkedDuration(durationMs: number): string {
  const tenths = Math.max(1, Math.round(Math.max(0, durationMs) / 100));
  if (tenths < 600) {
    return `${(tenths / 10).toFixed(1)}s`;
  }
  const totalSeconds = Math.floor(Math.max(0, durationMs) / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}m ${String(seconds).padStart(2, "0")}s`;
}

function MarkdownLink({
  node,
  ...props
}: { node?: unknown } & ComponentPropsWithoutRef<"a">) {
  void node;
  return <a {...props} target="_blank" rel="noreferrer noopener" />;
}

function MarkdownTable({
  node,
  ...props
}: { node?: unknown } & ComponentPropsWithoutRef<"table">) {
  void node;
  return (
    <div className="table-scroll">
      <table {...props} />
    </div>
  );
}

export default function ChatTab({
  active = true,
  refreshVersion = 0,
  onStartedChange,
  onOpenSettings,
  onOpenPreviews,
}: ChatTabProps) {
  const [state, setState] = useState<RunState | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<ChatFailure | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [busyMode, setBusyMode] = useState<BusyMode>(null);
  const [transcribeStatus, setTranscribeStatus] =
    useState<TranscriptionStatus | null>(null);
  const [confirm, setConfirm] = useState<ConfirmKind>(null);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [sending, setSending] = useState(false);
  const [pendingMessage, setPendingMessage] = useState<string | null>(null);
  const [activeAgent, setActiveAgent] = useState<string | null>(null);
  const [sendError, setSendError] = useState<ChatFailure | null>(null);
  const [draft, setDraft] = useState("");

  const { showToast } = useToast();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const thinkingSeconds = useElapsedSeconds(sending);

  const started = state?.chat.started ?? false;
  const hasVideo = state?.video.exists ?? false;
  const hasTranscript = state?.transcript.exists ?? false;
  const hasStored = hasVideo && hasTranscript;
  const panelsFinalized = (state?.panels.finalized ?? 0) > 0;
  const lastAssistantIndex = messages.reduce(
    (last, message, index) =>
      message.role === "assistant" ? index : last,
    -1,
  );
  const workingAgent = activeAgent ?? "Kairo Team";
  const transcribingReattached = Boolean(transcribeStatus?.active);
  const effectiveBusy: Busy =
    busy ?? (transcribingReattached ? "transcribe" : null);
  const effectiveBusyMode: BusyMode =
    busyMode ?? (transcribingReattached ? "transcribe" : null);
  const busyLabel =
    effectiveBusy === "upload"
      ? "Saving…"
      : effectiveBusy === "transcribe"
        ? "Transcribing…"
        : effectiveBusy === "start"
          ? "Starting…"
          : "Working…";

  function progress(): { steps: string[]; active: number } | null {
    if (effectiveBusy === null) {
      return null;
    }
    if (effectiveBusyMode === "save") {
      return {
        steps: SAVE_STEPS,
        active:
          effectiveBusy === "upload"
            ? 0
            : effectiveBusy === "transcribe"
              ? 1
              : 2,
      };
    }
    if (effectiveBusyMode === "transcribe") {
      return {
        steps: TRANSCRIBE_STEPS,
        active: effectiveBusy === "start" ? 1 : 0,
      };
    }
    return { steps: START_STEPS, active: 0 };
  }

  function applyState(next: RunState) {
    setState(next);
    onStartedChange?.(next.chat.started);
  }

  async function load() {
    setLoading(true);
    setLoadError(null);
    try {
      const [run, status] = await Promise.all([
        getState(),
        getTranscribeStatus().catch(() => null),
      ]);
      applyState(run);
      setTranscribeStatus(status?.active ? status : null);
      if (run.chat.started) {
        const history = await getChat();
        setMessages(history.messages);
      } else {
        setMessages([]);
      }
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    // Reload when the shell clears the chat.
  }, [refreshVersion]);

  useEffect(() => {
    if (!transcribingReattached) {
      return;
    }
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const job = await getTranscribeStatus();
        if (cancelled) {
          return;
        }
        if (!job.active) {
          try {
            const run = await getState();
            if (cancelled) {
              return;
            }
            applyState(run);
            if (run.chat.started) {
              try {
                const history = await getChat();
                if (!cancelled) {
                  setMessages(history.messages);
                }
              } catch {
                // Keep the current conversation if history cannot be loaded.
              }
            } else if (run.transcript.exists) {
              showToast(
                `Transcript ready (${run.transcript.segments} segments).`,
              );
            }
            setTranscribeStatus(null);
            setBusy(null);
            setBusyMode(null);
          } catch (error) {
            if (!cancelled) {
              setTranscribeStatus(null);
              setBusy(null);
              setBusyMode(null);
              setActionError(describeFailure(error));
            }
          }
          return;
        }
        setTranscribeStatus(job);
      } catch {
        // Keep polling through transient failures while transcription runs.
      }
      if (!cancelled) {
        timer = window.setTimeout(poll, 600);
      }
    };
    timer = window.setTimeout(poll, 600);
    return () => {
      cancelled = true;
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, [transcribingReattached]);

  async function attachRunningTranscription(error: unknown): Promise<boolean> {
    if (!(error instanceof ApiRequestError && error.code === "busy")) {
      return false;
    }
    try {
      const job = await getTranscribeStatus();
      if (job.active) {
        setTranscribeStatus(job);
        setActionError(null);
        return true;
      }
    } catch {
      // Fall through to the original busy error.
    }
    return false;
  }

  useEffect(() => {
    if (!active) {
      return;
    }
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [active, messages, pendingMessage, sending]);

  async function refreshState() {
    try {
      applyState(await getState());
    } catch {
      // Keep the last known state; the next action refreshes it.
    }
  }

  async function reloadConversation() {
    await refreshState();
    try {
      const history = await getChat();
      setMessages(history.messages);
    } catch {
      // Keep the local messages if history cannot be reloaded.
    }
  }

  async function markChatStarted() {
    setBusy("start");
    const startedState = await startChat();
    applyState(startedState.state);
    const history = await getChat();
    setMessages(history.messages);
  }

  async function saveAndTranscribe(file: File) {
    setActionError(null);
    setBusyMode("save");
    try {
      setBusy("upload");
      const uploaded = await uploadVideo(file, hasVideo);
      applyState(uploaded.state);

      setBusy("transcribe");
      const transcription = await transcribeVideo(false);
      applyState(transcription.state);

      await markChatStarted();
      setConfirm(null);
      setPendingFile(null);
      showToast(`Video saved. Transcript ready (${transcription.state.transcript.segments} segments). Chat started.`);
    } catch (error) {
      setConfirm(null);
      setPendingFile(null);
      if (await attachRunningTranscription(error)) {
        return;
      }
      setActionError(describeFailure(error));
      await refreshState();
    } finally {
      setBusy(null);
      setBusyMode(null);
    }
  }

  async function transcribeStored() {
    setActionError(null);
    setBusyMode("transcribe");
    try {
      setBusy("transcribe");
      const transcription = await transcribeVideo(false);
      applyState(transcription.state);
      await markChatStarted();
      showToast(`Transcript ready (${transcription.state.transcript.segments} segments). Chat started.`);
    } catch (error) {
      if (await attachRunningTranscription(error)) {
        return;
      }
      setActionError(describeFailure(error));
      await refreshState();
    } finally {
      setBusy(null);
      setBusyMode(null);
    }
  }

  async function retranscribe() {
    setActionError(null);
    setBusyMode("transcribe");
    try {
      setBusy("transcribe");
      const transcription = await transcribeVideo(true);
      applyState(transcription.state);
      await markChatStarted();
      setConfirm(null);
      showToast(`Transcript replaced (${transcription.state.transcript.segments} segments). Chat started.`);
    } catch (error) {
      setConfirm(null);
      if (await attachRunningTranscription(error)) {
        return;
      }
      setActionError(describeFailure(error));
      await refreshState();
    } finally {
      setBusy(null);
      setBusyMode(null);
    }
  }

  async function useStored() {
    setActionError(null);
    setBusyMode("start");
    try {
      await markChatStarted();
    } catch (error) {
      setActionError(describeFailure(error));
      await refreshState();
    } finally {
      setBusy(null);
      setBusyMode(null);
    }
  }

  function appendTurn(
    text: string,
    result: { reply: string; member: string | null; duration_ms?: number | null },
  ) {
    const reply = result.reply.trim()
      ? result.reply
      : "The agent returned an empty reply.";
    setMessages((current) => [
      ...current,
      { role: "user", content: text, created_at: null },
      {
        role: "assistant",
        content: reply,
        created_at: null,
        member: result.member,
        duration_ms: result.duration_ms ?? null,
      },
    ]);
    setPendingMessage(null);
    setActiveAgent(null);
  }

  async function send() {
    const text = draft.trim();
    if (!text || sending || !started) {
      return;
    }
    setSending(true);
    setSendError(null);
    setActionError(null);
    setPendingMessage(text);
    setDraft("");
    setActiveAgent(null);
    let receivedStreamEvent = false;
    try {
      let response: {
        reply: string;
        member: string | null;
        duration_ms?: number | null;
      };
      try {
        response = await streamChat(text, (event) => {
          receivedStreamEvent = true;
          if (event.type === "agent_start") {
            setActiveAgent(event.member);
          } else if (event.type === "agent_end") {
            setActiveAgent(null);
          }
        });
      } catch (streamError) {
        if (receivedStreamEvent) {
          setPendingMessage(null);
          setActiveAgent(null);
          setDraft(text);
          setSendError(describeFailure(streamError));
          await reloadConversation();
          return;
        }
        response = await sendChat(text);
      }
      appendTurn(text, response);
      await refreshState();
    } catch (error) {
      setPendingMessage(null);
      setActiveAgent(null);
      setDraft(text);
      setSendError(describeFailure(error));
    } finally {
      setSending(false);
      setActiveAgent(null);
    }
  }

  function handleComposerKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void send();
    }
  }

  function selectFile(file: File | null | undefined) {
    if (!file) {
      return;
    }
    if (!isSupportedFile(file)) {
      setActionError({
        text: "Use an MP4, MOV, MKV, AVI, or WebM video.",
        settings: false,
      });
      return;
    }
    setActionError(null);
    setPendingFile(file);
    setConfirm("upload");
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    selectFile(event.dataTransfer.files[0]);
  }

  function closeConfirm() {
    if (effectiveBusy !== null) {
      return;
    }
    setConfirm(null);
    setPendingFile(null);
  }

  function settingsAction(failure: ChatFailure): StatusAction[] | undefined {
    if (!failure.settings || !onOpenSettings) {
      return undefined;
    }
    return [{ label: "Open Settings", onClick: onOpenSettings }];
  }

  const progressInfo = progress();

  if (loading) {
    return (
      <section className="tab-panel chat-start" hidden={!active}>
        <p role="status">Loading the run…</p>
      </section>
    );
  }

  if (loadError) {
    return (
      <section className="tab-panel chat-start" hidden={!active}>
        <StatusMessage
          tone="error"
          action={{ label: "Try again", onClick: () => void load() }}
        >
          {loadError}
        </StatusMessage>
      </section>
    );
  }

  if (!started) {
    return (
      <section
        className="tab-panel chat-start"
        aria-label="Start a chat"
        aria-busy={effectiveBusy !== null}
        hidden={!active}
      >
        <div
          className={`dropzone dropzone--hero${dragActive ? " dropzone--active" : ""}`}
          onDragOver={(event) => {
            event.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
        >
          <input
            ref={fileInputRef}
            id="video-file"
            className="visually-hidden"
            type="file"
            accept=".mp4,.mov,.mkv,.avi,.webm"
            onChange={(event) => {
              selectFile(event.target.files?.[0]);
              event.target.value = "";
            }}
            disabled={effectiveBusy !== null}
          />
          <label htmlFor="video-file" className="dropzone-hero-label">
            <UploadIcon />
            <strong>Choose a file or drag it here</strong>
          </label>
        </div>
        <p className="field-hint">
          MP4, MOV, MKV, AVI, or WebM. Longer videos are rejected based on the
          limit in Settings.
        </p>

        {transcribeStatus?.active && (
          <StatusMessage tone="info">
            A transcription is already running.
          </StatusMessage>
        )}

        {actionError && (
          <StatusMessage tone="error" actions={settingsAction(actionError)}>
            {actionError.text}
          </StatusMessage>
        )}

        <div className="start-actions">
          <button
            type="button"
            className="start-primary"
            onClick={() => void useStored()}
            disabled={!hasStored || effectiveBusy !== null}
          >
            {effectiveBusy === "start" ? "Starting…" : "Use Video and Transcript Stored"}
          </button>
          {!hasStored && (
            <p className="field-hint">
              Upload a video to reuse it in a new chat later.
            </p>
          )}
          {hasVideo && !hasTranscript && (
            <button
              type="button"
              className="secondary"
              onClick={() => void transcribeStored()}
              disabled={effectiveBusy !== null}
            >
              {effectiveBusy === "transcribe" ? "Transcribing…" : "Transcribe video"}
            </button>
          )}
          {hasStored && (
            <button
              type="button"
              className="secondary"
              onClick={() => setConfirm("retranscribe")}
              disabled={effectiveBusy !== null}
            >
              Transcribe stored video again
            </button>
          )}
          {progressInfo && !confirm && (
            <BusySteps
              {...progressInfo}
              startedAt={transcribeStatus?.started_at_ms ?? null}
            />
          )}
        </div>

        {confirm === "upload" && (
          <ConfirmDialog
            title="Save this video and start transcription?"
            confirmLabel="Save and transcribe"
            busy={effectiveBusy !== null}
            busyLabel={busyLabel}
            onCancel={closeConfirm}
            onConfirm={() => {
              if (pendingFile) {
                void saveAndTranscribe(pendingFile);
              }
            }}
          >
            <p>
              The video will be saved and transcribed with the current Settings,
              then a new chat will start.
            </p>
            {hasVideo && (
              <p>
                This replaces the current video and transcript and deletes the
                existing chat and derived artifacts.
              </p>
            )}
            {progressInfo && (
              <BusySteps
                {...progressInfo}
                startedAt={transcribeStatus?.started_at_ms ?? null}
              />
            )}
          </ConfirmDialog>
        )}

        {confirm === "retranscribe" && (
          <ConfirmDialog
            title="Transcribe the stored video again?"
            confirmLabel="Transcribe again"
            busy={effectiveBusy !== null}
            busyLabel={busyLabel}
            danger
            onCancel={closeConfirm}
            onConfirm={() => void retranscribe()}
          >
            <p>
              The current transcript will be replaced using the current
              Settings. The chat, transcript review, cuts, panels, and render
              outputs will be cleared.
            </p>
            {progressInfo && (
              <BusySteps
                {...progressInfo}
                startedAt={transcribeStatus?.started_at_ms ?? null}
              />
            )}
          </ConfirmDialog>
        )}
      </section>
    );
  }

  return (
    <section
      className="tab-panel chat-active"
      aria-label="Conversation"
      hidden={!active}
    >
      <div
        className="chat-messages"
        role="log"
        aria-label="Conversation messages"
        aria-busy={sending}
      >
        {messages.length === 0 && !pendingMessage && !sending ? (
          <p className="chat-empty">
            Ask the team to review the transcript or propose cuts.
          </p>
        ) : (
          <ol className="messages">
            {messages.map((message, index) =>
              message.role === "user" ? (
                <li
                  key={`user-${index}`}
                  className="message message--user"
                >
                  <p className="message-plain">{message.content}</p>
                </li>
              ) : (
                <li
                  key={`assistant-${index}`}
                  className="message message--assistant"
                  data-agent={agentKeyForName(message.member)}
                >
                  <AgentAvatar member={message.member} />
                  <div className="message-body">
                    <div className="message-header">
                      <span className="message-author">
                        {agentDisplayName(message.member)}
                      </span>
                    </div>
                    <div className="message-markdown">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{ a: MarkdownLink, table: MarkdownTable }}
                      >
                        {message.content}
                      </ReactMarkdown>
                    </div>
                    {index === lastAssistantIndex &&
                      panelsFinalized &&
                      !sending &&
                      onOpenPreviews && (
                        <div className="message-action">
                          <button
                            type="button"
                            className="message-cta"
                            onClick={onOpenPreviews}
                          >
                            Open Previews
                          </button>
                        </div>
                      )}
                    {typeof message.duration_ms === "number" && (
                      <p className="message-worked">
                        Worked for {formatWorkedDuration(message.duration_ms)}
                      </p>
                    )}
                  </div>
                </li>
              ),
            )}
            {pendingMessage && (
              <li className="message message--user message--pending">
                <p className="message-plain">{pendingMessage}</p>
              </li>
            )}
            {sending && (
              <li
                className="message message--assistant is-working"
                data-agent={agentKeyForName(workingAgent)}
              >
                <AgentAvatar member={workingAgent} working />
                <div className="message-body">
                  <div className="message-header">
                    <span className="message-author">
                      {agentDisplayName(workingAgent)}
                    </span>
                    <AgentWave member={workingAgent} />
                  </div>
                  <p className="message-plain muted">
                    Thinking…{" "}
                    <span className="thinking-elapsed" aria-hidden="true">
                      {formatElapsed(thinkingSeconds)}
                    </span>
                  </p>
                </div>
              </li>
            )}
          </ol>
        )}
        <div ref={endRef} />
      </div>

      <form
        className="composer"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void send();
        }}
      >
        <label className="visually-hidden" htmlFor="chat-input">
          Message
        </label>
        <textarea
          id="chat-input"
          rows={1}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleComposerKey}
          placeholder="Ask about the transcript, cuts, or panels…"
          disabled={sending}
        />
        <button
          type="submit"
          className="composer-send"
          aria-label="Send message"
          disabled={sending || !draft.trim()}
        >
          <ArrowUpIcon />
        </button>
      </form>
      {sendError && (
        <StatusMessage
          tone="error"
          actions={[
            ...(settingsAction(sendError) ?? []),
            { label: "Try again", onClick: () => void send() },
          ]}
        >
          {sendError.text}
        </StatusMessage>
      )}
    </section>
  );
}
