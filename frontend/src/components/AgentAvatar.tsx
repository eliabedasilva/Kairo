export type AgentKey = "team" | "transcript" | "find" | "panels";

export function agentKeyForName(member?: string | null): AgentKey {
  const normalized = String(member ?? "").trim().toLowerCase();
  if (normalized.includes("transcript")) {
    return "transcript";
  }
  if (normalized.includes("find")) {
    return "find";
  }
  if (normalized.includes("panels")) {
    return "panels";
  }
  return "team";
}

export function agentDisplayName(member?: string | null): string {
  const cleaned = String(member ?? "").trim();
  return cleaned || "Kairo Team";
}

interface AgentAvatarProps {
  member?: string | null;
  working?: boolean;
}

export default function AgentAvatar({
  member,
  working = false,
}: AgentAvatarProps) {
  const agent = agentKeyForName(member);
  return (
    <span
      className={`message-avatar agent-avatar agent-avatar--${agent}${working ? " is-working" : ""}`}
      data-agent={agent}
      aria-hidden="true"
    >
      <svg
        className="agent-avatar-mark"
        viewBox="0 0 48 48"
        fill="none"
        focusable="false"
      >
        <circle cx="10" cy="22" r="3" fill="currentColor" />
        <path
          fill="currentColor"
          fillRule="evenodd"
          clipRule="evenodd"
          d="M14 12 C22 9 33 10 37 17 C40 23 39 32 33 36 C26 40 16 39 11.5 32 C8 26 8.5 15.5 14 12 Z M21.5 23 A2 2 0 0 1 23.5 25 V28 A2 2 0 0 1 21.5 30 A2 2 0 0 1 19.5 28 V25 A2 2 0 0 1 21.5 23 Z M29.5 23 A2 2 0 0 1 31.5 25 V28 A2 2 0 0 1 29.5 30 A2 2 0 0 1 27.5 28 V25 A2 2 0 0 1 29.5 23 Z"
        />
      </svg>
      {working && (
        <span className="agent-avatar-sheen" aria-hidden="true" />
      )}
    </span>
  );
}

export function AgentWave({ member }: { member?: string | null }) {
  const agent = agentKeyForName(member);
  return (
    <span
      className={`agent-wave agent-avatar--${agent}`}
      data-agent={agent}
      aria-hidden="true"
    >
      <span />
      <span />
      <span />
    </span>
  );
}
