import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, CheckCheck } from "lucide-react";
import { extractApiError } from "../services/api";
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../services/notifications";
import type { NotificationItem } from "../types/crm";

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const navigate = useNavigate();

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listNotifications({ limit: 15 });
      setItems(data.items);
      setUnreadCount(data.unread_count);
    } catch (err) {
      setError(extractApiError(err, "Failed to load notifications.").message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (
        open &&
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [open]);

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next) {
      void loadNotifications();
    }
  };

  const handleMarkRead = async (notif: NotificationItem) => {
    if (!notif.is_read) {
      setBusyId(notif.id);
      try {
        await markNotificationRead(notif.id);
        setItems((prev) =>
          prev.map((item) =>
            item.id === notif.id ? { ...item, is_read: true } : item
          )
        );
        setUnreadCount((c) => Math.max(0, c - 1));
      } catch (err) {
        setError(extractApiError(err, "Unable to mark notification read.").message);
      } finally {
        setBusyId(null);
      }
    }
    if (notif.ticket_id) {
      setOpen(false);
      navigate(`/tickets/${notif.ticket_id}`);
    }
  };

  const handleMarkAllRead = async () => {
    setMarkingAll(true);
    setError(null);
    try {
      await markAllNotificationsRead();
      setItems((prev) => prev.map((item) => ({ ...item, is_read: true })));
      setUnreadCount(0);
    } catch (err) {
      setError(extractApiError(err, "Unable to mark all read.").message);
    } finally {
      setMarkingAll(false);
    }
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={handleToggle}
        aria-expanded={open}
        aria-label={`Notifications (${unreadCount} unread)`}
        className="relative inline-flex h-10 w-10 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
      >
        <Bell className="h-5 w-5" aria-hidden="true" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 inline-flex min-w-[1.25rem] h-5 items-center justify-center rounded-full bg-rose-600 px-1 text-[11px] font-bold text-white">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          role="region"
          aria-label="Notifications panel"
          className="absolute right-0 mt-2 w-[min(22rem,calc(100vw-2rem))] sm:w-96 rounded-xl border border-slate-200 bg-white shadow-lg z-40"
        >
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Notifications
              </h2>
              <p className="text-xs text-slate-500">
                {unreadCount} unread
              </p>
            </div>
            {unreadCount > 0 && (
              <button
                type="button"
                disabled={markingAll}
                onClick={() => void handleMarkAllRead()}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-700 hover:underline disabled:opacity-60"
              >
                <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{markingAll ? "Marking..." : "Mark all read"}</span>
              </button>
            )}
          </div>

          <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
            {loading && items.length === 0 && (
              <p className="p-4 text-xs text-slate-500">
                Loading notifications...
              </p>
            )}

            {error && (
              <p role="alert" className="p-4 text-xs text-rose-700 bg-rose-50">
                {error}
              </p>
            )}

            {!loading && !error && items.length === 0 && (
              <p className="p-4 text-xs text-slate-500">
                You have no notifications yet.
              </p>
            )}

            {items.map((notif) => (
              <button
                key={notif.id}
                type="button"
                disabled={busyId === notif.id}
                onClick={() => void handleMarkRead(notif)}
                className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${
                  notif.is_read ? "bg-white" : "bg-blue-50/50"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-900">
                    {notif.title}
                  </p>
                  {!notif.is_read && (
                    <span className="mt-1 h-2 w-2 rounded-full bg-blue-600 shrink-0" />
                  )}
                </div>
                <p className="text-xs text-slate-600 mt-0.5 line-clamp-2">
                  {notif.message}
                </p>
                <p className="text-[11px] text-slate-400 mt-1">
                  {new Date(notif.created_at).toLocaleString()}
                </p>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
