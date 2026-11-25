import { useEffect, useRef, useState } from "react";
import type { ComponentPropsWithoutRef, DragEvent, FormEvent, KeyboardEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import {
  errorText,
  getChat,
  getState,
  sendChat,
  startChat,
  transcribeVideo,
  uploadVideo,
  type ChatMessage,
  type RunState,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import { ArrowUpIcon, SparkleIcon, UploadIcon } from "../icons";

const SUPPORTED_EXTENSIONS = [".mp4", ".mov", ".mkv", ".avi", ".webm"];

type DisplayMessage = ChatMessage & { member?: string | null };
type ConfirmKind = "upload" | "retranscribe" | null;
type Busy = "upload" | "transcribe" | "start" | null;

interface ChatTabProps {
  refreshVersion?: number;
  onStartedChange?: (started: boolean) => void;
}

function isSupportedFile(file: File): boolean {
  const name = file.name.toLowerCase();
  return SUPPORTED_EXTENSIONS.some((extension) => name.endsWith(extension));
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
  refreshVersion = 0,
  onStartedChange,
}: ChatTabProps) {
  const [state, setState] = useState<RunState | null>(null);
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [confirm, setConfirm] = useState<ConfirmKind>(null);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [sending, setSending] = useState(false);
  const [pendingMessage, setPendingMessage] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  const fileInputRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const started = state?.chat.started ?? false;
  const hasVideo = state?.video.exists ?? false;
  const hasTranscript = state?.transcript.exists ?? false;
  const hasStored = hasVideo && hasTranscript;
  const busyLabel =
    busy === "upload"
      ? "Saving…"
      : busy === "transcribe"
        ? "Transcribing…"
        : busy === "start"
          ? "Starting…"
          : "Working…";

  function applyState(next: RunState) {
    setState(next);
    onStartedChange?.(next.chat.started);
  }

  async function load() {
    setLoading(true);
    setLoadError(null);
    try {
      const run = await getState();
      applyState(run);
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
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [messages, pendingMessage, sending]);

  async function refreshState() {
    try {
      applyState(await getState());
    } catch {
      // Keep the last known state; the next action refreshes it.
    }
  }

  async function markChatStarted() {
    setBusy("start");
    const started = await startChat();
    applyState(started.state);
    const history = await getChat();
    setMessages(history.messages);
  }

  async function saveAndTranscribe(file: File) {
    setActionError(null);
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
    } catch (error) {
      setConfirm(null);
      setPendingFile(null);
      setActionError(errorText(error));
      await refreshState();
    } finally {
      setBusy(null);
    }
  }

  async function transcribeStored() {
    setActionError(null);
    try {
      setBusy("transcribe");
      const transcription = await transcribeVideo(false);
      applyState(transcription.state);
      await markChatStarted();
    } catch (error) {
      setActionError(errorText(error));
      await refreshState();
    } finally {
      setBusy(null);
    }
  }

  async function retranscribe() {
    setActionError(null);
    try {
      setBusy("transcribe");
      const transcription = await transcribeVideo(true);
      applyState(transcription.state);
      await markChatStarted();
      setConfirm(null);
    } catch (error) {
      setConfirm(null);
      setActionError(errorText(error));
      await refreshState();
    } finally {
      setBusy(null);
    }
  }

  async function useStored() {
    setActionError(null);
    try {
      await markChatStarted();
    } catch (error) {
      setActionError(errorText(error));
      await refreshState();
    } finally {
      setBusy(null);
    }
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
    try {
      const response = await sendChat(text);
      const reply = response.reply.trim()
        ? response.reply
        : "The agent returned an empty reply.";
      setMessages((current) => [
        ...current,
        { role: "user", content: text, created_at: null },
        {
          role: "assistant",
          content: reply,
          created_at: null,
          member: response.member,
        },
      ]);
      setPendingMessage(null);
      await refreshState();
    } catch (error) {
      setPendingMessage(null);
      setDraft(text);
      setSendError(errorText(error));
    } finally {
      setSending(false);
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
      setActionError("Use an MP4, MOV, MKV, AVI, or WebM video.");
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
    if (busy !== null) {
      return;
    }
    setConfirm(null);
    setPendingFile(null);
  }

  if (loading) {
    return (
      <section className="tab-panel chat-start">
        <p role="status">Loading the run…</p>
      </section>
    );
  }

  if (loadError) {
    return (
      <section className="tab-panel chat-start">
        <p className="banner banner--error" role="alert">
          {loadError}
        </p>
        <button type="button" onClick={() => void load()}>
          Try again
        </button>
      </section>
    );
  }

  if (!started) {
    return (
      <section className="tab-panel chat-start" aria-label="Start a chat">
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
            disabled={busy !== null}
          />
          <label htmlFor="video-file" className="dropzone-hero-label">
            <UploadIcon />
            <strong>Choose a file or drag it here</strong>
          </label>
        </div>

        {actionError && (
          <p className="banner banner--error" role="alert">
            {actionError}
          </p>
        )}

        <div className="start-actions">
          <button
            type="button"
            className="start-primary"
            onClick={() => void useStored()}
            disabled={!hasStored || busy !== null}
          >
            {busy === "start" ? "Starting…" : "Use Video and Transcript Stored"}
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
              disabled={busy !== null}
            >
              {busy === "transcribe" ? "Transcribing…" : "Transcribe video"}
            </button>
          )}
          {hasStored && (
            <button
              type="button"
              className="secondary"
              onClick={() => setConfirm("retranscribe")}
              disabled={busy !== null}
            >
              Transcribe stored video again
            </button>
          )}
          {busy !== null && !confirm && (
            <p className="field-hint" role="status">
              {busyLabel}
            </p>
          )}
        </div>

        {confirm === "upload" && (
          <ConfirmDialog
            title="Save this video and start transcription?"
            confirmLabel="Save and transcribe"
            busy={busy !== null}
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
          </ConfirmDialog>
        )}

        {confirm === "retranscribe" && (
          <ConfirmDialog
            title="Transcribe the stored video again?"
            confirmLabel="Transcribe again"
            busy={busy !== null}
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
          </ConfirmDialog>
        )}
      </section>
    );
  }

  return (
    <section className="tab-panel chat-active" aria-label="Conversation">
      <div className="chat-messages">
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
                >
                  <span className="message-avatar" aria-hidden="true">
                    <SparkleIcon />
                  </span>
                  <div className="message-body">
                    <span className="message-author">
                      {message.member ?? "Kairo Team"}
                    </span>
                    <div className="message-markdown">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{ a: MarkdownLink, table: MarkdownTable }}
                      >
                        {message.content}
                      </ReactMarkdown>
                    </div>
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
              <li className="message message--assistant">
                <span className="message-avatar" aria-hidden="true">
                  <SparkleIcon />
                </span>
                <div className="message-body">
                  <span className="message-author">Kairo Team</span>
                  <p className="message-plain muted">Thinking…</p>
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
        <p className="banner banner--error" role="alert">
          {sendError}
        </p>
      )}
    </section>
  );
}
