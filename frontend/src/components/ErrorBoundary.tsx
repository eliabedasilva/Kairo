import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
  /** Test hook; defaults to reloading the current page. */
  onReload?: () => void;
}

interface ErrorBoundaryState {
  failed: boolean;
}

/** Keep a render crash from turning the whole app into a blank page. */
export default class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { failed: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Kairo interface error", error, info);
  }

  render() {
    if (!this.state.failed) {
      return this.props.children;
    }
    return (
      <div className="error-boundary" role="alert">
        <h2>Something went wrong</h2>
        <p>
          The interface hit an unexpected error. Reload to continue; the video,
          transcript, and generated images stay on disk.
        </p>
        <button
          type="button"
          onClick={this.props.onReload ?? (() => window.location.reload())}
        >
          Reload
        </button>
      </div>
    );
  }
}
