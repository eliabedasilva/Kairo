import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  ApiRequestError,
  type ConnectionDraft,
  type ConnectionTestResponse,
  type KeyState,
  type SettingsUpdate,
  type SettingsValues,
  getSettings,
  saveSettings,
  testSettings,
} from "../api";
import StatusMessage from "../components/StatusMessage";
import { useToast } from "../components/ToastProvider";

const SECRET_FIELDS = [
  "openrouter_api_key",
  "groq_api_key",
  "google_api_key",
] as const;
type SecretField = (typeof SECRET_FIELDS)[number];
type DraftKeys = Record<SecretField, string>;
type FieldErrors = Record<string, string>;

const EMPTY_KEYS: DraftKeys = {
  openrouter_api_key: "",
  groq_api_key: "",
  google_api_key: "",
};

const SECRET_LABELS: Record<SecretField, string> = {
  openrouter_api_key: "OpenRouter API key",
  groq_api_key: "Groq API key",
  google_api_key: "Google AI Studio API key",
};

const SECRET_USAGE: Record<SecretField, string> = {
  openrouter_api_key: "Used by the OpenRouter LLM provider.",
  groq_api_key: "Used by Groq transcription and the Groq LLM provider.",
  google_api_key: "Used by the Google AI Studio (Gemini) LLM provider.",
};

const LLM_KEY_USAGE: Record<string, string> = {
  openrouter: "OpenRouter needs the OpenRouter API key.",
  groq: "Groq needs the Groq API key.",
  google: "Google AI Studio needs the Google AI Studio API key.",
  ollama: "Ollama uses the host below, not an API key.",
};

function errorText(error: unknown): string {
  if (error instanceof ApiRequestError) {
    return error.message;
  }
  return "Something went wrong. Try again.";
}

export function validateSettings(values: SettingsValues): FieldErrors {
  const errors: FieldErrors = {};
  const required: Array<[keyof SettingsValues, string]> = [
    ["whisper_model", "Enter a Whisper model."],
    ["groq_whisper_model", "Enter a Groq Whisper model."],
    ["language", "Enter a language code."],
    ["ollama_model", "Enter an Ollama model."],
    ["openrouter_model", "Enter an OpenRouter model."],
    ["groq_model", "Enter a Groq model."],
    ["google_model", "Enter a Google AI Studio model."],
  ];
  for (const [field, message] of required) {
    if (!String(values[field] ?? "").trim()) {
      errors[field] = message;
    }
  }

  const count = values.render_candidate_count;
  if (!Number.isInteger(count) || count < 1 || count > 10) {
    errors.render_candidate_count = "Use a whole number from 1 to 10.";
  }
  const size = values.render_preview_size;
  if (!Number.isInteger(size) || size < 64 || size > 1080) {
    errors.render_preview_size = "Use a whole number from 64 to 1080.";
  }
  const seconds = values.max_video_seconds;
  if (!Number.isInteger(seconds) || seconds < 1 || seconds > 600) {
    errors.max_video_seconds = "Use a whole number from 1 to 600.";
  }
  const autonomousLimit = values.autonomous_tool_call_limit;
  if (
    !Number.isInteger(autonomousLimit) ||
    autonomousLimit < 1 ||
    autonomousLimit > 10
  ) {
    errors.autonomous_tool_call_limit = "Use a whole number from 1 to 10.";
  }
  return errors;
}

function describeKey(state: KeyState | undefined): string {
  if (!state?.configured) {
    return "Not set.";
  }
  return state.source === "env"
    ? "Configured from .env. Edit the file to change it."
    : "Configured in data/settings.json.";
}

interface TextFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  error?: string;
  type?: string;
}

function TextField({
  id,
  label,
  value,
  onChange,
  hint,
  error,
  type = "text",
}: TextFieldProps) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
      />
      {error ? (
        <p className="field-error" id={`${id}-error`} role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="field-hint">{hint}</p>
      )}
    </div>
  );
}

interface NumberFieldProps {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
  hint?: string;
  error?: string;
}

function NumberField({
  id,
  label,
  value,
  min,
  max,
  onChange,
  hint,
  error,
}: NumberFieldProps) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="number"
        min={min}
        max={max}
        value={Number.isFinite(value) ? value : ""}
        onChange={(event) =>
          onChange(
            event.target.value === "" ? Number.NaN : Number(event.target.value),
          )
        }
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
      />
      {error ? (
        <p className="field-error" id={`${id}-error`} role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="field-hint">{hint}</p>
      )}
    </div>
  );
}

interface SettingsTabProps {
  onDirtyChange?: (dirty: boolean) => void;
}

export default function SettingsTab({ onDirtyChange }: SettingsTabProps) {
  const [form, setForm] = useState<SettingsValues | null>(null);
  const [keys, setKeys] = useState<Record<string, KeyState>>({});
  const [draftKeys, setDraftKeys] = useState<DraftKeys>(EMPTY_KEYS);
  const [clearKeys, setClearKeys] = useState<SecretField[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [status, setStatus] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [results, setResults] = useState<ConnectionTestResponse | null>(null);
  const [dirty, setDirty] = useState(false);

  const { showToast } = useToast();

  async function load() {
    setLoadError(null);
    try {
      const data = await getSettings();
      setForm(data.settings);
      setKeys(data.keys);
      setDirty(false);
    } catch (error) {
      setLoadError(errorText(error));
    }
  }

  useEffect(() => {
    void load();
    // Load once when the tab mounts.
  }, []);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  useEffect(() => {
    if (!dirty) {
      return;
    }
    function handleBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirty]);

  const errors = form ? validateSettings(form) : {};
  const valid = Object.keys(errors).length === 0;

  function update<K extends keyof SettingsValues>(
    field: K,
    value: SettingsValues[K],
  ) {
    setForm((current) => (current ? { ...current, [field]: value } : current));
    setDirty(true);
    setStatus(null);
    setResults(null);
  }

  function draftPayload(): ConnectionDraft {
    const draft: ConnectionDraft = { ...(form as SettingsValues) };
    for (const field of SECRET_FIELDS) {
      if (draftKeys[field].trim()) {
        draft[field] = draftKeys[field].trim();
      }
    }
    return draft;
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    if (!form || !valid || saving) {
      return;
    }
    setSaving(true);
    setStatus(null);
    const payload: SettingsUpdate = { ...form, clear_keys: clearKeys };
    for (const field of SECRET_FIELDS) {
      if (draftKeys[field].trim()) {
        payload[field] = draftKeys[field].trim();
      }
    }

    try {
      const data = await saveSettings(payload);
      setForm(data.settings);
      setKeys(data.keys);
      setDraftKeys(EMPTY_KEYS);
      setClearKeys([]);
      setDirty(false);
      setResults(null);
      showToast("Settings saved.");
    } catch (error) {
      setStatus({ kind: "error", text: errorText(error) });
    } finally {
      setSaving(false);
    }
  }

  async function handleTest() {
    if (!form || !valid || testing) {
      return;
    }
    setTesting(true);
    setStatus(null);
    setResults(null);
    try {
      setResults(await testSettings(draftPayload()));
    } catch (error) {
      setStatus({ kind: "error", text: errorText(error) });
    } finally {
      setTesting(false);
    }
  }

  function clearKey(field: SecretField) {
    setClearKeys((current) => [...current, field]);
    setDraftKeys((current) => ({ ...current, [field]: "" }));
    setDirty(true);
    setStatus(null);
    setResults(null);
  }

  function keepKey(field: SecretField) {
    setClearKeys((current) => current.filter((item) => item !== field));
    setDirty(true);
    setResults(null);
  }

  if (loadError) {
    return (
      <section className="tab-panel" aria-labelledby="settings-title">
        <h2 id="settings-title">Settings</h2>
        <StatusMessage
          tone="error"
          action={{ label: "Try again", onClick: () => void load() }}
        >
          {loadError}
        </StatusMessage>
      </section>
    );
  }

  if (!form) {
    return (
      <section className="tab-panel" aria-labelledby="settings-title">
        <h2 id="settings-title">Settings</h2>
        <p role="status">Loading settings…</p>
      </section>
    );
  }

  return (
    <section className="tab-panel" aria-labelledby="settings-title">
      <div className="tab-heading">
        <div className="tab-title-row">
          <h2 id="settings-title">Settings</h2>
          {dirty && (
            <span className="unsaved-badge" role="status">
              Unsaved changes
            </span>
          )}
        </div>
        <p className="muted">
          Providers, models, render options, and agent limits for this local run.
        </p>
      </div>

      <form className="settings-form" onSubmit={handleSave} noValidate>
        <fieldset>
          <legend>LLM</legend>
          <div className="field">
            <label htmlFor="llm_provider">Provider</label>
            <select
              id="llm_provider"
              value={form.llm_provider}
              onChange={(event) =>
                update("llm_provider", event.target.value as SettingsValues["llm_provider"])
              }
            >
              <option value="openrouter">OpenRouter</option>
              <option value="groq">Groq</option>
              <option value="google">Google AI Studio</option>
              <option value="ollama">Ollama</option>
            </select>
            <p className="field-hint">{LLM_KEY_USAGE[form.llm_provider]}</p>
          </div>
          <TextField
            id="openrouter_model"
            label="OpenRouter model"
            value={form.openrouter_model}
            error={errors.openrouter_model}
            onChange={(value) => update("openrouter_model", value)}
          />
          <TextField
            id="groq_model"
            label="Groq model"
            value={form.groq_model}
            error={errors.groq_model}
            onChange={(value) => update("groq_model", value)}
          />
          <TextField
            id="google_model"
            label="Google AI Studio model"
            value={form.google_model}
            error={errors.google_model}
            onChange={(value) => update("google_model", value)}
          />
          <TextField
            id="ollama_model"
            label="Ollama model"
            value={form.ollama_model}
            error={errors.ollama_model}
            onChange={(value) => update("ollama_model", value)}
          />
          <TextField
            id="ollama_host"
            label="Ollama host"
            value={form.ollama_host ?? ""}
            hint="Optional. Leave empty to use the Ollama default."
            onChange={(value) => update("ollama_host", value || null)}
          />
          {SECRET_FIELDS.map((field) => {
            const state = keys[field];
            const clearing = clearKeys.includes(field);
            const replacing = draftKeys[field].trim().length > 0;
            return (
              <div className="field" key={field}>
                <label htmlFor={field}>{SECRET_LABELS[field]}</label>
                <input
                  id={field}
                  type="password"
                  autoComplete="off"
                  value={draftKeys[field]}
                  placeholder={state?.configured ? "Stored key" : "Not set"}
                  onChange={(event) => {
                    setDraftKeys((current) => ({
                      ...current,
                      [field]: event.target.value,
                    }));
                    setDirty(true);
                    setStatus(null);
                    setResults(null);
                  }}
                />
                <p className="field-hint">{SECRET_USAGE[field]}</p>
                <div className="key-status">
                  <p className="field-hint">
                    {clearing
                      ? "The saved key will be removed when you save."
                      : replacing
                        ? "A new key will be saved."
                        : describeKey(state)}
                  </p>
                  {state?.source === "settings" && !clearing && (
                    <button
                      type="button"
                      className="key-action"
                      onClick={() => clearKey(field)}
                    >
                      Clear saved key
                    </button>
                  )}
                  {clearing && (
                    <button
                      type="button"
                      className="key-action"
                      onClick={() => keepKey(field)}
                    >
                      Keep saved key
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </fieldset>

        <fieldset>
          <legend>Transcription</legend>
          <div className="field">
            <label htmlFor="transcribe_provider">Provider</label>
            <select
              id="transcribe_provider"
              value={form.transcribe_provider}
              onChange={(event) =>
                update(
                  "transcribe_provider",
                  event.target.value as SettingsValues["transcribe_provider"],
                )
              }
            >
              <option value="local">Local Whisper</option>
              <option value="groq">Groq</option>
            </select>
            <p className="field-hint">
              Local runs Whisper on this machine (ffmpeg required); Groq
              uploads the audio to the Groq API.
            </p>
          </div>
          <TextField
            id="whisper_model"
            label="Local Whisper model"
            value={form.whisper_model}
            error={errors.whisper_model}
            onChange={(value) => update("whisper_model", value)}
          />
          <TextField
            id="groq_whisper_model"
            label="Groq Whisper model"
            value={form.groq_whisper_model}
            error={errors.groq_whisper_model}
            onChange={(value) => update("groq_whisper_model", value)}
          />
          <TextField
            id="language"
            label="Language"
            value={form.language}
            hint="Whisper language code, such as en or pt."
            error={errors.language}
            onChange={(value) => update("language", value)}
          />
        </fieldset>

        <fieldset>
          <legend>Agents</legend>
          <NumberField
            id="autonomous_tool_call_limit"
            label="Autonomous tool call limit"
            value={form.autonomous_tool_call_limit}
            min={1}
            max={10}
            hint="Maximum coordinator delegations per autonomous turn. Review → cuts → panels uses 3; 4 leaves one spare."
            error={errors.autonomous_tool_call_limit}
            onChange={(value) => update("autonomous_tool_call_limit", value)}
          />
        </fieldset>

        <fieldset>
          <legend>Render</legend>
          <NumberField
            id="render_candidate_count"
            label="Candidate frames per panel"
            value={form.render_candidate_count}
            min={1}
            max={10}
            error={errors.render_candidate_count}
            onChange={(value) => update("render_candidate_count", value)}
          />
          <NumberField
            id="render_preview_size"
            label="Preview size (px)"
            value={form.render_preview_size}
            min={64}
            max={1080}
            error={errors.render_preview_size}
            onChange={(value) => update("render_preview_size", value)}
          />
          <NumberField
            id="max_video_seconds"
            label="Maximum video length (s)"
            value={form.max_video_seconds}
            min={1}
            max={600}
            error={errors.max_video_seconds}
            onChange={(value) => update("max_video_seconds", value)}
          />
        </fieldset>

        {status && (
          <p
            className={`banner banner--${status.kind}`}
            role={status.kind === "error" ? "alert" : "status"}
          >
            {status.text}
          </p>
        )}

        {results && (
          <ul className="check-results" aria-label="Connection results">
            <li className={results.llm.ok ? "check-ok" : "check-failed"}>
              LLM: {results.llm.message}
            </li>
            <li
              className={
                results.transcription.ok ? "check-ok" : "check-failed"
              }
            >
              Transcription: {results.transcription.message}
            </li>
          </ul>
        )}

        <div className="form-actions">
          <button type="submit" disabled={!valid || !dirty || saving}>
            {saving ? "Saving…" : "Save settings"}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => void handleTest()}
            disabled={!valid || testing}
          >
            {testing ? "Testing…" : "Test connection"}
          </button>
        </div>
      </form>
    </section>
  );
}
