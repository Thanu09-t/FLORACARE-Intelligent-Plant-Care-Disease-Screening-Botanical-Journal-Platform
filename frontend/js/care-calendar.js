/**
 * FLORACARE Professional Care Calendar, Smart Schedules & Notifications Controller
 * Supports Daily / Weekly / Monthly calendar views, all 10 activity types,
 * recurrence rules, snooze, reschedule, edit, species suggestions, and condition adaptation.
 */

import {
  adaptPlantSchedules,
  addPlantCareTask,
  applyPlantSuggestedSchedules,
  checkRemindersNow,
  completeCareTask,
  deleteCareTask,
  fetchCurrentUser,
  getPlantSuggestedSchedules,
  getPushSubscriptionStatus,
  listCareTasks,
  listPlants,
  removePushSubscription,
  rescheduleCareTask,
  savePushSubscription,
  snoozeCareTask,
  updateCareTask,
  updateNotificationPreferences,
} from "./api.js";
import {
  getNotificationCapability,
  registerPushChannel,
  requestNotificationPermission,
} from "./notifications.js";
import {
  CONDITION_LABELS,
  detectBrowserTimezone,
  formatDueLabel,
  formatRecurrenceLabel,
  formatShortDate,
  TASK_TYPE_LABELS,
} from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

function toLocalDateKey(dateObj) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function initCareCalendarPage() {
  const workspace = document.querySelector("#care-calendar-workspace");
  if (!workspace) return;

  // Bucket counts & tabs
  const bucketButtons = Array.from(document.querySelectorAll("[data-bucket-filter]"));
  const viewButtons = Array.from(document.querySelectorAll("[data-cal-view]"));
  const prevBtn = document.querySelector("#cal-prev-btn");
  const todayBtn = document.querySelector("#cal-today-btn");
  const nextBtn = document.querySelector("#cal-next-btn");
  const rangeTitle = document.querySelector("#cal-range-title");
  const viewStage = document.querySelector("#cal-view-stage");

  const countOverdueEl = document.querySelector("#bucket-count-overdue");
  const countTodayEl = document.querySelector("#bucket-count-today");
  const countUpcomingEl = document.querySelector("#bucket-count-upcoming");
  const countCompletedEl = document.querySelector("#bucket-count-completed");
  const wateringOverviewGrid = document.querySelector("#cal-watering-overview-grid");

  // Create/Edit Modal
  const openCreateBtn = document.querySelector("#open-create-reminder-btn");
  const taskModal = document.querySelector("#reminder-form-modal");
  const taskModalTitle = document.querySelector("#reminder-modal-title");
  const closeTaskModalBtns = document.querySelectorAll("[data-close-reminder-modal]");
  const taskForm = document.querySelector("#cal-task-form");
  const editingTaskIdEl = document.querySelector("#cal-editing-task-id");
  const plantSelect = document.querySelector("#cal-plant-select");
  const typeSelect = document.querySelector("#cal-task-type");
  const customWrap = document.querySelector("#cal-custom-label-wrap");
  const customLabelInput = document.querySelector("#cal-custom-label");
  const titleInput = document.querySelector("#cal-task-title");
  const dueDateInput = document.querySelector("#cal-task-date");
  const dueTimeInput = document.querySelector("#cal-task-time");
  const tzSelect = document.querySelector("#cal-task-timezone");
  const recUnitSelect = document.querySelector("#cal-rec-unit");
  const recIntervalWrap = document.querySelector("#cal-rec-interval-wrap");
  const recIntervalInput = document.querySelector("#cal-rec-interval");
  const notesInput = document.querySelector("#cal-task-notes");
  const saveTaskBtn = document.querySelector("#cal-save-task-btn");

  // Snooze / Reschedule Modal
  const snoozeModal = document.querySelector("#snooze-reschedule-modal");
  const closeSnoozeBtns = document.querySelectorAll("[data-close-snooze-modal]");
  const snoozeTaskLabel = document.querySelector("#snooze-task-label");
  const rescheduleForm = document.querySelector("#reschedule-form");
  const rescheduleDate = document.querySelector("#reschedule-date");
  const rescheduleTime = document.querySelector("#reschedule-time");
  const rescheduleNote = document.querySelector("#reschedule-note");
  const rescheduleBtn = document.querySelector("#reschedule-submit-btn");

  // Smart Suggestions & Condition Adaptation
  const smartPlantSelect = document.querySelector("#smart-plant-select");
  const suggestBtn = document.querySelector("#generate-suggestions-btn");
  const suggestionsList = document.querySelector("#smart-suggestions-list");
  const applySuggestionsBtn = document.querySelector("#apply-suggestions-btn");

  const adaptForm = document.querySelector("#adapt-condition-form");
  const adaptPlantSelect = document.querySelector("#adapt-plant-select");
  const adaptConditionSelect = document.querySelector("#adapt-condition-select");
  const adaptNotesInput = document.querySelector("#adapt-notes");
  const adaptBtn = document.querySelector("#adapt-submit-btn");

  // Notification Preferences Panel
  const prefForm = document.querySelector("#cal-notif-pref-form");
  const prefTzSelect = document.querySelector("#pref-timezone");
  const prefDetectTzBtn = document.querySelector("#detect-tz-btn");
  const prefBrowserChk = document.querySelector("#cal-pref-browser");
  const prefPushChk = document.querySelector("#cal-pref-push");
  const prefEmailChk = document.querySelector("#cal-pref-email");
  const prefRemindersChk = document.querySelector("#cal-pref-reminders");
  const prefSaveBtn = document.querySelector("#cal-pref-save-btn");
  const enableBrowserBtn = document.querySelector("#cal-enable-browser-btn");
  const enablePushBtn = document.querySelector("#cal-enable-push-btn");
  const pushStatusLabel = document.querySelector("#cal-push-status");
  const checkNowBtn = document.querySelector("#cal-check-now-btn");

  let allTasks = [];
  let plantsList = [];
  let currentUser = null;
  let activeBucket = "all";
  let activeView = "daily";
  let selectedDate = new Date();
  let activeSnoozeTaskId = null;

  const openModal = (modalEl) => {
    if (!modalEl) return;
    modalEl.hidden = false;
    document.body.style.overflow = "hidden";
  };

  const closeModal = (modalEl) => {
    if (!modalEl) return;
    modalEl.hidden = true;
    document.body.style.overflow = "";
  };

  const ensureTimezoneOption = (selectEl, tz) => {
    if (!selectEl || !tz) return;
    const exists = Array.from(selectEl.options).some((o) => o.value === tz);
    if (!exists) {
      const opt = document.createElement("option");
      opt.value = tz;
      opt.textContent = tz;
      selectEl.appendChild(opt);
    }
    selectEl.value = tz;
  };

  const updateFormVisibility = () => {
    if (customWrap && typeSelect) {
      customWrap.hidden = typeSelect.value !== "custom";
    }
    if (recIntervalWrap && recUnitSelect) {
      recIntervalWrap.hidden = recUnitSelect.value === "none";
    }
  };

  const resetTaskModal = (defaultDateStr = toLocalDateKey(selectedDate)) => {
    taskForm?.reset();
    if (editingTaskIdEl) editingTaskIdEl.value = "";
    if (taskModalTitle) taskModalTitle.textContent = "Schedule Care Reminder";
    if (plantSelect) plantSelect.disabled = false;
    if (dueDateInput) dueDateInput.value = defaultDateStr;
    if (dueTimeInput) dueTimeInput.value = "09:00";
    if (recUnitSelect) recUnitSelect.value = "weekly";
    if (recIntervalInput) recIntervalInput.value = "1";
    ensureTimezoneOption(
      tzSelect,
      currentUser?.profile?.timezone || detectBrowserTimezone()
    );
    updateFormVisibility();
  };

  const openEditTask = (task) => {
    resetTaskModal(task.local_due_date);
    if (editingTaskIdEl) editingTaskIdEl.value = String(task.id);
    if (taskModalTitle) taskModalTitle.textContent = `Edit: ${task.title}`;
    if (plantSelect) {
      plantSelect.value = String(task.plant_id);
      plantSelect.disabled = true;
    }
    if (typeSelect) typeSelect.value = task.task_type;
    if (customLabelInput) customLabelInput.value = task.custom_label || "";
    if (titleInput) titleInput.value = task.title;
    if (dueDateInput) dueDateInput.value = task.local_due_date;
    if (dueTimeInput) dueTimeInput.value = task.local_due_time;
    ensureTimezoneOption(tzSelect, task.task_timezone);
    if (recUnitSelect) recUnitSelect.value = task.recurrence_unit || "none";
    if (recIntervalInput) recIntervalInput.value = String(task.recurrence_interval || 1);
    if (notesInput) notesInput.value = task.notes || "";
    updateFormVisibility();
    openModal(taskModal);
  };

  const openSnoozeModal = (task) => {
    activeSnoozeTaskId = task.id;
    if (snoozeTaskLabel) snoozeTaskLabel.textContent = `${task.title} (${task.plant_name})`;
    if (rescheduleDate) rescheduleDate.value = task.local_due_date;
    if (rescheduleTime) rescheduleTime.value = task.local_due_time;
    if (rescheduleNote) rescheduleNote.value = "";
    openModal(snoozeModal);
  };

  const buildTaskRow = (task) => {
    const row = document.createElement("div");
    row.className = "activity-item";

    const main = document.createElement("div");
    main.className = "activity-item__main";

    const topLine = document.createElement("div");
    topLine.className = "cluster";

    const link = document.createElement("a");
    link.className = "activity-item__title";
    link.href = `./plant-profile.html?id=${task.plant_id}`;
    link.textContent = `${task.title} · ${task.plant_name}`;
    topLine.appendChild(link);

    const typeBadge = document.createElement("span");
    typeBadge.className = "badge badge--neutral";
    typeBadge.textContent =
      task.task_type === "custom" && task.custom_label
        ? task.custom_label
        : TASK_TYPE_LABELS[task.task_type] || task.task_type;
    topLine.appendChild(typeBadge);

    if (task.bucket === "overdue") {
      const ov = document.createElement("span");
      ov.className = "badge badge--terracotta";
      ov.textContent = "Overdue";
      topLine.appendChild(ov);
    } else if (task.bucket === "today") {
      const td = document.createElement("span");
      td.className = "badge badge--forest";
      td.textContent = "Today";
      topLine.appendChild(td);
    }

    if (task.is_adaptive) {
      const ad = document.createElement("span");
      ad.className = "badge badge--sage";
      ad.textContent = "Adaptive";
      topLine.appendChild(ad);
    }

    const sub = document.createElement("span");
    sub.className = "caption";
    const recText = formatRecurrenceLabel(task.recurrence_unit, task.recurrence_interval);
    sub.textContent = task.completed_at
      ? `Completed ${formatShortDate(task.completed_at)} · ${recText}`
      : `${task.local_due_date} at ${task.local_due_time} (${task.task_timezone}) · ${recText} · ${formatDueLabel(
          task.effective_due_at
        )}`;

    main.append(topLine, sub);
    if (task.notes) {
      const instrLine = document.createElement("span");
      instrLine.className = "text-sm";
      instrLine.textContent = task.notes;
      main.appendChild(instrLine);
    }
    if (task.condition_note) {
      const noteLine = document.createElement("span");
      noteLine.className = "caption";
      noteLine.style.color = "var(--color-warning-text)";
      noteLine.textContent = `Adapted: ${task.condition_note}`;
      main.appendChild(noteLine);
    }

    const actions = document.createElement("div");
    actions.className = "cluster";

    if (!task.completed_at) {
      const doneBtn = document.createElement("button");
      doneBtn.type = "button";
      doneBtn.className = "btn btn--sage btn--sm";
      doneBtn.textContent = "Mark as Completed";
      doneBtn.addEventListener("click", async () => {
        await completeCareTask(task.id);
        showToast(
          task.task_type === "watering"
            ? "Watering logged, last-watered updated, and next date scheduled."
            : "Reminder completed and next occurrence scheduled."
        );
        await refreshTasks();
      });

      const snoozeBtn = document.createElement("button");
      snoozeBtn.type = "button";
      snoozeBtn.className = "btn btn--secondary btn--sm";
      snoozeBtn.textContent = "Snooze";
      snoozeBtn.title = "Snooze reminder by 1 day";
      snoozeBtn.addEventListener("click", async () => {
        await snoozeCareTask(task.id, { days: 1 });
        showToast(`Snoozed "${task.title}" for 1 day.`);
        await refreshTasks();
      });

      const reschedBtn = document.createElement("button");
      reschedBtn.type = "button";
      reschedBtn.className = "btn btn--secondary btn--sm";
      reschedBtn.textContent = "Reschedule";
      reschedBtn.addEventListener("click", () => openSnoozeModal(task));

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn btn--ghost btn--sm";
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", () => openEditTask(task));

      actions.append(doneBtn, snoozeBtn, reschedBtn, editBtn);
    } else {
      const badge = document.createElement("span");
      badge.className = "badge badge--sage";
      badge.textContent = "Completed";
      actions.appendChild(badge);
    }

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn--ghost btn--sm";
    delBtn.textContent = "Delete Reminder";
    delBtn.addEventListener("click", async () => {
      const ok = await confirmAction({
        title: "Delete Reminder?",
        message: `Remove "${task.title}" for ${task.plant_name}?`,
        confirmLabel: "Delete Reminder",
      });
      if (!ok) return;
      await deleteCareTask(task.id);
      showToast("Reminder deleted.");
      await refreshTasks();
    });
    actions.appendChild(delBtn);

    row.append(main, actions);
    return row;
  };

  const getFilteredTasks = () => {
    if (activeBucket === "all") return allTasks;
    return allTasks.filter((t) => t.bucket === activeBucket);
  };

  const renderCalendar = () => {
    if (!viewStage) return;

    const overdueCount = allTasks.filter((t) => t.bucket === "overdue").length;
    const todayCount = allTasks.filter((t) => t.bucket === "today").length;
    const upcomingCount = allTasks.filter((t) => t.bucket === "upcoming").length;
    const completedCount = allTasks.filter((t) => t.bucket === "completed").length;

    if (countOverdueEl) countOverdueEl.textContent = String(overdueCount);
    if (countTodayEl) countTodayEl.textContent = String(todayCount);
    if (countUpcomingEl) countUpcomingEl.textContent = String(upcomingCount);
    if (countCompletedEl) countCompletedEl.textContent = String(completedCount);

    const tasks = getFilteredTasks();
    viewStage.replaceChildren();

    if (activeView === "daily") {
      const selectedKey = toLocalDateKey(selectedDate);
      if (rangeTitle) {
        rangeTitle.textContent = selectedDate.toLocaleDateString(undefined, {
          weekday: "long",
          year: "numeric",
          month: "long",
          day: "numeric",
        });
      }

      const dayTasks =
        activeBucket === "all"
          ? tasks.filter(
              (t) => t.local_due_date === selectedKey || t.bucket === "overdue"
            )
          : tasks;

      const list = document.createElement("div");
      list.className = "activity-list";
      if (dayTasks.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.innerHTML = `<p class="text-sm">No tasks in this bucket for ${selectedKey}.</p>`;
        const quickAdd = document.createElement("button");
        quickAdd.type = "button";
        quickAdd.className = "btn btn--primary btn--sm";
        quickAdd.textContent = "Schedule Reminder for This Date";
        quickAdd.addEventListener("click", () => {
          resetTaskModal(selectedKey);
          openModal(taskModal);
        });
        empty.appendChild(quickAdd);
        list.appendChild(empty);
      } else {
        dayTasks.forEach((t) => list.appendChild(buildTaskRow(t)));
      }
      viewStage.appendChild(list);
      return;
    }

    if (activeView === "weekly") {
      const start = new Date(selectedDate);
      const day = start.getDay();
      const diffToMon = (day + 6) % 7;
      start.setDate(start.getDate() - diffToMon);
      const end = new Date(start);
      end.setDate(start.getDate() + 6);

      if (rangeTitle) {
        rangeTitle.textContent = `${start.toLocaleDateString(undefined, {
          month: "short",
          day: "numeric",
        })} – ${end.toLocaleDateString(undefined, {
          month: "short",
          day: "numeric",
          year: "numeric",
        })}`;
      }

      const board = document.createElement("div");
      board.className = "week-board";
      const todayKey = toLocalDateKey(new Date());

      for (let i = 0; i < 7; i += 1) {
        const cur = new Date(start);
        cur.setDate(start.getDate() + i);
        const curKey = toLocalDateKey(cur);

        const col = document.createElement("div");
        col.className = `week-col ${curKey === todayKey ? "week-col--today" : ""}`.trim();

        const head = document.createElement("div");
        head.className = "week-col__head";
        const label = document.createElement("strong");
        label.className = "text-sm";
        label.textContent = cur.toLocaleDateString(undefined, {
          weekday: "short",
          day: "numeric",
        });

        const addMini = document.createElement("button");
        addMini.type = "button";
        addMini.className = "btn btn--ghost btn--sm";
        addMini.textContent = "+";
        addMini.title = `Add reminder on ${curKey}`;
        addMini.addEventListener("click", () => {
          selectedDate = cur;
          resetTaskModal(curKey);
          openModal(taskModal);
        });
        head.append(label, addMini);
        col.appendChild(head);

        const dayItems = tasks.filter((t) => t.local_due_date === curKey);
        if (dayItems.length === 0) {
          const none = document.createElement("span");
          none.className = "caption";
          none.textContent = "Clear";
          col.appendChild(none);
        } else {
          dayItems.forEach((item) => {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = `week-chip ${
              item.bucket === "overdue" ? "week-chip--overdue" : ""
            } ${item.completed_at ? "week-chip--completed" : ""}`.trim();
            chip.innerHTML = `<strong>${item.local_due_time} · ${item.title}</strong><span>${item.plant_name}</span>`;
            chip.addEventListener("click", () => {
              selectedDate = cur;
              activeView = "daily";
              viewButtons.forEach((b) =>
                b.setAttribute("aria-selected", String(b.getAttribute("data-cal-view") === "daily"))
              );
              renderCalendar();
            });
            col.appendChild(chip);
          });
        }
        board.appendChild(col);
      }

      viewStage.appendChild(board);
      return;
    }

    // Monthly View
    const year = selectedDate.getFullYear();
    const month = selectedDate.getMonth();
    const firstOfMonth = new Date(year, month, 1);
    const startOffset = (firstOfMonth.getDay() + 6) % 7;
    const gridStart = new Date(year, month, 1 - startOffset);

    if (rangeTitle) {
      rangeTitle.textContent = firstOfMonth.toLocaleDateString(undefined, {
        month: "long",
        year: "numeric",
      });
    }

    const weekdays = document.createElement("div");
    weekdays.className = "month-weekdays";
    ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].forEach((d) => {
      const span = document.createElement("span");
      span.textContent = d;
      weekdays.appendChild(span);
    });

    const grid = document.createElement("div");
    grid.className = "month-grid";
    const todayKey = toLocalDateKey(new Date());
    const selectedKey = toLocalDateKey(selectedDate);

    for (let cellIdx = 0; cellIdx < 42; cellIdx += 1) {
      const cellDate = new Date(gridStart);
      cellDate.setDate(gridStart.getDate() + cellIdx);
      const cellKey = toLocalDateKey(cellDate);
      const inCurrentMonth = cellDate.getMonth() === month;

      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = `month-cell ${!inCurrentMonth ? "month-cell--muted" : ""} ${
        cellKey === todayKey ? "month-cell--today" : ""
      } ${cellKey === selectedKey ? "month-cell--selected" : ""}`.trim();

      const num = document.createElement("strong");
      num.textContent = String(cellDate.getDate());

      const dayTasks = tasks.filter((t) => t.local_due_date === cellKey);
      const dots = document.createElement("div");
      dots.className = "month-dots";
      dayTasks.slice(0, 5).forEach((t) => {
        const dot = document.createElement("span");
        dot.className = `month-dot ${t.bucket === "overdue" ? "month-dot--overdue" : ""}`.trim();
        dot.title = `${t.title} (${t.plant_name})`;
        dots.appendChild(dot);
      });

      const countSpan = document.createElement("span");
      countSpan.className = "caption";
      countSpan.textContent = dayTasks.length > 0 ? `${dayTasks.length} task${dayTasks.length > 1 ? "s" : ""}` : "";

      cell.append(num, dots, countSpan);
      cell.addEventListener("click", () => {
        selectedDate = cellDate;
        activeView = "daily";
        viewButtons.forEach((b) =>
          b.setAttribute("aria-selected", String(b.getAttribute("data-cal-view") === "daily"))
        );
        renderCalendar();
      });

      grid.appendChild(cell);
    }

    viewStage.append(weekdays, grid);
  };

  const renderWateringOverview = () => {
    if (!wateringOverviewGrid) return;
    wateringOverviewGrid.replaceChildren();
    if (!plantsList.length) {
      const p = document.createElement("p");
      p.className = "text-sm";
      p.style.gridColumn = "1 / -1";
      p.textContent = "Add a plant in My Garden to see personalized watering estimates here.";
      wateringOverviewGrid.appendChild(p);
      return;
    }

    plantsList.forEach((plant) => {
      const card = document.createElement("div");
      card.className = "info-kv stack stack--sm";

      const titleLink = document.createElement("a");
      titleLink.href = `./plant-profile.html?id=${plant.id}`;
      titleLink.className = "activity-item__title";
      titleLink.textContent = plant.name;

      const lastWateredLine = document.createElement("span");
      lastWateredLine.className = "caption";
      lastWateredLine.textContent = `Last watered: ${
        plant.last_watered_at ? formatShortDate(plant.last_watered_at) : "Not logged yet"
      }`;

      const nextWaterLine = document.createElement("span");
      nextWaterLine.className = "text-sm";
      const nextDue = plant.next_watering_task
        ? formatDueLabel(plant.next_watering_task.effective_due_at || plant.next_watering_task.due_at)
        : plant.suggested_next_watering_at
        ? `Est. ${formatDueLabel(plant.suggested_next_watering_at)}`
        : `Every ${plant.watering_frequency_days} days`;
      nextWaterLine.innerHTML = `<strong>Suggested next watering:</strong> `;
      nextWaterLine.append(document.createTextNode(nextDue));

      const freqLine = document.createElement("span");
      freqLine.className = "caption";
      freqLine.textContent = `Watering frequency: Every ~${plant.watering_frequency_days} days`;

      const instrLine = document.createElement("span");
      instrLine.className = "caption";
      instrLine.textContent = `Instructions: ${plant.watering_preference}`;

      const soilEstLine = document.createElement("span");
      soilEstLine.className = "caption";
      soilEstLine.style.color = "var(--color-terracotta)";
      soilEstLine.textContent =
        plant.soil_check_notice ||
        "Estimated schedule — check the top 3–5 cm of soil before watering.";

      card.append(
        titleLink,
        lastWateredLine,
        nextWaterLine,
        freqLine,
        instrLine,
        soilEstLine
      );
      wateringOverviewGrid.appendChild(card);
    });
  };

  const refreshTasks = async () => {
    try {
      const [tasksRes, latestPlants] = await Promise.all([
        listCareTasks("all"),
        listPlants({ sort: "name_asc" }).catch(() => plantsList),
      ]);
      allTasks = tasksRes;
      if (Array.isArray(latestPlants)) {
        plantsList = latestPlants;
      }
      renderWateringOverview();
      renderCalendar();
    } catch (error) {
      if (error.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      showToast(error.message, { variant: "terracotta" });
    }
  };

  const populatePlantDropdowns = async () => {
    try {
      plantsList = await listPlants({ sort: "name_asc" });
      [plantSelect, smartPlantSelect, adaptPlantSelect].forEach((sel) => {
        if (!sel) return;
        sel.replaceChildren();
        if (plantsList.length === 0) {
          const opt = document.createElement("option");
          opt.value = "";
          opt.textContent = "Add a plant in My Garden first";
          sel.appendChild(opt);
          return;
        }
        plantsList.forEach((p) => {
          const opt = document.createElement("option");
          opt.value = String(p.id);
          opt.textContent = `${p.name}${p.species ? ` (${p.species})` : ""}`;
          sel.appendChild(opt);
        });
      });

      const disabled = plantsList.length === 0;
      if (saveTaskBtn) saveTaskBtn.disabled = disabled;
      if (suggestBtn) suggestBtn.disabled = disabled;
      if (adaptBtn) adaptBtn.disabled = disabled;
    } catch {
      // Redirect handled by refreshTasks
    }
  };

  const syncNotificationPreferencesUI = async () => {
    try {
      currentUser = await fetchCurrentUser();
      const prof = currentUser.profile || {};
      ensureTimezoneOption(prefTzSelect, prof.timezone || detectBrowserTimezone());
      ensureTimezoneOption(tzSelect, prof.timezone || detectBrowserTimezone());
      if (prefBrowserChk) prefBrowserChk.checked = Boolean(prof.notify_browser);
      if (prefPushChk) prefPushChk.checked = Boolean(prof.notify_push);
      if (prefEmailChk) prefEmailChk.checked = Boolean(prof.notify_email);
      if (prefRemindersChk) prefRemindersChk.checked = Boolean(prof.notify_care_reminders);

      const pushRes = await getPushSubscriptionStatus();
      if (pushStatusLabel) pushStatusLabel.textContent = pushRes.message;
    } catch {
      // Handled by auth guard
    }
  };

  // Event Listeners
  bucketButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeBucket = btn.getAttribute("data-bucket-filter") || "all";
      bucketButtons.forEach((b) => b.classList.toggle("is-active", b === btn));
      renderCalendar();
    });
  });

  viewButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeView = btn.getAttribute("data-cal-view") || "daily";
      viewButtons.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
      renderCalendar();
    });
  });

  prevBtn?.addEventListener("click", () => {
    if (activeView === "daily") selectedDate.setDate(selectedDate.getDate() - 1);
    else if (activeView === "weekly") selectedDate.setDate(selectedDate.getDate() - 7);
    else selectedDate.setMonth(selectedDate.getMonth() - 1);
    renderCalendar();
  });

  todayBtn?.addEventListener("click", () => {
    selectedDate = new Date();
    renderCalendar();
  });

  nextBtn?.addEventListener("click", () => {
    if (activeView === "daily") selectedDate.setDate(selectedDate.getDate() + 1);
    else if (activeView === "weekly") selectedDate.setDate(selectedDate.getDate() + 7);
    else selectedDate.setMonth(selectedDate.getMonth() + 1);
    renderCalendar();
  });

  openCreateBtn?.addEventListener("click", () => {
    resetTaskModal();
    openModal(taskModal);
  });

  closeTaskModalBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(taskModal))
  );
  closeSnoozeBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(snoozeModal))
  );

  typeSelect?.addEventListener("change", updateFormVisibility);
  recUnitSelect?.addEventListener("change", updateFormVisibility);

  taskForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const editingId = editingTaskIdEl?.value ? Number(editingTaskIdEl.value) : null;
    const plantId = Number(plantSelect?.value);
    const title = titleInput?.value.trim();
    const dateStr = dueDateInput?.value;
    const timeStr = dueTimeInput?.value || "09:00";

    if ((!editingId && !plantId) || !title || !dateStr) {
      showToast("Select a plant, title, and date.", { variant: "terracotta" });
      return;
    }

    const localIso = `${dateStr}T${timeStr}:00`;
    const payload = {
      task_type: typeSelect?.value || "watering",
      custom_label: typeSelect?.value === "custom" ? customLabelInput?.value.trim() || null : null,
      title,
      notes: notesInput?.value.trim() || null,
      due_at: localIso,
      recurrence_unit: recUnitSelect?.value || "none",
      recurrence_interval:
        recUnitSelect?.value === "none" ? 1 : Number(recIntervalInput?.value || 1),
      task_timezone: tzSelect?.value || "UTC",
    };

    setButtonLoading(saveTaskBtn, true, "Saving...");
    try {
      if (editingId) {
        await updateCareTask(editingId, payload);
        showToast("Reminder updated.");
      } else {
        await addPlantCareTask(plantId, payload);
        showToast("Reminder created.");
      }
      closeModal(taskModal);
      await refreshTasks();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(saveTaskBtn, false);
    }
  });

  // Snooze quick options
  document.querySelectorAll("[data-snooze-preset]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!activeSnoozeTaskId) return;
      const preset = btn.getAttribute("data-snooze-preset");
      const payload =
        preset === "3h" ? { minutes: 180 } : preset === "3d" ? { days: 3 } : { days: 1 };
      try {
        await snoozeCareTask(activeSnoozeTaskId, payload);
        closeModal(snoozeModal);
        showToast("Reminder snoozed.");
        await refreshTasks();
      } catch (error) {
        showToast(error.message, { variant: "terracotta" });
      }
    });
  });

  rescheduleForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!activeSnoozeTaskId || !rescheduleDate?.value) return;
    setButtonLoading(rescheduleBtn, true, "Rescheduling...");
    try {
      await rescheduleCareTask(activeSnoozeTaskId, {
        due_at: `${rescheduleDate.value}T${rescheduleTime?.value || "09:00"}:00`,
        task_timezone: currentUser?.profile?.timezone || detectBrowserTimezone(),
        condition_note: rescheduleNote?.value.trim() || null,
      });
      closeModal(snoozeModal);
      showToast("Reminder rescheduled.");
      await refreshTasks();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(rescheduleBtn, false);
    }
  });

  // Smart Suggestions
  suggestBtn?.addEventListener("click", async () => {
    const plantId = Number(smartPlantSelect?.value);
    if (!plantId || !suggestionsList) return;
    setButtonLoading(suggestBtn, true, "Analyzing...");
    try {
      const items = await getPlantSuggestedSchedules(plantId);
      suggestionsList.replaceChildren();
      items.forEach((item) => {
        const label = document.createElement("label");
        label.className = "suggestion-item";
        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = true;
        chk.value = item.task_type;

        const textWrap = document.createElement("div");
        textWrap.className = "stack stack--sm";
        const head = document.createElement("strong");
        head.className = "text-sm";
        head.textContent = `${item.title} (${formatRecurrenceLabel(
          item.recurrence_unit,
          item.recurrence_interval
        )})`;
        const rat = document.createElement("span");
        rat.className = "caption";
        rat.textContent = item.rationale;
        textWrap.append(head, rat);

        label.append(chk, textWrap);
        suggestionsList.appendChild(label);
      });
      if (applySuggestionsBtn) applySuggestionsBtn.hidden = items.length === 0;
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(suggestBtn, false);
    }
  });

  applySuggestionsBtn?.addEventListener("click", async () => {
    const plantId = Number(smartPlantSelect?.value);
    if (!plantId || !suggestionsList) return;
    const selectedTypes = Array.from(
      suggestionsList.querySelectorAll('input[type="checkbox"]:checked')
    ).map((el) => el.value);

    if (selectedTypes.length === 0) {
      showToast("Select at least one schedule to apply.", { variant: "terracotta" });
      return;
    }

    setButtonLoading(applySuggestionsBtn, true, "Applying...");
    try {
      const created = await applyPlantSuggestedSchedules(plantId, {
        task_types: selectedTypes,
        task_timezone: currentUser?.profile?.timezone || detectBrowserTimezone(),
      });
      showToast(`Added ${created.length} intelligent reminder(s).`);
      await refreshTasks();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(applySuggestionsBtn, false);
    }
  });

  // Condition Adaptation
  adaptForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const plantId = Number(adaptPlantSelect?.value);
    if (!plantId) return;
    setButtonLoading(adaptBtn, true, "Adjusting...");
    try {
      const res = await adaptPlantSchedules(plantId, {
        condition: adaptConditionSelect?.value || "soil_still_wet",
        notes: adaptNotesInput?.value.trim() || null,
      });
      showToast(res.summary);
      adaptNotesInput.value = "";
      await refreshTasks();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(adaptBtn, false);
    }
  });

  // Notification Preferences & Channels
  prefDetectTzBtn?.addEventListener("click", () => {
    const detected = detectBrowserTimezone();
    ensureTimezoneOption(prefTzSelect, detected);
    showToast(`Detected timezone: ${detected}`);
  });

  enableBrowserBtn?.addEventListener("click", async () => {
    const res = await requestNotificationPermission();
    if (res.permission === "granted") {
      if (prefBrowserChk) prefBrowserChk.checked = true;
      showToast("Browser notification permission granted.");
    } else {
      showToast(`Notification permission: ${res.permission}`, { variant: "terracotta" });
    }
  });

  enablePushBtn?.addEventListener("click", async () => {
    setButtonLoading(enablePushBtn, true, "Enabling...");
    try {
      const sub = await registerPushChannel();
      const statusRes = await savePushSubscription(sub);
      if (prefPushChk) prefPushChk.checked = true;
      if (pushStatusLabel) pushStatusLabel.textContent = statusRes.message;
      showToast("Optional push channel registered.");
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(enablePushBtn, false);
    }
  });

  checkNowBtn?.addEventListener("click", async () => {
    setButtonLoading(checkNowBtn, true, "Checking...");
    try {
      const sum = await checkRemindersNow();
      showToast(
        `Checked ${sum.checked_tasks} task(s): ${sum.notifications_created} due, ${sum.overdue_alerts_created} overdue alert(s).`
      );
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(checkNowBtn, false);
    }
  });

  prefForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    setButtonLoading(prefSaveBtn, true, "Saving...");
    try {
      currentUser = await updateNotificationPreferences({
        timezone: prefTzSelect?.value || "UTC",
        notify_browser: Boolean(prefBrowserChk?.checked),
        notify_push: Boolean(prefPushChk?.checked),
        notify_email: Boolean(prefEmailChk?.checked),
        notify_care_reminders: Boolean(prefRemindersChk?.checked),
        notify_weather_alerts: Boolean(currentUser?.profile?.notify_weather_alerts ?? true),
      });
      if (!prefPushChk?.checked) {
        const res = await removePushSubscription();
        if (pushStatusLabel) pushStatusLabel.textContent = res.message;
      }
      showToast("Timezone & notification preferences saved.");
      await refreshTasks();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(prefSaveBtn, false);
    }
  });

  // Populate condition select labels cleanly
  if (adaptConditionSelect && adaptConditionSelect.options.length === 0) {
    Object.entries(CONDITION_LABELS).forEach(([val, label]) => {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      adaptConditionSelect.appendChild(opt);
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (taskModal && !taskModal.hidden) closeModal(taskModal);
      if (snoozeModal && !snoozeModal.hidden) closeModal(snoozeModal);
    }
  });

  syncNotificationPreferencesUI();
  populatePlantDropdowns();
  refreshTasks();
}
