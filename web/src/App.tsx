import { useMemo, useState } from "react";

import { ApiClient, TOKEN_STORAGE_KEY } from "./api/client";
import Layout, { type ViewName } from "./components/Layout";
import AuthGate from "./pages/AuthGate";
import Browser from "./pages/Browser";
import CompressPage from "./pages/CompressPage";
import Dashboard from "./pages/Dashboard";
import DuplicatesPage from "./pages/DuplicatesPage";
import ItemDetail from "./pages/ItemDetail";
import LogsPage from "./pages/LogsPage";
import SettingsPage from "./pages/SettingsPage";

export interface View {
  name: ViewName;
  itemId?: string;
  /** View to return to when leaving the item detail ("dashboard" by default). */
  origin?: Exclude<ViewName, "item">;
}

export default function App() {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY)
  );
  const [view, setView] = useState<View>({ name: "dashboard" });

  const client = useMemo(() => new ApiClient("", token), [token]);

  const handleAuthenticated = (newToken: string) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    setToken(newToken);
    setView({ name: "dashboard" });
  };

  const handleLogout = async () => {
    try {
      await client.logout();
    } catch {
      // Local state cleanup matters more than server-side session removal.
    }
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
  };

  if (!token) {
    return <AuthGate client={client} onAuthenticated={handleAuthenticated} />;
  }

  const navigate = (name: ViewName) => {
    if (name === "item") return; // items are opened from the browser/dashboard only
    setView({ name, itemId: undefined });
  };

  return (
    <Layout
      client={client}
      activeView={view.name}
      onNavigate={navigate}
      onLogout={handleLogout}
    >
      {view.name === "dashboard" && (
        <Dashboard
          client={client}
          onOpenItem={(itemId) =>
            setView({ name: "item", itemId, origin: "dashboard" })
          }
          onNavigateSettings={() => setView({ name: "settings" })}
        />
      )}
      {view.name === "browser" && (
        <Browser
          client={client}
          onOpenItem={(itemId) =>
            setView({ name: "item", itemId, origin: "browser" })
          }
        />
      )}
      {view.name === "duplicates" && <DuplicatesPage client={client} />}
      {view.name === "compress" && <CompressPage client={client} />}
      {view.name === "item" && view.itemId && (
        <ItemDetail
          client={client}
          itemId={view.itemId}
          onBack={() => setView({ name: view.origin ?? "dashboard" })}
        />
      )}
      {view.name === "settings" && <SettingsPage client={client} />}
      {view.name === "logs" && <LogsPage client={client} />}
    </Layout>
  );
}
