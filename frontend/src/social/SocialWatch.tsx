import { useDesktopAlertSettings } from "./desktopAlerts";
import MediaGallery from "./MediaGallery";
import { useEffect, useMemo, useState } from "react";

import SourceAvatar from "./SourceAvatar";

import type {
  SocialDashboard,
  SocialItem,
  SocialNotification,
  SocialSource,
} from "./types";

import "./social.css";


// ========================================
// Types
// ========================================

type Tab =
  | "feed"
  | "notifications"
  | "upcoming"
  | "sources";

type Props = {
  onUnreadChange?: (count: number) => void;
};

type NotificationSourceReference =
  SocialNotification & {
    source_id?: string | null;
    item_id?: string | number | null;
  };


// ========================================
// Constants
// ========================================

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


function normalizeIdentity(
  value: string | null | undefined,
): string {

  return (value ?? "")
    .trim()
    .replace(/^@/, "")
    .toLowerCase();
}


// ========================================
// Platform badge
// ========================================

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
// Shared source identity
// ========================================

function SourceIdentity({
  sourceId,
  author,
  handle,
  platform,
  size = 44,
}: {
  sourceId?: string | null;
  author: string;
  handle?: string | null;
  platform: string;
  size?: number;
}) {

  return (

    <div className="sw-source-identity">

      <SourceAvatar
        sourceId={sourceId ?? ""}
        author={author}
        platform={platform}
        size={size}
      />

      <div className="sw-source-identity-text">

        <strong className="sw-source-name">
          {author}
        </strong>

        {handle &&
         normalizeIdentity(handle) !==
         normalizeIdentity(author) && (

          <span className="sw-source-handle">
            {handle}
          </span>
        )}

      </div>

    </div>
  );
}


// ========================================
// Feed card
// ========================================

function FeedCard({
  item,
  source,
}: {
  item: SocialItem;
  source?: SocialSource;
}) {

  const url = safeUrl(item.url);

  const thumbnail = safeUrl(
    item.thumbnail_url,
  );

  const author =
    item.author ||
    source?.name ||
    "Unknown source";

  return (

    <article className="sw-card">

      <div className="sw-card-header">

        <SourceIdentity
          sourceId={item.source_id}
          author={author}
          handle={source?.handle}
          platform={item.platform}
          size={44}
        />

        <PlatformBadge
          platform={item.platform}
        />

        <span className="sw-muted sw-date">
          {formatDate(item.published_at)}
        </span>

      </div>

      <div className="sw-card-body">

        {thumbnail && item.platform !== "x" && (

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

          {item.title && <h3>{item.title}</h3>}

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
          <MediaGallery key={item.id} media={item.media} originalUrl={url || ""} />
          {item.references?.map((reference) => (
            <div className="sw-reference" key={reference.id}>
              <small>Referenced post</small>
              <p>{reference.text}</p>
              <a href={`https://x.com/i/web/status/${encodeURIComponent(reference.id)}`} target="_blank" rel="noopener noreferrer">View referenced post</a>
            </div>
          ))}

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
  source,
  onToggleRead,
  disabled,
}: {
  item: SocialNotification;
  source?: SocialSource;
  onToggleRead: () => void;
  disabled: boolean;
}) {

  const isRead = Boolean(item.is_read);

  const url = safeUrl(item.url);

  const author =
    item.author ||
    source?.name ||
    "Unknown source";

  const sourceId =
    (item as NotificationSourceReference).source_id ||
    source?.id;

  return (

    <article
      className={
        `sw-card ${!isRead ? "sw-card-unread" : ""}`
      }
    >

      <div className="sw-card-header">

        <SourceIdentity
          sourceId={sourceId}
          author={author}
          handle={source?.handle}
          platform={item.platform}
          size={44}
        />

        <PlatformBadge
          platform={item.platform}
        />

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

        <SourceIdentity
          sourceId={source.id}
          author={source.name}
          handle={source.handle}
          platform={source.platform}
          size={48}
        />

        <PlatformBadge
          platform={source.platform}
        />

        <span
          className={
            `sw-health sw-health-${status.toLowerCase()}`
          }
        >
          {status}
        </span>

      </div>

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


type DateFieldProps = {
    label: string;
    value: string;
    onChange: (value: string) => void;
};

function DateField({
    label,
    value,
    onChange
}: DateFieldProps) {

    const displayValue = value
        ? value.replace(/-/g, "/")
        : "yyyy/mm/dd";

    return (
        <label className="sw-date-field">

            <span>{label}</span>

            <span className="sw-date-input-wrapper">

                <span
                    className="sw-date-display"
                    aria-hidden="true"
                >
                    {displayValue}
                </span>

                <span
                    className="sw-date-calendar-icon"
                    aria-hidden="true"
                >
                    ▦
                </span>

                <input
                    type="date"
                    aria-label={label}
                    value={value}
                    onChange={e => onChange(e.target.value)}
                    onClick={e => {
                        try {
                            e.currentTarget.showPicker?.();
                        } catch {
                            // Use the native date input as fallback.
                        }
                    }}
                />

            </span>

        </label>
    );
}

// ========================================
// Main Social Watch page
// ========================================

export default function SocialWatch({
  onUnreadChange,
}: Props) {

  const alerts = useDesktopAlertSettings();
  const [query,setQuery] = useState("");
  const [sourceFilter,setSourceFilter] = useState("");
  const [dateFrom,setDateFrom] = useState("");
  const [dateTo,setDateTo] = useState("");
  const [eventType,setEventType] = useState("");
  const [page,setPage] = useState(0);
  const [filteredFeed,setFilteredFeed] = useState<SocialItem[]>([]);
  const [feedBusy,setFeedBusy] = useState(true);
  const [feedError,setFeedError] = useState("");
  const PAGE_SIZE = 30;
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


  // ========================================
  // Source lookup
  // ========================================

  const sourceMap = useMemo(() => {

    const map = new Map<string, SocialSource>();

    for (const source of data?.sources ?? []) {

      map.set(
        String(source.id),
        source,
      );
    }

    return map;

  }, [data?.sources]);


  // ========================================
  // Social item lookup
  // ========================================

  const itemMap = useMemo(() => {

    const map = new Map<string, SocialItem>();

    for (const item of data?.feed ?? []) {

      map.set(
        String(item.id),
        item,
      );
    }

    for (const item of data?.upcoming ?? []) {

      map.set(
        String(item.id),
        item,
      );
    }

    return map;

  }, [data?.feed, data?.upcoming]);


  // ========================================
  // Resolve notification source
  // ========================================

  function resolveNotificationSource(
    notification: SocialNotification,
  ): SocialSource | undefined {

    const reference =
      notification as NotificationSourceReference;

    // Priority 1: Source ID returned by backend

    if (reference.source_id) {

      return sourceMap.get(
        String(reference.source_id),
      );
    }


    // Priority 2: Linked social item

    if (reference.item_id != null) {

      const linkedItem = itemMap.get(
        String(reference.item_id),
      );

      if (linkedItem) {

        return sourceMap.get(
          String(linkedItem.source_id),
        );
      }
    }


    // Priority 3: Exact platform and author match

    const author = normalizeIdentity(
      notification.author,
    );

    if (!author) {
      return undefined;
    }

    const matches = (data?.sources ?? []).filter(
      (source) => (

        source.platform === notification.platform &&

        (
          normalizeIdentity(source.name) === author ||
          normalizeIdentity(source.handle) === author
        )
      ),
    );

    // Avoid assigning an incorrect avatar
    // when multiple sources have the same name.

    return matches.length === 1
      ? matches[0]
      : undefined;
  }


  // ========================================
  // Automatic refresh
  // ========================================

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


  // ========================================
  // Manual refresh
  // ========================================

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


  // ========================================
  // Toggle notification read status
  // ========================================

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


  // ========================================
  // Mark all notifications as read
  // ========================================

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


  // ========================================
  // Platform filtering
  // ========================================

  const matchesPlatform = (
    item: { platform: string },
  ) => (

    platform === "all" ||
    item.platform === platform
  );


  useEffect(() => {
    if (tab !== "feed") return;
    const controller = new AbortController();
    setFeedBusy(true);
    setFeedError("");
    const params = new URLSearchParams({limit:String(PAGE_SIZE),offset:String(page*PAGE_SIZE)});
    if (platform !== "all") params.set("platform",platform);
    if (sourceFilter) params.set("source_id",sourceFilter);
    if (query.trim()) params.set("q",query.trim());
    if (dateFrom) params.set("date_from",dateFrom);
    if (dateTo) params.set("date_to",dateTo);
    if (eventType) params.set("event_type",eventType);
    const timer = window.setTimeout(() => {
      request<SocialItem[]>("/feed?"+params,{signal:controller.signal}).then(items => {
        if (!controller.signal.aborted) setFilteredFeed(items);
      }).catch(err => {
        if (!controller.signal.aborted) setFeedError(err.message);
      }).finally(() => {
        if (!controller.signal.aborted) setFeedBusy(false);
      });
    },250);
    return () => { controller.abort(); window.clearTimeout(timer); };
  },[tab,platform,sourceFilter,query,dateFrom,dateTo,eventType,page,data]);
  const feed = filteredFeed;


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

    {
      id: "feed",
      label: "Feed",
    },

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


  // ========================================
  // Page rendering
  // ========================================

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


        {/* Error message */}

        {error && (

          <div role="alert" className="sw-error">
            {error}
          </div>
        )}


        {/* Dashboard statistics */}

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


        {/* Navigation tabs */}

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


        {/* Filter toolbar */}

        <div className="sw-toolbar">

          <select
            aria-label="Filter by platform"
            value={platform}
            onChange={(event) =>
              { setPlatform(event.target.value); setSourceFilter(""); setPage(0); }
            }
          >

            <option value="all">
              All platforms
            </option>

            <option value="youtube">
              YouTube
            </option>

            <option value="x">
              X
            </option>

            <option value="instagram">
              Instagram
            </option>

          </select>

          {tab === "feed" && <>
            <input aria-label="Search posts" placeholder="Search posts" value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}}/>
            <select aria-label="Filter by account" value={sourceFilter} onChange={e=>{setSourceFilter(e.target.value);setPage(0);}}>
              <option value="">All accounts</option>
              {sources.map(s=><option key={s.id} value={s.id}>{s.name} · {s.platform}</option>)}
            </select>
            <select aria-label="Filter by event type" value={eventType} onChange={e=>{setEventType(e.target.value);setPage(0);}}>
              <option value="">All event types</option>
              {Object.entries({...EVENT_LABELS,livestream:"Announced livestream",concert:"Concert",release:"Release",merchandise:"Merchandise"}).map(([value,label])=><option key={value} value={value}>{label}</option>)}
            </select>
            <DateField
              label="From (UTC)"
              value={dateFrom}
              onChange={value => {
              setDateFrom(value);
              setPage(0);
              }}
            />

            <DateField
              label="To (UTC)"
              value={dateTo}
              onChange={value => {
                setDateTo(value);
                setPage(0);
              }}
            />
            <button className="sw-button" onClick={()=>{setQuery("");setSourceFilter("");setDateFrom("");setDateTo("");setEventType("");setPage(0);}}>Clear filters</button>
          </>}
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


        {/* Loading state */}

        {loading && !data && (

          <div className="sw-empty">
            Loading Social Watch...
          </div>
        )}


        {/* Main content */}

        {!loading && data && (

          <div className="sw-feed">


            {/* Feed */}

            {tab === "feed" && (

              feedBusy ? <div className="sw-empty">Loading posts...</div> : feedError ? <div className="sw-error">{feedError}</div> : feed.length > 0

                ? feed.map((item) => (

                    <FeedCard
                      key={item.id}
                      item={item}
                      source={sourceMap.get(
                        String(item.source_id),
                      )}
                    />
                  ))

                : (

                    <div className="sw-empty">
                      No public updates found.
                    </div>
                  )
            )}


            {tab === "feed" && !feedBusy && !feedError && <div className="sw-toolbar">
              <button className="sw-button" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button>
              <span>Page {page+1}</span>
              <button className="sw-button" disabled={feed.length<PAGE_SIZE} onClick={()=>setPage(p=>p+1)}>Next</button>
            </div>}
            {/* Notifications */}

            {tab === "notifications" && (

              notifications.length > 0

                ? notifications.map((item) => (

                    <NotificationCard
                      key={item.id}
                      item={item}
                      source={
                        resolveNotificationSource(item)
                      }
                      disabled={busy || refreshing}
                      onToggleRead={() =>
                        toggleRead(item)
                      }
                    />
                  ))

                : (

                    <div className="sw-empty">
                      No matching notifications.
                    </div>
                  )
            )}


            {/* Upcoming livestreams */}

            {tab === "upcoming" && (

              upcoming.length > 0

                ? upcoming.map((item) => (

                    <div key={item.id}><FeedCard
                      item={item}
                      source={sourceMap.get(
                        String(item.source_id),
                      )}
                    />
                    {data?.events?.filter(e => e.youtube_item_id === item.id).map(e => <div className="sw-reference" key={e.event_key}>
                      <strong>Related announcements</strong>
                      {e.schedule_conflict && <p>Schedule differs from YouTube. Check original sources.</p>}
                      {e.sources?.map(s => <div key={s.url}><a href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.author} · View source</a></div>)}
                    </div>)}
                    </div>
                  ))

                : (

                    <div className="sw-empty">

                      No upcoming or active
                      livestreams.

                    </div>
                  )
            )}


            {tab === "upcoming" && (platform === "all" || platform === "x") && (
              <section>
                <h3>Announced Events</h3>
                {!data?.events?.some(event => !upcoming.some(item => item.id === event.youtube_item_id)) && <div className="sw-empty">No upcoming announced events.</div>}
                {data?.events?.filter(event => !upcoming.some(item => item.id === event.youtube_item_id)).map(event => (
                  <article className="sw-card" key={event.event_key}>
                    <div className="sw-card-header">
                      <strong>{event.title}</strong>
                      <span className="sw-health sw-health-stale">Extracted</span>
                    </div>
                    <div>{formatDate(event.scheduled_at)}</div>
                    <p className="sw-description">{event.evidence_text}</p>
                    {event.schedule_conflict && <p>Conflicting announcement times. Check original sources.</p>}
                    {event.sources?.map(s => <div key={s.url}><a href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.author} · View source</a></div>)}
                  </article>
                ))}
              </section>
            )}
            {tab === "sources" && <article className="sw-card">
              <strong>Desktop notifications</strong>
              <p className="sw-muted">Important livestream updates while this application is open.</p>
              <button className="sw-button" disabled={alerts.busy || !alerts.supported} onClick={()=>void alerts.toggle()}>{alerts.active ? "Disable desktop alerts" : "Enable desktop alerts"}</button>
              <p>{alerts.supported ? alerts.message : "Desktop notifications are unavailable in this browser."}</p>
            </article>}
            {tab === "sources" && data?.worker && (
              <article className="sw-card">
                <div className="sw-card-header">
                  <strong>Social Watch Worker</strong>
                  <span className="sw-worker-state">{data.worker.status}</span>
                </div>
                <div className="sw-muted">Last heartbeat: {data.worker.heartbeat_age_seconds == null ? "Never" : `${data.worker.heartbeat_age_seconds}s ago`}</div>
              </article>
            )}
            {/* Monitored sources */}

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


        {/* Footer */}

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