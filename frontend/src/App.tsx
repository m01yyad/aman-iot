import { lazy, Suspense } from "react";
import { I18nProvider } from "./i18n";
import { PrefsProvider } from "./hooks/usePrefs";
import { LiveProvider } from "./hooks/useLive";
import { useRoute, type Route } from "./hooks/useData";
import { ToastProvider } from "./components/Toast";
import { Layout, ConnectionLost } from "./components/Layout";
import { AlertCenter, useAlertSound } from "./components/AlertCenter";
import Overview from "./pages/Overview";
import LiveTracking from "./pages/LiveTracking";

const Children = lazy(() => import("./pages/Children"));
const Reports = lazy(() => import("./pages/Reports"));
const Stations = lazy(() => import("./pages/Stations"));
const History = lazy(() => import("./pages/History"));
const CameraPage = lazy(() => import("./pages/CameraPage"));
const Diagnostics = lazy(() => import("./pages/Diagnostics"));
const Evaluation = lazy(() => import("./pages/Evaluation"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));

function Page({ route }: { route: Route }) {
  switch (route) {
    case "overview":
      return <Overview />;
    case "tracking":
      return <LiveTracking />;
    case "children":
      return <Children />;
    case "reports":
      return <Reports />;
    case "stations":
      return <Stations />;
    case "history":
      return <History />;
    case "camera":
      return <CameraPage />;
    case "diagnostics":
      return <Diagnostics />;
    case "evaluation":
      return <Evaluation />;
    case "settings":
      return <SettingsPage />;
  }
}

function Shell() {
  const [route] = useRoute();
  const sound = useAlertSound();
  return (
    <LiveProvider onAlert={(a) => sound(a.prominent)}>
      <Layout route={route}>
        <Suspense fallback={<div className="p-6 text-muted">Loading…</div>}>
          <Page route={route} />
        </Suspense>
      </Layout>
      <AlertCenter />
      <ConnectionLost />
    </LiveProvider>
  );
}

export default function App() {
  return (
    <I18nProvider>
      <PrefsProvider>
        <ToastProvider>
          <Shell />
        </ToastProvider>
      </PrefsProvider>
    </I18nProvider>
  );
}
