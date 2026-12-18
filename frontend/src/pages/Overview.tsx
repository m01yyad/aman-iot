import { useLive } from "../hooks/useLive";
import { LiveMap } from "../components/map/LiveMap";
import { ActivityFeed, ChildPanel, RssiChart, SimulationPanel, SummaryCards } from "../components/Panels";

export function useHighlightStation(): string | null {
  const { state } = useLive();
  if (!state || !state.active_reports.length || !state.tracking.detected) return null;
  return state.tracking.nearest_station;
}

export default function Overview() {
  const { state } = useLive();
  const highlight = useHighlightStation();
  return (
    <div className="p-4 xl:p-5 flex flex-col gap-4">
      <SummaryCards />
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_340px] gap-4">
        <LiveMap
          snapshot={state?.tracking ?? null}
          simulation={state?.simulation ?? null}
          height="clamp(440px, calc(100vh - 300px), 760px)"
          highlightStation={highlight}
        />
        <div className="flex flex-col gap-4 min-w-0">
          <ChildPanel compact />
          <SimulationPanel />
        </div>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px] gap-4">
        <RssiChart />
        <ActivityFeed className="max-h-[330px]" limit={20} />
      </div>
    </div>
  );
}
