import {
  createContext,
  useContext,
  useState,
  useEffect,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import { useAuth } from "./AuthContext";
import type { RecordRow } from "../types";
import { recentFinancialYears } from "./financialYears";
type Cycle = RecordRow & {
  name: string;
  start_date: string;
  periods: RecordRow[];
};
type Reporting = {
  cycles: Cycle[];
  cycleId: string;
  periodId: string;
  setCycleId: (id: string) => void;
  setPeriodId: (id: string) => void;
  params: { cycle_id?: string; period_id?: string };
};
const Context = createContext<Reporting | null>(null);
export function ReportingProvider({ children }: { children: ReactNode }) {
  // Until a first-login password is changed the API refuses everything else.
  const mustChangePassword = !!useAuth().user?.must_change_password;
  const { data: configuredCycles = [] } = useQuery({
    queryKey: ["reporting-cycles"],
    queryFn: () => get<Cycle[]>("/performance/cycles"),
    enabled: !mustChangePassword,
  });
  const cycles = recentFinancialYears(configuredCycles);
  const [cycleId, setCycle] = useState(
    () => sessionStorage.getItem("kpa-cycle") || "",
  );
  const [periodId, setPeriodId] = useState(
    () => sessionStorage.getItem("kpa-period") || "",
  );
  useEffect(() => {
    sessionStorage.setItem("kpa-cycle", cycleId);
    sessionStorage.setItem("kpa-period", periodId);
  }, [cycleId, periodId]);
  useEffect(() => {
    if (cycles.length && !cycles.some((c) => c.id === cycleId)) {
      const current = cycles[0];
      setCycle(current.id);
      setPeriodId("");
    }
  }, [cycles, cycleId]);
  useEffect(() => {
    const periods = cycles.find((cycle) => cycle.id === cycleId)?.periods || [];
    if (periods.length && !periods.some((period) => period.id === periodId)) {
      const parts = new Intl.DateTimeFormat("en-GB", {
        timeZone: "Asia/Kolkata",
        year: "numeric",
        month: "2-digit",
      }).formatToParts(new Date());
      const currentMonth = `${parts.find((part) => part.type === "year")!.value}-${parts.find((part) => part.type === "month")!.value}`;
      setPeriodId(
        periods.find((period) =>
          String(period.start_date).startsWith(currentMonth),
        )?.id || periods[0].id,
      );
    }
  }, [cycles, cycleId, periodId]);
  const setCycleId = (id: string) => {
    setCycle(id);
    setPeriodId("");
  };
  return (
    <Context.Provider
      value={{
        cycles,
        cycleId,
        periodId,
        setCycleId,
        setPeriodId,
        params: {
          cycle_id: cycleId || undefined,
          period_id: periodId || undefined,
        },
      }}
    >
      {children}
    </Context.Provider>
  );
}
export function useReporting() {
  const context = useContext(Context);
  if (!context) throw new Error("Reporting provider missing");
  return context;
}
