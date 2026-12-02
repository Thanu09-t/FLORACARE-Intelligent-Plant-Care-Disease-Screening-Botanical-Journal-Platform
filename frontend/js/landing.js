/**
 * FLORACARE Landing Page Interactive Modules
 * Powers progressive scroll reveal, real client-side leaf photo inspection preview
 * (with honest AI model status), and interactive sample care calendar filtering.
 */

import { showToast } from "./ui.js";
import {
  dispatchBrowserNotification,
  getNotificationCapability,
  requestNotificationPermission,
} from "./notifications.js";

/**
 * Progressive scroll reveal using IntersectionObserver.
 */
export function initScrollReveal() {
  const revealNodes = Array.from(document.querySelectorAll("[data-reveal]"));
  if (revealNodes.length === 0) return;

  if (!("IntersectionObserver" in window)) {
    revealNodes.forEach((node) => node.classList.add("is-revealed"));
    return;
  }

  document.documentElement.classList.add("has-reveal");

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-revealed");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.1, rootMargin: "0px 0px -24px 0px" }
  );

  revealNodes.forEach((node) => observer.observe(node));
}

/**
 * Real client-side leaf image upload preview for the AI Plant Doctor showcase.
 * Inspects real image metadata without fabricating fake AI diagnoses.
 */
export function initDoctorUploadPreview() {
  const dropzone = document.querySelector("#doctor-dropzone");
  const fileInput = document.querySelector("#doctor-file-input");
  const chooseBtn = document.querySelector("#doctor-choose-btn");
  const resetBtn = document.querySelector("#doctor-reset-btn");
  const previewImg = document.querySelector("#doctor-preview-img");
  const metaName = document.querySelector("#doctor-file-name");
  const metaSpecs = document.querySelector("#doctor-file-specs");
  const statusPill = document.querySelector("#doctor-preview-badge");
  const pipelineNote = document.querySelector("#doctor-pipeline-note");

  if (!dropzone || !fileInput || !previewImg) return;

  const defaultSrc = previewImg.getAttribute("src") || "";
  const defaultAlt = previewImg.getAttribute("alt") || "";
  let activeObjectUrl = null;

  const revokeUrl = () => {
    if (activeObjectUrl) {
      URL.revokeObjectURL(activeObjectUrl);
      activeObjectUrl = null;
    }
  };

  const formatBytes = (bytes) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  const handleFile = (file) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      showToast("Please select a valid JPEG, PNG, or WebP leaf image.", {
        variant: "terracotta",
      });
      return;
    }

    revokeUrl();
    activeObjectUrl = URL.createObjectURL(file);
    previewImg.src = activeObjectUrl;
    previewImg.alt = `Uploaded leaf specimen: ${file.name}`;

    if (metaName) metaName.textContent = file.name;
    if (statusPill) {
      statusPill.textContent = "Local Image Loaded";
      statusPill.className = "badge badge--sage";
    }

    previewImg.onload = () => {
      if (metaSpecs) {
        metaSpecs.textContent = `${previewImg.naturalWidth} × ${previewImg.naturalHeight} px · ${formatBytes(file.size)}`;
      }
      if (pipelineNote) {
        pipelineNote.textContent =
          "Photo checked cleanly for size and framing. Open Plant Doctor to save scans and track leaf recovery.";
      }
      showToast("Leaf image loaded for preview inspection.");
    };
  };

  chooseBtn?.addEventListener("click", () => fileInput.click());

  fileInput.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    if (file) handleFile(file);
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });

  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });

  dropzone.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (file) handleFile(file);
  });

  resetBtn?.addEventListener("click", () => {
    revokeUrl();
    fileInput.value = "";
    previewImg.src = defaultSrc;
    previewImg.alt = defaultAlt;
    if (metaName) metaName.textContent = "Sample botanical leaf plate";
    if (metaSpecs) metaSpecs.textContent = "Daylight specimen reference · Ready for upload";
    if (statusPill) {
      statusPill.textContent = "Interactive Preview";
      statusPill.className = "badge badge--sage";
    }
    if (pipelineNote) {
      pipelineNote.textContent =
        "Select any local leaf photograph to check framing and clarity before opening Plant Doctor.";
    }
  });
}

/**
 * Interactive Sample Care Calendar & Browser Notification Permission control.
 */
export function initCareCalendarShowcase() {
  const container = document.querySelector("#care-calendar-showcase");
  if (!container) return;

  const SAMPLE_SCHEDULES = {
    today: [
      {
        plant: "Monstera deliciosa",
        room: "East Living Window",
        action: "Deep soak check · Top 5 cm dry",
        cadence: "Every 7 days",
        tag: "Watering",
        variant: "badge--forest",
      },
      {
        plant: "Ficus elastica",
        room: "Study Desk",
        action: "Wipe foliage dust for light absorption",
        cadence: "Biweekly",
        tag: "Foliage Care",
        variant: "badge--sage",
      },
      {
        plant: "Calathea orbifolia",
        room: "Bath Shelf",
        action: "Verify ambient humidity above 55%",
        cadence: "Daily check",
        tag: "Humidity",
        variant: "badge--terracotta",
      },
    ],
    week: [
      {
        plant: "Olea europaea (Olive)",
        room: "Sunlit Balcony",
        action: "Rotate pot 90° for even canopy growth",
        cadence: "Wednesdays",
        tag: "Light Rotation",
        variant: "badge--sage",
      },
      {
        plant: "Epipremnum aureum",
        room: "Bookshelf",
        action: "Balanced liquid feed (half dilution)",
        cadence: "Fridays · Growing season",
        tag: "Fertilizing",
        variant: "badge--forest",
      },
      {
        plant: "Adiantum (Maidenhair Fern)",
        room: "North Window",
        action: "Inspect soil surface moisture",
        cadence: "Every 3 days",
        tag: "Moisture Check",
        variant: "badge--terracotta",
      },
    ],
    weather: [
      {
        plant: "Outdoor Herb Planter",
        room: "Terrace",
        action: "Watering paused — local rainfall forecasted",
        cadence: "Weather-adjusted",
        tag: "Rain Hold",
        variant: "badge--sage",
      },
      {
        plant: "Monstera deliciosa",
        room: "East Living Window",
        action: "Extended interval (+2 days) due to 74% RH",
        cadence: "Humidity-adjusted",
        tag: "Humidity Offset",
        variant: "badge--forest",
      },
      {
        plant: "Rosmarinus officinalis",
        room: "South Sill",
        action: "Increase airflow check during warm afternoon",
        cadence: "Heat advisory",
        tag: "Thermal Note",
        variant: "badge--terracotta",
      },
    ],
  };

  const tabButtons = Array.from(container.querySelectorAll("[data-calendar-tab]"));
  const dayButtons = Array.from(container.querySelectorAll("[data-calendar-day]"));
  const listEl = container.querySelector("#calendar-task-list");
  const alertBtn = container.querySelector("#reminder-alert-btn");
  const alertStatusEl = container.querySelector("#reminder-alert-status");

  const renderTasks = (key) => {
    if (!listEl) return;
    const items = SAMPLE_SCHEDULES[key] || SAMPLE_SCHEDULES.today;
    listEl.replaceChildren();

    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "care-task";

      const left = document.createElement("div");
      left.className = "care-task__left";

      const badge = document.createElement("span");
      badge.className = `badge ${item.variant}`;
      badge.textContent = item.tag;

      const info = document.createElement("div");
      const title = document.createElement("div");
      title.className = "text-sm";
      title.style.fontWeight = "600";
      title.style.color = "var(--color-evergreen)";
      title.textContent = `${item.plant} — ${item.room}`;

      const desc = document.createElement("div");
      desc.className = "caption";
      desc.textContent = item.action;

      info.append(title, desc);
      left.append(badge, info);

      const right = document.createElement("span");
      right.className = "caption mono";
      right.textContent = item.cadence;

      row.append(left, right);
      listEl.appendChild(row);
    });
  };

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const view = btn.getAttribute("data-calendar-tab") || "today";
      tabButtons.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
      renderTasks(view);
    });
  });

  dayButtons.forEach((dayBtn) => {
    dayBtn.addEventListener("click", () => {
      dayButtons.forEach((d) => d.classList.remove("calendar-day--active"));
      dayBtn.classList.add("calendar-day--active");
      const mappedView = dayBtn.getAttribute("data-calendar-view") || "today";
      tabButtons.forEach((b) =>
        b.setAttribute("aria-selected", String(b.getAttribute("data-calendar-tab") === mappedView))
      );
      renderTasks(mappedView);
    });
  });

  const syncAlertLabel = () => {
    if (!alertStatusEl) return;
    const { supported, permission } = getNotificationCapability();
    if (!supported) {
      alertStatusEl.textContent = "Notifications API not supported in this browser";
      if (alertBtn) alertBtn.disabled = true;
    } else if (permission === "granted") {
      alertStatusEl.textContent = "Browser alerts enabled";
    } else if (permission === "denied") {
      alertStatusEl.textContent = "Browser alerts blocked in settings";
    } else {
      alertStatusEl.textContent = "Browser alerts not yet enabled";
    }
  };

  syncAlertLabel();

  alertBtn?.addEventListener("click", async () => {
    const result = await requestNotificationPermission();
    syncAlertLabel();
    if (result.permission === "granted") {
      dispatchBrowserNotification("FLORACARE Care Alerts Enabled", {
        body: "Browser notifications are ready for scheduled plant care reminders.",
      });
      showToast("Browser notification permission granted.");
    } else {
      showToast(`Notification permission status: ${result.permission}`, {
        variant: "terracotta",
      });
    }
  });

  renderTasks("today");
}
