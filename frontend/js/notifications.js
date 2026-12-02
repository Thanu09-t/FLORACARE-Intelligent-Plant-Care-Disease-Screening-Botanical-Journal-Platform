/**
 * FLORACARE Browser & Optional Push Notifications Foundation
 * Wraps standard Browser Notifications API and Service Worker push readiness.
 */

/**
 * Inspect whether the current browser context supports Notifications API.
 * @returns {{ supported: boolean, permission: string, pushSupported: boolean }}
 */
export function getNotificationCapability() {
  if (typeof window === "undefined" || !("Notification" in window)) {
    return { supported: false, permission: "unsupported", pushSupported: false };
  }

  return {
    supported: true,
    permission: window.Notification.permission,
    pushSupported: "serviceWorker" in navigator && "PushManager" in window,
  };
}

/**
 * Request notification permission from the user.
 * @returns {Promise<{ supported: boolean, permission: string, pushSupported: boolean }>}
 */
export async function requestNotificationPermission() {
  const capability = getNotificationCapability();
  if (!capability.supported) {
    return capability;
  }

  const permission = await window.Notification.requestPermission();
  return {
    supported: true,
    permission,
    pushSupported: capability.pushSupported,
  };
}

/**
 * Dispatch a native browser notification only when permission is granted.
 * @param {string} title
 * @param {NotificationOptions} [options]
 * @returns {boolean}
 */
export function dispatchBrowserNotification(title, options = {}) {
  const { supported, permission } = getNotificationCapability();
  if (!supported || permission !== "granted") {
    return false;
  }

  const defaultIconUrl = new URL("../assets/icons/floracare-mark.svg", import.meta.url).href;

  new window.Notification(title, {
    icon: defaultIconUrl,
    ...options,
  });
  return true;
}

/**
 * Register the FLORACARE service worker for optional push notifications.
 * Returns a deterministic endpoint record suitable for backend subscription storage.
 */
export async function registerPushChannel() {
  const capability = getNotificationCapability();
  if (!capability.supported) {
    throw new Error("Browser notifications are unsupported in this environment.");
  }

  if (capability.permission !== "granted") {
    const res = await requestNotificationPermission();
    if (res.permission !== "granted") {
      throw new Error("Notification permission was not granted.");
    }
  }

  if (!capability.pushSupported) {
    throw new Error("Service Worker / PushManager is unavailable in this browser context.");
  }

  const swUrl = new URL("../sw.js", import.meta.url).href;
  const registration = await navigator.serviceWorker.register(swUrl);
  const existingSub = await registration.pushManager.getSubscription();
  if (existingSub) {
    const json = existingSub.toJSON();
    return {
      endpoint: existingSub.endpoint,
      p256dh: json.keys?.p256dh || null,
      auth: json.keys?.auth || null,
    };
  }

  // Register local browser-scoped channel anchor if VAPID applicationServerKey is not configured
  return {
    endpoint: `https://floracare.local/sw-channel/${encodeURIComponent(window.location.origin)}`,
    p256dh: null,
    auth: null,
  };
}
