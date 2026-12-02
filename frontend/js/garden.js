/**
 * FLORACARE My Garden Collection Controller
 * Manages user plant CRUD, search, category/environment filters, sorting, and photo uploads.
 */

import {
  createPlant,
  deletePlant,
  listPlants,
  updatePlant,
  uploadPlantImage,
} from "./api.js";
import { setFieldState, validateNumberRange, validateText } from "./forms.js";
import {
  CATEGORY_LABELS,
  createHealthBadge,
  formatDueLabel,
  resolvePlantPhotoSrc,
  SUNLIGHT_LABELS,
} from "./plant-formatters.js";
import { setButtonLoading, showToast } from "./ui.js";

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

  const deleteModal = document.querySelector("#delete-plant-modal");
  const deleteNameEl = document.querySelector("#delete-plant-name");
  const confirmDeleteBtn = document.querySelector("#confirm-delete-plant-btn");
  const cancelDeleteBtns = document.querySelectorAll("[data-close-delete-modal]");

  // Form Inputs
  const editingIdInput = document.querySelector("#plant-editing-id");
  const nameGroup = plantForm?.querySelector('[data-field="name"]');
  const nameInput = document.querySelector("#plant-name");
  const speciesInput = document.querySelector("#plant-species");
  const photoInput = document.querySelector("#plant-photo-input");
  const photoPreview = document.querySelector("#plant-photo-preview");
  const categoryInput = document.querySelector("#plant-category");
  const environmentInput = document.querySelector("#plant-environment");
  const dateInput = document.querySelector("#plant-acquired-date");
  const locationInput = document.querySelector("#plant-location");
  const sunlightInput = document.querySelector("#plant-sunlight");
  const soilInput = document.querySelector("#plant-soil");
  const wateringPrefInput = document.querySelector("#plant-watering-pref");
  const freqGroup = plantForm?.querySelector('[data-field="watering_frequency_days"]');
  const freqInput = document.querySelector("#plant-watering-days");
  const potSizeSelect = document.querySelector("#plant-pot-size");
  const moistureInput = document.querySelector("#plant-soil-moisture");
  const healthSelect = document.querySelector("#plant-health-status");
  const notesInput = document.querySelector("#plant-notes");

  let activePreviewUrl = null;
  let pendingDeleteId = null;
  let plantsCache = [];

  const revokePreview = () => {
    if (activePreviewUrl) {
      URL.revokeObjectURL(activePreviewUrl);
      activePreviewUrl = null;
    }
  };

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

  const resetFormToCreate = () => {
    plantForm?.reset();
    revokePreview();
    if (editingIdInput) editingIdInput.value = "";
    if (modalTitle) modalTitle.textContent = "Add a New Plant";
    if (photoPreview) photoPreview.src = "../assets/images/botanical-plate-specimen.svg";
    if (freqInput) freqInput.value = "7";
    if (potSizeSelect) potSizeSelect.value = "medium";
    if (moistureInput) moistureInput.value = "";
    if (healthSelect) healthSelect.value = "healthy";
    [nameGroup, freqGroup].forEach((g) => setFieldState(g, { state: "neutral", message: "" }));
  };

  const openEditPlant = (plant) => {
    resetFormToCreate();
    if (editingIdInput) editingIdInput.value = String(plant.id);
    if (modalTitle) modalTitle.textContent = `Edit ${plant.name}`;
    if (nameInput) nameInput.value = plant.name;
    if (speciesInput) speciesInput.value = plant.species || "";
    if (categoryInput) categoryInput.value = plant.category;
    if (environmentInput) environmentInput.value = plant.environment;
    if (dateInput) dateInput.value = plant.acquired_date || "";
    if (locationInput) locationInput.value = plant.location_detail || "";
    if (sunlightInput) sunlightInput.value = plant.sunlight;
    if (soilInput) soilInput.value = plant.soil_type || "";
    if (wateringPrefInput) wateringPrefInput.value = plant.watering_preference;
    if (freqInput) freqInput.value = String(plant.watering_frequency_days);
    if (potSizeSelect) potSizeSelect.value = plant.pot_size || "medium";
    if (moistureInput) moistureInput.value = plant.soil_moisture_note || "";
    if (healthSelect) healthSelect.value = plant.health_status;
    if (notesInput) notesInput.value = plant.notes || "";
    if (photoPreview) photoPreview.src = resolvePlantPhotoSrc(plant.primary_image_url);
    openModal(formModal);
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
      title.textContent = "No plants match this view yet";

      const desc = document.createElement("p");
      desc.className = "text-sm";
      desc.textContent =
        "Add a specimen to your Digital Garden or clear search and filter selections.";

      const cta = document.createElement("button");
      cta.type = "button";
      cta.className = "btn btn--primary";
      cta.textContent = "Add Your First Plant";
      cta.addEventListener("click", () => {
        resetFormToCreate();
        openModal(formModal);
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
      const h3 = document.createElement("h2");
      h3.className = "card-title";
      h3.textContent = plant.name;
      titleLink.appendChild(h3);

      const species = document.createElement("p");
      species.className = "plant-card__species";
      species.textContent = plant.species || "Species not specified";

      const meta = document.createElement("div");
      meta.className = "plant-card__meta";
      const locLine = document.createElement("span");
      locLine.textContent = `Location: ${plant.location_detail || "Not specified"} · ${
        SUNLIGHT_LABELS[plant.sunlight] || plant.sunlight
      }`;
      const waterLine = document.createElement("span");
      waterLine.textContent = plant.next_due_task
        ? `Next watering: ${formatDueLabel(plant.next_due_task.due_at)}`
        : `Watering cadence: every ${plant.watering_frequency_days} days`;
      meta.append(locLine, waterLine);

      body.append(tags, titleLink, species, meta);

      const footer = document.createElement("div");
      footer.className = "plant-card__footer";

      const viewLink = document.createElement("a");
      viewLink.className = "btn btn--primary btn--sm";
      viewLink.href = `./plant-profile.html?id=${plant.id}`;
      viewLink.textContent = "Open Profile";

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

  addPlantBtn?.addEventListener("click", () => {
    resetFormToCreate();
    openModal(formModal);
  });

  closeModalBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(formModal))
  );
  cancelDeleteBtns.forEach((btn) =>
    btn.addEventListener("click", () => closeModal(deleteModal))
  );

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (formModal && !formModal.hidden) closeModal(formModal);
      if (deleteModal && !deleteModal.hidden) closeModal(deleteModal);
    }
  });

  photoInput?.addEventListener("change", () => {
    const file = photoInput.files?.[0];
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      showToast("Upload a JPEG, PNG, or WebP photograph.", { variant: "terracotta" });
      photoInput.value = "";
      return;
    }
    revokePreview();
    activePreviewUrl = URL.createObjectURL(file);
    if (photoPreview) photoPreview.src = activePreviewUrl;
  });

  plantForm?.addEventListener("submit", async (event) => {
    event.preventDefault();

    const nameErr = validateText(nameInput?.value || "", 2);
    setFieldState(nameGroup, {
      state: nameErr ? "error" : "neutral",
      message: nameErr || "",
    });

    const freqErr = validateNumberRange(freqInput?.value || "", 1, 90);
    setFieldState(freqGroup, {
      state: freqErr ? "error" : "neutral",
      message: freqErr || "",
    });

    if (nameErr || freqErr) return;

    const payload = {
      name: nameInput.value.trim(),
      species: speciesInput?.value.trim() || null,
      category: categoryInput?.value || "foliage",
      environment: environmentInput?.value || "indoor",
      acquired_date: dateInput?.value || null,
      location_detail: locationInput?.value.trim() || null,
      sunlight: sunlightInput?.value || "bright_indirect",
      soil_type: soilInput?.value.trim() || null,
      watering_preference:
        wateringPrefInput?.value.trim() || "Moderate — water when top 3–5 cm feel dry",
      watering_frequency_days: Number(freqInput.value),
      pot_size: potSizeSelect?.value || "medium",
      soil_moisture_note: moistureInput?.value.trim() || null,
      health_status: healthSelect?.value || "healthy",
      notes: notesInput?.value.trim() || null,
    };

    const editingId = editingIdInput?.value ? Number(editingIdInput.value) : null;
    setButtonLoading(saveBtn, true, editingId ? "Updating..." : "Saving plant...");

    try {
      const savedPlant = editingId
        ? await updatePlant(editingId, payload)
        : await createPlant(payload);

      const selectedFile = photoInput?.files?.[0];
      if (selectedFile) {
        const fd = new FormData();
        fd.append("image", selectedFile);
        fd.append("image_type", "cover");
        fd.append("is_primary", "true");
        await uploadPlantImage(savedPlant.id, fd);
      }

      closeModal(formModal);
      showToast(editingId ? `Updated ${savedPlant.name}.` : `Added ${savedPlant.name} to My Garden.`);
      await fetchAndRender();
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(saveBtn, false);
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

  const params = new URLSearchParams(window.location.search);
  if (params.get("action") === "add") {
    resetFormToCreate();
    openModal(formModal);
  }

  fetchAndRender();
}
