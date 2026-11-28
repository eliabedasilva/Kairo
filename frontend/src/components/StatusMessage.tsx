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
  actions?: StatusAction[];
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
  actions,
  className,
}: StatusMessageProps) {
  const classes = ["banner", `banner--${tone}`, "banner--row", className]
    .filter(Boolean)
    .join(" ");
  const buttons = actions?.length ? actions : action ? [action] : [];

  return (
    <div className={classes} role={tone === "error" ? "alert" : "status"}>
      <p className="banner-text">{children}</p>
      {buttons.length > 0 && (
        <div className="banner-actions">
          {buttons.map((item) => (
            <button
              key={item.label}
              type="button"
              className="secondary banner-action"
              onClick={item.onClick}
              disabled={item.disabled}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
