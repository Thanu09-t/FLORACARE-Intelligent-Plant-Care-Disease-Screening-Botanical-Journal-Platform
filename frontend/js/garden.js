/**
 * FLORACARE My Garden Collection Controller
 * Manages user plant registration, searchable species autocomplete, photo uploads,
 * adaptive schedule previews, reminder confirmation, filtering, editing, and deletion.
 */

import {
  applyPlantSuggestedSchedules,
  createPlant,
  deletePlant,
  deletePlantImage,
  estimatePlantSchedule,
  getPlantDetail,
  getPlantSuggestedSchedules,
  listPlants,
  searchPlantLibrary,
  updatePlant,
  uploadPlantImage,
} from "./api.js";
import { setFieldState, validateNumberRange, validateText } from "./forms.js";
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
import { setButtonLoading, showToast } from "./ui.js";

const DEFAULT_PLANT_ILLUSTRATION = "../assets/images/botanical-plate-specimen.svg";
const PRESET_LOCATIONS = ["Living Room", "Bedroom", "Balcony", "Garden", "Terrace", "Office"];
const INDOOR_LOCATIONS = new Set(["Living Room", "Bedroom", "Office"]);
const OUTDOOR_LOCATIONS = new Set(["Balcony", "Garden", "Terrace"]);

export function initMyGardenPage() {
  const gridEl = document.querySelector("#garden-plant-grid");
  if (!gridEl) return;

  const countEl = document.querySelector("#garden-plant-count");
  const searchInput = document.querySelector("#garden-search");
  const categorySelect = document.querySelector("#garden-category");
  const envSelect = document.querySelector("#garden-environment");
  const sortSelect = document.querySelector("#garden-sort");
  const addPlantBtn = document.querySelector("#open-add-plant-btn");

  const formModal = document.querySelector("#plant-form-modal");
  const modalTitle = document.querySelector("#plant-modal-title");
  const closeModalBtns = document.querySelectorAll("[data-close-plant-modal]");
  const plantForm = document.querySelector("#plant-form");
  const saveBtn = document.querySelector("#plant-save-btn");

  const scheduleModal = document.querySelector("#schedule-confirm-modal");
  const scheduleModalTitle = document.querySelector("#schedule-modal-title");
  const scheduleModalSubtitle = document.querySelector("#schedule-modal-subtitle");
  const scheduleBanner = document.querySelector("#schedule-confirm-banner");
  const scheduleWateringSummary = document.querySelector("#schedule-watering-summary");
  const scheduleWateringBadge = document.querySelector("#schedule-watering-badge");
  const scheduleDisclaimer = document.querySelector("#schedule-disclaimer-text");
  const scheduleReviewList = document.querySelector("#schedule-review-list");
  const confirmSchedulesBtn = document.querySelector("#confirm-schedules-btn");
  const closeScheduleBtns = document.querySelectorAll("[data-close-schedule-modal]");

  const deleteModal = document.querySelector("#delete-plant-modal");
  const deleteNameEl = document.querySelector("#delete-plant-name");
  const confirmDeleteBtn = document.querySelector("#confirm-delete-plant-btn");
  const cancelDeleteBtns = document.querySelectorAll("[data-close-delete-modal]");

  // Photo controls
  const photoDropzone = document.querySelector("#plant-photo-dropzone");
  const photoInput = document.querySelector("#plant-photo-input");
  const photoPreview = document.querySelector("#plant-photo-preview");
  const photoFilenameEl = document.querySelector("#plant-photo-filename");
  const uploadPhotoBtn = document.querySelector("#plant-upload-photo-btn");
  const removePhotoBtn = document.querySelector("#plant-remove-photo-btn");

  // Form Inputs
  const editingIdInput = document.querySelector("#plant-editing-id");
  const nameGroup = plantForm?.querySelector('[data-field="name"]');
  const nameInput = document.querySelector("#plant-name");
  const suggestionsBox = document.querySelector("#plant-suggestions-list");
  const libraryHintEl = document.querySelector("#plant-library-hint");
  const speciesInput = document.querySelector("#plant-species");
  const categoryInput = document.querySelector("#plant-category");
  const environmentInput = document.querySelector("#plant-environment");
  const dateInput = document.querySelector("#plant-acquired-date");
  const locationSelect = document.querySelector("#plant-location-select");
  const locationCustomInput = document.querySelector("#plant-location-custom");
  const sunlightInput = document.querySelector("#plant-sunlight");
  const wateringStyleSelect = document.querySelector("#plant-watering-style");
  const lastWateredInput = document.querySelector("#plant-last-watered");
  const potSizeSelect = document.querySelector("#plant-pot-size");
  const soilInput = document.querySelector("#plant-soil");
  const healthSelect = document.querySelector("#plant-health-status");
  const freqGroup = plantForm?.querySelector('[data-field="watering_frequency_days"]');
  const freqInput = document.querySelector("#plant-watering-days");
  const wateringPrefInput = document.querySelector("#plant-watering-pref");
  const moistureInput = document.querySelector("#plant-soil-moisture");
  const notesInput = document.querySelector("#plant-notes");
  const estimateBox = document.querySelector("#plant-estimate-box");
  const estimateBadge = document.querySelector("#plant-estimate-badge");
  const schedulePreviewEl = document.querySelector("#plant-schedule-preview");
  const soilNoticeEl = document.querySelector("#plant-schedule-soil-notice");

  let activePreviewUrl = null;
  let pendingPhotoFile = null;
  let photoRemoved = false;
  let editingPrimaryImageId = null;
  let pendingDeleteId = null;
  let pendingSchedulePlant = null;
  let plantsCache = [];
  let libraryCache = [];
  let libraryLoaded = false;
  let selectedLibrarySlug = null;
  let activeSuggestionIdx = -1;
  let freqManuallyEdited = false;

  const todayIso = () => new Date().toISOString().slice(0, 10);

  const revokePreview = () => {
    if (activePreviewUrl) {
      URL.revokeObjectURL(activePreviewUrl);
      activePreviewUrl = null;
    }
  };

  const openModal = (modalEl, focusTarget = null) => {
    if (!modalEl) return;
    modalEl.hidden = false;
    document.body.style.overflow = "hidden";
    if (focusTarget) {
      window.setTimeout(() => focusTarget.focus(), 20);
    }
  };

  const closeModal = (modalEl) => {
    if (!modalEl) return;
    modalEl.hidden = true;
    const anyOpen = [formModal, scheduleModal, deleteModal].some((m) => m && !m.hidden);
    if (!anyOpen) {
      document.body.style.overflow = "";
    }
  };

  const extractImageId = (url) => {
    if (!url) return null;
    const match = String(url).match(/\/images\/(\d+)\/file/);
    return match ? Number(match[1]) : null;
  };

  const inferWateringStyleFromPref = (prefText) => {
    const lower = (prefText || "").toLowerCase();
    if (lower.includes("frequent")) return "frequent";
    if (lower.includes("occasional")) return "occasional";
    if (lower.includes("moderate")) return "moderate";
    return "not_sure";
  };

  const syncLocationCustomVisibility = () => {
    if (!locationSelect || !locationCustomInput) return;
    const isOther = locationSelect.value === "Other";
    locationCustomInput.hidden = !isOther;
  };

  const updatePhotoUi = ({ src, filenameText, hasCustomPhoto }) => {
    if (photoPreview) photoPreview.src = src;
    if (photoFilenameEl) photoFilenameEl.textContent = filenameText;
    if (uploadPhotoBtn) {
      uploadPhotoBtn.textContent = hasCustomPhoto ? "Replace Photo" : "Upload Plant Photo";
    }
    if (removePhotoBtn) {
      removePhotoBtn.hidden = !hasCustomPhoto;
    }
  };

  const applySelectedPhotoFile = (file) => {
    if (!file) return;
    const ext = (file.name || "").split(".").pop()?.toLowerCase() || "";
    const validMime = ["image/jpeg", "image/png", "image/webp"].includes(file.type);
    const validExt = ["jpg", "jpeg", "png", "webp"].includes(ext);
    if (!validMime && !validExt) {
      showToast("Please upload a JPG, JPEG, PNG, or WEBP photograph.", { variant: "terracotta" });
      if (photoInput) photoInput.value = "";
      return;
    }
    revokePreview();
    activePreviewUrl = URL.createObjectURL(file);
    pendingPhotoFile = file;
    photoRemoved = false;
    updatePhotoUi({
      src: activePreviewUrl,
      filenameText: file.name || "Selected plant photograph",
      hasCustomPhoto: true,
    });
  };

  const clearSelectedPhoto = () => {
    revokePreview();
    pendingPhotoFile = null;
    photoRemoved = Boolean(editingPrimaryImageId);
    if (photoInput) photoInput.value = "";
    updatePhotoUi({
      src: DEFAULT_PLANT_ILLUSTRATION,
      filenameText: "No photo uploaded (uses botanical illustration)",
      hasCustomPhoto: false,
    });
  };

  const hideSuggestions = () => {
    if (!suggestionsBox) return;
    suggestionsBox.hidden = true;
    activeSuggestionIdx = -1;
    nameInput?.setAttribute("aria-expanded", "false");
  };

  const ensureLibraryLoaded = async () => {
    if (libraryLoaded) return libraryCache;
    try {
      libraryCache = await searchPlantLibrary({});
      libraryLoaded = true;
    } catch {
      libraryCache = [];
    }
    return libraryCache;
  };

  const renderLibraryHint = (entry) => {
    if (!libraryHintEl) return;
    if (!entry) {
      libraryHintEl.hidden = true;
      libraryHintEl.replaceChildren();
      return;
    }
    libraryHintEl.replaceChildren();
    const badge = document.createElement("span");
    badge.className = `badge ${entry.pet_safe ? "badge--sage" : "badge--terracotta"}`;
    badge.textContent = entry.pet_safe ? "Pet-Safe (ASPCA)" : "Keep Out of Pet Reach";

    const msg = document.createElement("span");
    msg.textContent = `Library match: ${entry.common_name} (${entry.scientific_name}) — baseline ~${entry.recommended_watering_days}d · ${entry.sunlight_requirements}`;

    libraryHintEl.append(badge, msg);
    libraryHintEl.hidden = false;
  };

  const selectLibraryEntry = (entry, typedQuery = "") => {
    selectedLibrarySlug = entry.slug;
    const aliasMatch = (entry.aliases || []).find((a) =>
      a.toLowerCase().includes((typedQuery || "").trim().toLowerCase())
    );
    if (nameInput) {
      nameInput.value =
        aliasMatch && typedQuery.trim().length >= 2 && !entry.common_name.toLowerCase().includes(typedQuery.trim().toLowerCase())
          ? aliasMatch
          : entry.common_name;
    }
    if (speciesInput) speciesInput.value = entry.scientific_name || "";
    if (categoryInput) {
      const hasOption = Array.from(categoryInput.options).some((opt) => opt.value === entry.category);
      if (hasOption) categoryInput.value = entry.category;
    }
    if (sunlightInput && entry.sunlight_code) {
      const hasSun = Array.from(sunlightInput.options).some((opt) => opt.value === entry.sunlight_code);
      if (hasSun) sunlightInput.value = entry.sunlight_code;
    }
    if (environmentInput && entry.default_environment) {
      environmentInput.value = entry.default_environment;
      if (locationSelect) {
        if (entry.default_environment === "outdoor" && INDOOR_LOCATIONS.has(locationSelect.value)) {
          locationSelect.value = "Garden";
        } else if (entry.default_environment === "indoor" && OUTDOOR_LOCATIONS.has(locationSelect.value)) {
          locationSelect.value = "Living Room";
        }
        syncLocationCustomVisibility();
      }
    }
    if (soilInput && entry.soil_requirements) {
      soilInput.value = entry.soil_requirements;
    }
    if (wateringStyleSelect) {
      if (entry.recommended_watering_days <= 4) wateringStyleSelect.value = "frequent";
      else if (entry.recommended_watering_days >= 12) wateringStyleSelect.value = "occasional";
      else wateringStyleSelect.value = "moderate";
    }
    if (wateringPrefInput && !wateringPrefInput.value.trim()) {
      wateringPrefInput.placeholder = entry.watering_needs || wateringPrefInput.placeholder;
    }
    renderLibraryHint(entry);
    hideSuggestions();
    setFieldState(nameGroup, { state: "success", message: "Plant profile selected." });
    refreshScheduleEstimate();
  };

  const renderSuggestions = (query) => {
    if (!suggestionsBox) return;
    const q = (query || "").trim().toLowerCase();
    const matches = q
      ? libraryCache.filter((item) => {
          const aliases = (item.aliases || []).join(" ").toLowerCase();
          return (
            item.common_name.toLowerCase().includes(q) ||
            item.scientific_name.toLowerCase().includes(q) ||
            aliases.includes(q) ||
            (CATEGORY_LABELS[item.category] || item.category).toLowerCase().includes(q)
          );
        })
      : libraryCache.slice(0, 10);

    suggestionsBox.replaceChildren();
    activeSuggestionIdx = -1;

    matches.slice(0, 10).forEach((entry) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "plant-suggestion-item";
      btn.setAttribute("role", "option");

      const top = document.createElement("span");
      top.className = "plant-suggestion-item__top";
      const matchedAlias = q
        ? (entry.aliases || []).find((a) => a.toLowerCase().includes(q))
        : null;
      const titleSpan = document.createElement("span");
      titleSpan.textContent =
        matchedAlias && !entry.common_name.toLowerCase().includes(q)
          ? `${matchedAlias} (${entry.common_name})`
          : entry.common_name;

      const catBadge = document.createElement("span");
      catBadge.className = "badge badge--sage";
      catBadge.textContent = CATEGORY_LABELS[entry.category] || entry.category;
      top.append(titleSpan, catBadge);

      const sub = document.createElement("span");
      sub.className = "plant-suggestion-item__sub";
      sub.textContent = `${entry.scientific_name} · ~every ${entry.recommended_watering_days}d · ${
        SUNLIGHT_LABELS[entry.sunlight_code] || entry.sunlight_code
      }`;

      btn.append(top, sub);
      btn.addEventListener("mousedown", (e) => {
        e.preventDefault();
        selectLibraryEntry(entry, query);
      });
      suggestionsBox.appendChild(btn);
    });

    if (q.length >= 2) {
      const exactHit = matches.some(
        (m) =>
          m.common_name.toLowerCase() === q ||
          (m.aliases || []).some((a) => a.toLowerCase() === q)
      );
      if (!exactHit) {
        const customBtn = document.createElement("button");
        customBtn.type = "button";
        customBtn.className = "plant-suggestion-item plant-suggestion-item--custom";
        customBtn.setAttribute("role", "option");
        const top = document.createElement("span");
        top.className = "plant-suggestion-item__top";
        top.textContent = `Add "${query.trim()}" as a custom plant`;
        const sub = document.createElement("span");
        sub.className = "plant-suggestion-item__sub";
        sub.textContent = "Enter scientific name and growing conditions manually below.";
        customBtn.append(top, sub);
        customBtn.addEventListener("mousedown", (e) => {
          e.preventDefault();
          selectedLibrarySlug = null;
          renderLibraryHint(null);
          hideSuggestions();
          refreshScheduleEstimate();
        });
        suggestionsBox.appendChild(customBtn);
      }
    }

    const hasItems = suggestionsBox.children.length > 0;
    suggestionsBox.hidden = !hasItems;
    nameInput?.setAttribute("aria-expanded", hasItems ? "true" : "false");
  };

  const refreshScheduleEstimate = async () => {
    if (!schedulePreviewEl) return;
    try {
      const est = await estimatePlantSchedule({
        name: nameInput?.value.trim() || "Plant",
        species: speciesInput?.value.trim() || "",
        category: categoryInput?.value || "indoor_plant",
        environment: environmentInput?.value || "indoor",
        sunlight: sunlightInput?.value || "bright_indirect",
        soil_type: soilInput?.value.trim() || "",
        pot_size: potSizeSelect?.value || "medium",
        watering_style: wateringStyleSelect?.value || "not_sure",
        last_watered_at: lastWateredInput?.value || "",
      });

      const nextStr = est.suggested_next_watering_at
        ? `${formatShortDate(est.suggested_next_watering_at)} (${formatDueLabel(est.suggested_next_watering_at)})`
        : `in ~${est.recommended_frequency_days} days`;

      if (estimateBadge) {
        estimateBadge.textContent = `Every ~${est.recommended_frequency_days} days (Suggestion)`;
      }
      schedulePreviewEl.textContent = `Suggested Next Watering: ${nextStr}. ${est.confidence_basis}`;

      if (soilNoticeEl) {
        soilNoticeEl.textContent = est.needs_confirmation
          ? `${est.soil_check_notice} Limited species or watering info provided — please review and confirm the suggested schedule after saving.`
          : est.soil_check_notice;
      }
      if (estimateBox) {
        estimateBox.classList.toggle("plant-estimate-card--notice", Boolean(est.needs_confirmation));
      }

      if (!editingIdInput?.value && !freqManuallyEdited) {
        if (freqInput) freqInput.placeholder = `Suggested: ${est.recommended_frequency_days} days`;
        if (wateringPrefInput && !wateringPrefInput.value.trim()) {
          wateringPrefInput.placeholder = est.watering_preference;
        }
      }
    } catch {
      // Optional preview hint
    }
  };

  const resetFormToCreate = () => {
    plantForm?.reset();
    revokePreview();
    pendingPhotoFile = null;
    photoRemoved = false;
    editingPrimaryImageId = null;
    selectedLibrarySlug = null;
    freqManuallyEdited = false;

    if (editingIdInput) editingIdInput.value = "";
    if (modalTitle) modalTitle.textContent = "Add a Plant";
    if (saveBtn) {
      const lbl = saveBtn.querySelector(".btn__label");
      if (lbl) lbl.textContent = "Save Plant";
    }
    updatePhotoUi({
      src: DEFAULT_PLANT_ILLUSTRATION,
      filenameText: "No photo uploaded (uses botanical illustration)",
      hasCustomPhoto: false,
    });
    renderLibraryHint(null);
    hideSuggestions();

    const today = todayIso();
    if (dateInput) dateInput.value = today;
    if (lastWateredInput) {
      lastWateredInput.value = "";
      lastWateredInput.max = today;
    }
    if (categoryInput) categoryInput.value = "indoor_plant";
    if (environmentInput) environmentInput.value = "indoor";
    if (locationSelect) locationSelect.value = "Living Room";
    if (locationCustomInput) locationCustomInput.value = "";
    syncLocationCustomVisibility();
    if (sunlightInput) sunlightInput.value = "bright_indirect";
    if (wateringStyleSelect) wateringStyleSelect.value = "moderate";
    if (potSizeSelect) potSizeSelect.value = "medium";
    if (freqInput) freqInput.value = "";
    if (wateringPrefInput) wateringPrefInput.value = "";
    if (moistureInput) moistureInput.value = "";
    if (healthSelect) healthSelect.value = "healthy";
    [nameGroup, freqGroup].forEach((g) => setFieldState(g, { state: "neutral", message: "" }));

    ensureLibraryLoaded();
    refreshScheduleEstimate();
  };

  const openEditPlant = (plant) => {
    resetFormToCreate();
    freqManuallyEdited = true;
    editingPrimaryImageId = extractImageId(plant.primary_image_url);

    if (editingIdInput) editingIdInput.value = String(plant.id);
    if (modalTitle) modalTitle.textContent = `Edit ${plant.name}`;
    if (saveBtn) {
      const lbl = saveBtn.querySelector(".btn__label");
      if (lbl) lbl.textContent = "Save Changes";
    }

    if (nameInput) nameInput.value = plant.name || "";
    if (speciesInput) speciesInput.value = plant.species || "";
    if (categoryInput) categoryInput.value = plant.category || "indoor_plant";
    if (environmentInput) environmentInput.value = plant.environment || "indoor";
    if (dateInput) dateInput.value = plant.acquired_date || todayIso();

    if (locationSelect) {
      const loc = (plant.location_detail || "").trim();
      if (PRESET_LOCATIONS.includes(loc)) {
        locationSelect.value = loc;
        if (locationCustomInput) locationCustomInput.value = "";
      } else if (loc) {
        locationSelect.value = "Other";
        if (locationCustomInput) locationCustomInput.value = loc;
      } else {
        locationSelect.value = plant.environment === "outdoor" ? "Garden" : "Living Room";
        if (locationCustomInput) locationCustomInput.value = "";
      }
      syncLocationCustomVisibility();
    }

    if (sunlightInput) sunlightInput.value = plant.sunlight || "bright_indirect";
    if (wateringStyleSelect) {
      wateringStyleSelect.value = inferWateringStyleFromPref(plant.watering_preference);
    }
    if (lastWateredInput && plant.last_watered_at) {
      lastWateredInput.value = String(plant.last_watered_at).slice(0, 10);
    }
    if (soilInput) soilInput.value = plant.soil_type || "";
    if (wateringPrefInput) wateringPrefInput.value = plant.watering_preference || "";
    if (freqInput) freqInput.value = String(plant.watering_frequency_days || 7);
    if (potSizeSelect) potSizeSelect.value = plant.pot_size || "medium";
    if (moistureInput) moistureInput.value = plant.soil_moisture_note || "";
    if (healthSelect) healthSelect.value = plant.health_status || "healthy";
    if (notesInput) notesInput.value = plant.notes || "";

    const hasExistingPhoto = Boolean(plant.primary_image_url);
    updatePhotoUi({
      src: resolvePlantPhotoSrc(plant.primary_image_url),
      filenameText: hasExistingPhoto
        ? "Current uploaded plant photograph"
        : "No photo uploaded (uses botanical illustration)",
      hasCustomPhoto: hasExistingPhoto,
    });

    refreshScheduleEstimate();
    openModal(formModal, nameInput);
  };

  const openScheduleConfirmModal = async (savedPlant, usedWateringStyle = "moderate") => {
    if (!scheduleModal || !scheduleReviewList) return;
    pendingSchedulePlant = savedPlant;

    if (scheduleModalTitle) {
      scheduleModalTitle.textContent = `Smart Care Schedule for ${savedPlant.name}`;
    }

    const limitedInfo =
      !savedPlant.species || usedWateringStyle === "not_sure";
    if (scheduleModalSubtitle) {
      scheduleModalSubtitle.textContent = limitedInfo
        ? "Initial details were limited — please review, adjust if needed, and confirm your suggested reminders."
        : "Tailored recommendations based on plant category, sunlight, indoor/outdoor placement, and species.";
    }

    const nextDateIso =
      savedPlant.next_watering_task?.due_at || savedPlant.suggested_next_watering_at;
    if (scheduleWateringSummary) {
      scheduleWateringSummary.textContent = nextDateIso
        ? `Suggested Next Watering Date: ${formatShortDate(nextDateIso)} (${formatDueLabel(nextDateIso)}) — every ~${savedPlant.watering_frequency_days} days`
        : `Suggested Watering Cadence: every ~${savedPlant.watering_frequency_days} days`;
    }
    if (scheduleWateringBadge) {
      scheduleWateringBadge.textContent = `Est. every ${savedPlant.watering_frequency_days}d`;
    }
    if (scheduleDisclaimer) {
      scheduleDisclaimer.textContent =
        savedPlant.soil_check_notice ||
        "Estimated watering date is a suggestion — because actual soil moisture is unknown, check the top 3–5 cm of soil before watering.";
    }
    if (scheduleBanner) {
      scheduleBanner.classList.toggle("plant-estimate-card--notice", limitedInfo);
    }

    scheduleReviewList.replaceChildren();
    const loadingP = document.createElement("p");
    loadingP.className = "text-sm";
    loadingP.textContent = "Generating personalized schedule recommendations...";
    scheduleReviewList.appendChild(loadingP);

    openModal(scheduleModal);

    try {
      const suggestions = await getPlantSuggestedSchedules(savedPlant.id);
      scheduleReviewList.replaceChildren();

      suggestions.forEach((item) => {
        const row = document.createElement("div");
        row.className = "schedule-review-item";
        row.dataset.taskType = item.task_type;
        row.dataset.recUnit = item.recurrence_unit;

        const topRow = document.createElement("label");
        topRow.className = "cluster";
        topRow.style.justifyContent = "space-between";
        topRow.style.cursor = "pointer";

        const left = document.createElement("span");
        left.className = "cluster";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "schedule-review-checkbox";
        cb.checked = item.task_type !== "repotting";

        const titleEl = document.createElement("strong");
        titleEl.className = "text-sm";
        titleEl.textContent = `${TASK_TYPE_LABELS[item.task_type] || item.task_type}: ${item.title}`;
        left.append(cb, titleEl);

        const cadenceBadge = document.createElement("span");
        cadenceBadge.className = "badge badge--sage";
        cadenceBadge.textContent = formatRecurrenceLabel(item.recurrence_unit, item.recurrence_interval);
        topRow.append(left, cadenceBadge);

        const rationale = document.createElement("p");
        rationale.className = "caption";
        rationale.style.margin = "0";
        rationale.textContent = item.rationale;

        const controls = document.createElement("div");
        controls.className = "schedule-review-item__controls";

        const intervalWrap = document.createElement("div");
        intervalWrap.className = "form-group";
        const intervalLbl = document.createElement("label");
        intervalLbl.className = "caption";
        const unitLabel =
          item.recurrence_unit === "monthly"
            ? "months"
            : item.recurrence_unit === "weekly"
            ? "weeks"
            : "days";
        intervalLbl.textContent = `Repeat Every (${unitLabel})`;
        const intervalIn = document.createElement("input");
        intervalIn.type = "number";
        intervalIn.min = "1";
        intervalIn.max = "365";
        intervalIn.className = "form-input schedule-review-interval";
        intervalIn.value = String(
          item.task_type === "watering" ? savedPlant.watering_frequency_days : item.recurrence_interval
        );
        intervalWrap.append(intervalLbl, intervalIn);

        const dateWrap = document.createElement("div");
        dateWrap.className = "form-group";
        const dateLbl = document.createElement("label");
        dateLbl.className = "caption";
        dateLbl.textContent =
          item.task_type === "watering" ? "Suggested Next Date (Est.)" : "First Reminder Date";
        const dueDateIn = document.createElement("input");
        dueDateIn.type = "date";
        dueDateIn.className = "form-input schedule-review-date";
        const initialDateIso =
          item.task_type === "watering" && nextDateIso
            ? String(nextDateIso).slice(0, 10)
            : String(item.recommended_first_due_at).slice(0, 10);
        dueDateIn.value = initialDateIso;
        dateWrap.append(dateLbl, dueDateIn);

        controls.append(intervalWrap, dateWrap);
        row.append(topRow, rationale, controls);
        scheduleReviewList.appendChild(row);
      });
    } catch (error) {
      scheduleReviewList.replaceChildren();
      const errP = document.createElement("p");
      errP.className = "text-sm";
      errP.textContent = error.message || "Could not load additional schedule suggestions.";
      scheduleReviewList.appendChild(errP);
    }
  };

  const openDeleteModal = (plant) => {
    pendingDeleteId = plant.id;
    if (deleteNameEl) deleteNameEl.textContent = plant.name;
    openModal(deleteModal);
  };

  const renderPlants = (plants) => {
    gridEl.replaceChildren();
    if (countEl) {
      countEl.textContent = `${plants.length} ${plants.length === 1 ? "plant" : "plants"}`;
    }

    if (plants.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.style.gridColumn = "1 / -1";

      const title = document.createElement("h2");
      title.className = "card-title";
      title.textContent = "No plants in this view yet";

      const desc = document.createElement("p");
      desc.className = "text-sm";
      desc.textContent =
        "Register your first plant with a photograph, location, sunlight level, and adaptive care schedule.";

      const cta = document.createElement("button");
      cta.type = "button";
      cta.className = "btn btn--primary";
      cta.textContent = "Add Your First Plant";
      cta.addEventListener("click", () => {
        resetFormToCreate();
        openModal(formModal, nameInput);
      });

      empty.append(title, desc, cta);
      gridEl.appendChild(empty);
      return;
    }

    plants.forEach((plant) => {
      const card = document.createElement("article");
      card.className = "plant-card";

      const media = document.createElement("div");
      media.className = "plant-card__media";
      const img = document.createElement("img");
      img.src = resolvePlantPhotoSrc(plant.primary_image_url);
      img.alt = `${plant.name}${plant.species ? ` (${plant.species})` : ""}`;
      img.loading = "lazy";
      const overlay = document.createElement("div");
      overlay.className = "plant-card__badge-overlay";
      overlay.appendChild(createHealthBadge(plant.health_status));
      media.append(img, overlay);

      const body = document.createElement("div");
      body.className = "plant-card__body";

      const tags = document.createElement("div");
      tags.className = "cluster";
      const envTag = document.createElement("span");
      envTag.className = "badge badge--neutral";
      envTag.textContent = plant.environment === "outdoor" ? "Outdoor" : "Indoor";
      const catTag = document.createElement("span");
      catTag.className = "badge badge--neutral";
      catTag.textContent = CATEGORY_LABELS[plant.category] || plant.category;
      tags.append(envTag, catTag);

      const titleLink = document.createElement("a");
      titleLink.href = `./plant-profile.html?id=${plant.id}`;
      titleLink.style.textDecoration = "none";
      const h2 = document.createElement("h2");
      h2.className = "card-title";
      h2.textContent = plant.name;
      titleLink.appendChild(h2);

      const species = document.createElement("p");
      species.className = "plant-card__species";
      species.textContent = plant.species || "Custom plant (scientific name optional)";

      const meta = document.createElement("div");
      meta.className = "plant-card__meta";

      const locLine = document.createElement("span");
      locLine.textContent = `Location: ${plant.location_detail || "Not specified"} · ${
        SUNLIGHT_LABELS[plant.sunlight] || plant.sunlight
      }`;

      const waterLine = document.createElement("span");
      if (plant.next_watering_task) {
        waterLine.textContent = `Suggested next watering: ${formatDueLabel(
          plant.next_watering_task.effective_due_at || plant.next_watering_task.due_at
        )}${plant.last_watered_at ? ` · Last watered ${formatShortDate(plant.last_watered_at)}` : ""}`;
      } else if (plant.suggested_next_watering_at) {
        waterLine.textContent = `Suggested next watering (est.): ${formatDueLabel(
          plant.suggested_next_watering_at
        )} · every ${plant.watering_frequency_days}d`;
      } else {
        waterLine.textContent = `Watering cadence: every ~${plant.watering_frequency_days} days`;
      }

      const upcomingLine = document.createElement("span");
      if (plant.upcoming_activities?.length) {
        const summaryItems = plant.upcoming_activities
          .slice(0, 2)
          .map(
            (t) =>
              `${TASK_TYPE_LABELS[t.task_type] || t.task_type} (${formatShortDate(t.effective_due_at)})`
          );
        upcomingLine.textContent = `Care schedule: ${summaryItems.join(" · ")}${
          plant.upcoming_tasks_count > 2 ? ` +${plant.upcoming_tasks_count - 2} more` : ""
        }`;
      } else {
        upcomingLine.textContent = "Care schedule: Ready to personalize";
      }

      const diagLine = document.createElement("span");
      diagLine.textContent = plant.latest_diagnosis
        ? `Health check: ${plant.latest_diagnosis}`
        : "Health check: No diagnosis alerts";

      meta.append(locLine, waterLine, upcomingLine, diagLine);
      body.append(tags, titleLink, species, meta);

      const footer = document.createElement("div");
      footer.className = "plant-card__footer";

      const viewLink = document.createElement("a");
      viewLink.className = "btn btn--primary btn--sm";
      viewLink.href = `./plant-profile.html?id=${plant.id}`;
      viewLink.textContent = "View Details";

      const actions = document.createElement("div");
      actions.className = "cluster";

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn btn--secondary btn--sm";
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", () => openEditPlant(plant));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn--ghost btn--sm";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => openDeleteModal(plant));

      actions.append(editBtn, delBtn);
      footer.append(viewLink, actions);

      card.append(media, body, footer);
      gridEl.appendChild(card);
    });
  };

  const fetchAndRender = async () => {
    try {
      plantsCache = await listPlants({
        q: searchInput?.value || "",
        category: categorySelect?.value || "all",
        environment: envSelect?.value || "all",
        sort: sortSelect?.value || "name_asc",
      });
      renderPlants(plantsCache);
    } catch (error) {
      if (error.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      showToast(error.message, { variant: "terracotta" });
    }
  };

  let searchTimer = null;
  searchInput?.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(fetchAndRender, 220);
  });
  [categorySelect, envSelect, sortSelect].forEach((sel) =>
    sel?.addEventListener("change", fetchAndRender)
  );

  // Modal open / close wiring
  addPlantBtn?.addEventListener("click", () => {
    resetFormToCreate();
    openModal(formModal, nameInput);
  });

  closeModalBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(formModal))
  );
  closeScheduleBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(scheduleModal))
  );
  cancelDeleteBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(deleteModal))
  );

  [formModal, scheduleModal, deleteModal].forEach((backdrop) => {
    backdrop?.addEventListener("click", (event) => {
      if (event.target === backdrop) closeModal(backdrop);
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (suggestionsBox && !suggestionsBox.hidden) {
        hideSuggestions();
        return;
      }
      if (scheduleModal && !scheduleModal.hidden) closeModal(scheduleModal);
      else if (formModal && !formModal.hidden) closeModal(formModal);
      else if (deleteModal && !deleteModal.hidden) closeModal(deleteModal);
    }
  });

  // Photo upload, drag-and-drop, replace, and remove wiring
  uploadPhotoBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    photoInput?.click();
  });

  removePhotoBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    clearSelectedPhoto();
  });

  photoDropzone?.addEventListener("click", (e) => {
    if (e.target.closest("button")) return;
    photoInput?.click();
  });

  photoDropzone?.addEventListener("dragover", (e) => {
    e.preventDefault();
    photoDropzone.classList.add("is-dragover");
  });
  photoDropzone?.addEventListener("dragleave", () => {
    photoDropzone.classList.remove("is-dragover");
  });
  photoDropzone?.addEventListener("drop", (e) => {
    e.preventDefault();
    photoDropzone.classList.remove("is-dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) applySelectedPhotoFile(file);
  });

  photoInput?.addEventListener("change", () => {
    const file = photoInput.files?.[0];
    if (file) applySelectedPhotoFile(file);
  });

  // Searchable Plant Name autocomplete wiring
  nameInput?.addEventListener("focus", async () => {
    await ensureLibraryLoaded();
    if (!editingIdInput?.value) {
      renderSuggestions(nameInput.value);
    }
  });

  nameInput?.addEventListener("input", async () => {
    await ensureLibraryLoaded();
    if (selectedLibrarySlug) {
      const matchedEntry = libraryCache.find((e) => e.slug === selectedLibrarySlug);
      const valLower = nameInput.value.trim().toLowerCase();
      const stillMatches =
        matchedEntry &&
        (matchedEntry.common_name.toLowerCase() === valLower ||
          (matchedEntry.aliases || []).some((a) => a.toLowerCase() === valLower));
      if (!stillMatches) {
        selectedLibrarySlug = null;
        renderLibraryHint(null);
      }
    }
    renderSuggestions(nameInput.value);
    window.clearTimeout(estTimer);
    estTimer = window.setTimeout(refreshScheduleEstimate, 260);
  });

  nameInput?.addEventListener("blur", () => {
    window.setTimeout(hideSuggestions, 150);
  });

  nameInput?.addEventListener("keydown", (event) => {
    if (!suggestionsBox || suggestionsBox.hidden) return;
    const items = Array.from(suggestionsBox.querySelectorAll(".plant-suggestion-item"));
    if (!items.length) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      activeSuggestionIdx = (activeSuggestionIdx + 1) % items.length;
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      activeSuggestionIdx = (activeSuggestionIdx - 1 + items.length) % items.length;
    } else if (event.key === "Enter" && activeSuggestionIdx >= 0) {
      event.preventDefault();
      items[activeSuggestionIdx]?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      return;
    } else {
      return;
    }
    items.forEach((el, idx) => el.classList.toggle("is-active", idx === activeSuggestionIdx));
  });

  // Category & Location smart sync
  categoryInput?.addEventListener("change", () => {
    if (environmentInput) {
      if (categoryInput.value === "indoor_plant") environmentInput.value = "indoor";
      else if (categoryInput.value === "outdoor_plant") environmentInput.value = "outdoor";
    }
    refreshScheduleEstimate();
  });

  locationSelect?.addEventListener("change", () => {
    syncLocationCustomVisibility();
    if (environmentInput) {
      if (OUTDOOR_LOCATIONS.has(locationSelect.value)) environmentInput.value = "outdoor";
      else if (INDOOR_LOCATIONS.has(locationSelect.value)) environmentInput.value = "indoor";
    }
    if (locationSelect.value === "Other") {
      locationCustomInput?.focus();
    }
    refreshScheduleEstimate();
  });

  freqInput?.addEventListener("input", () => {
    freqManuallyEdited = Boolean(freqInput.value.trim());
  });

  let estTimer = null;
  [speciesInput, soilInput].forEach((inp) =>
    inp?.addEventListener("input", () => {
      window.clearTimeout(estTimer);
      estTimer = window.setTimeout(refreshScheduleEstimate, 260);
    })
  );
  [environmentInput, sunlightInput, wateringStyleSelect, lastWateredInput, potSizeSelect].forEach(
    (sel) => sel?.addEventListener("change", refreshScheduleEstimate)
  );

  plantForm?.addEventListener("submit", async (event) => {
    event.preventDefault();

    const nameErr = validateText(nameInput?.value || "", 2);
    setFieldState(nameGroup, {
      state: nameErr ? "error" : "neutral",
      message: nameErr || "",
    });

    const rawFreqVal = (freqInput?.value || "").trim();
    const editingId = editingIdInput?.value ? Number(editingIdInput.value) : null;
    const freqErr = rawFreqVal || editingId ? validateNumberRange(rawFreqVal, 1, 90) : "";
    setFieldState(freqGroup, {
      state: freqErr ? "error" : "neutral",
      message: freqErr || "",
    });

    if (nameErr || freqErr) {
      showToast("Please check highlighted plant registration fields.", { variant: "terracotta" });
      return;
    }

    const resolvedLocation =
      locationSelect?.value === "Other"
        ? locationCustomInput?.value.trim() || "Other"
        : locationSelect?.value || null;
    const selectedStyle = wateringStyleSelect?.value || "not_sure";
    const lastWateredIso = lastWateredInput?.value ? `${lastWateredInput.value}T09:00:00` : null;

    const payload = {
      name: nameInput.value.trim(),
      species: speciesInput?.value.trim() || null,
      category: categoryInput?.value || "indoor_plant",
      environment: environmentInput?.value || "indoor",
      acquired_date: dateInput?.value || null,
      location_detail: resolvedLocation,
      sunlight: sunlightInput?.value || "bright_indirect",
      soil_type: soilInput?.value.trim() || null,
      watering_style: selectedStyle,
      last_watered_at: lastWateredIso,
      watering_preference: wateringPrefInput?.value.trim() || null,
      watering_frequency_days: rawFreqVal ? Number(rawFreqVal) : null,
      pot_size: potSizeSelect?.value || "medium",
      soil_moisture_note: moistureInput?.value.trim() || null,
      health_status: healthSelect?.value || "healthy",
      notes: notesInput?.value.trim() || null,
    };

    if (editingId && !payload.watering_preference) {
      payload.watering_preference = "Moderately watered — check top 3–5 cm before watering";
    }

    setButtonLoading(saveBtn, true, editingId ? "Updating..." : "Saving plant...");

    try {
      const savedPlant = editingId
        ? await updatePlant(editingId, payload)
        : await createPlant(payload);

      if (pendingPhotoFile) {
        const fd = new FormData();
        fd.append("image", pendingPhotoFile);
        fd.append("image_type", "cover");
        fd.append("is_primary", "true");
        await uploadPlantImage(savedPlant.id, fd);
      } else if (editingId && photoRemoved && editingPrimaryImageId) {
        await deletePlantImage(savedPlant.id, editingPrimaryImageId).catch(() => {});
      }

      closeModal(formModal);
      showToast(editingId ? `Updated ${savedPlant.name}.` : `Added ${savedPlant.name} to My Garden.`);
      await fetchAndRender();

      if (!editingId) {
        await openScheduleConfirmModal(savedPlant, selectedStyle);
      }
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(saveBtn, false);
    }
  });

  confirmSchedulesBtn?.addEventListener("click", async () => {
    if (!pendingSchedulePlant || !scheduleReviewList) return;
    const rows = Array.from(scheduleReviewList.querySelectorAll(".schedule-review-item"));
    const selectedTypes = [];
    const overrides = [];

    rows.forEach((row) => {
      const cb = row.querySelector(".schedule-review-checkbox");
      if (!cb?.checked) return;
      const taskType = row.dataset.taskType;
      const recUnit = row.dataset.recUnit || "custom_days";
      const intervalVal = Number(row.querySelector(".schedule-review-interval")?.value || 1);
      const dateVal = row.querySelector(".schedule-review-date")?.value;

      selectedTypes.push(taskType);
      overrides.push({
        task_type: taskType,
        recurrence_unit: recUnit,
        recurrence_interval: Math.max(1, Math.min(365, intervalVal)),
        first_due_at: dateVal ? `${dateVal}T09:00:00` : null,
      });
    });

    if (selectedTypes.length === 0) {
      closeModal(scheduleModal);
      return;
    }

    setButtonLoading(confirmSchedulesBtn, true, "Saving reminders...");
    try {
      await applyPlantSuggestedSchedules(pendingSchedulePlant.id, {
        task_types: selectedTypes,
        task_timezone: detectBrowserTimezone(),
        overrides,
      });
      showToast(`Saved ${selectedTypes.length} personalized care reminder(s) for ${pendingSchedulePlant.name}.`);
      pendingSchedulePlant = null;
      closeModal(scheduleModal);
      await fetchAndRender();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(confirmSchedulesBtn, false);
    }
  });

  confirmDeleteBtn?.addEventListener("click", async () => {
    if (!pendingDeleteId) return;
    setButtonLoading(confirmDeleteBtn, true, "Deleting...");
    try {
      await deletePlant(pendingDeleteId);
      pendingDeleteId = null;
      closeModal(deleteModal);
      showToast("Plant removed from your garden.");
      await fetchAndRender();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(confirmDeleteBtn, false);
    }
  });

  const handleInitialRouteParams = async () => {
    const params = new URLSearchParams(window.location.search);
    const editParam = Number(params.get("edit"));
    if (editParam && !Number.isNaN(editParam)) {
      await fetchAndRender();
      const cached = plantsCache.find((p) => p.id === editParam);
      if (cached) {
        openEditPlant(cached);
        return;
      }
      try {
        const detail = await getPlantDetail(editParam);
        openEditPlant(detail);
      } catch {
        // Ignore invalid edit id
      }
      return;
    }

    await fetchAndRender();
    if (params.get("action") === "add") {
      resetFormToCreate();
      openModal(formModal, nameInput);
    }
  };

  handleInitialRouteParams();
}
