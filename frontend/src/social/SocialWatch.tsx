
import { useEffect, useState } from "react";

import type {
  SocialDashboard,
  SocialItem,
  SocialNotification,
  SocialSource,
} from "./types";

import "./social.css";


type Tab =
  | "feed"
  | "notifications"
  | "upcoming"
  | "sources";


type Props = {
  onUnreadChange?: (count: number) => void;
};


const API_BASE = "/api/social";

const REFRESH_INTERVAL = 30000;


const PLATFORM_LABELS: Record<string, string> = {
  youtube: "YouTube",
  x: "X",
  instagram: "Instagram",
  rss: "RSS",
  website: "Website",
};


const EVENT_LABELS: Record<string, string> = {
  new_video: "New Video",
  new_post: "New Post",
  scheduled_stream: "Scheduled Stream",
  schedule_changed: "Schedule Changed",
  stream_started: "Stream Started",
  stream_ended: "Stream Ended",
  content_updated: "Content Updated",
};


// ========================================
// API utility
// ========================================

async function request<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {

  const response = await fetch(
    `${API_BASE}${path}`,
    options,
  );

  if (!response.ok) {

    throw new Error(
      `Social Watch API error: ${response.status}`,
    );
  }

  return response.json() as Promise<T>;
}


// ========================================
// Formatting utilities
// ========================================

function formatDate(
  value: string | null | undefined,
): string {

  if (!value) return "Not available";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Not available";
  }

  return new Intl.DateTimeFormat(
    "en-US",
    {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short",
    },
  ).format(date);
}


function safeUrl(
  value: string | null | undefined,
): string | undefined {

  if (!value) return undefined;

  try {

    const url = new URL(value);

    if (
      url.protocol !== "https:" &&
      url.protocol !== "http:"
    ) {
      return undefined;
    }

    return url.href;

  } catch {

    return undefined;
  }
}


function PlatformBadge({
  platform,
}: {
  platform: string;
}) {

  return (
    <span className={`sw-platform sw-${platform}`}>
      {PLATFORM_LABELS[platform] ?? platform}
    </span>
  );
}


// ========================================
// Feed card
// ========================================

function FeedCard({
  item,
}: {
  item: SocialItem;
}) {

  const url = safeUrl(item.url);

  const thumbnail = safeUrl(
    item.thumbnail_url,
  );

  return (

    <article className="sw-card">

      <div className="sw-card-header">

        <PlatformBadge
          platform={item.platform}
        />

        <strong>{item.author}</strong>

        <span className="sw-muted sw-date">

          {formatDate(item.published_at)}

        </span>

      </div>

      <div className="sw-card-body">

        {thumbnail && (

          <img

            className="sw-thumbnail"

            src={thumbnail}

            alt="Video thumbnail"

            loading="lazy"

          />
        )}

        <div className="sw-card-text">

          {item.live_status !== "none" &&
           item.live_status !== "unknown" && (

            <span
              className={
                `sw-event sw-${item.live_status}`
              }
            >

              {item.live_status.toUpperCase()}

            </span>
          )}

          <h3>

            {item.title || "Public update"}

          </h3>

          {item.scheduled_at &&
           item.live_status === "upcoming" && (

            <div className="sw-schedule">

              Scheduled:
              {" "}
              {formatDate(item.scheduled_at)}

            </div>
          )}

          {item.started_at &&
           item.live_status === "live" && (

            <div className="sw-schedule">

              Started:
              {" "}
              {formatDate(item.started_at)}

            </div>
          )}

          {item.content && (

            <p className="sw-description">

              {item.content}

            </p>
          )}

        </div>

      </div>

      {url && (

        <div className="sw-card-footer">

          <a

            href={url}

            target="_blank"

            rel="noopener noreferrer"

          >

            View original ↗

          </a>

        </div>
      )}

    </article>
  );
}


// ========================================
// Notification card
// ========================================

function NotificationCard({

  item,

  onToggleRead,

  disabled,

}: {

  item: SocialNotification;

  onToggleRead: () => void;

  disabled: boolean;

}) {

  const isRead = Boolean(item.is_read);

  const url = safeUrl(item.url);

  return (

    <article
      className={
        `sw-card ${!isRead ? "sw-card-unread" : ""}`
      }
    >

      <div className="sw-card-header">

        <PlatformBadge
          platform={item.platform}
        />

        <strong>{item.author}</strong>

        <span className="sw-muted sw-date">

          {formatDate(item.created_at)}

        </span>

        {!isRead && (
          <span
            className="sw-unread-dot"
            aria-label="Unread"
          />
        )}

      </div>

      <span
        className={
          `sw-event sw-${item.event_type}`
        }
      >

        {EVENT_LABELS[item.event_type]
          ?? item.event_type}

      </span>

      <h3>

        {item.title || item.message}

      </h3>

      <p className="sw-muted">

        {item.message}

      </p>

      <div className="sw-card-footer">

        {url && (

          <a

            href={url}

            target="_blank"

            rel="noopener noreferrer"

          >

            View original ↗

          </a>
        )}

        <button

          className="sw-button"

          disabled={disabled}

          onClick={onToggleRead}

        >

          {isRead
            ? "Mark unread"
            : "Mark read"}

        </button>

      </div>

    </article>
  );
}


// ========================================
// Source status card
// ========================================

function SourceCard({
  source,
}: {
  source: SocialSource;
}) {

  const lastSuccess = source.last_success_at
    ? Date.parse(source.last_success_at)
    : NaN;

  const ageMinutes = Number.isFinite(lastSuccess)
    ? (Date.now() - lastSuccess) / 60000
    : Infinity;

  let status = "Disabled";

  if (source.enabled) {

    if (source.consecutive_failures > 0) {

      status = "Error";

    } else if (!source.initialized) {

      status = "Pending";

    } else if (
      ageMinutes >
      source.poll_interval_minutes * 2 + 5
    ) {

      status = "Stale";

    } else {

      status = "Healthy";
    }
  }

  return (

    <article className="sw-card">

      <div className="sw-card-header">

        <PlatformBadge
          platform={source.platform}
        />

        <strong>{source.name}</strong>

        <span
          className={
            `sw-health sw-health-${status.toLowerCase()}`
          }
        >

          {status}

        </span>

      </div>

      <p>{source.handle}</p>

      <div className="sw-source-details">

        <span>Polling interval</span>

        <span>
          {source.poll_interval_minutes} min
        </span>

        <span>Last attempt</span>

        <span>
          {formatDate(source.last_attempt_at)}
        </span>

        <span>Last successful check</span>

        <span>
          {formatDate(source.last_success_at)}
        </span>

        <span>Consecutive failures</span>

        <span>
          {source.consecutive_failures}
        </span>

      </div>

      {source.last_error && (

        <div className="sw-error">

          {source.last_error}

        </div>
      )}

    </article>
  );
}


// ========================================
// Main Social Watch page
// ========================================

export default function SocialWatch({

  onUnreadChange,

}: Props) {

  const [data, setData] =
    useState<SocialDashboard | null>(null);

  const [tab, setTab] =
    useState<Tab>("feed");

  const [platform, setPlatform] =
    useState("all");

  const [unreadOnly, setUnreadOnly] =
    useState(false);

  const [loading, setLoading] =
    useState(true);

  const [refreshing, setRefreshing] =
    useState(false);

  const [error, setError] =
    useState("");

  const [busy, setBusy] =
    useState(false);


  useEffect(() => {

    let disposed = false;

    let timer: number | undefined;

    const controller = new AbortController();

    async function refresh() {

      try {

        const result =
          await request<SocialDashboard>(
            "/dashboard",
            {
              signal: controller.signal,
            },
          );

        if (disposed) return;

        setData(result);

        onUnreadChange?.(
          result.unread_count,
        );

        setError("");

      } catch (err) {

        if (disposed) return;

        setError(
          err instanceof Error
            ? err.message
            : "Unable to load Social Watch.",
        );

      } finally {

        if (!disposed) {

          setLoading(false);

          timer = window.setTimeout(
            refresh,
            REFRESH_INTERVAL,
          );
        }
      }
    }

    refresh();

    return () => {

      disposed = true;

      controller.abort();

      if (timer !== undefined) {

        window.clearTimeout(timer);
      }
    };

  }, [onUnreadChange]);


  async function refreshNow() {

    setRefreshing(true);

    try {

      const result =
        await request<SocialDashboard>(
          "/dashboard",
        );

      setData(result);

      onUnreadChange?.(
        result.unread_count,
      );

      setError("");

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : "Refresh failed.",
      );

    } finally {

      setRefreshing(false);
    }
  }


  async function toggleRead(
    item: SocialNotification,
  ) {

    if (busy) return;

    setBusy(true);

    try {

      await request(
        `/notifications/${item.id}/read`,
        {

          method: "PATCH",

          headers: {
            "Content-Type": "application/json",
          },

          body: JSON.stringify({

            is_read: !Boolean(item.is_read),

          }),
        },
      );

      await refreshNow();

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : "Unable to update notification.",
      );

    } finally {

      setBusy(false);
    }
  }


  async function markAllRead() {

    if (busy) return;

    setBusy(true);

    try {

      await request(
        "/notifications/read-all",
        {
          method: "POST",
        },
      );

      await refreshNow();

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : "Unable to mark notifications.",
      );

    } finally {

      setBusy(false);
    }
  }


  const matchesPlatform = (
    item: { platform: string },
  ) => (

    platform === "all" ||
    item.platform === platform
  );


  const feed = data?.feed.filter(
    matchesPlatform,
  ) ?? [];


  const notifications =
    data?.notifications.filter(
      (item) =>

        matchesPlatform(item) &&

        (
          !unreadOnly ||
          !Boolean(item.is_read)
        ),
    ) ?? [];


  const upcoming =
    data?.upcoming.filter(
      matchesPlatform,
    ) ?? [];


  const sources =
    data?.sources.filter(
      matchesPlatform,
    ) ?? [];


  const tabs: {
    id: Tab;
    label: string;
  }[] = [

    { id: "feed", label: "Feed" },

    {
      id: "notifications",
      label: "Notifications",
    },

    {
      id: "upcoming",
      label: "Upcoming",
    },

    {
      id: "sources",
      label: "Sources",
    },
  ];


  return (

    <section className="sw-page">

      <div className="sw-container">

        <header className="sw-header">

          <div>

            <h1>Social Watch</h1>

            <p>
              Public updates & livestreams
            </p>

          </div>

          <button

            className="sw-button"

            disabled={refreshing || busy}

            onClick={refreshNow}

          >

            {refreshing
              ? "Refreshing..."
              : "↻ Refresh"}

          </button>

        </header>

        {error && (

          <div role="alert" className="sw-error">

            {error}

          </div>
        )}

        {data && (

          <div className="sw-stats">

            <div className="sw-stat">

              <span>Unread</span>

              <strong className="sw-accent">

                {data.unread_count}

              </strong>

            </div>

            <div className="sw-stat">

              <span>Sources</span>

              <strong>

                {data.enabled_sources}

              </strong>

            </div>

            <div className="sw-stat">

              <span>Upcoming</span>

              <strong>

                {data.upcoming_count}

              </strong>

            </div>

            <div className="sw-stat">

              <span>Live Now</span>

              <strong>

                {data.live_count}

              </strong>

            </div>

          </div>
        )}

        <nav className="sw-tabs">

          {tabs.map((item) => (

            <button

              key={item.id}

              className={
                `sw-tab ${
                  tab === item.id
                    ? "sw-tab-active"
                    : ""
                }`
              }

              onClick={() => setTab(item.id)}

            >

              {item.label}

              {item.id === "notifications" &&
               Boolean(data?.unread_count) && (

                <span className="sw-count">

                  {data?.unread_count}

                </span>
              )}

            </button>
          ))}

        </nav>

        <div className="sw-toolbar">

          <select

            aria-label="Filter by platform"

            value={platform}

            onChange={(event) =>
              setPlatform(event.target.value)
            }

          >

            <option value="all">
              All platforms
            </option>

            <option value="youtube">
              YouTube
            </option>

            <option value="x">X</option>

            <option value="instagram">
              Instagram
            </option>

          </select>

          {tab === "notifications" && (

            <>

              <label className="sw-checkbox">

                <input

                  type="checkbox"

                  checked={unreadOnly}

                  onChange={(event) =>
                    setUnreadOnly(
                      event.target.checked,
                    )
                  }

                />

                Unread only

              </label>

              <button

                className="sw-button"

                disabled={
                  busy ||
                  !data?.unread_count
                }

                onClick={markAllRead}

              >

                Mark all read

              </button>

            </>
          )}

        </div>

        {loading && !data && (

          <div className="sw-empty">

            Loading Social Watch...

          </div>
        )}

        {!loading && data && (

          <div className="sw-feed">

            {tab === "feed" && (

              feed.length > 0

                ? feed.map((item) => (

                    <FeedCard

                      key={item.id}

                      item={item}

                    />
                  ))

                : (
                    <div className="sw-empty">

                      No public updates found.

                    </div>
                  )
            )}

            {tab === "notifications" && (

              notifications.length > 0

                ? notifications.map(
                    (item) => (

                      <NotificationCard

                        key={item.id}

                        item={item}

                        disabled={busy || refreshing}

                        onToggleRead={() =>
                          toggleRead(item)
                        }

                      />
                    )
                  )

                : (
                    <div className="sw-empty">

                      No matching notifications.

                    </div>
                  )
            )}

            {tab === "upcoming" && (

              upcoming.length > 0

                ? upcoming.map((item) => (

                    <FeedCard

                      key={item.id}

                      item={item}

                    />
                  ))

                : (
                    <div className="sw-empty">

                      No upcoming or active
                      livestreams.

                    </div>
                  )
            )}

            {tab === "sources" && (

              sources.length > 0

                ? sources.map((source) => (

                    <SourceCard

                      key={source.id}

                      source={source}

                    />
                  ))

                : (
                    <div className="sw-empty">

                      No configured sources.

                    </div>
                  )
            )}

          </div>
        )}

        <footer className="sw-page-footer">

          CyberMiyako · Social Watch

          <span>

            Automatically refreshes every
            {" "}
            {REFRESH_INTERVAL / 1000} seconds

          </span>

        </footer>

      </div>

    </section>
  );
}
