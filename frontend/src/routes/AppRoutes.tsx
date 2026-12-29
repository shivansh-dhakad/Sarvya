import { Navigate, Route, Routes } from "react-router-dom";
import { FullPageLoader } from "../components/ui/Spinner";
import { PageTransition } from "../components/ui/PageTransition";
import { useAuth } from "../hooks/useAuth";
import { AdminLayout } from "../layouts/AdminLayout";
import { AuthorityLayout } from "../layouts/AuthorityLayout";
import { CitizenLayout } from "../layouts/LayoutParts";
import { AdminDashboard } from "../pages/admin/AdminDashboard";
import { AuditLogsPage } from "../pages/admin/AuditLogsPage";
import { JurisdictionsPage } from "../pages/admin/JurisdictionsPage";
import { MonitoringPage } from "../pages/admin/MonitoringPage";
import { ScoringPage } from "../pages/admin/ScoringPage";
import { UsersPage } from "../pages/admin/UsersPage";
import { AuthorityAnalyticsPage } from "../pages/authority/AuthorityAnalyticsPage";
import { AuthorityDashboard } from "../pages/authority/AuthorityDashboard";
import { AuthorityMapPage } from "../pages/authority/AuthorityMapPage";
import { AuthorityReportsPage } from "../pages/authority/AuthorityReportsPage";
import { InvestigationPage } from "../pages/authority/InvestigationPage";
import { RoadHealthPage } from "../pages/authority/RoadHealthPage";
import { RoadHistoryPage } from "../pages/authority/RoadHistoryPage";
import { TeamsPage } from "../pages/authority/TeamsPage";
import { TicketDetailPage } from "../pages/authority/TicketDetailPage";
import { TicketsPage } from "../pages/authority/TicketsPage";
import { CitizenDashboard } from "../pages/citizen/CitizenDashboard";
import { CitizenTicketTrackingPage } from "../pages/citizen/CitizenTicketTrackingPage";
import { MyReportsPage } from "../pages/citizen/MyReportsPage";
import { NewReportPage } from "../pages/citizen/NewReportPage";
import { ReportDetailPage } from "../pages/citizen/ReportDetailPage";
import { LandingPage } from "../pages/public/LandingPage";
import { AuthPage } from "../pages/public/AuthPage";
import { ForbiddenPage, NotFoundPage } from "../pages/public/StatusPages";
import { NotificationsPage } from "../pages/shared/NotificationsPage";
import { ProfilePage } from "../pages/shared/ProfilePage";
import { ROLE_HOME } from "../utils/constants";
import { ProtectedRoute } from "./ProtectedRoute";

function HomeRoute() {
  const { user, initializing } = useAuth();
  if (initializing) return <FullPageLoader label="Loading Sarvya…" />;
  if (!user) return <LandingPage />;
  return <Navigate to={ROLE_HOME[user.role]} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomeRoute />} />

      <Route path="/login" element={<PageTransition><AuthPage initialMode="signin" /></PageTransition>} />
      <Route path="/register" element={<PageTransition><AuthPage initialMode="signup" /></PageTransition>} />

      <Route path="/forbidden" element={<PageTransition><ForbiddenPage /></PageTransition>} />

      {/* Citizen workspace: mobile-first */}
      <Route
        path="/citizen"
        element={
          <ProtectedRoute allowedRoles={["citizen"]}>
            <CitizenLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<CitizenDashboard />} />
        <Route path="report" element={<NewReportPage />} />
        <Route path="reports" element={<MyReportsPage />} />
        <Route path="reports/:reportId" element={<ReportDetailPage />} />
        <Route path="tickets/:ticketId" element={<CitizenTicketTrackingPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>

      {/* Authority workspace: desktop-first */}
      <Route
        path="/authority"
        element={
          <ProtectedRoute allowedRoles={["authority"]}>
            <AuthorityLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<AuthorityDashboard />} />
        <Route path="tickets" element={<TicketsPage />} />
        <Route path="tickets/:ticketId" element={<TicketDetailPage />} />
        <Route path="reports" element={<AuthorityReportsPage />} />
        <Route path="map" element={<AuthorityMapPage />} />
        <Route path="investigations" element={<InvestigationPage />} />
        <Route path="road-health" element={<RoadHealthPage />} />
        <Route path="road-health/:segmentId" element={<RoadHistoryPage />} />
        <Route path="analytics" element={<AuthorityAnalyticsPage />} />
        <Route path="teams" element={<TeamsPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>

      {/* Administrator workspace: desktop-first */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={["admin"]}>
            <AdminLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<AdminDashboard />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="jurisdictions" element={<JurisdictionsPage />} />
        <Route path="scoring" element={<ScoringPage />} />
        <Route path="monitoring" element={<MonitoringPage />} />
        <Route path="audit-logs" element={<AuditLogsPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>

      <Route path="*" element={<PageTransition><NotFoundPage /></PageTransition>} />
    </Routes>
  );
}
