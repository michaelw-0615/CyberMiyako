
export type SocialPlatform =
  | "youtube"
  | "x"
  | "instagram"
  | "rss"
  | "website";


export type LiveStatus =
  | "none"
  | "upcoming"
  | "live"
  | "ended"
  | "unknown";


export interface SocialItem {
  media?: SocialMedia[];
  references?: SocialReference[];
  metadata?: Record<string, unknown>;

  id: number;

  source_id: string;

  platform: SocialPlatform;

  external_id: string;

  author: string;

  title: string;

  content: string;

  url: string;

  thumbnail_url: string | null;

  published_at: string | null;

  first_seen_at: string;

  last_seen_at: string;

  live_status: LiveStatus;

  scheduled_at: string | null;

  started_at: string | null;

  ended_at: string | null;

  revision: number;
}


export interface SocialNotification {

  id: number;

  item_id: number;

  platform: SocialPlatform;

  author: string;

  title: string;

  url: string;

  thumbnail_url: string | null;

  event_type: string;

  revision: number;

  message: string;

  details_json: string | null;

  created_at: string;

  is_read: number | boolean;

  read_at: string | null;
}


export interface SocialSource {

  id: string;

  platform: SocialPlatform;

  name: string;

  handle: string;

  category: string;

  enabled: boolean;

  initialized: boolean;

  poll_interval_minutes: number;

  last_attempt_at: string | null;

  last_success_at: string | null;

  consecutive_failures: number;

  last_error: string | null;
}


export interface SocialDashboard {
  worker?: WorkerState;
  events?: SocialEvent[];

  unread_count: number;

  enabled_sources: number;

  upcoming_count: number;

  live_count: number;

  feed: SocialItem[];

  notifications: SocialNotification[];

  upcoming: SocialItem[];

  sources: SocialSource[];
}

export interface SocialMedia {
  media_key?: string;
  type: string;
  url?: string | null;
  preview_image_url?: string | null;
  alt_text?: string | null;
}
export interface SocialReference { id: string; type: string; text?: string }
export interface WorkerState { status: string; heartbeat_age_seconds?: number }
export interface SocialEvent {
  event_key: string;
  youtube_item_id?: number | null;
  schedule_conflict?: boolean;
  sources?: {url:string; author:string}[];
  id: number;
  title: string;
  scheduled_at: string;
  evidence_text: string;
  source_url?: string;
}
