"use client";

import { logError } from '@/lib/client-logger';
import { useCallback, useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { SegmentedControl } from '@/components/ui/segmented-control';
import {
  getNotifications,
  markNotificationAsRead,
  markNotificationAsArchived,
  markAllNotificationsAsRead,
  type Notification,
} from '@/lib/api/notifications';
import { formatDateTime } from '@/lib/correspondence-helpers';
import { Check, CheckCheck, Archive, ExternalLink, Settings, Search } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { toast } from "@/components/ui/sonner";
import { NotificationPreferencesDialog } from '@/components/notifications/NotificationPreferencesDialog';
import { useNotificationWebSocket } from '@/hooks/use-notification-websocket';
import { StatStrip } from '@/components/shared/StatStrip';
import { QueuePageShell } from '@/components/shared/QueuePageShell';
import { ListRowCard } from '@/components/shared/ListRowCard';
import { EmptyState } from '@/components/shared/EmptyState';
import { getPriorityBadgeVariant } from '@/lib/status-badge';
import { appType } from '@/lib/app-type';
import { cn } from '@/lib/utils';

const STATUS_FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'unread', label: 'Unread' },
  { value: 'read', label: 'Read' },
  { value: 'archived', label: 'Archived' },
] as const;

type StatusFilter = (typeof STATUS_FILTERS)[number]['value'];

export default function NotificationsPage() {
  const router = useRouter();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [preferencesOpen, setPreferencesOpen] = useState(false);

  const loadNotifications = useCallback(async () => {
    try {
      setLoading(true);
      const params: { status?: string; search?: string } = {};
      if (statusFilter !== 'all') params.status = statusFilter;
      if (debouncedSearch) params.search = debouncedSearch;
      const data = await getNotifications(params);
      setNotifications(Array.isArray(data) ? data : []);
    } catch (error: unknown) {
      logError('Failed to load notifications', error);
      toast.error('Failed to load notifications');
      setNotifications([]);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, debouncedSearch]);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(searchQuery.trim()), 350);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  const handleSocketNotification = useCallback(() => {
    void loadNotifications();
  }, [loadNotifications]);

  useNotificationWebSocket({ onNotification: handleSocketNotification });

  const handleMarkRead = async (notification: Notification) => {
    try {
      await markNotificationAsRead(notification.id);
      await loadNotifications();
    } catch (_error: unknown) {
      toast.error('Failed to mark notification as read');
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await markAllNotificationsAsRead();
      await loadNotifications();
      toast.success('All notifications marked as read');
    } catch (_error: unknown) {
      toast.error('Failed to mark all as read');
    }
  };

  const handleArchive = async (notification: Notification) => {
    try {
      await markNotificationAsArchived(notification.id);
      await loadNotifications();
      toast.success('Notification archived');
    } catch (_error: unknown) {
      toast.error('Failed to archive notification');
    }
  };

  const handleClick = async (notification: Notification) => {
    if (notification.status === 'unread') {
      await handleMarkRead(notification);
    }

    if (notification.actionUrl) {
      if (notification.actionUrl.startsWith('http')) {
        window.open(notification.actionUrl, '_blank');
      } else {
        router.push(notification.actionUrl);
      }
    }
  };

  const unreadCount = notifications.filter((notification) => notification.status === 'unread').length;
  const readCount = notifications.filter((notification) => notification.status === 'read').length;
  const archivedCount = notifications.filter((notification) => notification.status === 'archived').length;

  const emptyMessage =
    statusFilter === 'unread'
      ? "You're all caught up — nothing unread."
      : statusFilter === 'archived'
        ? 'Archived notifications will collect here.'
        : debouncedSearch
          ? 'No notifications match this search.'
          : 'Notifications about your correspondence and system alerts will appear here.';

  return (
    <>
      <QueuePageShell
        title="Notifications"
        subtitle="Correspondence, minutes and system alerts addressed to you."
        actions={
          <>
            <Button
              variant="outline"
              size="compact"
              onClick={() => setPreferencesOpen(true)}
            >
              <Settings className="h-3.5 w-3.5" />
              Preferences
            </Button>
            {unreadCount > 0 ? (
              <Button size="compact" onClick={handleMarkAllRead}>
                <CheckCheck className="h-3.5 w-3.5" />
                Mark all read
              </Button>
            ) : null}
          </>
        }
        stats={
          <StatStrip
            items={[
              { key: 'total', label: 'Total', value: notifications.length },
              { key: 'unread', label: 'Unread', value: unreadCount },
              { key: 'read', label: 'Read', value: readCount },
              { key: 'archived', label: 'Archived', value: archivedCount },
            ]}
          />
        }
      >
        <div className="rounded-xl bg-muted/30 p-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] max-w-sm flex-1">
              <Search
                className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                placeholder="Search notifications"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                className="h-8 pl-8 text-xs"
                aria-label="Search notifications"
              />
            </div>
            <SegmentedControl
              value={statusFilter}
              onValueChange={(value) => setStatusFilter(value)}
              options={STATUS_FILTERS.map((filter) => ({ ...filter }))}
              ariaLabel="Filter notifications by status"
              tone="quiet"
              size="sm"
              className="sm:ml-auto sm:w-auto"
            />
          </div>
        </div>

        {loading ? (
          <div className="space-y-2">
            {[1, 2, 3].map((index) => (
              <div key={index} className="flex gap-3 rounded-xl border border-border/60 p-3">
                <Skeleton className="h-2 w-2 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3 w-1/3" />
                  <Skeleton className="h-3 w-3/4" />
                </div>
              </div>
            ))}
          </div>
        ) : notifications.length === 0 ? (
          <EmptyState
            icon="inbox"
            title="No notifications"
            message={emptyMessage}
            variant="muted"
          />
        ) : (
          <div className="space-y-2">
            {notifications.map((notification) => {
              const unread = notification.status === 'unread';
              return (
                <ListRowCard
                  key={notification.id}
                  density="compact"
                  onRowClick={() => void handleClick(notification)}
                  className={cn(
                    unread && 'border-l-2 border-l-primary bg-primary/5',
                  )}
                  leading={
                    <span
                      className={cn(
                        'mt-1.5 h-2 w-2 shrink-0 rounded-full',
                        unread ? 'bg-primary' : 'bg-transparent',
                      )}
                      aria-hidden="true"
                    />
                  }
                  actions={
                    <>
                      {unread ? (
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          aria-label={`Mark "${notification.title}" as read`}
                          onClick={(event) => {
                            event.stopPropagation();
                            void handleMarkRead(notification);
                          }}
                        >
                          <Check className="h-3.5 w-3.5" />
                        </Button>
                      ) : null}
                      {notification.status !== 'archived' ? (
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          aria-label={`Archive "${notification.title}"`}
                          onClick={(event) => {
                            event.stopPropagation();
                            void handleArchive(notification);
                          }}
                        >
                          <Archive className="h-3.5 w-3.5" />
                        </Button>
                      ) : null}
                    </>
                  }
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={getPriorityBadgeVariant(notification.priority)}
                      className="h-5 px-1.5 text-[10px] capitalize"
                    >
                      {notification.priority}
                    </Badge>
                    <Badge variant="outline" className="h-5 px-1.5 text-[10px] capitalize">
                      {notification.notificationType.replace(/_/g, ' ')}
                    </Badge>
                    <span className={cn(appType.meta, 'ml-auto')}>
                      {formatDateTime(notification.createdAt)}
                    </span>
                  </div>
                  <p className={cn(appType.itemTitle, 'mt-1 line-clamp-1')}>
                    {notification.title}
                  </p>
                  <p className={cn(appType.meta, 'line-clamp-2')}>{notification.message}</p>
                  {notification.actionUrl ? (
                    <span className={cn(appType.caption, 'mt-1 inline-flex items-center gap-1 text-primary-text')}>
                      <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      Open
                    </span>
                  ) : null}
                </ListRowCard>
              );
            })}
          </div>
        )}
      </QueuePageShell>

      <NotificationPreferencesDialog open={preferencesOpen} onOpenChange={setPreferencesOpen} />
    </>
  );
}
