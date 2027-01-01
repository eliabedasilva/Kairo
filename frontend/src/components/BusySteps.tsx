import { useEffect, useState } from "react";

interface BusyStepsProps {
  steps: string[];
  active: number;
  startedAt?: number | null;
}

/** Format elapsed seconds as `12s`, `1:05`, or `1:02:05`. */
export function formatElapsed(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
  }
  return minutes > 0
    ? `${minutes}:${String(rest).padStart(2, "0")}`
    : `${seconds}s`;
}

/**
 * Seconds elapsed while `active` is truthy; resets whenever it changes.
 * Elapsed time is derived from the wall clock so throttled background timers
 * do not make the counter lag behind real elapsed time.
 */
export function useElapsedSeconds(
  active: unknown,
  startedAt?: number | null,
): number {
  const [seconds, setSeconds] = useState(0);
  const enabled = active !== false && active !== null && active !== undefined;

  useEffect(() => {
    if (!enabled) {
      setSeconds(0);
      return;
    }
    const start =
      typeof startedAt === "number" && Number.isFinite(startedAt)
        ? startedAt
        : Date.now();
    const update = () => {
      setSeconds(Math.max(0, Math.floor((Date.now() - start) / 1000)));
    };
    update();
    const timer = window.setInterval(update, 1000);
    window.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
    };
  }, [active, enabled, startedAt]);

  return seconds;
}

/**
 * Deterministic progress for a blocking action: the current step is announced
 * once, while the elapsed counter stays out of the accessibility tree so it is
 * not re-announced every second.
 */
export default function BusySteps({
  steps,
  active,
  startedAt,
}: BusyStepsProps) {
  const seconds = useElapsedSeconds(active, startedAt);
  const current = Math.min(Math.max(active, 0), Math.max(steps.length - 1, 0));

  return (
    <div className="busy-steps" aria-busy="true">
      <p className="busy-steps-summary" role="status">
        {steps[current] ?? "Working…"}
      </p>
      <ol aria-hidden="true">
        {steps.map((step, index) => {
          const state =
            index < current
              ? "is-done"
              : index === current
                ? "is-active"
                : "is-pending";
          return (
            <li key={step} className={state}>
              <span className="busy-step-dot" aria-hidden="true" />
              {step}
            </li>
          );
        })}
      </ol>
      <p className="busy-steps-elapsed" aria-hidden="true">
        {formatElapsed(seconds)} elapsed
      </p>
    </div>
  );
}
