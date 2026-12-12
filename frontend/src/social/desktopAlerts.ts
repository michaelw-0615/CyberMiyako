import { useEffect, useState } from "react";

const KEY = "cybermiyako.desktopAlerts.v1";
type Reply = {cursor:number; alerts:{id:number; message:string; url:string; event_type:string}[]};
function enabled() { try { return localStorage.getItem(KEY) !== null; } catch { return false; } }
async function read(after?: number): Promise<Reply> {
  const r = await fetch("/api/social/desktop-alerts" + (after === undefined ? "" : "?after="+after));
  if (!r.ok) throw Error("Desktop alerts unavailable.");
  return r.json();
}
export function useDesktopAlerts() {
  useEffect(() => {
    let stopped = false, busy = false;
    async function poll() {
      if (busy || stopped || !enabled() || !("Notification" in window) || Notification.permission !== "granted") return;
      busy = true;
      try {
        // A shared browser lock prevents duplicate notifications across tabs when supported.
        const deliver = async () => {
          const raw = localStorage.getItem(KEY);
          if (raw === null || stopped) return;
          const after = Number(raw);
          if (!Number.isSafeInteger(after) || after < 0) return;
          const result = await read(after);
          if (stopped || localStorage.getItem(KEY) !== raw) return;
          for (const alert of result.alerts) {
            const n = new Notification("CyberMiyako · Social Watch", {body:alert.message, tag:"cyber-alert-"+alert.id});
            n.onclick = () => {
              try { const u = new URL(alert.url); if (u.protocol === "https:") window.open(u.href,"_blank","noopener,noreferrer"); } catch { /* Invalid URL */ }
              n.close();
            };
            localStorage.setItem(KEY,String(alert.id));
          }
          localStorage.setItem(KEY,String(result.cursor));
        };
        if (navigator.locks) await navigator.locks.request(KEY,deliver);
        else await deliver();
      } catch { /* Desktop alerts must not interrupt chat. */ }
      finally { busy = false; }
    }
    void poll();
    const timer = window.setInterval(poll,30000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, []);
}

export function useDesktopAlertSettings() {
  const [active,setActive] = useState(enabled);
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  const supported = typeof Notification !== "undefined" && window.isSecureContext;
  async function toggle() {
    if (active) { localStorage.removeItem(KEY); setActive(false); setMessage(""); return; }
    if (!supported) { setMessage("Desktop notifications require a supported secure browser."); return; }
    setBusy(true);
    try {
      if (await Notification.requestPermission() !== "granted") { setMessage("Notification permission was not granted."); return; }
      const result = await read();
      localStorage.setItem(KEY,String(result.cursor));
      setActive(true);
      setMessage("Desktop alerts enabled. Only new important notifications will be shown.");
    } catch { setMessage("Unable to enable desktop alerts."); }
    finally { setBusy(false); }
  }
  return {active,supported,message,busy,toggle};
}
