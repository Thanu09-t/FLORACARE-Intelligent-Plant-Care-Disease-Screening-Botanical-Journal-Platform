/**
 * FLORACARE Module 3 Controller: Growth Tracker SVG Charts, Before/After Slider,
 * Calendar-Browsable Digital Journal, and PDF Plant History Reports
 */

import {
  addGrowthMeasurement,
  createJournalEntry,
  deleteGrowthMeasurement,
  deleteJournalEntry,
  getGrowthOverview,
  getPlantReportPdfUrl,
  listJournalEntries,
  listPlants,
  uploadPlantImage,
} from "./api.js";
import { APP_CONFIG } from "./config.js";
import { formatShortDate } from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function resolveUrl(url) {
  if (!url) return "../assets/images/botanical-plate-specimen.svg";
  if (url.startsWith("http")) return url;
  return `${APP_CONFIG.apiBaseUrl}${url}`;
}

function renderLineChart(container, points, { unit, strokeColor, emptyText }) {
  if (!container) return;
  container.replaceChildren();
  if (!points || points.length === 0) {
    const p = document.createElement("p");
    p.className = "text-sm";
    p.textContent = emptyText;
    container.appendChild(p);
    return;
  }

  const W = 360;
  const H = 200;
  const padL = 38;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const vals = points.map((d) => d.value);
  let minVal = Math.min(...vals);
  let maxVal = Math.max(...vals);
  if (minVal === maxVal) {
    minVal = Math.max(0, minVal - 2);
    maxVal = maxVal + 2;
  }

  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "chart-svg");

  [0, 0.5, 1].forEach((ratio) => {
    const y = padT + plotH - ratio * plotH;
    const grid = document.createElementNS(SVG_NS, "line");
    grid.setAttribute("x1", String(padL));
    grid.setAttribute("x2", String(W - padR));
    grid.setAttribute("y1", String(y));
    grid.setAttribute("y2", String(y));
    grid.setAttribute("stroke", "#DCE6D8");
    grid.setAttribute("stroke-width", "1");
    svg.appendChild(grid);

    const lbl = document.createElementNS(SVG_NS, "text");
    lbl.setAttribute("x", "4");
    lbl.setAttribute("y", String(y + 4));
    lbl.setAttribute("font-size", "10");
    lbl.setAttribute("fill", "#28332D");
    const v = minVal + ratio * (maxVal - minVal);
    lbl.textContent = `${Math.round(v * 10) / 10}${unit}`;
    svg.appendChild(lbl);
  });

  const coords = points.map((pt, idx) => {
    const x =
      points.length === 1
        ? padL + plotW / 2
        : padL + (idx / (points.length - 1)) * plotW;
    const y = padT + plotH - ((pt.value - minVal) / (maxVal - minVal)) * plotH;
    return { x, y, ...pt };
  });

  if (coords.length > 1) {
    const path = document.createElementNS(SVG_NS, "path");
    const dAttr = coords
      .map((c, idx) => `${idx === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`)
      .join(" ");
    path.setAttribute("d", dAttr);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", strokeColor);
    path.setAttribute("stroke-width", "2.6");
    path.setAttribute("stroke-linecap", "round");
    svg.appendChild(path);
  }

  coords.forEach((c, idx) => {
    const circle = document.createElementNS(SVG_NS, "circle");
    circle.setAttribute("cx", String(c.x));
    circle.setAttribute("cy", String(c.y));
    circle.setAttribute("r", "4.5");
    circle.setAttribute("fill", "#FFFDF7");
    circle.setAttribute("stroke", strokeColor);
    circle.setAttribute("stroke-width", "2.4");
    svg.appendChild(circle);

    if (idx === 0 || idx === coords.length - 1 || coords.length <= 5) {
      const xl = document.createElementNS(SVG_NS, "text");
      xl.setAttribute("x", String(c.x));
      xl.setAttribute("y", String(H - 8));
      xl.setAttribute("text-anchor", "middle");
      xl.setAttribute("font-size", "9.5");
      xl.setAttribute("fill", "#28332D");
      xl.textContent = c.label;
      svg.appendChild(xl);
    }
  });

  container.appendChild(svg);
}

function renderCareBarChart(container, series) {
  if (!container) return;
  container.replaceChildren();
  if (!series || series.length === 0) {
    const p = document.createElement("p");
    p.className = "text-sm";
    p.textContent = "Complete scheduled tasks to populate weekly care completion.";
    container.appendChild(p);
    return;
  }

  const W = 360;
  const H = 200;
  const padL = 32;
  const padR = 12;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const barSlot = plotW / series.length;
  const barW = Math.min(34, barSlot * 0.56);

  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "chart-svg");

  [0, 50, 100].forEach((pct) => {
    const y = padT + plotH - (pct / 100) * plotH;
    const grid = document.createElementNS(SVG_NS, "line");
    grid.setAttribute("x1", String(padL));
    grid.setAttribute("x2", String(W - padR));
    grid.setAttribute("y1", String(y));
    grid.setAttribute("y2", String(y));
    grid.setAttribute("stroke", "#DCE6D8");
    svg.appendChild(grid);

    const lbl = document.createElementNS(SVG_NS, "text");
    lbl.setAttribute("x", "2");
    lbl.setAttribute("y", String(y + 4));
    lbl.setAttribute("font-size", "9.5");
    lbl.setAttribute("fill", "#28332D");
    lbl.textContent = `${pct}%`;
    svg.appendChild(lbl);
  });

  series.forEach((wk, i) => {
    const x = padL + i * barSlot + (barSlot - barW) / 2;
    const pct = Math.max(4, wk.completion_pct || 0);
    const barH = (pct / 100) * plotH;
    const y = padT + plotH - barH;

    const rect = document.createElementNS(SVG_NS, "rect");
    rect.setAttribute("x", String(x));
    rect.setAttribute("y", String(y));
    rect.setAttribute("width", String(barW));
    rect.setAttribute("height", String(barH));
    rect.setAttribute("rx", "4");
    rect.setAttribute("fill", wk.completed > 0 ? "#183D32" : "#DCE6D8");
    svg.appendChild(rect);

    const xl = document.createElementNS(SVG_NS, "text");
    xl.setAttribute("x", String(x + barW / 2));
    xl.setAttribute("y", String(H - 8));
    xl.setAttribute("text-anchor", "middle");
    xl.setAttribute("font-size", "9");
    xl.setAttribute("fill", "#28332D");
    xl.textContent = wk.week_label;
    svg.appendChild(xl);
  });

  container.appendChild(svg);
}

export function initGrowthJournalPage() {
  const root = document.querySelector("#growth-journal-root");
  if (!root) return;

  const plantSelect = document.querySelector("#gj-plant-select");
  const pdfBtn = document.querySelector("#gj-pdf-btn");
  const heightChartEl = document.querySelector("#gj-height-chart");
  const leafChartEl = document.querySelector("#gj-leaf-chart");
  const careChartEl = document.querySelector("#gj-care-chart");
  const compareContainer = document.querySelector("#gj-compare-container");
  const measListEl = document.querySelector("#gj-measurement-list");
  const healthHistEl = document.querySelector("#gj-health-history");

  const measureForm = document.querySelector("#gj-measure-form");
  const gmDate = document.querySelector("#gm-date");
  const gmHeight = document.querySelector("#gm-height");
  const gmLeaves = document.querySelector("#gm-leaves");
  const gmFlower = document.querySelector("#gm-flowering");
  const gmHealth = document.querySelector("#gm-health");
  const gmNewGrowth = document.querySelector("#gm-new-growth");
  const gmPhoto = document.querySelector("#gm-photo");
  const gmNotes = document.querySelector("#gm-notes");
  const gmSubmitBtn = document.querySelector("#gm-submit-btn");

  const calPrevBtn = document.querySelector("#cal-prev-month");
  const calNextBtn = document.querySelector("#cal-next-month");
  const calMonthLabel = document.querySelector("#cal-month-label");
  const calGrid = document.querySelector("#gj-calendar-grid");
  const calClearDayBtn = document.querySelector("#cal-clear-day-btn");
  const journalTypeSelect = document.querySelector("#journal-filter-type");

  const journalForm = document.querySelector("#gj-journal-form");
  const jeDate = document.querySelector("#je-date");
  const jeType = document.querySelector("#je-type");
  const jeTitle = document.querySelector("#je-title");
  const jeContent = document.querySelector("#je-content");
  const jeSubmitBtn = document.querySelector("#je-submit-btn");
  const journalListEl = document.querySelector("#gj-journal-list");

  const now = new Date();
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(
    now.getDate()
  ).padStart(2, "0")}`;
  if (gmDate) gmDate.value = todayIso;
  if (jeDate) jeDate.value = todayIso;

  const params = new URLSearchParams(window.location.search);
  let activePlantId = params.get("plant_id") ? Number(params.get("plant_id")) : null;

  let viewYear = now.getFullYear();
  let viewMonth = now.getMonth() + 1;
  let selectedDayIso = null;
  let monthEntriesCache = [];

  const currentMonthStr = () => `${viewYear}-${String(viewMonth).padStart(2, "0")}`;

  const renderCompareSlider = (overview) => {
    if (!compareContainer) return;
    compareContainer.replaceChildren();

    if (!overview.before_photo_url) {
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = "Upload plant cover or growth milestone photographs to unlock interactive Before & After comparisons.";
      compareContainer.appendChild(p);
      return;
    }

    const box = document.createElement("div");
    box.className = "compare-box";

    const afterImg = document.createElement("img");
    afterImg.src = resolveUrl(overview.after_photo_url || overview.before_photo_url);
    afterImg.alt = "After / Latest plant photograph";

    const beforeImg = document.createElement("img");
    beforeImg.src = resolveUrl(overview.before_photo_url);
    beforeImg.alt = "Before / Earliest plant photograph";
    beforeImg.style.clipPath = "inset(0 50% 0 0)";

    const divider = document.createElement("div");
    divider.style.position = "absolute";
    divider.style.top = "0";
    divider.style.bottom = "0";
    divider.style.left = "50%";
    divider.style.width = "2px";
    divider.style.background = "#FFFDF7";
    divider.style.zIndex = "2";
    divider.style.pointerEvents = "none";

    const lblB = document.createElement("span");
    lblB.className = "compare-label compare-label--before";
    lblB.textContent = `Before · ${overview.before_photo_date || ""}`;

    const lblA = document.createElement("span");
    lblA.className = "compare-label compare-label--after";
    lblA.textContent = `Latest · ${overview.after_photo_date || ""}`;

    box.append(afterImg, beforeImg, divider, lblB, lblA);

    const slider = document.createElement("input");
    slider.type = "range";
    slider.min = "0";
    slider.max = "100";
    slider.value = "50";
    slider.className = "compare-range";
    slider.setAttribute("aria-label", "Before and after image comparison slider");
    slider.addEventListener("input", () => {
      const pct = Number(slider.value);
      beforeImg.style.clipPath = `inset(0 ${100 - pct}% 0 0)`;
      divider.style.left = `${pct}%`;
    });

    compareContainer.append(box, slider);
  };

  const loadPlantOverview = async () => {
    if (!activePlantId) return;
    if (pdfBtn) {
      pdfBtn.href = getPlantReportPdfUrl(activePlantId);
      pdfBtn.hidden = false;
    }

    const overview = await getGrowthOverview(activePlantId);

    renderLineChart(
      heightChartEl,
      overview.measurements
        .filter((m) => m.height_cm != null)
        .map((m) => ({ label: m.measured_at.slice(5), value: m.height_cm })),
      { unit: "cm", strokeColor: "#183D32", emptyText: "Log height measurements to chart vertical growth." }
    );

    renderLineChart(
      leafChartEl,
      overview.measurements
        .filter((m) => m.leaf_count != null)
        .map((m) => ({ label: m.measured_at.slice(5), value: m.leaf_count })),
      { unit: "", strokeColor: "#C47F62", emptyText: "Log leaf counts to visualize foliage development." }
    );

    renderCareBarChart(careChartEl, overview.care_completion_series);
    renderCompareSlider(overview);

    if (measListEl) {
      measListEl.replaceChildren();
      if (overview.measurements.length === 0) {
        const p = document.createElement("p");
        p.className = "text-sm";
        p.textContent = "No growth measurements recorded yet for this specimen.";
        measListEl.appendChild(p);
      } else {
        [...overview.measurements].reverse().forEach((m) => {
          const row = document.createElement("div");
          row.className = "activity-item";
          const main = document.createElement("div");
          main.className = "activity-item__main";
          const top = document.createElement("strong");
          top.className = "text-sm";
          const parts = [];
          if (m.height_cm != null) parts.push(`${m.height_cm} cm`);
          if (m.leaf_count != null) parts.push(`${m.leaf_count} leaves`);
          if (m.new_growth_observed) parts.push("New growth");
          parts.push(`Flowering: ${m.flowering_status}`);
          top.textContent = `${m.measured_at} · ${parts.join(" · ")}`;
          const sub = document.createElement("span");
          sub.className = "caption";
          sub.textContent = `[${m.health_status.replace("_", " ")}] ${m.observation_notes || ""}`;
          main.append(top, sub);

          const del = document.createElement("button");
          del.type = "button";
          del.className = "btn btn--ghost btn--sm";
          del.textContent = "Delete";
          del.addEventListener("click", async () => {
            const ok = await confirmAction({
              title: "Remove Growth Log?",
              message: `Delete the measurement logged for ${m.measured_at}?`,
              confirmLabel: "Remove",
            });
            if (!ok) return;
            await deleteGrowthMeasurement(m.id);
            showToast("Measurement removed.");
            await loadPlantOverview();
          });

          row.append(main, del);
          measListEl.appendChild(row);
        });
      }
    }

    if (healthHistEl) {
      healthHistEl.replaceChildren();
      if (!overview.health_observations || overview.health_observations.length === 0) {
        const p = document.createElement("p");
        p.className = "text-sm";
        p.textContent = "No AI diagnosis or manual health observations logged for this plant yet.";
        healthHistEl.appendChild(p);
      } else {
        overview.health_observations.forEach((obs) => {
          const row = document.createElement("div");
          row.className = "activity-item";
          const main = document.createElement("div");
          main.className = "activity-item__main";
          const title = document.createElement("strong");
          title.className = "text-sm";
          title.textContent = `${obs.date} · ${obs.summary}`;
          const meta = document.createElement("span");
          meta.className = "caption";
          meta.textContent = `${obs.source.replace("_", " ")} · ${obs.status.replace("_", " ")}${
            obs.details ? ` — ${obs.details}` : ""
          }`;
          main.append(title, meta);
          row.appendChild(main);
          healthHistEl.appendChild(row);
        });
      }
    }
  };

  const renderCalendarAndJournal = () => {
    if (calMonthLabel) {
      const d = new Date(viewYear, viewMonth - 1, 1);
      calMonthLabel.textContent = d.toLocaleDateString(undefined, {
        month: "long",
        year: "numeric",
      });
    }

    if (calGrid) {
      calGrid.replaceChildren();
      ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].forEach((wd) => {
        const h = document.createElement("span");
        h.className = "caption";
        h.textContent = wd;
        calGrid.appendChild(h);
      });

      const firstDay = new Date(viewYear, viewMonth - 1, 1);
      const startOffset = (firstDay.getDay() + 6) % 7;
      for (let i = 0; i < startOffset; i++) {
        calGrid.appendChild(document.createElement("span"));
      }

      const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();
      const entryDates = new Set(monthEntriesCache.map((e) => e.entry_date));

      for (let d = 1; d <= daysInMonth; d++) {
        const iso = `${currentMonthStr()}-${String(d).padStart(2, "0")}`;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cal-day-cell";
        if (entryDates.has(iso)) btn.classList.add("has-entries");
        if (selectedDayIso === iso) btn.classList.add("is-selected");
        btn.textContent = String(d);
        btn.addEventListener("click", () => {
          selectedDayIso = selectedDayIso === iso ? null : iso;
          if (selectedDayIso && jeDate) jeDate.value = selectedDayIso;
          renderCalendarAndJournal();
        });
        calGrid.appendChild(btn);
      }
    }

    if (journalListEl) {
      journalListEl.replaceChildren();
      const visible = selectedDayIso
        ? monthEntriesCache.filter((e) => e.entry_date === selectedDayIso)
        : monthEntriesCache;

      if (visible.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.innerHTML = "<h3 class='card-title'>No journal entries for this period</h3><p class='text-sm'>Use the form above to record daily care notes, issues, or treatments.</p>";
        journalListEl.appendChild(empty);
        return;
      }

      visible.forEach((entry) => {
        const card = document.createElement("article");
        card.className = "card";
        const body = document.createElement("div");
        body.className = "card__body stack stack--sm";

        const head = document.createElement("div");
        head.className = "card__header";
        const metaWrap = document.createElement("div");
        metaWrap.className = "cluster";
        const b = document.createElement("span");
        b.className = "badge badge--sage";
        b.textContent = entry.entry_type.replaceAll("_", " ");
        const dt = document.createElement("span");
        dt.className = "caption";
        dt.textContent = `${formatShortDate(entry.entry_date)}${
          entry.plant_name ? ` · ${entry.plant_name}` : " · General Garden"
        }`;
        metaWrap.append(b, dt);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn--ghost btn--sm";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          const ok = await confirmAction({
            title: "Delete Journal Entry?",
            message: `Permanently delete "${entry.title}"?`,
            confirmLabel: "Delete Entry",
          });
          if (!ok) return;
          await deleteJournalEntry(entry.id);
          showToast("Journal entry deleted.");
          await loadJournalMonth();
        });

        head.append(metaWrap, delBtn);

        const h = document.createElement("h4");
        h.className = "card-title";
        h.textContent = entry.title;

        const p = document.createElement("p");
        p.className = "text-sm";
        p.style.whiteSpace = "pre-line";
        p.textContent = entry.content;

        body.append(head, h, p);
        card.appendChild(body);
        journalListEl.appendChild(card);
      });
    }
  };

  const loadJournalMonth = async () => {
    monthEntriesCache = await listJournalEntries({
      plant_id: activePlantId || null,
      entry_type: journalTypeSelect?.value || "all",
      month: currentMonthStr(),
    });
    renderCalendarAndJournal();
  };

  calPrevBtn?.addEventListener("click", () => {
    viewMonth -= 1;
    if (viewMonth < 1) {
      viewMonth = 12;
      viewYear -= 1;
    }
    selectedDayIso = null;
    loadJournalMonth();
  });

  calNextBtn?.addEventListener("click", () => {
    viewMonth += 1;
    if (viewMonth > 12) {
      viewMonth = 1;
      viewYear += 1;
    }
    selectedDayIso = null;
    loadJournalMonth();
  });

  calClearDayBtn?.addEventListener("click", () => {
    selectedDayIso = null;
    renderCalendarAndJournal();
  });

  journalTypeSelect?.addEventListener("change", loadJournalMonth);

  plantSelect?.addEventListener("change", async () => {
    activePlantId = Number(plantSelect.value);
    await loadPlantOverview();
    await loadJournalMonth();
  });

  measureForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!activePlantId) {
      showToast("Add a plant in My Garden first.", { variant: "terracotta" });
      return;
    }
    setButtonLoading(gmSubmitBtn, true, "Saving...");
    try {
      let photoId = null;
      const file = gmPhoto?.files?.[0];
      if (file) {
        const fd = new FormData();
        fd.append("image", file);
        fd.append("image_type", "growth");
        fd.append("is_primary", "false");
        if (gmNotes?.value.trim()) fd.append("caption", gmNotes.value.trim().slice(0, 120));
        if (gmDate?.value) fd.append("taken_at", gmDate.value);
        const uploaded = await uploadPlantImage(activePlantId, fd);
        photoId = uploaded.id;
      }

      await addGrowthMeasurement(activePlantId, {
        measured_at: gmDate.value,
        height_cm: gmHeight?.value ? Number(gmHeight.value) : null,
        leaf_count: gmLeaves?.value ? Number(gmLeaves.value) : null,
        flowering_status: gmFlower?.value || "none",
        new_growth_observed: Boolean(gmNewGrowth?.checked),
        health_status: gmHealth?.value || "healthy",
        observation_notes: gmNotes?.value.trim() || null,
        photo_id: photoId,
      });
      measureForm.reset();
      if (gmDate) gmDate.value = todayIso;
      showToast("Growth measurement logged.");
      await loadPlantOverview();
    } catch (err) {
      showToast(err.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(gmSubmitBtn, false);
    }
  });

  journalForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    setButtonLoading(jeSubmitBtn, true, "Saving...");
    try {
      await createJournalEntry({
        plant_id: activePlantId || null,
        entry_date: jeDate.value,
        entry_type: jeType?.value || "daily_note",
        title: jeTitle.value.trim(),
        content: jeContent.value.trim(),
      });
      jeTitle.value = "";
      jeContent.value = "";
      const [y, m] = jeDate.value.split("-").map(Number);
      if (y && m) {
        viewYear = y;
        viewMonth = m;
      }
      showToast("Journal entry saved.");
      await loadJournalMonth();
    } catch (err) {
      showToast(err.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(jeSubmitBtn, false);
    }
  });

  listPlants()
    .then(async (plants) => {
      if (!plantSelect) return;
      plantSelect.replaceChildren();
      if (plants.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "No plants yet — add one in My Garden";
        plantSelect.appendChild(opt);
        await loadJournalMonth();
        return;
      }

      plants.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = String(p.id);
        opt.textContent = `${p.name} (${p.species || p.category})`;
        plantSelect.appendChild(opt);
      });

      if (!activePlantId || !plants.some((p) => p.id === activePlantId)) {
        activePlantId = plants[0].id;
      }
      plantSelect.value = String(activePlantId);

      await loadPlantOverview();
      await loadJournalMonth();
    })
    .catch((err) => {
      if (err.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      showToast(err.message, { variant: "terracotta" });
    });
}
