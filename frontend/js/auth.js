/**
 * FLORACARE Authentication Flows & Shared Nav Session State
 * Handles registration, login, show/hide password, password reset, logout,
 * and dynamic header actions without storing tokens in browser storage.
 */

import { APP_CONFIG } from "./config.js";
import {
  ensureCsrfToken,
  fetchCurrentUser,
  loginAccount,
  logoutAccount,
  registerAccount,
  requestPasswordReset,
  submitPasswordReset,
} from "./api.js";
import { setFieldState, validateText } from "./forms.js";
import { mountNotificationCenter } from "./notification-center.js";
import { setButtonLoading, showToast } from "./ui.js";

function pageUrl(filename) {
  const inPagesDir = window.location.pathname.includes("/pages/");
  return inPagesDir ? `./${filename}` : `./pages/${filename}`;
}

export function getInitials(fullName = "") {
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "FC";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function resolveAvatarSrc(avatarUrl) {
  if (!avatarUrl) return "";
  if (avatarUrl.startsWith("http")) return avatarUrl;
  return `${APP_CONFIG.apiBaseUrl}${avatarUrl}`;
}

function getSafeNextPath(fallback = pageUrl("dashboard.html")) {
  const params = new URLSearchParams(window.location.search);
  const next = params.get("next");
  if (next && next.startsWith("/") && !next.startsWith("//")) {
    const lower = next.toLowerCase();
    const isAuthLoop =
      lower.includes("/login.html") ||
      lower.includes("/register.html") ||
      lower.includes("/forgot-password.html") ||
      lower.includes("/reset-password.html");
    if (!isAuthLoop) {
      if (window.location.pathname.startsWith("/frontend/") && next.startsWith("/pages/")) {
        return `/frontend${next}`;
      }
      return next;
    }
  }
  return fallback;
}

function setFormAlert(alertEl, { type = "", message = "" } = {}) {
  if (!alertEl) return;
  const resolvedMessage =
    message || (type === "error" ? "Something went wrong. Please try again." : "");
  if (!resolvedMessage) {
    alertEl.hidden = true;
    alertEl.textContent = "";
    alertEl.className = "form-alert";
    return;
  }
  alertEl.hidden = false;
  alertEl.textContent = resolvedMessage;
  alertEl.className = `form-alert ${type === "success" ? "form-alert--success" : "form-alert--error"}`;
  if (type === "error") {
    alertEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

function validateEmailAddress(value) {
  const trimmed = value.trim();
  if (!trimmed) return "Email address is required.";
  const pattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  if (!pattern.test(trimmed)) return "Enter a valid email address.";
  return null;
}

function evaluatePasswordRules(password) {
  return {
    length: password.length >= 8 && password.length <= 128,
    upper: /[A-Z]/.test(password),
    lower: /[a-z]/.test(password),
    digit: /\d/.test(password),
  };
}

function validatePasswordStrength(password) {
  const rules = evaluatePasswordRules(password);
  if (!rules.length) return "Password must be at least 8 characters.";
  if (!rules.upper) return "Include at least one uppercase letter.";
  if (!rules.lower) return "Include at least one lowercase letter.";
  if (!rules.digit) return "Include at least one number.";
  return null;
}

/**
 * Bind accessible show/hide password toggles across auth pages.
 */
export function initPasswordToggles() {
  const toggles = document.querySelectorAll("[data-password-toggle]");
  toggles.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-password-toggle");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;

      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.setAttribute("aria-pressed", String(!showing));
      btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");

      const eyeOpen = btn.querySelector("[data-eye-open]");
      const eyeClosed = btn.querySelector("[data-eye-closed]");
      if (eyeOpen && eyeClosed) {
        eyeOpen.hidden = !showing;
        eyeClosed.hidden = showing;
      }
    });
  });
}

function currentPageName() {
  const path = window.location.pathname;
  if (!path.includes("/pages/")) return "index.html";
  return path.split("/").pop() || "index.html";
}

function buildDropdownGroup({ label, items, activePage }) {
  const li = document.createElement("li");
  li.className = "nav-item-group";

  const hasActiveChild = items.some((item) => item.page === activePage);
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = `nav-link nav-dropdown-trigger ${hasActiveChild ? "is-active" : ""}`.trim();
  trigger.setAttribute("aria-expanded", "false");
  trigger.innerHTML = `${label} <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg>`;

  const panel = document.createElement("div");
  panel.className = "nav-dropdown-panel";
  panel.hidden = true;

  items.forEach((item) => {
    const a = document.createElement("a");
    a.className = `nav-dropdown-link ${item.page === activePage ? "is-active" : ""}`.trim();
    a.href = item.href;
    a.textContent = item.label;
    panel.appendChild(a);
  });

  const setOpen = (open) => {
    panel.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
  };

  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const isOpening = panel.hidden;
    document.querySelectorAll(".nav-dropdown-panel").forEach((p) => {
      if (p !== panel) {
        p.hidden = true;
        p.previousElementSibling?.setAttribute("aria-expanded", "false");
      }
    });
    setOpen(isOpening);
  });

  li.addEventListener("mouseleave", () => setOpen(false));
  document.addEventListener("click", (e) => {
    if (!li.contains(e.target)) setOpen(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) {
      setOpen(false);
      trigger.focus();
    }
  });

  li.append(trigger, panel);
  return li;
}

function renderSignedInDesktopMenu() {
  const navList = document.querySelector(".nav-desktop .nav-list");
  if (!navList) return;
  const activePage = currentPageName();
  const homeUrl = window.location.pathname.includes("/pages/") ? "../index.html" : "./index.html";

  navList.replaceChildren();

  const simpleLink = (label, href, page) => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.className = `nav-link ${activePage === page ? "is-active" : ""}`.trim();
    a.href = href;
    a.textContent = label;
    li.appendChild(a);
    return li;
  };

  navList.append(
    simpleLink("Home", homeUrl, "index.html"),
    simpleLink("Dashboard", pageUrl("dashboard.html"), "dashboard.html"),
    buildDropdownGroup({
      label: "My Garden",
      activePage,
      items: [
        { label: "My Garden", href: pageUrl("my-garden.html"), page: "my-garden.html" },
        { label: "Growth Journal", href: pageUrl("growth-journal.html"), page: "growth-journal.html" },
        { label: "Plant Library", href: pageUrl("plant-library.html"), page: "plant-library.html" },
      ],
    }),
    buildDropdownGroup({
      label: "Plant Doctor",
      activePage,
      items: [
        { label: "Plant Doctor", href: pageUrl("plant-doctor.html"), page: "plant-doctor.html" },
        { label: "Diagnosis History", href: pageUrl("diagnosis-history.html"), page: "diagnosis-history.html" },
        { label: "Plant Rescue", href: pageUrl("rescue.html"), page: "rescue.html" },
      ],
    }),
    simpleLink("Reminders", pageUrl("care-calendar.html"), "care-calendar.html"),
    simpleLink("Community", pageUrl("community.html"), "community.html")
  );
}

function renderSignedInMobileMenu(drawerPanel) {
  const list = drawerPanel?.querySelector(".mobile-drawer__list");
  if (!list) return;
  const activePage = currentPageName();
  const homeUrl = window.location.pathname.includes("/pages/") ? "../index.html" : "./index.html";

  const links = [
    { label: "Home", href: homeUrl, page: "index.html" },
    { label: "Dashboard", href: pageUrl("dashboard.html"), page: "dashboard.html" },
    { label: "My Garden", href: pageUrl("my-garden.html"), page: "my-garden.html" },
    { label: "Reminders", href: pageUrl("care-calendar.html"), page: "care-calendar.html" },
    { label: "Plant Doctor", href: pageUrl("plant-doctor.html"), page: "plant-doctor.html" },
    { label: "Diagnosis History", href: pageUrl("diagnosis-history.html"), page: "diagnosis-history.html" },
    { label: "Plant Rescue", href: pageUrl("rescue.html"), page: "rescue.html" },
    { label: "Growth Journal", href: pageUrl("growth-journal.html"), page: "growth-journal.html" },
    { label: "Plant Library", href: pageUrl("plant-library.html"), page: "plant-library.html" },
    { label: "Community", href: pageUrl("community.html"), page: "community.html" },
    { label: "Profile", href: pageUrl("profile.html"), page: "profile.html" },
  ];

  list.replaceChildren();
  links.forEach((item) => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.className = `mobile-drawer__link ${activePage === item.page ? "is-active" : ""}`.trim();
    a.href = item.href;
    a.textContent = item.label;
    li.appendChild(a);
    list.appendChild(li);
  });
}

function renderSignedInNav(container, user, { compact = false } = {}) {
  if (!container) return;
  container.replaceChildren();

  const profileChip = document.createElement("a");
  profileChip.className = "nav-user-chip";
  profileChip.href = pageUrl("profile.html");
  profileChip.title = "Profile settings";

  const avatarSpan = document.createElement("span");
  avatarSpan.className = "avatar-badge";
  if (user.profile?.avatar_url) {
    const img = document.createElement("img");
    img.src = resolveAvatarSrc(user.profile.avatar_url);
    img.alt = "";
    avatarSpan.appendChild(img);
  } else {
    avatarSpan.textContent = getInitials(user.full_name);
  }

  const nameSpan = document.createElement("span");
  nameSpan.textContent = "Profile";
  profileChip.append(avatarSpan, nameSpan);

  const logoutBtn = document.createElement("button");
  logoutBtn.type = "button";
  logoutBtn.className = "btn btn--ghost btn--sm";
  logoutBtn.innerHTML =
    '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Logout</span>';
  logoutBtn.addEventListener("click", async () => {
    setButtonLoading(logoutBtn, true, "Signing out...");
    try {
      await logoutAccount();
      showToast("Signed out safely.");
      window.location.href = pageUrl("login.html");
    } catch (err) {
      if (err?.status === 401) {
        window.location.href = pageUrl("login.html");
        return;
      }
      setButtonLoading(logoutBtn, false);
      showToast(err?.message || "Unable to sign out right now.", { variant: "terracotta" });
    }
  });

  if (compact) {
    const dashBtn = document.createElement("a");
    dashBtn.className = "btn btn--primary btn--sm";
    dashBtn.href = pageUrl("dashboard.html");
    dashBtn.textContent = "Dashboard";
    container.append(profileChip, dashBtn, logoutBtn);
    return;
  }

  container.append(profileChip, logoutBtn);
}

/**
 * Sync navbar links and auth actions cleanly with the current server-side session state.
 */
export async function initAuthNav() {
  if (!window.location.protocol.startsWith("http")) return;

  const desktopActions = document.querySelector(".nav-actions");
  const mobilePanel = document.querySelector(".mobile-drawer__panel");
  let mobileActions = mobilePanel?.querySelector(".cluster");
  if (mobilePanel && !mobileActions) {
    mobileActions = document.createElement("div");
    mobileActions.className = "cluster";
    mobilePanel.appendChild(mobileActions);
  }
  if (!desktopActions && !mobileActions) return;

  try {
    const user = await fetchCurrentUser();
    renderSignedInDesktopMenu();
    renderSignedInMobileMenu(mobilePanel);
    renderSignedInNav(desktopActions, user);
    renderSignedInNav(mobileActions, user, { compact: true });
    mountNotificationCenter(user);
  } catch {
    // Unauthenticated visitor — keep clean public navigation and Login / Get Started controls
  }
}

/**
 * Initialize registration page form validation and API submission.
 */
export function initRegisterPage() {
  const form = document.querySelector("#register-form");
  if (!form) return;

  const nameGroup = form.querySelector('[data-field="full_name"]');
  const emailGroup = form.querySelector('[data-field="email"]');
  const passwordGroup = form.querySelector('[data-field="password"]');
  const confirmGroup = form.querySelector('[data-field="confirm_password"]');
  const termsGroup = form.querySelector('[data-field="terms_accepted"]');

  const nameInput = form.querySelector("#reg-name");
  const emailInput = form.querySelector("#reg-email");
  const passwordInput = form.querySelector("#reg-password");
  const confirmInput = form.querySelector("#reg-confirm");
  const termsCheckbox = form.querySelector("#reg-terms");
  const submitBtn = form.querySelector("#register-submit-btn");
  const alertEl = form.querySelector("#register-alert");

  window.addEventListener("pageshow", () => {
    setButtonLoading(submitBtn, false);
  });

  if (!window.location.protocol.startsWith("http")) {
    setFormAlert(alertEl, {
      type: "error",
      message:
        "Please open FLORACARE from the running web address (for example http://127.0.0.1:8000) to create an account.",
    });
  } else {
    ensureCsrfToken().catch(() => {});
    fetchCurrentUser()
      .then((user) => {
        if (!user) return;
        const params = new URLSearchParams(window.location.search);
        if (params.get("next")) {
          window.location.href = getSafeNextPath();
          return;
        }
        setFormAlert(alertEl, {
          type: "success",
          message: `You are already signed in as ${user.full_name}. Open your Dashboard or log out from the top bar to switch accounts.`,
        });
      })
      .catch(() => {});
  }

  const updateRuleChips = () => {
    const rules = evaluatePasswordRules(passwordInput.value);
    Object.entries(rules).forEach(([key, met]) => {
      const chip = form.querySelector(`[data-pw-rule="${key}"]`);
      if (chip) chip.classList.toggle("is-met", met);
    });
  };

  passwordInput?.addEventListener("input", updateRuleChips);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFormAlert(alertEl, { message: "" });

    const nameErr = validateText(nameInput.value, 2);
    setFieldState(nameGroup, {
      state: nameErr ? "error" : "success",
      message: nameErr || "",
    });

    const emailErr = validateEmailAddress(emailInput.value);
    setFieldState(emailGroup, {
      state: emailErr ? "error" : "success",
      message: emailErr || "",
    });

    const pwErr = validatePasswordStrength(passwordInput.value);
    setFieldState(passwordGroup, {
      state: pwErr ? "error" : "success",
      message: pwErr || "",
    });

    const confirmErr =
      confirmInput.value !== passwordInput.value
        ? "Passwords do not match."
        : !confirmInput.value
        ? "Please confirm your password."
        : null;
    setFieldState(confirmGroup, {
      state: confirmErr ? "error" : "success",
      message: confirmErr || "",
    });

    const termsErr = termsCheckbox.checked
      ? null
      : "Please accept the Terms of Use and Privacy Policy.";
    setFieldState(termsGroup, {
      state: termsErr ? "error" : "neutral",
      message: termsErr || "",
    });

    if (nameErr || emailErr || pwErr || confirmErr || termsErr) {
      setFormAlert(alertEl, {
        type: "error",
        message: "Please review the highlighted fields before continuing.",
      });
      return;
    }

    let navigating = false;
    setButtonLoading(submitBtn, true, "Creating account...");
    try {
      await registerAccount({
        full_name: nameInput.value.trim(),
        email: emailInput.value.trim(),
        password: passwordInput.value,
        confirm_password: confirmInput.value,
        terms_accepted: termsCheckbox.checked,
      });

      // Verify the authenticated cookie session persisted cleanly before opening Dashboard
      let sessionVerified = false;
      try {
        await fetchCurrentUser();
        sessionVerified = true;
      } catch {
        sessionVerified = false;
      }

      if (sessionVerified) {
        setFormAlert(alertEl, {
          type: "success",
          message: "Account created successfully. Opening your FLORACARE dashboard...",
        });
        showToast("Welcome to FLORACARE.");
        navigating = true;
        window.location.assign(pageUrl("dashboard.html"));
        window.setTimeout(() => {
          navigating = false;
          setButtonLoading(submitBtn, false);
        }, 5000);
      } else {
        setFormAlert(alertEl, {
          type: "success",
          message: "Account created successfully. Please sign in.",
        });
        showToast("Account created successfully. Please sign in.");
        navigating = true;
        window.location.assign(pageUrl("login.html?registered=1"));
      }
    } catch (error) {
      const msg = error?.message || "Unable to create account right now. Please try again.";
      setFormAlert(alertEl, { type: "error", message: msg });
      showToast(msg, { variant: "terracotta" });
    } finally {
      if (!navigating) {
        setButtonLoading(submitBtn, false);
      }
    }
  });
}

/**
 * Initialize login page form validation, remember me, and redirect handling.
 */
export function initLoginPage() {
  const form = document.querySelector("#login-form");
  if (!form) return;

  const emailGroup = form.querySelector('[data-field="email"]');
  const passwordGroup = form.querySelector('[data-field="password"]');
  const emailInput = form.querySelector("#login-email");
  const passwordInput = form.querySelector("#login-password");
  const rememberInput = form.querySelector("#login-remember");
  const submitBtn = form.querySelector("#login-submit-btn");
  const alertEl = form.querySelector("#login-alert");

  window.addEventListener("pageshow", () => {
    setButtonLoading(submitBtn, false);
  });

  const urlParams = new URLSearchParams(window.location.search);
  const showRegisteredBanner = urlParams.get("registered") === "1";

  if (!window.location.protocol.startsWith("http")) {
    setFormAlert(alertEl, {
      type: "error",
      message:
        "Please open FLORACARE from the running web address (for example http://127.0.0.1:8000) to sign in.",
    });
  } else {
    if (showRegisteredBanner) {
      setFormAlert(alertEl, {
        type: "success",
        message: "Account created successfully. Please sign in.",
      });
    }
    ensureCsrfToken().catch(() => {});
    fetchCurrentUser()
      .then((user) => {
        if (!user) return;
        if (urlParams.get("next")) {
          window.location.assign(getSafeNextPath());
          return;
        }
        setFormAlert(alertEl, {
          type: "success",
          message: `You are already signed in as ${user.full_name}. Continue to your Dashboard or sign in below to switch accounts.`,
        });
      })
      .catch(() => {});
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFormAlert(alertEl, { message: "" });

    const emailErr = validateEmailAddress(emailInput.value);
    setFieldState(emailGroup, {
      state: emailErr ? "error" : "neutral",
      message: emailErr || "",
    });

    const pwErr = passwordInput.value ? null : "Password is required.";
    setFieldState(passwordGroup, {
      state: pwErr ? "error" : "neutral",
      message: pwErr || "",
    });

    if (emailErr || pwErr) {
      setFormAlert(alertEl, {
        type: "error",
        message:
          emailErr && pwErr
            ? "Please enter your email address and password."
            : emailErr || pwErr,
      });
      return;
    }

    let navigating = false;
    setButtonLoading(submitBtn, true, "Signing in...");
    try {
      await loginAccount({
        email: emailInput.value.trim(),
        password: passwordInput.value,
        remember_me: Boolean(rememberInput?.checked),
      });

      // Verify the server session cookie persisted before leaving Sign In (prevents silent bounce loops)
      try {
        await fetchCurrentUser();
      } catch (sessionErr) {
        if (sessionErr?.status === 401) {
          throw new Error(
            "Sign-in credentials matched, but your session could not be restored. Ensure browser cookies are allowed and the database is configured for persistent storage."
          );
        }
        throw sessionErr;
      }

      setFormAlert(alertEl, {
        type: "success",
        message: "Signed in successfully. Opening your dashboard...",
      });
      navigating = true;
      window.location.assign(getSafeNextPath());
      window.setTimeout(() => {
        navigating = false;
        setButtonLoading(submitBtn, false);
      }, 5000);
    } catch (error) {
      const msg = error?.message || "Unable to sign in right now. Please try again.";
      setFormAlert(alertEl, { type: "error", message: msg });
      showToast(msg, { variant: "terracotta" });
    } finally {
      if (!navigating) {
        setButtonLoading(submitBtn, false);
      }
    }
  });
}

/**
 * Initialize forgot password request flow.
 */
export function initForgotPasswordPage() {
  const form = document.querySelector("#forgot-form");
  if (!form) return;

  const emailGroup = form.querySelector('[data-field="email"]');
  const emailInput = form.querySelector("#forgot-email");
  const submitBtn = form.querySelector("#forgot-submit-btn");
  const alertEl = form.querySelector("#forgot-alert");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFormAlert(alertEl, { message: "" });

    const emailErr = validateEmailAddress(emailInput.value);
    setFieldState(emailGroup, {
      state: emailErr ? "error" : "neutral",
      message: emailErr || "",
    });
    if (emailErr) return;

    setButtonLoading(submitBtn, true, "Submitting...");
    try {
      const res = await requestPasswordReset(emailInput.value.trim());
      setFormAlert(alertEl, {
        type: "success",
        message: `${res.message} Automated password reset emails are not enabled on this installation yet; please contact support if you need help restoring access.`,
      });
      form.reset();
    } catch (error) {
      setFormAlert(alertEl, { type: "error", message: error.message });
    } finally {
      setButtonLoading(submitBtn, false);
    }
  });
}

/**
 * Initialize password reset completion flow.
 */
export function initResetPasswordPage() {
  const form = document.querySelector("#reset-form");
  if (!form) return;

  const tokenGroup = form.querySelector('[data-field="token"]');
  const passwordGroup = form.querySelector('[data-field="new_password"]');
  const confirmGroup = form.querySelector('[data-field="confirm_password"]');

  const tokenInput = form.querySelector("#reset-token");
  const passwordInput = form.querySelector("#reset-password");
  const confirmInput = form.querySelector("#reset-confirm");
  const submitBtn = form.querySelector("#reset-submit-btn");
  const alertEl = form.querySelector("#reset-alert");

  const params = new URLSearchParams(window.location.search);
  const queryToken = params.get("token");
  if (queryToken && tokenInput && !tokenInput.value) {
    tokenInput.value = queryToken;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFormAlert(alertEl, { message: "" });

    const tokenErr = validateText(tokenInput.value, 16);
    setFieldState(tokenGroup, {
      state: tokenErr ? "error" : "neutral",
      message: tokenErr || "",
    });

    const pwErr = validatePasswordStrength(passwordInput.value);
    setFieldState(passwordGroup, {
      state: pwErr ? "error" : "neutral",
      message: pwErr || "",
    });

    const confirmErr =
      confirmInput.value !== passwordInput.value
        ? "Passwords do not match."
        : !confirmInput.value
        ? "Confirm your new password."
        : null;
    setFieldState(confirmGroup, {
      state: confirmErr ? "error" : "neutral",
      message: confirmErr || "",
    });

    if (tokenErr || pwErr || confirmErr) return;

    setButtonLoading(submitBtn, true, "Updating password...");
    try {
      const res = await submitPasswordReset({
        token: tokenInput.value.trim(),
        new_password: passwordInput.value,
        confirm_password: confirmInput.value,
      });
      setFormAlert(alertEl, { type: "success", message: res.message });
      form.reset();
      showToast("Password updated. You can now sign in.");
    } catch (error) {
      setFormAlert(alertEl, { type: "error", message: error.message });
    } finally {
      setButtonLoading(submitBtn, false);
    }
  });
}
