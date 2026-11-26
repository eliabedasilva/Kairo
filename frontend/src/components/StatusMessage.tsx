import type { ReactNode } from "react";

export type StatusTone = "success" | "error" | "info";

export interface StatusAction {
  label: string;
  onClick: () => void;
  disabled?: boolean;
}

interface StatusMessageProps {
  tone: StatusTone;
  children: ReactNode;
  action?: StatusAction;
  className?: string;
}

/**
 * One banner for success, failure, or neutral guidance.
 *
 * Progress belongs in `BusySteps`; this component is for a single, stable
 * message whose announcement does not repeat while the user works.
 */
export default function StatusMessage({
  tone,
  children,
  action,
  className,
}: StatusMessageProps) {
  const classes = ["banner", `banner--${tone}`, "banner--row", className]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes} role={tone === "error" ? "alert" : "status"}>
      <p className="banner-text">{children}</p>
      {action && (
        <button
          type="button"
          className="secondary banner-action"
          onClick={action.onClick}
          disabled={action.disabled}
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
