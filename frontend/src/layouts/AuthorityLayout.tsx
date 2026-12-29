import { useEffect, useState } from "react";
import {
  BellIcon,
  ClipboardIcon,
  HistoryIcon,
  HomeIcon,
  InboxIcon,
  MapIcon,
  SearchIcon,
  TicketIcon,
  UserIcon,
  UsersIcon,
} from "../components/Icons";
import { useAuthorityRealtime } from "../hooks/useAuthorityRealtime";
import { useToast } from "../hooks/useToast";
import { notificationsService } from "../services/notifications.service";
import { DashboardLayout, type NavItem } from "./LayoutParts";

export function AuthorityLayout() {
  const { info } = useToast();
  const [unread, setUnread] = useState(0);
  const { connected } = useAuthorityRealtime((event) => {
    if (event.title) {
      info(event.body ? `${event.title}: ${event.body}` : event.title);
    }
    refreshUnread();
  });

  const refreshUnread = () => {
    notificationsService
      .unreadCount()
      .then(setUnread)
      .catch(() => {
        // Keep the previous badge value on short network errors.
      });
  };

  useEffect(() => {
    refreshUnread();
    const timer = window.setInterval(refreshUnread, 45000);
    return () => window.clearInterval(timer);
  }, []);

  const authorityNav: NavItem[] = [
    { to: "/authority", label: "Overview", icon: HomeIcon, end: true },
    { to: "/authority/tickets", label: "Priority queue", icon: TicketIcon },
    { to: "/authority/map", label: "GIS map", icon: MapIcon },
    { to: "/authority/investigations", label: "Investigations", icon: SearchIcon },
    { to: "/authority/road-health", label: "Road health", icon: HistoryIcon },
    { to: "/authority/analytics", label: "Repair analytics", icon: ClipboardIcon },
    { to: "/authority/teams", label: "Repair teams", icon: UsersIcon },
    { to: "/authority/reports", label: "Citizen reports", icon: InboxIcon },
    { to: "/authority/notifications", label: "Notifications", icon: BellIcon, badge: unread },
    { to: "/authority/profile", label: "Profile", icon: UserIcon },
  ];

  return <DashboardLayout roleLabel="Authority" navItems={authorityNav} live={connected} />;
}
