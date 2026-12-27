import { useState } from "react";
import { Link } from "react-router-dom";
import { BellIcon, ChevronRightIcon } from "../../components/Icons";
import { Alert } from "../../components/ui/Alert";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardBody } from "../../components/ui/Card";
import { EmptyState, PageHeader, Pagination } from "../../components/ui/Misc";
import { InlineLoader } from "../../components/ui/Spinner";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import { useTranslation } from "../../i18n/I18nContext";
import { getApiErrorMessage } from "../../services/api";
import { notificationsService } from "../../services/notifications.service";
import { NOTIFICATION_TYPE_LABELS } from "../../utils/constants";
import { formatDateTime } from "../../utils/format";

export function NotificationsPage() {
  const { user } = useAuth();
  const { dict } = useTranslation();
  const { success, error: toastError } = useToast();
  const [page, setPage] = useState(1);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const { data, loading, error, reload } = useApi(
    () => notificationsService.list({ page, per_page: 12, unread_only: unreadOnly || undefined }),
    [page, unreadOnly],
  );

  const markRead = async (id: string) => {
    setBusy(id);
    try {
      await notificationsService.markRead(id);
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const markAll = async () => {
    setBusy("all");
    try {
      const updated = await notificationsService.markAllRead();
      success(
        updated > 0
          ? `${updated} notification${updated === 1 ? "" : "s"} marked as read.`
          : "Nothing to mark as read.",
      );
      reload();
    } catch (err) {
      toastError(getApiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const resolveLink = (entityType: string | null, entityId: string | null): string | null => {
    if (!entityType || !entityId || user?.role !== "citizen") return null;
    if (entityType === "report") return `/citizen/reports/${entityId}`;
    if (entityType === "ticket") return `/citizen/tickets/${entityId}`;
    return null;
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow={dict.notifications.eyebrow}
        title={dict.notifications.title}
        description={`${dict.notifications.subtitle} ${dict.notifications.channelHint}`}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex min-h-[38px] items-center gap-2 text-sm text-slate-600">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500"
                checked={unreadOnly}
                onChange={(event) => {
                  setUnreadOnly(event.target.checked);
                  setPage(1);
                }}
              />
              {dict.notifications.unreadOnly}
            </label>
            <Button size="sm" variant="secondary" loading={busy === "all"} onClick={markAll}>
              {dict.notifications.markAllRead}
            </Button>
          </div>
        }
      />

      {error && (
        <Alert tone="error">
          {error}{" "}
          <button type="button" onClick={reload} className="font-semibold underline">
            {dict.common.tryAgain}
          </button>
        </Alert>
      )}

      {loading ? (
        <InlineLoader label={dict.common.loading} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<BellIcon className="h-5 w-5" />}
          title={dict.notifications.emptyTitle}
          description={unreadOnly ? dict.notifications.emptyUnread : dict.notifications.emptyAll}
        />
      ) : (
        <>
          <Card>
            <CardBody className="p-0">
              <ul className="divide-y divide-slate-100">
                {data.items.map((notification) => {
                  const eventKey = notification.event_type as keyof typeof dict.notifications.events | undefined;
                  const eventLabel =
                    (eventKey && dict.notifications.events[eventKey]) ||
                    NOTIFICATION_TYPE_LABELS[notification.type];
                  const href = resolveLink(notification.entity_type, notification.entity_id);
                  return (
                    <li
                      key={notification.id}
                      className={`flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-start sm:justify-between ${
                        notification.is_read ? "" : "bg-brand-50/40"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          {!notification.is_read && (
                            <span className="h-2 w-2 rounded-full bg-brand-600" aria-label="Unread" />
                          )}
                          <p className="text-sm font-semibold text-slate-900">{notification.title}</p>
                          <Badge tone="neutral">{eventLabel}</Badge>
                        </div>
                        {notification.body && (
                          <p className="mt-1 text-sm text-slate-600">{notification.body}</p>
                        )}
                        <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                          <span>{formatDateTime(notification.created_at)}</span>
                          {href && (
                            <Link
                              to={href}
                              className="inline-flex items-center gap-0.5 font-semibold text-brand-700 hover:underline"
                            >
                              {notification.entity_type === "ticket"
                                ? dict.dashboard.trackTicket
                                : dict.dashboard.viewReport}
                              <ChevronRightIcon className="h-3 w-3" />
                            </Link>
                          )}
                        </div>
                      </div>
                      {!notification.is_read && (
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={busy === notification.id}
                          onClick={() => markRead(notification.id)}
                        >
                          {dict.notifications.markRead}
                        </Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </CardBody>
          </Card>
          <Pagination
            page={data.pagination.page}
            pages={data.pagination.pages}
            total={data.pagination.total}
            onChange={setPage}
          />
        </>
      )}
    </div>
  );
}
