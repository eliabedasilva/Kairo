import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { clearChat, errorText, getHealth } from "./api";
import ConfirmDialog from "./components/ConfirmDialog";
import {
  ChatIcon,
  GearIcon,
  GridIcon,
  MenuIcon,
  MoonIcon,
  SunIcon,
  TrashIcon,
} from "./icons";
import ChatTab from "./tabs/ChatTab";
import PreviewsTab from "./tabs/PreviewsTab";
import SettingsTab from "./tabs/SettingsTab";
import { applyTheme, readTheme } from "./theme";
import type { Theme } from "./theme";
import "./app.css";

type ApiStatus = "checking" | "connected" | "unavailable";
type Tab = "chat" | "previews" | "settings";

const TABS: Array<{ id: Tab; label: string; icon: ReactNode }> = [
  { id: "chat", label: "Chat", icon: <ChatIcon /> },
  { id: "previews", label: "Previews", icon: <GridIcon /> },
  { id: "settings", label: "Settings", icon: <GearIcon /> },
];

export default function App() {
  const [apiStatus, setApiStatus] = useState<ApiStatus>("checking");
  const [activeTab, setActiveTab] = useState<Tab>("chat");
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [clearOpen, setClearOpen] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [chatStarted, setChatStarted] = useState(false);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  useEffect(() => {
    let isMounted = true;

    getHealth()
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

  const nextTheme: Theme = theme === "dark" ? "light" : "dark";

  async function handleClear() {
    setClearing(true);
    setClearError(null);
    try {
      await clearChat();
      setClearOpen(false);
      setChatStarted(false);
      setRefreshVersion((value) => value + 1);
    } catch (error) {
      setClearError(errorText(error));
    } finally {
      setClearing(false);
    }
  }

  return (
    <div className="app-shell" data-collapsed={collapsed}>
      {collapsed && (
        <button
          type="button"
          className="icon-button floating-toggle"
          onClick={() => setCollapsed(false)}
          aria-label="Expand sidebar"
          aria-expanded={false}
          aria-controls="app-sidebar"
          title="Expand sidebar"
        >
          <MenuIcon />
        </button>
      )}

      <aside id="app-sidebar" className="sidebar" inert={collapsed}>
        <div className="sidebar-top">
          <button
            type="button"
            className="icon-button sidebar-toggle"
            onClick={() => setCollapsed(true)}
            aria-label="Collapse sidebar"
            aria-expanded={true}
            aria-controls="app-sidebar"
            title="Collapse sidebar"
          >
            <MenuIcon />
          </button>

          <div className="app-brand">
            <h1 className="brand-name">Kairo</h1>
            <span
              className={`status-indicator status-indicator--${apiStatus}`}
              data-testid="api-status"
              role="status"
              aria-label={`API status: ${apiStatus}`}
            />
          </div>
        </div>

        <nav className="tab-nav" aria-label="Kairo sections">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className="tab-button"
              aria-label={tab.label}
              aria-pressed={activeTab === tab.id}
              title={tab.label}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.icon}
              <span className="tab-label">{tab.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <button
            type="button"
            className="sidebar-action theme-button"
            onClick={() => setTheme(nextTheme)}
            aria-label={`Switch to ${nextTheme} theme`}
            title={`Switch to ${nextTheme} theme`}
          >
            {nextTheme === "light" ? <SunIcon /> : <MoonIcon />}
            <span className="action-label">
              {nextTheme === "light" ? "Light theme" : "Dark theme"}
            </span>
          </button>

          <button
            type="button"
            className="sidebar-action clear-button"
            aria-label="Clear"
            aria-haspopup="dialog"
            disabled={!chatStarted}
            title={chatStarted ? "Clear the chat" : "Start a chat first"}
            onClick={() => {
              setClearError(null);
              setClearOpen(true);
            }}
          >
            <TrashIcon />
            <span className="action-label">Clear</span>
          </button>
        </div>
      </aside>

      <main className="app-main" role="tabpanel" aria-label={activeTab}>
        {activeTab === "chat" && (
          <ChatTab
            refreshVersion={refreshVersion}
            onStartedChange={setChatStarted}
          />
        )}
        {activeTab === "previews" && (
          <PreviewsTab refreshVersion={refreshVersion} />
        )}
        {activeTab === "settings" && <SettingsTab />}
      </main>

      {clearOpen && (
        <ConfirmDialog
          title="Clear the chat?"
          confirmLabel="Clear chat"
          busy={clearing}
          error={clearError}
          danger
          onCancel={() => {
            if (!clearing) {
              setClearOpen(false);
            }
          }}
          onConfirm={() => void handleClear()}
        >
          <p>
            This deletes the conversation, transcript review, cuts, panels, and
            render outputs. The video and raw transcript are kept.
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}
