import {
  BellIcon,
  HistoryIcon,
  HomeIcon,
  MapPinIcon,
  SearchIcon,
  SlidersIcon,
  UserIcon,
  UsersIcon,
} from "../components/Icons";
import { DashboardLayout, type NavItem } from "./LayoutParts";

const adminNav: NavItem[] = [
  { to: "/admin", label: "Overview", icon: HomeIcon, end: true },
  { to: "/admin/users", label: "Users & teams", icon: UsersIcon },
  { to: "/admin/jurisdictions", label: "Jurisdictions", icon: MapPinIcon },
  { to: "/admin/scoring", label: "Scoring model", icon: SlidersIcon },
  { to: "/admin/monitoring", label: "Monitoring", icon: SearchIcon },
  { to: "/admin/audit-logs", label: "Audit log", icon: HistoryIcon },
  { to: "/admin/notifications", label: "Notifications", icon: BellIcon },
  { to: "/admin/profile", label: "Profile", icon: UserIcon },
];

export function AdminLayout() {
  return <DashboardLayout roleLabel="Administrator" navItems={adminNav} />;
}
