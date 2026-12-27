import {
  BellIcon,
  HomeIcon,
  InboxIcon,
  MapIcon,
  TicketIcon,
  UserIcon,
} from "../components/Icons";
import { DashboardLayout, type NavItem } from "./LayoutParts";

const authorityNav: NavItem[] = [
  { to: "/authority", label: "Dashboard", icon: HomeIcon, end: true },
  { to: "/authority/tickets", label: "Tickets", icon: TicketIcon },
  { to: "/authority/reports", label: "Citizen reports", icon: InboxIcon },
  { to: "/authority/map", label: "Map & hotspots", icon: MapIcon },
  { to: "/authority/notifications", label: "Notifications", icon: BellIcon },
  { to: "/authority/profile", label: "Profile", icon: UserIcon },
];

export function AuthorityLayout() {
  return <DashboardLayout roleLabel="Authority" navItems={authorityNav} />;
}
