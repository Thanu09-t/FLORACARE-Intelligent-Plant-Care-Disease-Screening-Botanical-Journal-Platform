/**
 * FLORACARE In-Website Notification Center & Browser Alert Bridge
 * Renders a live notification bell in the header for authenticated users,
 * polls periodically when visible, and prevents duplicate browser notifications.
 */

import {
  checkRemindersNow,
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "./api.js";
import { formatShortDate } from "./plant-formatters.js";
import { dispatchBrowserNotification, getNotificationCapability } from "./notifications.js";
import { setButtonLoading, showToast } from "./ui.js";

const DELIVERED_STORAGE_KEY = "floracare_delivered_browser_notifs";
const LAST_CHECK_STORAGE_KEY = "floracare_last_due_check_ms";
const memoryDeliveredIds = new Set();
let pollTimer = null;

function getDeliveredSet() {
  try {
    const raw = window.sessionStorage?.getItem(DELIVERED_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        parsed.forEach((id) => memoryDeliveredIds.add(id));
      }
    }
  } catch {
    // Fallback to in-memory set
  }
  return memoryDeliveredIds;
}

function markBrowserDelivered(notifId) {
  const delivered = getDeliveredSet();
  delivered.add(notifId);
  try {
    window.sessionStorage?.setItem(
      DELIVERED_STORAGE_KEY,
      JSON.stringify(Array.from(delivered).slice(-120))
    );
  } catch {
    // Ignore storage quota errors
  }
}

async function runThrottledDueCheck({ force = false } = {}) {
  const now = Date.now();
  try {
    const lastRun = Number(window.sessionStorage?.getItem(LAST_CHECK_STORAGE_KEY) || "0");
    if (!force && lastRun && now - lastRun < 30000) {
      return;
    }
    window.sessionStorage?.setItem(LAST_CHECK_STORAGE_KEY, String(now));
  } catch {
    // Proceed cleanly without sessionStorage throttle
  }
  await checkRemindersNow().catch(() => null);
}

function pageHref(filename) {
  const inPagesDir = window.location.pathname.includes("/pages/");
  return inPagesDir ? `./${filename}` : `./pages/${filename}`;
}

export function mountNotificationCenter(user) {
  const navActions = document.querySelector(".nav-actions");
  if (!navActions || document.querySelector("[data-notif-bell-wrap]")) {
    return;
  }

  const wrap = document.createElement("div");
  wrap.className = "notif-bell-wrap";
  wrap.setAttribute("data-notif-bell-wrap", "");

  const bellBtn = document.createElement("button");
  bellBtn.type = "button";
  bellBtn.className = "notif-bell-btn";
  bellBtn.setAttribute("aria-label", "Open care notifications");
  bellBtn.setAttribute("aria-expanded", "false");
  bellBtn.innerHTML = `
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/>
      <path d="M13.7 21a2 2 0 0 1-3.4 0"/>
    </svg>
  `;

  const badge = document.createElement("span");
  badge.className = "notif-count-badge";
  badge.hidden = true;
  bellBtn.appendChild(badge);

  const dropdown = document.createElement("div");
  dropdown.className = "notif-dropdown";
  dropdown.hidden = true;

  const head = document.createElement("div");
  head.className = "notif-dropdown__head";

  const headTitle = document.createElement("strong");
  headTitle.className = "text-sm";
  headTitle.style.color = "var(--color-evergreen)";
  headTitle.textContent = "Notifications";

  const headActions = document.createElement("div");
  headActions.className = "cluster";

  const checkBtn = document.createElement("button");
  checkBtn.type = "button";
  checkBtn.className = "btn btn--sage btn--sm";
  checkBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Check Now</span>';

  const markAllBtn = document.createElement("button");
  markAllBtn.type = "button";
  markAllBtn.className = "btn btn--ghost btn--sm";
  markAllBtn.textContent = "Mark all read";

  headActions.append(checkBtn, markAllBtn);
  head.append(headTitle, headActions);

  const list = document.createElement("div");
  list.className = "notif-dropdown__list";

  dropdown.append(head, list);
  wrap.append(bellBtn, dropdown);
  navActions.prepend(wrap);

  const refreshNotifications = async ({ triggerBrowserForNew = false } = {}) => {
    try {
      const data = await fetchNotifications(false);
      badge.textContent = data.unread_count > 99 ? "99+" : String(data.unread_count);
      badge.hidden = data.unread_count === 0;

      const delivered = getDeliveredSet();
      list.replaceChildren();
      if (data.items.length === 0) {
        const empty = document.createElement("div");
        empty.className = "notif-item";
        const p = document.createElement("span");
        p.className = "text-sm";
        p.textContent = "No care notifications yet.";
        empty.appendChild(p);
        list.appendChild(empty);
      } else {
        data.items.forEach((item) => {
          if (
            triggerBrowserForNew &&
            !item.is_read &&
            !delivered.has(item.id)
          ) {
            markBrowserDelivered(item.id);
            const cap = getNotificationCapability();
            if (user.profile?.notify_browser && cap.permission === "granted") {
              dispatchBrowserNotification(item.title, { body: item.message });
            }
          }

          const row = document.createElement("div");
          row.className = `notif-item ${!item.is_read ? "notif-item--unread" : ""} ${
            item.kind === "overdue" ? "notif-item--overdue" : ""
          }`.trim();

          const top = document.createElement("div");
          top.className = "card__header";
          const title = document.createElement("strong");
          title.className = "text-sm";
          title.style.color = "var(--color-evergreen)";
          title.textContent = item.title;

          const kindPill = document.createElement("span");
          kindPill.className = `badge ${
            item.kind === "overdue"
              ? "badge--terracotta"
              : item.kind === "adaptive"
              ? "badge--forest"
              : "badge--sage"
          }`;
          kindPill.textContent =
            item.kind === "overdue"
              ? "Overdue"
              : item.kind === "adaptive"
              ? "Smart Alert"
              : "Reminder";
          top.append(title, kindPill);

          const msg = document.createElement("p");
          msg.className = "caption";
          msg.style.color = "var(--color-text-secondary)";
          msg.textContent = item.message;

          const bottom = document.createElement("div");
          bottom.className = "card__header";
          const timeEl = document.createElement("span");
          timeEl.className = "caption";
          timeEl.textContent = formatShortDate(item.created_at);

          const itemBtns = document.createElement("div");
          itemBtns.className = "cluster";
          if (item.plant_id) {
            const viewLink = document.createElement("a");
            viewLink.className = "text-link caption";
            viewLink.href = `${pageHref("plant-profile.html")}?id=${item.plant_id}`;
            viewLink.textContent = "Open plant";
            itemBtns.appendChild(viewLink);
          }
          if (!item.is_read) {
            const readBtn = document.createElement("button");
            readBtn.type = "button";
            readBtn.className = "btn btn--ghost btn--sm";
            readBtn.textContent = "Mark read";
            readBtn.addEventListener("click", async () => {
              await markNotificationRead(item.id);
              await refreshNotifications();
            });
            itemBtns.appendChild(readBtn);
          }

          bottom.append(timeEl, itemBtns);
          row.append(top, msg, bottom);
          list.appendChild(row);
        });
      }

    } catch {
      // Quietly ignore transient network drops during background polling
    }
  };

  bellBtn.addEventListener("click", async () => {
    const opening = dropdown.hidden;
    dropdown.hidden = !opening;
    bellBtn.setAttribute("aria-expanded", String(opening));
    if (opening) {
      await refreshNotifications();
    }
  });

  document.addEventListener("click", (event) => {
    if (!wrap.contains(event.target) && !dropdown.hidden) {
      dropdown.hidden = true;
      bellBtn.setAttribute("aria-expanded", "false");
    }
  });

  checkBtn.addEventListener("click", async () => {
    setButtonLoading(checkBtn, true, "Checking...");
    try {
      const summary = await checkRemindersNow();
      await refreshNotifications({ triggerBrowserForNew: true });
      const totalNew = summary.notifications_created + summary.overdue_alerts_created;
      showToast(
        totalNew > 0
          ? `Created ${totalNew} reminder alert(s).`
          : "All due reminders are already up to date."
      );
    } catch (err) {
      showToast(err.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(checkBtn, false);
    }
  });

  markAllBtn.addEventListener("click", async () => {
    await markAllNotificationsRead();
    await refreshNotifications();
    showToast("All notifications marked as read.");
  });

  runThrottledDueCheck().then(() => refreshNotifications({ triggerBrowserForNew: true }));

  if (!pollTimer) {
    pollTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        runThrottledDueCheck({ force: true }).then(() =>
          refreshNotifications({ triggerBrowserForNew: true })
        );
      }
    }, 60000);
  }
}
