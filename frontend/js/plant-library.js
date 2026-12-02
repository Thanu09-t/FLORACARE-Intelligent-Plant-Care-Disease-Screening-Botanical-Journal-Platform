/**
 * FLORACARE Module 2 Controller: Searchable Plant Library & ASPCA Pet Safety Profiles
 */

import { createPlant, searchPlantLibrary } from "./api.js";
import { CATEGORY_LABELS, SUNLIGHT_LABELS } from "./plant-formatters.js";
import { setButtonLoading, showToast } from "./ui.js";

export function initPlantLibraryPage() {
  const root = document.querySelector("#library-grid");
  if (!root) return;

  const searchIn = document.querySelector("#library-search");
  const categorySel = document.querySelector("#library-category");
  const sunSel = document.querySelector("#library-sunlight");
  const petSel = document.querySelector("#library-petsafe");
  const countBadge = document.querySelector("#library-count-badge");

  const modal = document.querySelector("#library-detail-modal");
  const modalTitle = document.querySelector("#library-modal-title");
  const modalSci = document.querySelector("#library-modal-scientific");
  const modalBody = document.querySelector("#library-modal-body");
  const closeBtns = document.querySelectorAll("[data-close-library-modal]");

  const closeModal = () => {
    if (!modal) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  };

  closeBtns.forEach((b) => b.addEventListener("click", closeModal));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal && !modal.hidden) closeModal();
  });

  const openDetailModal = (species) => {
    if (!modal || !modalBody) return;
    if (modalTitle) modalTitle.textContent = species.common_name;
    if (modalSci) modalSci.textContent = `${species.scientific_name} · ${CATEGORY_LABELS[species.category] || species.category}`;

    modalBody.replaceChildren();

    const hero = document.createElement("div");
    hero.className = "grid grid--2";
    const img = document.createElement("img");
    img.src = species.photo_url;
    img.alt = species.common_name;
    img.style.width = "100%";
    img.style.height = "220px";
    img.style.objectFit = "cover";
    img.style.borderRadius = "var(--radius-sm)";

    const intro = document.createElement("div");
    intro.className = "stack stack--sm";
    const petBadge = document.createElement("span");
    petBadge.className = `badge ${species.pet_safe ? "pet-badge--safe" : "pet-badge--toxic"}`;
    petBadge.textContent = species.pet_safe ? "ASPCA Pet-Safe" : "Caution: Toxic to Pets";
    const desc = document.createElement("p");
    desc.className = "text-sm";
    desc.textContent = species.description;
    const petNote = document.createElement("p");
    petNote.className = "caption";
    petNote.textContent = `${species.pet_safety_summary} (${species.pet_safety_source})`;
    intro.append(petBadge, desc, petNote);
    hero.append(img, intro);

    const specGrid = document.createElement("div");
    specGrid.className = "info-kv-grid";
    const specs = [
      ["Sunlight Requirements", species.sunlight_requirements],
      ["Watering Needs", species.watering_needs],
      ["Soil Requirements", species.soil_requirements],
      ["Temperature Preferences", species.temperature_preferences],
      ["Fertilizer Recommendations", species.fertilizer_recommendations],
      ["Baseline Check Cadence", `~Every ${species.recommended_watering_days} days (adapt to moisture & weather)`],
    ];
    specs.forEach(([k, v]) => {
      const box = document.createElement("div");
      box.className = "info-kv";
      const lbl = document.createElement("span");
      lbl.className = "caption";
      lbl.textContent = k;
      const val = document.createElement("span");
      val.className = "text-sm";
      val.textContent = v;
      box.append(lbl, val);
      specGrid.appendChild(box);
    });

    const listsRow = document.createElement("div");
    listsRow.className = "grid grid--2";
    const makeSection = (title, items) => {
      const sec = document.createElement("div");
      sec.className = "report-section stack stack--sm";
      const h = document.createElement("strong");
      h.className = "text-sm";
      h.textContent = title;
      const ul = document.createElement("ul");
      ul.className = "report-list";
      items.forEach((t) => {
        const li = document.createElement("li");
        li.textContent = t;
        ul.appendChild(li);
      });
      sec.append(h, ul);
      return sec;
    };
    listsRow.append(
      makeSection("Common Diseases & Risks", species.common_diseases),
      makeSection("Propagation Methods", species.propagation_methods)
    );

    const footerActions = document.createElement("div");
    footerActions.className = "cluster";
    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "btn btn--primary";
    addBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Add to My Garden</span>';
    addBtn.addEventListener("click", async () => {
      setButtonLoading(addBtn, true, "Adding...");
      try {
        const created = await createPlant({
          name: species.common_name,
          species: species.scientific_name,
          category: species.category,
          environment: species.sunlight_code === "full_sun" && species.category === "tree" ? "outdoor" : "indoor",
          sunlight: species.sunlight_code,
          soil_type: species.soil_requirements,
          watering_preference: species.watering_needs,
          watering_frequency_days: species.recommended_watering_days,
          pot_size: "medium",
          notes: `Added from Plant Library. Pet safety: ${species.pet_safety_summary}`,
        });
        showToast(`Added ${created.name} to My Garden!`);
        window.location.href = `./plant-profile.html?id=${created.id}`;
      } catch (err) {
        setButtonLoading(addBtn, false);
        if (err.status === 401) {
          showToast("Sign in to add species directly to your private garden.", { variant: "terracotta" });
          window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
          return;
        }
        showToast(err.message, { variant: "terracotta" });
      }
    });
    footerActions.appendChild(addBtn);

    modalBody.append(hero, specGrid, listsRow, footerActions);
    modal.hidden = false;
    document.body.style.overflow = "hidden";
  };

  const renderCards = (items) => {
    root.replaceChildren();
    if (countBadge) {
      countBadge.textContent = `${items.length} species`;
    }

    if (items.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.style.gridColumn = "1 / -1";
      empty.innerHTML = "<h2 class='card-title'>No matching plants</h2><p class='text-sm'>Try broadening your search keyword or pet-safety filter.</p>";
      root.appendChild(empty);
      return;
    }

    items.forEach((sp) => {
      const card = document.createElement("article");
      card.className = "library-card";

      const media = document.createElement("div");
      media.className = "library-card__media";
      const img = document.createElement("img");
      img.src = sp.photo_url;
      img.alt = sp.common_name;
      img.loading = "lazy";
      media.appendChild(img);

      const body = document.createElement("div");
      body.className = "card__body stack stack--sm";
      body.style.flex = "1";

      const tags = document.createElement("div");
      tags.className = "cluster";
      const cat = document.createElement("span");
      cat.className = "badge badge--neutral";
      cat.textContent = CATEGORY_LABELS[sp.category] || sp.category;
      const pet = document.createElement("span");
      pet.className = `badge ${sp.pet_safe ? "pet-badge--safe" : "pet-badge--toxic"}`;
      pet.textContent = sp.pet_safe ? "Pet-Safe" : "Toxic to Pets";
      tags.append(cat, pet);

      const title = document.createElement("h2");
      title.className = "card-title";
      title.textContent = sp.common_name;

      const sci = document.createElement("span");
      sci.className = "caption";
      sci.style.fontStyle = "italic";
      sci.textContent = sp.scientific_name;

      const desc = document.createElement("p");
      desc.className = "text-sm";
      desc.textContent = sp.description;

      const quickMeta = document.createElement("span");
      quickMeta.className = "caption";
      quickMeta.textContent = `${SUNLIGHT_LABELS[sp.sunlight_code] || sp.sunlight_code} · Water check ~${sp.recommended_watering_days}d · ${sp.temperature_preferences}`;

      const btnRow = document.createElement("div");
      btnRow.className = "cluster";
      btnRow.style.marginTop = "auto";
      btnRow.style.paddingTop = "var(--space-2)";
      const viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "btn btn--primary btn--sm";
      viewBtn.textContent = "Inspect Care Guide";
      viewBtn.addEventListener("click", () => openDetailModal(sp));
      btnRow.appendChild(viewBtn);

      body.append(tags, title, sci, desc, quickMeta, btnRow);
      card.append(media, body);
      root.appendChild(card);
    });
  };

  const refresh = async () => {
    try {
      const petVal = petSel?.value;
      const items = await searchPlantLibrary({
        q: searchIn?.value || "",
        category: categorySel?.value || "all",
        sunlight: sunSel?.value || "all",
        pet_safe: petVal === "true" ? true : petVal === "false" ? false : null,
      });
      renderCards(items);
    } catch (err) {
      showToast(err.message, { variant: "terracotta" });
    }
  };

  let timer = null;
  searchIn?.addEventListener("input", () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(refresh, 200);
  });
  [categorySel, sunSel, petSel].forEach((el) => el?.addEventListener("change", refresh));

  refresh();
}
