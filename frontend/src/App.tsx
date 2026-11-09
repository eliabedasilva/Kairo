import { useEffect, useState } from "react";
import "./app.css";

type ApiStatus = "checking" | "connected" | "unavailable";

export default function App() {
  const [apiStatus, setApiStatus] = useState<ApiStatus>("checking");

  useEffect(() => {
    let isMounted = true;

    fetch("/api/health")
      .then((response) => {
        if (!response.ok) {
          throw new Error("The local API is unavailable");
        }
        return response.json() as Promise<{ status: string }>;
      })
      .then(({ status }) => {
        if (isMounted) {
          setApiStatus(status === "ok" ? "connected" : "unavailable");
        }
      })
      .catch(() => {
        if (isMounted) {
          setApiStatus("unavailable");
        }
      });

    return () => {
      isMounted = false;
    };
  }, []);

  return (
    <main className="app-shell">
      <h1>Kairo</h1>
      <span
        className={`status-indicator status-indicator--${apiStatus}`}
        data-testid="api-status"
        role="status"
        aria-label={`API status: ${apiStatus}`}
      />
    </main>
  );
}
