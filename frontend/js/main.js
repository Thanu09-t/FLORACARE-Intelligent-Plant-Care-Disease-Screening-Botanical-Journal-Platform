/**
 * FLORACARE Application Bootstrap
 * Initializes shared navigation, auth state, landing page interactive sections,
 * auth/profile views, and system diagnostics controls where present.
 */

import { APP_CONFIG } from "./config.js";
import { checkBackendHealth, submitContactMessage } from "./api.js";
import { copyToClipboard, setButtonLoading, showToast } from "./ui.js";
import { initNavigation } from "./navigation.js";
import {
  dispatchBrowserNotification,
  getNotificationCapability,
  requestNotificationPermission,
} from "./notifications.js";
import { setFieldState, validateNumberRange, validateText } from "./forms.js";
import {
  initCareCalendarShowcase,
  initDoctorUploadPreview,
  initScrollReveal,
} from "./landing.js";
import {
  initAuthNav,
  initForgotPasswordPage,
  initLoginPage,
  initPasswordToggles,
  initRegisterPage,
  initResetPasswordPage,
} from "./auth.js";
import { initDashboardPage, initProfilePage } from "./profile.js";
import { initMyGardenPage } from "./garden.js";
import { initPlantProfilePage } from "./plant-profile.js";
import { initCareCalendarPage } from "./care-calendar.js";
import { initPlantDoctorWorkspace } from "./plant-doctor.js";
import { initDiagnosisHistoryPage } from "./diagnosis-history.js";
import { initRescueModePage } from "./rescue.js";
import { initPlantLibraryPage } from "./plant-library.js";
import { initGrowthJournalPage } from "./growth-journal.js";
import { initCommunityPage } from "./community.js";

function initSwatchCopy() {
  const swatches = document.querySelectorAll("[data-copy-token]");
  swatches.forEach((swatch) => {
    swatch.addEventListener("click", async () => {
      const value = swatch.getAttribute("data-copy-token");
      if (!value) return;

      const ok = await copyToClipboard(value);
      if (ok) {
        showToast(`Copied ${value} to clipboard`);
      } else {
        showToast(`Token: ${value}`, { variant: "terracotta" });
      }
    });
  });
}

function initLoadingStateDemo() {
  const demoBtn = document.querySelector("#demo-loading-btn");
  if (!demoBtn) return;

  demoBtn.addEventListener("click", () => {
    setButtonLoading(demoBtn, true, "Checking specimen...");
    window.setTimeout(() => {
      setButtonLoading(demoBtn, false);
      showToast("Loading state helper verified.");
    }, 1100);
  });
}

function initFormValidationDemo() {
  const form = document.querySelector("#foundation-form");
  if (!form) return;

  const speciesGroup = form.querySelector('[data-field="species"]');
  const intervalGroup = form.querySelector('[data-field="interval"]');
  const exposureGroup = form.querySelector('[data-field="exposure"]');
  const speciesInput = form.querySelector("#species-input");
  const intervalInput = form.querySelector("#interval-input");
  const exposureSelect = form.querySelector("#exposure-select");
  const resetBtn = form.querySelector("#foundation-form-reset");

  const validateSingle = () => {
    const speciesError = validateText(speciesInput.value, 2);
    setFieldState(speciesGroup, {
      state: speciesError ? "error" : "success",
      message: speciesError || "Valid botanical name format.",
    });

    const intervalError = validateNumberRange(intervalInput.value, 1, 60);
    setFieldState(intervalGroup, {
      state: intervalError ? "error" : "success",
      message: intervalError || "Interval within 1–60 day range.",
    });

    const exposureError = exposureSelect.value ? null : "Select a light exposure profile.";
    setFieldState(exposureGroup, {
      state: exposureError ? "error" : "success",
      message: exposureError || "Light profile selected.",
    });

    return !speciesError && !intervalError && !exposureError;
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (validateSingle()) {
      showToast("Client-side validation passed (API persistence connects in the Plant Registry chunk).");
    } else {
      showToast("Please resolve highlighted validation errors.", { variant: "terracotta" });
    }
  });

  resetBtn?.addEventListener("click", () => {
    form.reset();
    [speciesGroup, intervalGroup, exposureGroup].forEach((group) =>
      setFieldState(group, { state: "neutral", message: "" })
    );
  });
}

function initContactValidationForm() {
  const contactForm = document.querySelector("#contact-form");
  if (!contactForm) return;

  const nameGroup = contactForm.querySelector('[data-field="name"]');
  const emailGroup = contactForm.querySelector('[data-field="email"]');
  const messageGroup = contactForm.querySelector('[data-field="message"]');
  const nameInput = contactForm.querySelector("#contact-name");
  const emailInput = contactForm.querySelector("#contact-email");
  const messageInput = contactForm.querySelector("#contact-message");

  const submitBtn = contactForm.querySelector('button[type="submit"]');

  contactForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const nameError = validateText(nameInput.value, 2);
    setFieldState(nameGroup, {
      state: nameError ? "error" : "success",
      message: nameError || "Looks good.",
    });

    const emailValue = emailInput.value.trim();
    const emailError = !emailValue.includes("@") || !emailValue.includes(".")
      ? "Enter a valid email address."
      : null;
    setFieldState(emailGroup, {
      state: emailError ? "error" : "success",
      message: emailError || "Valid email address.",
    });

    const messageError = validateText(messageInput.value, 10);
    setFieldState(messageGroup, {
      state: messageError ? "error" : "success",
      message: messageError || "Ready to send.",
    });

    if (nameError || emailError || messageError) {
      showToast("Please check the highlighted fields.", { variant: "terracotta" });
      return;
    }

    setButtonLoading(submitBtn, true, "Sending...");
    try {
      const res = await submitContactMessage({
        name: nameInput.value.trim(),
        email: emailValue,
        message: messageInput.value.trim(),
      });
      contactForm.reset();
      [nameGroup, emailGroup, messageGroup].forEach((g) =>
        setFieldState(g, { state: "neutral", message: "" })
      );
      showToast(res.message || "Message received! Thank you.");
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(submitBtn, false);
    }
  });
}

function initNotificationsPanel() {
  const statusEl = document.querySelector("#notification-status");
  const dotEl = document.querySelector("#notification-dot");
  const requestBtn = document.querySelector("#notification-permission-btn");
  const testBtn = document.querySelector("#notification-test-btn");

  if (!statusEl || !dotEl) return;

  const renderPermission = () => {
    const { supported, permission } = getNotificationCapability();
    dotEl.className = "status-dot";
    if (!supported) {
      statusEl.textContent = "Unsupported in this browser";
      dotEl.classList.add("status-dot--warn");
      if (requestBtn) requestBtn.disabled = true;
      if (testBtn) testBtn.disabled = true;
      return;
    }

    if (permission === "granted") {
      statusEl.textContent = "Granted (ready for reminders)";
      dotEl.classList.add("status-dot--ok");
      if (testBtn) testBtn.disabled = false;
    } else if (permission === "denied") {
      statusEl.textContent = "Blocked in browser settings";
      dotEl.classList.add("status-dot--error");
      if (testBtn) testBtn.disabled = true;
    } else {
      statusEl.textContent = "Not requested yet (default)";
      dotEl.classList.add("status-dot--warn");
      if (testBtn) testBtn.disabled = true;
    }
  };

  renderPermission();

  requestBtn?.addEventListener("click", async () => {
    const result = await requestNotificationPermission();
    renderPermission();
    showToast(`Notification permission: ${result.permission}`);
  });

  testBtn?.addEventListener("click", () => {
    const sent = dispatchBrowserNotification("FLORACARE Foundation", {
      body: "Browser notifications are configured for upcoming care reminders.",
    });
    if (!sent) {
      showToast("Grant notification permission first to test native alerts.", {
        variant: "terracotta",
      });
    }
  });
}

function initViewportIndicator() {
  const viewportEl = document.querySelector("#viewport-status");
  if (!viewportEl) return;

  const update = () => {
    const width = window.innerWidth;
    let tier = "Mobile (<640px)";
    if (width >= 1024) tier = "Desktop (>=1024px)";
    else if (width >= 768) tier = "Tablet (>=768px)";
    else if (width >= 640) tier = "Small Tablet (>=640px)";

    viewportEl.textContent = `${tier} · ${width}px`;
  };

  update();
  window.addEventListener("resize", update, { passive: true });
}

function initHealthDiagnostics() {
  const apiStatusEl = document.querySelector("#api-status");
  const apiDotEl = document.querySelector("#api-dot");
  const dbStatusEl = document.querySelector("#db-status");
  const schedulerStatusEl = document.querySelector("#scheduler-status");
  const refreshBtn = document.querySelector("#check-health-btn");
  const footerBadgeEl = document.querySelector("[data-footer-health]");

  if (!apiStatusEl) return;

  const runHealthCheck = async (triggerBtn = null) => {
    setButtonLoading(triggerBtn, true, "Checking...");

    try {
      const data = await checkBackendHealth();
      if (apiDotEl) apiDotEl.className = "status-dot status-dot--ok";
      if (apiStatusEl) {
        apiStatusEl.textContent = `Connected (${data.service} · ${data.environment})`;
      }
      if (dbStatusEl) {
        dbStatusEl.textContent = data.database?.connected
          ? `Connected (${data.database.dialect})`
          : `Unavailable (${data.database?.dialect || "unknown"})`;
      }
      if (schedulerStatusEl) {
        schedulerStatusEl.textContent = data.scheduler?.running
          ? `Active (${data.scheduler.backend})`
          : `Standby (${data.scheduler?.backend || "not started"})`;
      }
      if (footerBadgeEl) {
        footerBadgeEl.textContent = `Online · ${data.service}`;
      }
      if (triggerBtn) {
        showToast("Backend health check succeeded.");
      }
    } catch (error) {
      if (apiDotEl) apiDotEl.className = "status-dot status-dot--warn";
      if (apiStatusEl) {
        apiStatusEl.textContent = "Offline (start FastAPI with uvicorn to connect)";
      }
      if (dbStatusEl) dbStatusEl.textContent = "Awaiting backend connection";
      if (schedulerStatusEl) schedulerStatusEl.textContent = "Awaiting backend connection";
      if (footerBadgeEl) footerBadgeEl.textContent = "API Standby (static preview)";
      if (triggerBtn) {
        showToast(error.message, { variant: "terracotta" });
      }
    } finally {
      setButtonLoading(triggerBtn, false);
    }
  };

  refreshBtn?.addEventListener("click", () => runHealthCheck(refreshBtn));

  if (window.location.protocol.startsWith("http")) {
    runHealthCheck(null);
  } else if (apiStatusEl) {
    apiStatusEl.textContent = `Static file preview (API target: ${APP_CONFIG.apiBaseUrl})`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initAuthNav();
  initPasswordToggles();
  initRegisterPage();
  initLoginPage();
  initForgotPasswordPage();
  initResetPasswordPage();
  initDashboardPage();
  initProfilePage();
  initMyGardenPage();
  initPlantProfilePage();
  initCareCalendarPage();
  initPlantDoctorWorkspace();
  initDiagnosisHistoryPage();
  initRescueModePage();
  initPlantLibraryPage();
  initGrowthJournalPage();
  initCommunityPage();
  initScrollReveal();
  initDoctorUploadPreview();
  initCareCalendarShowcase();
  initSwatchCopy();
  initLoadingStateDemo();
  initFormValidationDemo();
  initContactValidationForm();
  initNotificationsPanel();
  initViewportIndicator();
  initHealthDiagnostics();
});
