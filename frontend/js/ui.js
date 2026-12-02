/**
 * FLORACARE UI Helpers
 * Reusable button loading states, toast notifications, and clipboard utilities.
 */

let toastRegion = null;

function ensureToastRegion() {
  if (toastRegion && document.body.contains(toastRegion)) {
    return toastRegion;
  }

  toastRegion = document.querySelector("[data-toast-region]");
  if (!toastRegion) {
    toastRegion = document.createElement("div");
    toastRegion.className = "toast-region";
    toastRegion.setAttribute("data-toast-region", "");
    toastRegion.setAttribute("aria-live", "polite");
    toastRegion.setAttribute("aria-atomic", "true");
    document.body.appendChild(toastRegion);
  }
  return toastRegion;
}

/**
 * Display a non-intrusive toast message.
 * @param {string} message
 * @param {{ variant?: "forest" | "terracotta", durationMs?: number }} [options]
 */
export function showToast(message, options = {}) {
  const { variant = "forest", durationMs = 3600 } = options;
  const region = ensureToastRegion();

  const toast = document.createElement("div");
  toast.className = `toast ${variant === "terracotta" ? "toast--terracotta" : ""}`.trim();
  toast.setAttribute("role", "status");

  const text = document.createElement("span");
  text.textContent = message;

  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "toast__close";
  closeBtn.setAttribute("aria-label", "Dismiss notification");
  closeBtn.textContent = "×";

  const removeToast = () => {
    toast.remove();
  };

  closeBtn.addEventListener("click", removeToast);
  toast.append(text, closeBtn);
  region.appendChild(toast);

  if (durationMs > 0) {
    window.setTimeout(removeToast, durationMs);
  }
}

/**
 * Toggle loading state on a button that contains a `.btn__label` span.
 * Preserves exact original text and disabled attributes safely.
 * @param {HTMLButtonElement | null} button
 * @param {boolean} isLoading
 * @param {string} [loadingText]
 */
export function setButtonLoading(button, isLoading, loadingText = "Working...") {
  if (!button) return;

  const labelEl = button.querySelector(".btn__label");
  if (isLoading) {
    if (labelEl && !button.dataset.originalLabel) {
      button.dataset.originalLabel = labelEl.textContent || "";
    }
    if (labelEl) {
      labelEl.textContent = loadingText;
    }
    button.classList.add("is-loading");
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
  } else {
    button.classList.remove("is-loading");
    button.removeAttribute("aria-busy");
    button.disabled = false;
    if (labelEl && button.dataset.originalLabel !== undefined) {
      labelEl.textContent = button.dataset.originalLabel;
      delete button.dataset.originalLabel;
    }
  }
}

/**
 * Copy text to clipboard with fallback for restricted contexts.
 * @param {string} value
 * @returns {Promise<boolean>}
 */
export async function copyToClipboard(value) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fall through to legacy selection copy.
    }
  }

  try {
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    textarea.remove();
    return ok;
  } catch {
    return false;
  }
}

/**
 * Display an accessible botanical confirmation modal before destructive actions.
 * @param {{ title?: string, message: string, confirmLabel?: string }} options
 * @returns {Promise<boolean>}
 */
export function confirmAction({
  title = "Confirm Deletion",
  message,
  confirmLabel = "Delete",
}) {
  return new Promise((resolve) => {
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");

    const panel = document.createElement("div");
    panel.className = "modal-panel modal-panel--sm stack";

    const head = document.createElement("div");
    head.className = "modal-header";
    head.style.marginBottom = "0";
    const h = document.createElement("h2");
    h.className = "card-title";
    h.textContent = title;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn btn--ghost btn--sm";
    closeBtn.textContent = "Close";
    head.append(h, closeBtn);

    const p = document.createElement("p");
    p.className = "text-sm";
    p.textContent = message;

    const btns = document.createElement("div");
    btns.className = "cluster";
    const okBtn = document.createElement("button");
    okBtn.type = "button";
    okBtn.className = "btn btn--terracotta";
    okBtn.textContent = confirmLabel;
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn--secondary";
    cancelBtn.textContent = "Cancel";
    btns.append(okBtn, cancelBtn);

    panel.append(head, p, btns);
    backdrop.appendChild(panel);
    document.body.appendChild(backdrop);

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const cleanup = (accepted) => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      backdrop.remove();
      resolve(accepted);
    };

    const onKey = (e) => {
      if (e.key === "Escape") cleanup(false);
    };

    document.addEventListener("keydown", onKey);
    closeBtn.addEventListener("click", () => cleanup(false));
    cancelBtn.addEventListener("click", () => cleanup(false));
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) cleanup(false);
    });
    okBtn.addEventListener("click", () => cleanup(true));
    cancelBtn.focus();
  });
}
