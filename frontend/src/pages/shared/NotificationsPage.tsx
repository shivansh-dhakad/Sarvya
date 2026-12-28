import { useEffect, useState } from "react";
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

  useEffect(() => {
    if (user?.role !== "authority") return;
    const onRealtime = () => reload();
    window.addEventListener("authority:realtime", onRealtime);
    return () => window.removeEventListener("authority:realtime", onRealtime);
  }, [user?.role, reload]);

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
    if (!entityType || !entityId) return null;
    if (user?.role === "citizen") {
      if (entityType === "report") return `/citizen/reports/${entityId}`;
      if (entityType === "ticket") return `/citizen/tickets/${entityId}`;
      return null;
    }
    if (user?.role === "authority") {
      if (entityType === "ticket") return `/authority/tickets/${entityId}`;
      if (entityType === "report") return "/authority/investigations";
    }
    return null;
  };

  const eventPillClass = (eventType?: string | null) => {
    if (eventType === "report_received") return "bg-success-container text-on-success-container";
    if (eventType === "ai_processing_completed" || eventType === "manual_review_requested") {
      return "bg-warning-container text-on-warning-container";
    }
    if (eventType === "ticket_created") return "bg-light-surface-container-lowest text-light-primary";
    return "bg-light-secondary-container text-light-on-secondary-container";
  };

  if (user?.role === "citizen") {
    return (
      <div className="mx-auto flex w-full max-w-md flex-col gap-gutter-md">
        <section className="flex flex-col gap-gutter-xs">
          <span className="self-start rounded-full bg-light-secondary-container px-2.5 py-0.5 font-label text-label-sm uppercase text-light-on-secondary-container">
            {dict.notifications.eyebrow}
          </span>
          <h1 className="font-headline text-headline-lg text-light-on-surface">{dict.notifications.title}</h1>
          <p className="text-pretty font-body text-body-md text-light-on-surface-variant">
            {dict.notifications.subtitle}
          </p>
        </section>

        <div className="flex items-center justify-between gap-gutter-sm">
          <label className="inline-flex cursor-pointer items-center gap-gutter-xs">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-light-outline-variant text-light-primary focus:ring-light-primary"
              checked={unreadOnly}
              onChange={(event) => {
                setUnreadOnly(event.target.checked);
                setPage(1);
              }}
            />
            <span className="font-label text-label-lg text-light-on-surface">{dict.notifications.unreadOnly}</span>
          </label>
          <button
            type="button"
            disabled={busy === "all"}
            onClick={markAll}
            className="rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-4 py-1.5 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container-low disabled:opacity-60"
          >
            {dict.notifications.markAllRead}
          </button>
        </div>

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
            <section className="flex flex-col gap-gutter-sm">
              {data.items.map((notification) => {
                const eventKey = notification.event_type as keyof typeof dict.notifications.events | undefined;
                const eventLabel =
                  (eventKey && dict.notifications.events[eventKey]) ||
                  NOTIFICATION_TYPE_LABELS[notification.type];
                const href = resolveLink(notification.entity_type, notification.entity_id);
                return (
                  <article
                    key={notification.id}
                    className={`flex flex-col gap-gutter-sm rounded-lg p-gutter-md shadow-sm ${
                      notification.is_read
                        ? "border border-light-outline-variant bg-light-surface-container-lowest"
                        : "border border-light-primary-container bg-light-secondary-container/40"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-gutter-sm">
                      <div className="flex items-center gap-gutter-xs">
                        {!notification.is_read && (
                          <span className="h-2 w-2 shrink-0 rounded-full bg-light-primary" aria-label="Unread" />
                        )}
                        <h2 className="font-title text-title-md text-light-on-surface">{notification.title}</h2>
                      </div>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 font-label text-label-sm ${eventPillClass(notification.event_type)}`}
                      >
                        {eventLabel}
                      </span>
                    </div>
                    {notification.body && (
                      <p className="text-pretty font-body text-body-md text-light-on-surface-variant">
                        {notification.body}
                      </p>
                    )}
                    <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-t border-light-outline-variant pt-gutter-xs">
                      <span className="font-label text-label-sm tabular-nums text-light-on-surface-variant">
                        {formatDateTime(notification.created_at)}
                      </span>
                      <div className="flex items-center gap-gutter-sm">
                        {href ? (
                          <Link
                            to={href}
                            className="inline-flex items-center gap-1 font-label text-label-sm text-light-primary"
                          >
                            {notification.entity_type === "ticket"
                              ? dict.dashboard.trackTicket
                              : dict.dashboard.viewReport}
                            <ChevronRightIcon className="h-4 w-4" />
                          </Link>
                        ) : (
                          !notification.is_read &&
                          notification.channels &&
                          notification.channels.length > 0 && (
                            <span className="font-mono text-mono-sm text-light-on-surface-variant">In-app</span>
                          )
                        )}
                        {!notification.is_read && (
                          <button
                            type="button"
                            disabled={busy === notification.id}
                            onClick={() => markRead(notification.id)}
                            className="rounded-full bg-light-primary px-3 py-1 font-label text-label-sm text-light-on-primary disabled:opacity-60"
                          >
                            {dict.notifications.markRead}
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </section>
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

  if (user?.role === "authority") {
    const items = data?.items ?? [];
    const unreadVisible = items.filter((item) => !item.is_read).length;

    const authorityCardTone = (notification: (typeof items)[number]) => {
      if (notification.is_read) {
        return {
          card: "bg-light-surface-container-low border-light-outline-variant",
          dot: "bg-success",
          title: "text-light-on-surface",
          body: "text-light-on-surface-variant",
          meta: "text-light-on-surface-variant",
          pill: "bg-success-container text-on-success-container",
        };
      }
      if (notification.event_type === "sla_overdue" || notification.event_type === "ticket_escalated") {
        return {
          card: "bg-light-error-container border-light-outline-variant",
          dot: "bg-light-error",
          title: "text-light-on-error-container",
          body: "text-light-on-error-container",
          meta: "text-light-on-error-container",
          pill: "bg-light-surface-container-lowest text-light-error",
        };
      }
      return {
        card: "bg-warning-container border-light-outline-variant",
        dot: "bg-light-tertiary-container",
        title: "text-on-warning-container",
        body: "text-on-warning-container",
        meta: "text-on-warning-container",
        pill: "bg-light-surface-container-lowest text-light-on-surface",
      };
    };

    return (
      <div className="flex flex-col gap-gutter-md">
        {/* Dark-Teal Header Strip */}
        <section className="flex flex-col gap-gutter-sm rounded-lg bg-light-primary p-gutter-md text-light-on-primary shadow-sm md:flex-row md:items-center md:justify-between">
          <div className="flex flex-col gap-0.5">
            <span className="font-mono text-mono-sm uppercase text-light-on-primary-container">
              UPDATES · IN-APP STREAM
            </span>
            <h1 className="font-headline text-headline-lg text-light-on-primary">
              {dict.notifications.title}
            </h1>
            <p className="font-body text-body-md text-light-on-primary-container">
              In-app alerts for AI analysis, incoming reports, tickets, and repairs. Ready for email and push.
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-light-primary-container px-3 py-1.5 font-label text-label-sm text-light-on-primary">
              <input
                type="checkbox"
                checked={unreadOnly}
                onChange={(event) => {
                  setUnreadOnly(event.target.checked);
                  setPage(1);
                }}
                className="rounded border-light-outline text-light-primary focus:ring-light-primary"
              />
              <span>{dict.notifications.unreadOnly}</span>
            </label>
            <button
              type="button"
              disabled={busy === "all"}
              onClick={markAll}
              className="rounded-full bg-warning-container px-3.5 py-1.5 font-label text-label-sm text-on-warning-container transition-opacity hover:opacity-90 disabled:opacity-60"
            >
              {busy === "all" ? "Marking…" : dict.notifications.markAllRead}
            </button>
          </div>
        </section>

        {error && (
          <Alert tone="error">
            {error}{" "}
            <button type="button" onClick={reload} className="font-semibold underline">
              {dict.common.tryAgain}
            </button>
          </Alert>
        )}

        {/* Compact Alert Stream */}
        <section className="flex flex-col gap-2.5 rounded-lg border border-light-outline-variant bg-light-surface-container-lowest p-3 shadow-sm">
          {loading ? (
            <div className="py-6">
              <InlineLoader label={dict.common.loading} />
            </div>
          ) : !data || items.length === 0 ? (
            <div className="py-6">
              <EmptyState
                icon={<BellIcon className="h-5 w-5" />}
                title={dict.notifications.emptyTitle}
                description={unreadOnly ? dict.notifications.emptyUnread : dict.notifications.emptyAll}
              />
            </div>
          ) : (
            <>
              {items.map((notification) => {
                const eventKey = notification.event_type as keyof typeof dict.notifications.events | undefined;
                const eventLabel =
                  (eventKey && dict.notifications.events[eventKey]) ||
                  NOTIFICATION_TYPE_LABELS[notification.type];
                const href = resolveLink(notification.entity_type, notification.entity_id);
                const tone = authorityCardTone(notification);
                return (
                  <article
                    key={notification.id}
                    className={`flex flex-col gap-2.5 rounded-md border p-3 sm:flex-row sm:items-center sm:justify-between ${tone.card}`}
                  >
                    <div className="flex items-start gap-2.5">
                      <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${tone.dot}`} />
                      <div className="flex min-w-0 flex-col gap-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`font-headline text-title-md ${tone.title}`}>
                            {notification.title}
                          </span>
                          <span className={`rounded-full px-2 py-0.5 font-label text-label-sm ${tone.pill}`}>
                            {eventLabel}
                          </span>
                        </div>
                        {notification.body && (
                          <p className={`font-body text-body-md ${tone.body}`}>{notification.body}</p>
                        )}
                        <div className="flex flex-wrap items-center gap-3 pt-0.5">
                          <span className={`font-mono text-mono-sm tabular-nums ${tone.meta}`}>
                            {formatDateTime(notification.created_at)}
                          </span>
                          {href && (
                            <Link
                              to={href}
                              className="font-label text-label-sm text-light-primary hover:underline"
                            >
                              {notification.entity_type === "ticket" ? "Inspect ticket →" : "Review reports →"}
                            </Link>
                          )}
                        </div>
                      </div>
                    </div>
                    {!notification.is_read ? (
                      <button
                        type="button"
                        disabled={busy === notification.id}
                        onClick={() => markRead(notification.id)}
                        className="shrink-0 self-start rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-3 py-1 font-label text-label-sm text-light-on-surface hover:bg-light-surface-container disabled:opacity-60 sm:self-center"
                      >
                        {busy === notification.id ? "Saving…" : dict.notifications.markRead}
                      </button>
                    ) : (
                      <span className="shrink-0 self-start font-label text-label-sm text-light-on-surface-variant sm:self-center">
                        Read
                      </span>
                    )}
                  </article>
                );
              })}

              <div className="flex items-center justify-between gap-2 px-1 pt-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  {items.length} alert{items.length === 1 ? "" : "s"} · {unreadVisible} unread
                </span>
                <span className="font-label text-label-sm text-light-on-surface-variant">
                  Delivery channel: In-app
                </span>
              </div>
            </>
          )}
        </section>

        {data && data.pagination.pages > 1 && (
          <Pagination
            page={data.pagination.page}
            pages={data.pagination.pages}
            total={data.pagination.total}
            onChange={setPage}
          />
        )}
      </div>
    );
  }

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
