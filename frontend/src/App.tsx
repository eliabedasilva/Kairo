import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { clearChat, errorText, getHealth } from "./api";
import ConfirmDialog from "./components/ConfirmDialog";
import StatusMessage from "./components/StatusMessage";
import ToastProvider, { useToast } from "./components/ToastProvider";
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
import mark from "./assets/kairo-mark.png";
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

function tabLabel(tab: Tab): string {
  return TABS.find((item) => item.id === tab)?.label ?? tab;
}

export default function App() {
  return (
    <ToastProvider>
      <AppShell />
    </ToastProvider>
  );
}

function AppShell() {
  const { showToast } = useToast();
  const [apiStatus, setApiStatus] = useState<ApiStatus>("checking");
  const [healthBusy, setHealthBusy] = useState(false);
  const [activeTab, setActiveTab] = useState<Tab>("chat");
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [clearOpen, setClearOpen] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [chatStarted, setChatStarted] = useState(false);
  const [settingsDirty, setSettingsDirty] = useState(false);
  const [pendingTab, setPendingTab] = useState<Tab | null>(null);
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  async function checkHealth() {
    setHealthBusy(true);
    try {
      const { status } = await getHealth();
      setApiStatus(status === "ok" ? "connected" : "unavailable");
    } catch {
      setApiStatus("unavailable");
    } finally {
      setHealthBusy(false);
    }
  }

  useEffect(() => {
    void checkHealth();
    // Check once on load; the banner offers a manual retry.
  }, []);

  const nextTheme: Theme = theme === "dark" ? "light" : "dark";

  function applyTab(tab: Tab) {
    setPendingTab(null);
    setActiveTab(tab);
    setAnnouncement(`${tabLabel(tab)} tab selected.`);
  }

  function selectTab(tab: Tab) {
    if (tab === activeTab) {
      return;
    }
    if (activeTab === "settings" && settingsDirty) {
      setPendingTab(tab);
      return;
    }
    applyTab(tab);
  }

  async function handleClear() {
    setClearing(true);
    setClearError(null);
    try {
      await clearChat();
      setClearOpen(false);
      setChatStarted(false);
      showToast("Chat cleared. Video and transcript kept.");
      setRefreshVersion((value) => value + 1);
    } catch (error) {
      setClearError(errorText(error));
    } finally {
      setClearing(false);
    }
  }

  return (
    <div className="app-shell" data-collapsed={collapsed} data-tab={activeTab}>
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
            <h1 className="brand-name">
              <img className="brand-mark" src={mark} alt="" />
              <span className="brand-text">Kairo</span>
            </h1>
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
              onClick={() => selectTab(tab.id)}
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
        <div className="app-content">
          <p className="visually-hidden" role="status">
            {announcement}
          </p>

          {apiStatus === "unavailable" && (
            <StatusMessage
              tone="error"
              className="api-banner"
              action={{
                label: healthBusy ? "Checking…" : "Retry",
                onClick: () => void checkHealth(),
                disabled: healthBusy,
              }}
            >
              The local server is not responding. Start it with{" "}
              <code>poetry run kairo-web</code>, then retry.
            </StatusMessage>
          )}

          {activeTab === "chat" && (
            <ChatTab
              refreshVersion={refreshVersion}
              onStartedChange={setChatStarted}
              onOpenSettings={() => selectTab("settings")}
              onOpenPreviews={() => selectTab("previews")}
            />
          )}
          {activeTab === "previews" && (
            <PreviewsTab refreshVersion={refreshVersion} />
          )}
          {activeTab === "settings" && (
            <SettingsTab onDirtyChange={setSettingsDirty} />
          )}
        </div>
      </main>

      {pendingTab && (
        <ConfirmDialog
          title="Discard unsaved settings?"
          confirmLabel="Discard and switch"
          cancelLabel="Keep editing"
          danger
          onCancel={() => setPendingTab(null)}
          onConfirm={() => {
            setSettingsDirty(false);
            applyTab(pendingTab);
          }}
        >
          <p>
            Your Settings changes have not been saved. Switching tabs discards
            them.
          </p>
        </ConfirmDialog>
      )}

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
          {settingsDirty && (
            <p>
              You have unsaved Settings changes. Clear does not save or discard
              them.
            </p>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}
