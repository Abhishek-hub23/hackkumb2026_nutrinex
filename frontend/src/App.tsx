import { MotionConfig } from "framer-motion";
import { lazy, Suspense, useEffect } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { useCareSync } from "./care/hooks";
import { Skeleton } from "./components/ui";
import { DoctorLayout, Header, Footer, lastRole, PatientLayout, rememberRole, type Role } from "./Shell";
import { DoseToasts } from "./patient/DoseToasts";
import { useReminderEngine } from "./reminders/useReminders";

const Upload = lazy(() => import("./doctor/pages/Upload"));
const Overview = lazy(() => import("./doctor/pages/Overview"));
const Signatures = lazy(() => import("./doctor/pages/Signatures"));
const Clonal = lazy(() => import("./doctor/pages/Clonal"));
const Evidence = lazy(() => import("./doctor/pages/Evidence"));
const Pipeline = lazy(() => import("./doctor/pages/Pipeline"));
const Care = lazy(() => import("./doctor/pages/Care"));
const Home = lazy(() => import("./patient/pages/Home"));
const Results = lazy(() => import("./patient/pages/Results"));
const Food = lazy(() => import("./patient/pages/Food"));
const Reminders = lazy(() => import("./patient/pages/Reminders"));
const Profile = lazy(() => import("./patient/pages/Profile"));

function Frame() {
  const { pathname } = useLocation();
  const role: Role = pathname.startsWith("/patient") ? "patient" : "doctor";
  useCareSync();
  const due = useReminderEngine();
  useEffect(() => { rememberRole(role); document.documentElement.dataset.role = role; }, [role]);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-3">Skip to content</a>
      <Header role={role} />
      <Suspense fallback={<div className="mx-auto w-full max-w-[1100px] flex-1 space-y-4 p-8"><Skeleton className="h-9 w-64" /><Skeleton className="h-48" /></div>}><Outlet context={due} /></Suspense>
      <Footer role={role} />
      {role === "patient" && <DoseToasts due={due} />}
    </div>
  );
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <Routes>
        <Route element={<Frame />}>
          <Route path="/doctor" element={<DoctorLayout />}>
            <Route index element={<Navigate to="overview" replace />} />
            <Route path="upload" element={<Upload />} /><Route path="overview" element={<Overview />} />
            <Route path="signatures" element={<Signatures />} /><Route path="clonal" element={<Clonal />} />
            <Route path="evidence" element={<Evidence />} /><Route path="pipeline" element={<Pipeline />} /><Route path="care" element={<Care />} />
          </Route>
          <Route path="/patient" element={<PatientLayout />}>
            <Route index element={<Navigate to="home" replace />} />
            <Route path="home" element={<Home />} /><Route path="results" element={<Results />} /><Route path="food" element={<Food />} />
            <Route path="reminders" element={<Reminders />} /><Route path="profile" element={<Profile />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to={lastRole() === "patient" ? "/patient/home" : "/doctor/overview"} replace />} />
      </Routes>
    </MotionConfig>
  );
}
