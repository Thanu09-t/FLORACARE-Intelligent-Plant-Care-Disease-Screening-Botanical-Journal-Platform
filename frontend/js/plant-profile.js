/**
 * FLORACARE Individual Plant Profile Controller
 * Displays full specimen details, reminders, activity log, health reports,
 * growth photographs gallery, and personal notes.
 */

import {
  addPlantCareTask,
  addPlantHealthReport,
  applyPlantSuggestedSchedules,
  completeCareTask,
  deleteCareTask,
  deletePlant,
  deletePlantImage,
  getPlantCareRecommendations,
  getPlantDetail,
  getPlantReportPdfUrl,
  listFilteredDiagnosisScans,
  snoozeCareTask,
  updatePlant,
  uploadPlantImage,
} from "./api.js";
import {
  CATEGORY_LABELS,
  createHealthBadge,
  detectBrowserTimezone,
  formatDueLabel,
  formatRecurrenceLabel,
  formatShortDate,
  resolvePlantPhotoSrc,
  SUNLIGHT_LABELS,
  TASK_TYPE_LABELS,
} from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

export function initPlantProfilePage() {
  const root = document.querySelector("#plant-profile-root");
  if (!root) return;

  const params = new URLSearchParams(window.location.search);
  const plantId = Number(params.get("id"));
  if (!plantId || Number.isNaN(plantId)) {
    window.location.href = "./my-garden.html";
    return;
  }

  const coverImg = document.querySelector("#plant-cover-img");
  const coverInput = document.querySelector("#plant-cover-input");
  const coverBtn = document.querySelector("#plant-cover-btn");

  const nameEl = document.querySelector("#plant-title");
  const speciesEl = document.querySelector("#plant-species");
  const healthBadgeSlot = document.querySelector("#plant-health-badge");
  const infoGridEl = document.querySelector("#plant-info-grid");
  const careGridEl = document.querySelector("#plant-care-grid");

  const upcomingList = document.querySelector("#plant-upcoming-list");
  const previousList = document.querySelector("#plant-previous-list");
  const diagnosisList = document.querySelector("#plant-diagnosis-list");
  const galleryEl = document.querySelector("#plant-growth-gallery");

  const reminderForm = document.querySelector("#add-reminder-form");
  const reminderBtn = document.querySelector("#add-reminder-btn");

  const healthForm = document.querySelector("#add-health-form");
  const healthBtn = document.querySelector("#add-health-btn");

  const growthForm = document.querySelector("#add-growth-photo-form");
  const growthFileInput = document.querySelector("#growth-photo-file");
  const growthCaptionInput = document.querySelector("#growth-photo-caption");
  const growthDateInput = document.querySelector("#growth-photo-date");
  const growthBtn = document.querySelector("#add-growth-photo-btn");

  const notesForm = document.querySelector("#plant-notes-form");
  const notesTextarea = document.querySelector("#plant-personal-notes");
  const notesBtn = document.querySelector("#save-notes-btn");
  const deletePlantBtn = document.querySelector("#profile-delete-plant-btn");

  const renderInfoItem = (label, value) => {
    const box = document.createElement("div");
    box.className = "info-kv";
    const lbl = document.createElement("span");
    lbl.className = "caption";
    lbl.textContent = label;
    const val = document.createElement("strong");
    val.className = "text-sm";
    val.style.color = "var(--color-evergreen)";
    val.textContent = value;
    box.append(lbl, val);
    return box;
  };

  const loadPlant = async () => {
    try {
      const plant = await getPlantDetail(plantId);

      document.title = `${plant.name} — FLORACARE`;
      if (coverImg) {
        coverImg.src = resolvePlantPhotoSrc(plant.primary_image_url);
        coverImg.alt = plant.name;
      }
      if (nameEl) nameEl.textContent = plant.name;
      if (speciesEl) speciesEl.textContent = plant.species || "Species not specified";

      if (healthBadgeSlot) {
        healthBadgeSlot.replaceChildren(createHealthBadge(plant.health_status));
      }

      if (infoGridEl) {
        infoGridEl.replaceChildren(
          renderInfoItem("Category", CATEGORY_LABELS[plant.category] || plant.category),
          renderInfoItem("Environment", plant.environment === "outdoor" ? "Outdoor" : "Indoor"),
          renderInfoItem("Location", plant.location_detail || "Not specified"),
          renderInfoItem("Pot Size", (plant.pot_size || "medium").replace("_", " ")),
          renderInfoItem("Date Planted / Purchased", formatShortDate(plant.acquired_date))
        );
      }

      if (careGridEl) {
        const nextWaterText = plant.next_watering_task
          ? formatDueLabel(plant.next_watering_task.effective_due_at || plant.next_watering_task.due_at)
          : plant.suggested_next_watering_at
          ? `Est. ${formatDueLabel(plant.suggested_next_watering_at)}`
          : `Every ${plant.watering_frequency_days} days`;
        careGridEl.replaceChildren(
          renderInfoItem("Sunlight", SUNLIGHT_LABELS[plant.sunlight] || plant.sunlight),
          renderInfoItem("Soil Type", plant.soil_type || "Standard well-draining mix"),
          renderInfoItem("Watering Frequency", `Every ~${plant.watering_frequency_days} days`),
          renderInfoItem("Suggested Next Watering", nextWaterText),
          renderInfoItem("Watering Guidance", plant.watering_preference),
          renderInfoItem("Last Watered", plant.last_watered_at ? formatShortDate(plant.last_watered_at) : "Not logged yet")
        );
      }

      const wateringSummaryEl = document.querySelector("#plant-watering-summary");
      if (wateringSummaryEl) {
        const wateringLogs = (plant.previous_activities || []).filter((t) => t.task_type === "watering");
        const lastStr = plant.last_watered_at
          ? formatShortDate(plant.last_watered_at)
          : wateringLogs[0]
          ? formatShortDate(wateringLogs[0].completed_at)
          : "Not logged yet";
        const nextStr = plant.next_watering_task
          ? formatDueLabel(plant.next_watering_task.effective_due_at || plant.next_watering_task.due_at)
          : plant.suggested_next_watering_at
          ? `Est. ${formatDueLabel(plant.suggested_next_watering_at)}`
          : `Every ${plant.watering_frequency_days} days`;
        wateringSummaryEl.innerHTML = `<div class="stack stack--sm"><span class="text-sm"><strong>Last Watered:</strong> ${lastStr} · <strong>Suggested Next:</strong> ${nextStr} (${plant.watering_frequency_days}d cadence)</span><span class="caption">${plant.soil_check_notice || "Estimated schedule — check the top 3–5 cm of soil before watering."}</span></div>`;
      }

      const doctorHeroLink = document.querySelector("#profile-doctor-link");
      if (doctorHeroLink) doctorHeroLink.href = `./plant-doctor.html?plant_id=${plant.id}`;
      const editPlantLink = document.querySelector("#profile-edit-plant-link");
      if (editPlantLink) editPlantLink.href = `./my-garden.html?edit=${plant.id}`;
      const doctorInlineLink = document.querySelector("#profile-doctor-inline-link");
      if (doctorInlineLink) doctorInlineLink.href = `./plant-doctor.html?plant_id=${plant.id}`;
      const growthLink = document.querySelector("#profile-growth-link");
      if (growthLink) growthLink.href = `./growth-journal.html?plant_id=${plant.id}`;
      const rescueLink = document.querySelector("#profile-rescue-link");
      if (rescueLink) rescueLink.href = `./rescue.html?plant_id=${plant.id}`;
      const pdfLink = document.querySelector("#profile-pdf-link");
      if (pdfLink) {
        pdfLink.href = getPlantReportPdfUrl(plant.id);
        pdfLink.hidden = false;
      }

      getPlantCareRecommendations(plant.id)
        .then((intel) => {
          const headEl = document.querySelector("#care-intel-headline");
          const intBadge = document.querySelector("#care-intel-interval");
          const pillsEl = document.querySelector("#care-intel-inputs");
          const ratEl = document.querySelector("#care-intel-rationale");
          const actEl = document.querySelector("#care-intel-actions");
          const seaEl = document.querySelector("#care-intel-seasonal");

          if (headEl) headEl.textContent = intel.headline;
          if (intBadge) intBadge.textContent = `Check every ~${intel.suggested_interval_days}d`;
          if (seaEl) seaEl.textContent = intel.seasonal_guidance;
          if (pillsEl) {
            pillsEl.replaceChildren();
            Object.entries(intel.inputs_considered || {}).forEach(([k, v]) => {
              const span = document.createElement("span");
              span.className = "input-pill";
              span.textContent = `${k.replace("_", " ")}: ${v}`;
              pillsEl.appendChild(span);
            });
          }
          if (ratEl) {
            ratEl.replaceChildren();
            (intel.rationale || []).forEach((line) => {
              const li = document.createElement("li");
              li.textContent = line;
              ratEl.appendChild(li);
            });
          }
          if (actEl) {
            actEl.replaceChildren();
            (intel.care_actions || []).forEach((line) => {
              const li = document.createElement("li");
              li.textContent = line;
              actEl.appendChild(li);
            });
          }
        })
        .catch(() => {});

      if (notesTextarea) {
        notesTextarea.value = plant.notes || "";
      }

      // Upcoming Reminders
      if (upcomingList) {
        upcomingList.replaceChildren();
        if (plant.upcoming_reminders.length === 0) {
          const p = document.createElement("p");
          p.className = "text-sm";
          p.textContent = "No upcoming reminders scheduled. Add one below.";
          upcomingList.appendChild(p);
        } else {
          plant.upcoming_reminders.forEach((task) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const left = document.createElement("div");
            left.className = "activity-item__main";
            const t = document.createElement("strong");
            t.className = "text-sm";
            t.style.color = "var(--color-evergreen)";
            t.textContent = task.title;
            const sub = document.createElement("span");
            sub.className = "caption";
            const recStr = formatRecurrenceLabel(task.recurrence_unit, task.recurrence_interval);
            sub.textContent = `${TASK_TYPE_LABELS[task.task_type] || task.task_type} · ${recStr} · ${formatDueLabel(
              task.effective_due_at
            )}`;
            left.append(t, sub);

            const btns = document.createElement("div");
            btns.className = "cluster";

            const doneBtn = document.createElement("button");
            doneBtn.type = "button";
            doneBtn.className = "btn btn--sage btn--sm";
            doneBtn.textContent = "Complete";
            doneBtn.addEventListener("click", async () => {
              await completeCareTask(task.id);
              showToast("Activity completed and next occurrence scheduled.");
              await loadPlant();
            });

            const snoozeBtn = document.createElement("button");
            snoozeBtn.type = "button";
            snoozeBtn.className = "btn btn--secondary btn--sm";
            snoozeBtn.textContent = "Snooze +1d";
            snoozeBtn.addEventListener("click", async () => {
              await snoozeCareTask(task.id, { days: 1 });
              showToast("Snoozed 1 day.");
              await loadPlant();
            });

            const removeBtn = document.createElement("button");
            removeBtn.type = "button";
            removeBtn.className = "btn btn--ghost btn--sm";
            removeBtn.textContent = "Remove";
            removeBtn.addEventListener("click", async () => {
              await deleteCareTask(task.id);
              showToast("Reminder deleted.");
              await loadPlant();
            });

            btns.append(doneBtn, snoozeBtn, removeBtn);
            row.append(left, btns);
            upcomingList.appendChild(row);
          });
        }
      }

      // Previous Activities
      if (previousList) {
        previousList.replaceChildren();
        if (plant.previous_activities.length === 0) {
          const p = document.createElement("p");
          p.className = "text-sm";
          p.textContent = "No completed activities recorded yet.";
          previousList.appendChild(p);
        } else {
          plant.previous_activities.forEach((task) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const left = document.createElement("div");
            left.className = "activity-item__main";
            const t = document.createElement("strong");
            t.className = "text-sm";
            t.textContent = task.title;
            const sub = document.createElement("span");
            sub.className = "caption";
            sub.textContent = `Completed ${formatShortDate(task.completed_at)}`;
            left.append(t, sub);
            const badge = document.createElement("span");
            badge.className = "badge badge--sage";
            badge.textContent = TASK_TYPE_LABELS[task.task_type] || task.task_type;
            row.append(left, badge);
            previousList.appendChild(row);
          });
        }
      }

      // Diagnosis History (Manual Health Reports + Linked AI Plant Doctor Scans)
      if (diagnosisList) {
        diagnosisList.replaceChildren();
        const linkedScans = await listFilteredDiagnosisScans({ plant_id: plant.id }).catch(() => []);
        if (plant.diagnosis_history.length === 0 && linkedScans.length === 0) {
          const p = document.createElement("p");
          p.className = "text-sm";
          p.textContent =
            "No diagnosis reports recorded yet. Log a manual health check below or scan a leaf in AI Plant Doctor.";
          diagnosisList.appendChild(p);
        } else {
          linkedScans.forEach((scan) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const left = document.createElement("div");
            left.className = "activity-item__main";
            const title = document.createElement("strong");
            title.className = "text-sm";
            title.textContent = `AI Scan: ${scan.most_likely_problem}`;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.textContent = `${formatShortDate(scan.created_at)} · Severity: ${
              scan.severity_level || "Unable to determine"
            }${scan.observation_notes ? ` · Note: ${scan.observation_notes}` : ""}`;
            left.append(title, meta);

            const badge = document.createElement("span");
            const lbl = scan.health_status_label || "Unable to Identify";
            badge.className = `badge ${
              lbl === "Healthy"
                ? "badge--forest"
                : lbl === "Needs Attention"
                ? "badge--terracotta"
                : lbl === "Possible Disease"
                ? "badge--danger"
                : "badge--neutral"
            }`;
            badge.textContent = lbl;

            const thumbLink = document.createElement("a");
            thumbLink.href = `./diagnosis-history.html?scan_id=${scan.id}`;
            thumbLink.className = "btn btn--ghost btn--sm";
            thumbLink.textContent = "Inspect Scan";

            const right = document.createElement("div");
            right.className = "cluster";
            right.append(badge, thumbLink);
            row.append(left, right);
            diagnosisList.appendChild(row);
          });

          plant.diagnosis_history.forEach((rep) => {
            const row = document.createElement("div");
            row.className = "activity-item";
            const left = document.createElement("div");
            left.className = "activity-item__main";
            const title = document.createElement("strong");
            title.className = "text-sm";
            title.textContent = rep.summary;
            const meta = document.createElement("span");
            meta.className = "caption";
            meta.textContent = `${formatShortDate(rep.created_at)} · ${
              rep.details || rep.source.replace("_", " ")
            }`;
            left.append(title, meta);
            row.append(left, createHealthBadge(rep.status));
            diagnosisList.appendChild(row);
          });
        }
      }

      // Growth Photographs
      if (galleryEl) {
        galleryEl.replaceChildren();
        if (plant.images.length === 0) {
          const p = document.createElement("p");
          p.className = "text-sm";
          p.textContent = "No photographs uploaded yet. Add a growth milestone photo below.";
          galleryEl.appendChild(p);
        } else {
          plant.images.forEach((imgItem) => {
            const fig = document.createElement("figure");
            fig.className = "growth-photo-card";
            const imageEl = document.createElement("img");
            imageEl.src = resolvePlantPhotoSrc(imgItem.url);
            imageEl.alt = imgItem.caption || `${plant.name} photograph`;

            const cap = document.createElement("figcaption");
            cap.className = "growth-photo-card__caption";
            const text = document.createElement("span");
            text.textContent =
              imgItem.caption ||
              `${imgItem.is_primary ? "Cover" : "Growth"} · ${formatShortDate(
                imgItem.taken_at || imgItem.created_at
              )}`;

            const delImgBtn = document.createElement("button");
            delImgBtn.type = "button";
            delImgBtn.className = "btn btn--ghost btn--sm";
            delImgBtn.textContent = "Delete";
            delImgBtn.addEventListener("click", async () => {
              await deletePlantImage(plant.id, imgItem.id);
              showToast("Photograph removed.");
              await loadPlant();
            });

            cap.append(text, delImgBtn);
            fig.append(imageEl, cap);
            galleryEl.appendChild(fig);
          });
        }
      }
    } catch (error) {
      if (error.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(
          window.location.pathname + window.location.search
        )}`;
        return;
      }
      showToast(error.message, { variant: "terracotta" });
      if (error.status === 404) {
        window.setTimeout(() => {
          window.location.href = "./my-garden.html";
        }, 1200);
      }
    }
  };

  coverBtn?.addEventListener("click", () => coverInput?.click());
  coverInput?.addEventListener("change", async () => {
    const file = coverInput.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("image", file);
    fd.append("image_type", "cover");
    fd.append("is_primary", "true");
    setButtonLoading(coverBtn, true, "Uploading...");
    try {
      await uploadPlantImage(plantId, fd);
      showToast("Cover photograph updated.");
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      coverInput.value = "";
      setButtonLoading(coverBtn, false);
    }
  });

  const smartBtn = document.querySelector("#profile-smart-schedule-btn");
  smartBtn?.addEventListener("click", async () => {
    setButtonLoading(smartBtn, true, "Generating...");
    try {
      const created = await applyPlantSuggestedSchedules(plantId, {
        task_timezone: detectBrowserTimezone(),
      });
      showToast(
        created.length > 0
          ? `Added ${created.length} intelligent reminder(s) based on species and light.`
          : "All recommended schedules are already active for this plant."
      );
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(smartBtn, false);
    }
  });

  reminderForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const titleEl = document.querySelector("#reminder-title");
    const typeEl = document.querySelector("#reminder-type");
    const dateEl = document.querySelector("#reminder-due-date");
    const timeEl = document.querySelector("#reminder-due-time");
    const unitEl = document.querySelector("#reminder-rec-unit");
    const recurEl = document.querySelector("#reminder-recurrence");

    if (!titleEl?.value.trim() || !dateEl?.value) {
      showToast("Provide a reminder title and due date.", { variant: "terracotta" });
      return;
    }

    const recUnit = unitEl?.value || "none";
    setButtonLoading(reminderBtn, true, "Adding...");
    try {
      await addPlantCareTask(plantId, {
        title: titleEl.value.trim(),
        task_type: typeEl?.value || "watering",
        due_at: `${dateEl.value}T${timeEl?.value || "09:00"}:00`,
        recurrence_unit: recUnit,
        recurrence_interval: recUnit === "none" ? 1 : Number(recurEl?.value || 1),
        task_timezone: detectBrowserTimezone(),
      });
      reminderForm.reset();
      showToast("Care reminder scheduled.");
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(reminderBtn, false);
    }
  });

  healthForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const statusEl = document.querySelector("#health-report-status");
    const summaryEl = document.querySelector("#health-report-summary");
    const detailsEl = document.querySelector("#health-report-details");

    if (!summaryEl?.value.trim()) {
      showToast("Enter a short observation summary.", { variant: "terracotta" });
      return;
    }

    setButtonLoading(healthBtn, true, "Recording...");
    try {
      await addPlantHealthReport(plantId, {
        status: statusEl?.value || "healthy",
        summary: summaryEl.value.trim(),
        details: detailsEl?.value.trim() || null,
      });
      healthForm.reset();
      showToast("Health observation logged.");
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(healthBtn, false);
    }
  });

  growthForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = growthFileInput?.files?.[0];
    if (!file) {
      showToast("Select a photograph to upload.", { variant: "terracotta" });
      return;
    }

    const fd = new FormData();
    fd.append("image", file);
    fd.append("image_type", "growth");
    fd.append("is_primary", "false");
    if (growthCaptionInput?.value.trim()) {
      fd.append("caption", growthCaptionInput.value.trim());
    }
    if (growthDateInput?.value) {
      fd.append("taken_at", growthDateInput.value);
    }

    setButtonLoading(growthBtn, true, "Uploading...");
    try {
      await uploadPlantImage(plantId, fd);
      growthForm.reset();
      showToast("Growth photograph added.");
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(growthBtn, false);
    }
  });

  notesForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    setButtonLoading(notesBtn, true, "Saving...");
    try {
      await updatePlant(plantId, { notes: notesTextarea?.value.trim() || null });
      showToast("Personal notes saved.");
      await loadPlant();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(notesBtn, false);
    }
  });

  deletePlantBtn?.addEventListener("click", async () => {
    const ok = await confirmAction({
      title: "Remove Plant From Garden?",
      message: "Permanently delete this plant along with its reminders, photos, and growth logs?",
      confirmLabel: "Delete Plant",
    });
    if (!ok) return;
    setButtonLoading(deletePlantBtn, true, "Deleting...");
    try {
      await deletePlant(plantId);
      showToast("Plant removed.");
      window.location.href = "./my-garden.html";
    } catch (error) {
      setButtonLoading(deletePlantBtn, false);
      showToast(error.message, { variant: "terracotta" });
    }
  });

  loadPlant();
}
