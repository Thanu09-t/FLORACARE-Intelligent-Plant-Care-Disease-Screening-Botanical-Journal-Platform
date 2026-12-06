/**
 * FLORACARE Protected Dashboard & User Profile Controller
 */

import {
  completeCareTask,
  deleteAvatar,
  fetchCurrentUser,
  fetchDashboardOverview,
  logoutAccount,
  updateProfile,
  uploadAvatar,
} from "./api.js";
import { getInitials, resolveAvatarSrc } from "./auth.js";
import { setFieldState, validateText } from "./forms.js";
import {
  createHealthBadge,
  formatDueLabel,
  formatShortDate,
  resolvePlantPhotoSrc,
  TASK_TYPE_LABELS,
} from "./plant-formatters.js";
import { setButtonLoading, showToast } from "./ui.js";

function redirectToLogin() {
  const next = encodeURIComponent(window.location.pathname + window.location.search);
  window.location.href = `./login.html?next=${next}`;
}

function renderAvatarPreview(container, user) {
  if (!container) return;
  container.replaceChildren();
  if (user.profile?.avatar_url) {
    const img = document.createElement("img");
    img.src = resolveAvatarSrc(user.profile.avatar_url);
    img.alt = `${user.full_name} profile photograph`;
    container.appendChild(img);
  } else {
    container.textContent = getInitials(user.full_name);
  }
}

function renderWeatherCard(container, weather) {
  if (!container || !weather) return;
  container.replaceChildren();

  if (weather.status === "live") {
    const header = document.createElement("div");
    header.className = "card__header";
    const loc = document.createElement("strong");
    loc.className = "text-sm";
    loc.style.color = "var(--color-evergreen)";
    loc.textContent = weather.location || "Local Forecast";
    const condBadge = document.createElement("span");
    condBadge.className = "badge badge--forest";
    condBadge.textContent = weather.condition || "Live";
    header.append(loc, condBadge);

    const metrics = document.createElement("div");
    metrics.className = "weather-metrics";

    const addMetric = (label, value) => {
      const box = document.createElement("div");
      box.className = "weather-metric";
      const lbl = document.createElement("span");
      lbl.className = "caption";
      lbl.textContent = label;
      const val = document.createElement("span");
      val.className = "weather-metric__val";
      val.textContent = value;
      box.append(lbl, val);
      metrics.appendChild(box);
    };

    addMetric("Temperature", `${weather.temperature_c}°C`);
    addMetric("Humidity", `${weather.humidity_pct}%`);
    addMetric("Rain Prob", `${weather.rain_probability_pct ?? 0}%`);

    const advice = document.createElement("p");
    advice.className = "text-sm";
    advice.textContent = weather.advice;

    container.append(header, metrics, advice);

    if (weather.forecast_days && weather.forecast_days.length > 0) {
      const strip = document.createElement("div");
      strip.className = "forecast-strip";
      weather.forecast_days.slice(0, 3).forEach((day) => {
        const card = document.createElement("div");
        card.className = "forecast-day";
        const dLbl = document.createElement("span");
        dLbl.className = "caption";
        dLbl.style.color = "var(--color-soft-sage)";
        dLbl.textContent = day.date;
        const temps = document.createElement("strong");
        temps.className = "text-sm";
        temps.textContent = `${day.temp_min_c}° / ${day.temp_max_c}°C`;
        const cond = document.createElement("span");
        cond.className = "caption";
        cond.textContent = `${day.condition} · ${day.rain_probability_pct}% rain`;
        card.append(dLbl, temps, cond);
        strip.appendChild(card);
      });
      container.appendChild(strip);
    }

    if (weather.recommendations && weather.recommendations.length > 0) {
      const ul = document.createElement("ul");
      ul.className = "report-list";
      ul.style.color = "var(--color-soft-sage)";
      weather.recommendations.slice(0, 3).forEach((rec) => {
        const li = document.createElement("li");
        li.textContent = rec;
        ul.appendChild(li);
      });
      container.appendChild(ul);
    }
    return;
  }

  const msg = document.createElement("p");
  msg.className = "text-sm";
  msg.textContent = weather.advice;

  const action = document.createElement("a");
  action.className = "btn btn--secondary btn--sm";
  action.href = "./profile.html";
  action.textContent =
    weather.status === "location_unset" ? "Set Location in Profile" : "Check Profile Location";

  container.append(msg, action);
}

/**
 * Hydrate protected dashboard overview with real database records.
 */
export async function initDashboardPage() {
  const root = document.querySelector("#dashboard-root");
  if (!root) return;

  const greetingEl = document.querySelector("#dashboard-greeting");
  const metaEl = document.querySelector("#dashboard-meta");
  const avatarEl = document.querySelector("#dashboard-avatar");

  const totalEl = document.querySelector("#stat-total-plants");
  const healthyEl = document.querySelector("#stat-healthy-plants");
  const attentionEl = document.querySelector("#stat-attention-plants");
  const overdueStatEl = document.querySelector("#stat-overdue-tasks");
  const wateringEl = document.querySelector("#stat-watering-plants");
  const weeklyPctEl = document.querySelector("#stat-weekly-pct");
  const weeklySubEl = document.querySelector("#stat-weekly-sub");
  const weeklyFillEl = document.querySelector("#weekly-progress-fill");

  const upcomingListEl = document.querySelector("#dashboard-upcoming-list");
  const overdueListEl = document.querySelector("#dashboard-overdue-list");
  const recentPlantsEl = document.querySelector("#dashboard-recent-plants");
  const diagnosesListEl = document.querySelector("#dashboard-diagnoses-list");
  const completedListEl = document.querySelector("#dashboard-completed-list");
  const reportsListEl = document.querySelector("#dashboard-reports-list");
  const weatherBodyEl = document.querySelector("#dashboard-weather-body");
  const logoutBtn = document.querySelector("#dashboard-logout-btn");

  const loadDashboard = async () => {
    try {
      const overview = await fetchDashboardOverview();
      const { user, stats } = overview;

      if (greetingEl) greetingEl.textContent = `Welcome back, ${user.full_name}`;
      if (metaEl) {
        const locationText = user.profile.location || "Location not set";
        metaEl.textContent = `${locationText} · ${user.profile.gardening_experience} grower`;
      }
      renderAvatarPreview(avatarEl, user);

      if (totalEl) totalEl.textContent = String(stats.total_plants);
      if (healthyEl) healthyEl.textContent = String(stats.healthy_plants);
      if (attentionEl) attentionEl.textContent = String(stats.attention_plants);
      if (overdueStatEl) {
        overdueStatEl.textContent = String(
          stats.overdue_tasks_count ?? (overview.overdue_reminders?.length || 0)
        );
      }
      if (wateringEl) wateringEl.textContent = String(stats.plants_needing_watering);
      if (weeklyPctEl) weeklyPctEl.textContent = `${stats.weekly_care_completion_pct}%`;
      if (weeklySubEl) {
        weeklySubEl.textContent =
          stats.weekly_tasks_total > 0
            ? `${stats.weekly_tasks_completed} of ${stats.weekly_tasks_total} tasks completed`
            : "No tasks due yet this week";
      }
      if (weeklyFillEl) {
        weeklyFillEl.style.width = `${stats.weekly_care_completion_pct}%`;
      }

      // Upcoming Care Activities
      if (upcomingListEl) {
        upcomingListEl.replaceChildren();
        if (overview.upcoming_activities.length === 0) {
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent =
            stats.total_plants === 0
              ? "Add your first plant in My Garden to start generating care reminders."
              : "All scheduled care tasks are caught up.";
          upcomingListEl.appendChild(empty);
        } else {
          overview.upcoming_activities.forEach((task) => {
            const row = document.createElement("div");
            row.className = "activity-item";

            const main = document.createElement("div");
            main.className = "activity-item__main";

            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./plant-profile.html?id=${task.plant_id}`;
            link.textContent = `${task.title} (${task.plant_name})`;

            const meta = document.createElement("span");
            meta.className = "caption";
            const typeLabel = TASK_TYPE_LABELS[task.task_type] || task.task_type;
            meta.textContent = `${typeLabel} · ${formatDueLabel(task.due_at)}`;

            main.append(link, meta);

            const doneBtn = document.createElement("button");
            doneBtn.type = "button";
            doneBtn.className = "btn btn--sage btn--sm";
            doneBtn.innerHTML =
              '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Mark Done</span>';
            doneBtn.addEventListener("click", async () => {
              setButtonLoading(doneBtn, true, "Saving...");
              try {
                await completeCareTask(task.id);
                showToast(`Completed "${task.title}".`);
                await loadDashboard();
              } catch (err) {
                setButtonLoading(doneBtn, false);
                showToast(err.message, { variant: "terracotta" });
              }
            });

            row.append(main, doneBtn);
            upcomingListEl.appendChild(row);
          });
        }
      }

      // Recently Completed Tasks
      if (completedListEl) {
        completedListEl.replaceChildren();
        if (overview.recent_completed_tasks.length === 0) {
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent = "Completed watering and care tasks will appear here.";
          completedListEl.appendChild(empty);
        } else {
          overview.recent_completed_tasks.forEach((task) => {
            const row = document.createElement("div");
            row.className = "activity-item";

            const main = document.createElement("div");
            main.className = "activity-item__main";
            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./plant-profile.html?id=${task.plant_id}`;
            link.textContent = `${task.title} · ${task.plant_name}`;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.textContent = `Completed ${formatShortDate(task.completed_at)}`;
            main.append(link, meta);

            const badge = document.createElement("span");
            badge.className = "badge badge--sage";
            badge.textContent = "Done";

            row.append(main, badge);
            completedListEl.appendChild(row);
          });
        }
      }

      // Overdue Reminders
      if (overdueListEl) {
        overdueListEl.replaceChildren();
        const overdue = overview.overdue_reminders || [];
        if (overdue.length === 0) {
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent =
            stats.total_plants === 0
              ? "Add your first plant to start receiving personalized care reminders."
              : "You're all caught up — no overdue reminders right now.";
          overdueListEl.appendChild(empty);
        } else {
          overdue.forEach((task) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const main = document.createElement("div");
            main.className = "activity-item__main";
            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./plant-profile.html?id=${task.plant_id}`;
            link.textContent = `${task.title} (${task.plant_name})`;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.style.color = "var(--color-terracotta)";
            meta.textContent = `Overdue · ${formatDueLabel(task.due_at)}`;
            main.append(link, meta);

            const doneBtn = document.createElement("button");
            doneBtn.type = "button";
            doneBtn.className = "btn btn--terracotta btn--sm";
            doneBtn.innerHTML =
              '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Mark Done</span>';
            doneBtn.addEventListener("click", async () => {
              setButtonLoading(doneBtn, true, "Saving...");
              try {
                await completeCareTask(task.id);
                showToast(`Completed "${task.title}".`);
                await loadDashboard();
              } catch (err) {
                setButtonLoading(doneBtn, false);
                showToast(err.message, { variant: "terracotta" });
              }
            });
            row.append(main, doneBtn);
            overdueListEl.appendChild(row);
          });
        }
      }

      // Recently Added Plants
      if (recentPlantsEl) {
        recentPlantsEl.replaceChildren();
        const recentPlants = overview.recent_plants || [];
        if (recentPlants.length === 0) {
          const wrap = document.createElement("div");
          wrap.className = "stack stack--sm";
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent = "Your Digital Garden is empty. Add your first houseplant, herb, or outdoor tree to get tailored schedules.";
          const addLink = document.createElement("a");
          addLink.className = "btn btn--primary btn--sm";
          addLink.style.alignSelf = "flex-start";
          addLink.href = "./my-garden.html?action=add";
          addLink.textContent = "Add Your First Plant";
          wrap.append(empty, addLink);
          recentPlantsEl.appendChild(wrap);
        } else {
          recentPlants.forEach((plant) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const left = document.createElement("div");
            left.className = "cluster";
            const thumb = document.createElement("img");
            thumb.src = resolvePlantPhotoSrc(plant.primary_image_url);
            thumb.alt = plant.name;
            thumb.style.width = "46px";
            thumb.style.height = "46px";
            thumb.style.objectFit = "cover";
            thumb.style.borderRadius = "var(--radius-sm)";

            const textWrap = document.createElement("div");
            textWrap.className = "activity-item__main";
            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./plant-profile.html?id=${plant.id}`;
            link.textContent = plant.name;
            const sub = document.createElement("span");
            sub.className = "caption";
            sub.textContent = `${plant.species || plant.category} · Added ${formatShortDate(plant.created_at)}`;
            textWrap.append(link, sub);
            left.append(thumb, textWrap);

            row.append(left, createHealthBadge(plant.health_status));
            recentPlantsEl.appendChild(row);
          });
        }
      }

      // Recent Plant Diagnoses
      if (diagnosesListEl) {
        diagnosesListEl.replaceChildren();
        const diagnoses = overview.recent_diagnoses || [];
        if (diagnoses.length === 0) {
          const wrap = document.createElement("div");
          wrap.className = "stack stack--sm";
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent = "No leaf photos have been screened yet. Upload a photo in Plant Doctor whenever you notice leaf spots or wilting.";
          const docLink = document.createElement("a");
          docLink.className = "btn btn--secondary btn--sm";
          docLink.style.alignSelf = "flex-start";
          docLink.href = "./plant-doctor.html";
          docLink.textContent = "Open Plant Doctor";
          wrap.append(empty, docLink);
          diagnosesListEl.appendChild(wrap);
        } else {
          diagnoses.forEach((scan) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const main = document.createElement("div");
            main.className = "activity-item__main";
            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./diagnosis-history.html?scan_id=${scan.id}`;
            link.textContent = `${scan.most_likely_problem}${scan.plant_name ? ` · ${scan.plant_name}` : ""}`;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.textContent = formatShortDate(scan.created_at);
            main.append(link, meta);

            const badge = document.createElement("span");
            badge.className = `badge ${scan.disease_category === "healthy" ? "badge--sage" : "badge--terracotta"}`;
            badge.textContent =
              scan.calibrated_confidence != null
                ? `${Math.round(scan.calibrated_confidence * 100)}%`
                : "Checked";
            row.append(main, badge);
            diagnosesListEl.appendChild(row);
          });
        }
      }

      // Recent Plant Health Reports
      if (reportsListEl) {
        reportsListEl.replaceChildren();
        if (overview.recent_health_reports.length === 0) {
          const empty = document.createElement("p");
          empty.className = "text-sm";
          empty.textContent =
            "No plant health reports recorded yet. Log an observation on any plant profile or open AI Plant Doctor.";
          reportsListEl.appendChild(empty);
        } else {
          overview.recent_health_reports.forEach((report) => {
            const row = document.createElement("div");
            row.className = "activity-item";

            const main = document.createElement("div");
            main.className = "activity-item__main";
            const link = document.createElement("a");
            link.className = "activity-item__title";
            link.href = `./plant-profile.html?id=${report.plant_id}`;
            link.textContent = `${report.plant_name} — ${report.summary}`;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.textContent = `${formatShortDate(report.created_at)} · ${report.source.replace("_", " ")}`;
            main.append(link, meta);

            row.append(main, createHealthBadge(report.status));
            reportsListEl.appendChild(row);
          });
        }
      }

      renderWeatherCard(weatherBodyEl, overview.weather);
    } catch (error) {
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(error.message, { variant: "terracotta" });
    }
  };

  await loadDashboard();

  logoutBtn?.addEventListener("click", async () => {
    setButtonLoading(logoutBtn, true, "Signing out...");
    try {
      await logoutAccount();
      window.location.href = "./login.html";
    } catch (error) {
      if (error?.status === 401) {
        window.location.href = "./login.html";
        return;
      }
      setButtonLoading(logoutBtn, false);
      showToast(error?.message || "Unable to sign out right now.", { variant: "terracotta" });
    }
  });
}

/**
 * Hydrate protected user profile settings and avatar uploader.
 */
export async function initProfilePage() {
  const form = document.querySelector("#profile-form");
  if (!form) return;

  const avatarPreview = document.querySelector("#profile-avatar-preview");
  const avatarInput = document.querySelector("#avatar-file-input");
  const avatarChooseBtn = document.querySelector("#avatar-choose-btn");
  const avatarRemoveBtn = document.querySelector("#avatar-remove-btn");

  const nameGroup = form.querySelector('[data-field="full_name"]');
  const emailGroup = form.querySelector('[data-field="email"]');
  const nameInput = form.querySelector("#profile-name");
  const emailInput = form.querySelector("#profile-email");
  const locationInput = form.querySelector("#profile-location");
  const timezoneSelect = form.querySelector("#profile-timezone");
  const experienceSelect = form.querySelector("#profile-experience");
  const languageSelect = form.querySelector("#profile-language");
  const notifyBrowser = form.querySelector("#pref-browser");
  const notifyPush = form.querySelector("#pref-push");
  const notifyEmail = form.querySelector("#pref-email");
  const notifyCare = form.querySelector("#pref-care");
  const notifyWeather = form.querySelector("#pref-weather");
  const saveBtn = form.querySelector("#profile-save-btn");
  const alertEl = document.querySelector("#profile-alert");

  const hydrate = (user) => {
    nameInput.value = user.full_name;
    emailInput.value = user.email;
    locationInput.value = user.profile.location || "";
    if (timezoneSelect) {
      const tz = user.profile.timezone || "UTC";
      if (!Array.from(timezoneSelect.options).some((o) => o.value === tz)) {
        const opt = document.createElement("option");
        opt.value = tz;
        opt.textContent = tz;
        timezoneSelect.appendChild(opt);
      }
      timezoneSelect.value = tz;
    }
    experienceSelect.value = user.profile.gardening_experience || "beginner";
    languageSelect.value = user.profile.preferred_language || "en";
    notifyBrowser.checked = Boolean(user.profile.notify_browser);
    if (notifyPush) notifyPush.checked = Boolean(user.profile.notify_push);
    notifyEmail.checked = Boolean(user.profile.notify_email);
    notifyCare.checked = Boolean(user.profile.notify_care_reminders);
    notifyWeather.checked = Boolean(user.profile.notify_weather_alerts);

    renderAvatarPreview(avatarPreview, user);
    if (avatarRemoveBtn) {
      avatarRemoveBtn.disabled = !user.profile.avatar_url;
    }
  };

  try {
    const user = await fetchCurrentUser();
    hydrate(user);
  } catch (error) {
    if (error.status === 401) {
      redirectToLogin();
      return;
    }
    showToast(error.message, { variant: "terracotta" });
  }

  avatarChooseBtn?.addEventListener("click", () => avatarInput?.click());

  avatarInput?.addEventListener("change", async () => {
    const file = avatarInput.files?.[0];
    if (!file) return;

    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      showToast("Upload a JPEG, PNG, or WebP photograph.", { variant: "terracotta" });
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showToast("Profile photograph must be 5 MB or smaller.", { variant: "terracotta" });
      return;
    }

    const formData = new FormData();
    formData.append("avatar", file);
    setButtonLoading(avatarChooseBtn, true, "Uploading...");
    try {
      const updated = await uploadAvatar(formData);
      hydrate(updated);
      showToast("Profile photograph updated.");
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      avatarInput.value = "";
      setButtonLoading(avatarChooseBtn, false);
    }
  });

  avatarRemoveBtn?.addEventListener("click", async () => {
    setButtonLoading(avatarRemoveBtn, true, "Removing...");
    try {
      const updated = await deleteAvatar();
      hydrate(updated);
      showToast("Profile photograph removed.");
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(avatarRemoveBtn, false);
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (alertEl) alertEl.hidden = true;

    const nameErr = validateText(nameInput.value, 2);
    setFieldState(nameGroup, {
      state: nameErr ? "error" : "neutral",
      message: nameErr || "",
    });

    const emailVal = emailInput.value.trim();
    const emailErr = !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailVal)
      ? "Enter a valid email address."
      : null;
    setFieldState(emailGroup, {
      state: emailErr ? "error" : "neutral",
      message: emailErr || "",
    });

    if (nameErr || emailErr) return;

    setButtonLoading(saveBtn, true, "Saving changes...");
    try {
      const updated = await updateProfile({
        full_name: nameInput.value.trim(),
        email: emailVal,
        location: locationInput.value.trim() || null,
        timezone: timezoneSelect?.value || "UTC",
        gardening_experience: experienceSelect.value,
        preferred_language: languageSelect.value,
        notify_browser: notifyBrowser.checked,
        notify_push: Boolean(notifyPush?.checked),
        notify_email: notifyEmail.checked,
        notify_care_reminders: notifyCare.checked,
        notify_weather_alerts: notifyWeather.checked,
      });

      hydrate(updated);
      if (alertEl) {
        alertEl.hidden = false;
        alertEl.className = "form-alert form-alert--success";
        alertEl.textContent = "Profile and notification preferences saved.";
      }
      showToast("Profile saved.");
    } catch (error) {
      if (alertEl) {
        alertEl.hidden = false;
        alertEl.className = "form-alert form-alert--error";
        alertEl.textContent = error.message;
      }
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(saveBtn, false);
    }
  });
}
