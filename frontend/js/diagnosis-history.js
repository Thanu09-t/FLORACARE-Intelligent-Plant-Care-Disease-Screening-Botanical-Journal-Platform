/**
 * FLORACARE Module 1 Controller: Diagnosis History, Symptom Comparison & Follow-Ups
 */

import {
  addDiagnosisFollowUp,
  deleteDiagnosisScan,
  listFilteredDiagnosisScans,
  listPlants,
  updateDiagnosisObservation,
} from "./api.js";
import { APP_CONFIG } from "./config.js";
import { detectBrowserTimezone, formatShortDate } from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

const OUTCOME_BADGES = {
  diagnosed: { label: "AI Screened", cls: "badge--forest" },
  uncertain: { label: "Uncertain", cls: "badge--terracotta" },
  unsuitable_image: { label: "Retake Advised", cls: "badge--terracotta" },
  model_not_trained: { label: "Awaiting Model", cls: "badge--neutral" },
};

const TREND_BADGES = {
  improving: { label: "Improving", cls: "badge--sage" },
  stable: { label: "Stable", cls: "badge--neutral" },
  worsening: { label: "Worsening", cls: "badge--terracotta" },
};

function resolveProtectedImg(url) {
  if (!url) return "../assets/images/botanical-plate-leaf-macro.svg";
  if (url.startsWith("http")) return url;
  return `${APP_CONFIG.apiBaseUrl}${url}`;
}

function inferRescueKey(scan) {
  const txt = `${scan.most_likely_problem || ""} ${scan.disease_category || ""}`.toLowerCase();
  if (txt.includes("fung") || txt.includes("blight") || txt.includes("spot") || txt.includes("mildew") || txt.includes("rust")) {
    return "fungal_infections";
  }
  if (txt.includes("mite") || txt.includes("pest") || txt.includes("aphid") || txt.includes("insect")) {
    return "pest_infestations";
  }
  if (txt.includes("yellow") || txt.includes("chlorosis") || txt.includes("virus")) {
    return "yellowing_leaves";
  }
  if (txt.includes("scorch") || txt.includes("burn")) return "sunburn";
  if (txt.includes("rot")) return "root_rot";
  return "overwatering_underwatering";
}

export function initDiagnosisHistoryPage() {
  const root = document.querySelector("#diagnosis-history-root");
  if (!root) return;

  const filterForm = document.querySelector("#history-filter-form");
  const plantSelect = document.querySelector("#history-plant-filter");
  const dateFromInput = document.querySelector("#history-date-from");
  const dateToInput = document.querySelector("#history-date-to");
  const resetBtn = document.querySelector("#history-reset-btn");
  const countBadge = document.querySelector("#history-count-badge");
  const scanListEl = document.querySelector("#history-scan-list");
  const detailPane = document.querySelector("#history-detail-pane");

  let scansCache = [];
  let selectedScanId = null;

  const urlParams = new URLSearchParams(window.location.search);
  const prePlant = urlParams.get("plant_id");
  const preScan = urlParams.get("scan_id");
  if (preScan) selectedScanId = Number(preScan);

  const loadPlantOptions = async () => {
    try {
      const plants = await listPlants();
      if (!plantSelect) return;
      plantSelect.replaceChildren();
      const allOpt = document.createElement("option");
      allOpt.value = "";
      allOpt.textContent = "All plants";
      plantSelect.appendChild(allOpt);
      plants.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = String(p.id);
        opt.textContent = p.name;
        plantSelect.appendChild(opt);
      });
      if (prePlant) plantSelect.value = prePlant;
    } catch {
      // handled on scans fetch
    }
  };

  const renderDetail = (scan) => {
    if (!detailPane) return;
    detailPane.replaceChildren();
    if (!scan) {
      const h = document.createElement("h2");
      h.className = "subsection-title";
      h.textContent = "Select a Diagnosis Report";
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = "Pick any scan from the left panel to compare symptoms, edit notes, or add follow-ups.";
      detailPane.append(h, p);
      return;
    }

    const badgeInfo = OUTCOME_BADGES[scan.outcome_status] || {
      label: scan.outcome_status,
      cls: "badge--neutral",
    };

    const topRow = document.createElement("div");
    topRow.className = "card__header";
    const headLeft = document.createElement("div");
    headLeft.className = "stack stack--sm";
    const badge = document.createElement("span");
    badge.className = `badge ${badgeInfo.cls}`;
    badge.textContent = badgeInfo.label;
    const title = document.createElement("h2");
    title.className = "subsection-title";
    title.textContent = scan.most_likely_problem;
    const sub = document.createElement("span");
    sub.className = "caption";
    const confStr = scan.calibrated_confidence != null ? `${Math.round(scan.calibrated_confidence * 100)}% calibrated estimate` : "Uncertain / gated";
    sub.textContent = `${formatShortDate(scan.created_at)} · ${scan.plant_name || "Unlinked specimen"} · ${confStr}`;
    headLeft.append(badge, title, sub);

    const rescueBtn = document.createElement("a");
    rescueBtn.className = "btn btn--terracotta btn--sm";
    const qs = new URLSearchParams({ problem: inferRescueKey(scan), scan_id: String(scan.id) });
    if (scan.plant_id) qs.set("plant_id", String(scan.plant_id));
    rescueBtn.href = `./rescue.html?${qs.toString()}`;
    rescueBtn.textContent = "Open Rescue Mode";

    topRow.append(headLeft, rescueBtn);
    detailPane.appendChild(topRow);

    // Comparison strip: initial diagnosis vs latest follow-up photo & symptom comparison
    const followUps = scan.follow_ups || [];
    const latestFollowUp = followUps.length > 0 ? followUps[followUps.length - 1] : null;
    const latestPhotoFu = [...followUps].reverse().find((fu) => fu.image_url);

    const compareCard = document.createElement("div");
    compareCard.className = "report-section stack stack--sm";
    const compareTitle = document.createElement("strong");
    compareTitle.className = "text-sm";
    compareTitle.textContent = "Previous vs. Current Symptom Comparison";

    const compareGrid = document.createElement("div");
    compareGrid.className = "grid grid--2";

    const leftBox = document.createElement("div");
    leftBox.className = "stack stack--sm";
    const leftImg = document.createElement("img");
    leftImg.src = resolveProtectedImg(scan.image_url);
    leftImg.alt = "Initial diagnosis photo";
    leftImg.style.width = "100%";
    leftImg.style.height = "190px";
    leftImg.style.objectFit = "cover";
    leftImg.style.borderRadius = "var(--radius-sm)";
    const leftCap = document.createElement("span");
    leftCap.className = "caption";
    leftCap.textContent = `Baseline (${formatShortDate(scan.created_at)}): ${
      (scan.symptoms && scan.symptoms[0]) || scan.plain_summary || scan.most_likely_problem
    }`;
    leftBox.append(leftImg, leftCap);

    const rightBox = document.createElement("div");
    rightBox.className = "stack stack--sm";
    if (latestFollowUp) {
      if (latestPhotoFu) {
        const rImg = document.createElement("img");
        rImg.src = resolveProtectedImg(latestPhotoFu.image_url);
        rImg.alt = "Latest follow-up photo";
        rImg.style.width = "100%";
        rImg.style.height = "190px";
        rImg.style.objectFit = "cover";
        rImg.style.borderRadius = "var(--radius-sm)";
        rightBox.appendChild(rImg);
      }
      const trendInfo = TREND_BADGES[latestFollowUp.symptom_status] || TREND_BADGES.stable;
      const tBadge = document.createElement("span");
      tBadge.className = `badge ${trendInfo.cls}`;
      tBadge.textContent = `Latest Status: ${trendInfo.label}`;
      const rCap = document.createElement("span");
      rCap.className = "caption";
      rCap.textContent = `Current (${formatShortDate(latestFollowUp.created_at)}): ${latestFollowUp.notes}`;
      rightBox.append(tBadge, rCap);
    } else {
      const noFu = document.createElement("p");
      noFu.className = "text-sm";
      noFu.textContent = "No follow-up logs recorded yet. Add one below after 3–5 days of care to compare symptom progress.";
      rightBox.appendChild(noFu);
    }
    compareGrid.append(leftBox, rightBox);
    compareCard.append(compareTitle, compareGrid);
    detailPane.appendChild(compareCard);

    // Personal Observations Form
    const obsForm = document.createElement("form");
    obsForm.className = "form-stack";
    const obsLabel = document.createElement("label");
    obsLabel.className = "form-label";
    obsLabel.htmlFor = "scan-observation-notes";
    obsLabel.textContent = "Personal Observation Notes";
    const obsInput = document.createElement("textarea");
    obsInput.id = "scan-observation-notes";
    obsInput.className = "form-textarea";
    obsInput.style.minHeight = "90px";
    obsInput.placeholder = "Note room humidity, watering changes, pruned leaves, or soil smell...";
    obsInput.value = scan.observation_notes || "";
    const obsBtn = document.createElement("button");
    obsBtn.type = "submit";
    obsBtn.className = "btn btn--secondary btn--sm";
    obsBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Save Observation Note</span>';
    obsForm.append(obsLabel, obsInput, obsBtn);
    obsForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      setButtonLoading(obsBtn, true, "Saving...");
      try {
        const updated = await updateDiagnosisObservation(scan.id, obsInput.value.trim() || null);
        scansCache = scansCache.map((s) => (s.id === updated.id ? updated : s));
        renderScanList();
        renderDetail(updated);
        showToast("Observation note saved.");
      } catch (err) {
        showToast(err.message, { variant: "terracotta" });
      } finally {
        setButtonLoading(obsBtn, false);
      }
    });
    detailPane.appendChild(obsForm);

    // Chronological Follow-ups Timeline + Add Form
    const fuSection = document.createElement("div");
    fuSection.className = "stack";
    const fuTitle = document.createElement("strong");
    fuTitle.className = "text-sm";
    fuTitle.textContent = `Chronological Recovery Timeline (${followUps.length} follow-up${followUps.length === 1 ? "" : "s"})`;
    fuSection.appendChild(fuTitle);

    if (followUps.length > 0) {
      const timeline = document.createElement("div");
      timeline.className = "follow-up-timeline";
      followUps.forEach((fu) => {
        const item = document.createElement("div");
        item.className = "follow-up-item stack stack--sm";
        const head = document.createElement("div");
        head.className = "cluster";
        const tb = TREND_BADGES[fu.symptom_status] || TREND_BADGES.stable;
        const tSpan = document.createElement("span");
        tSpan.className = `badge ${tb.cls}`;
        tSpan.textContent = tb.label;
        const dSpan = document.createElement("span");
        dSpan.className = "caption";
        dSpan.textContent = formatShortDate(fu.created_at);
        head.append(tSpan, dSpan);
        const bodyP = document.createElement("p");
        bodyP.className = "text-sm";
        bodyP.textContent = fu.notes;
        item.append(head, bodyP);
        if (fu.image_url) {
          const img = document.createElement("img");
          img.src = resolveProtectedImg(fu.image_url);
          img.alt = "Follow-up photo";
          img.style.width = "140px";
          img.style.height = "100px";
          img.style.objectFit = "cover";
          img.style.borderRadius = "var(--radius-sm)";
          item.appendChild(img);
        }
        timeline.appendChild(item);
      });
      fuSection.appendChild(timeline);
    }

    const fuForm = document.createElement("form");
    fuForm.className = "form-stack";
    fuForm.style.paddingTop = "var(--space-3)";
    fuForm.style.borderTop = "1px solid var(--color-border-subtle)";
    const fuHead = document.createElement("strong");
    fuHead.className = "text-sm";
    fuHead.textContent = "Log Follow-Up Check & Photo";

    const rowGrid = document.createElement("div");
    rowGrid.className = "grid grid--2";
    const statusSel = document.createElement("select");
    statusSel.className = "form-select";
    [
      ["improving", "Symptoms Improving"],
      ["stable", "Symptoms Stable"],
      ["worsening", "Symptoms Worsening"],
    ].forEach(([val, lbl]) => {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = lbl;
      statusSel.appendChild(o);
    });
    const photoIn = document.createElement("input");
    photoIn.type = "file";
    photoIn.className = "form-input";
    photoIn.accept = "image/jpeg,image/png,image/webp";
    rowGrid.append(statusSel, photoIn);

    const fuNotes = document.createElement("input");
    fuNotes.type = "text";
    fuNotes.className = "form-input";
    fuNotes.required = true;
    fuNotes.placeholder = "Describe new growth, halted lesions, or moisture changes...";

    const fuBtn = document.createElement("button");
    fuBtn.type = "submit";
    fuBtn.className = "btn btn--primary btn--sm";
    fuBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Add Follow-Up Log</span>';

    fuForm.append(fuHead, rowGrid, fuNotes, fuBtn);
    fuForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (fuNotes.value.trim().length < 2) {
        showToast("Enter a short follow-up note.", { variant: "terracotta" });
        return;
      }
      const fd = new FormData();
      fd.append("symptom_status", statusSel.value);
      fd.append("notes", fuNotes.value.trim());
      if (photoIn.files?.[0]) {
        fd.append("image", photoIn.files[0]);
      }
      setButtonLoading(fuBtn, true, "Saving...");
      try {
        const updated = await addDiagnosisFollowUp(scan.id, fd);
        scansCache = scansCache.map((s) => (s.id === updated.id ? updated : s));
        renderScanList();
        renderDetail(updated);
        showToast("Follow-up logged to health timeline.");
      } catch (err) {
        showToast(err.message, { variant: "terracotta" });
      } finally {
        setButtonLoading(fuBtn, false);
      }
    });
    fuSection.appendChild(fuForm);
    detailPane.appendChild(fuSection);
  };

  const renderScanList = () => {
    if (!scanListEl) return;
    scanListEl.replaceChildren();
    if (countBadge) {
      countBadge.textContent = `${scansCache.length} ${scansCache.length === 1 ? "scan" : "scans"}`;
    }

    if (scansCache.length === 0) {
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = "No diagnosis reports match these filters yet.";
      scanListEl.appendChild(p);
      renderDetail(null);
      return;
    }

    if (!selectedScanId || !scansCache.some((s) => s.id === selectedScanId)) {
      selectedScanId = scansCache[0].id;
    }

    scansCache.forEach((scan) => {
      const card = document.createElement("div");
      card.className = `scan-list-card ${scan.id === selectedScanId ? "is-selected" : ""}`;
      card.tabIndex = 0;

      const thumb = document.createElement("img");
      thumb.className = "scan-list-card__thumb";
      thumb.src = resolveProtectedImg(scan.image_url);
      thumb.alt = scan.most_likely_problem;

      const body = document.createElement("div");
      body.className = "stack stack--sm";
      body.style.flex = "1";

      const badgeRow = document.createElement("div");
      badgeRow.className = "cluster";
      const badgeInfo = OUTCOME_BADGES[scan.outcome_status] || {
        label: scan.outcome_status,
        cls: "badge--neutral",
      };
      const b = document.createElement("span");
      b.className = `badge ${badgeInfo.cls}`;
      b.textContent = badgeInfo.label;
      badgeRow.appendChild(b);
      if (scan.follow_ups?.length > 0) {
        const fB = document.createElement("span");
        fB.className = "badge badge--sage";
        fB.textContent = `${scan.follow_ups.length} follow-up${scan.follow_ups.length === 1 ? "" : "s"}`;
        badgeRow.appendChild(fB);
      }

      const t = document.createElement("strong");
      t.className = "text-sm";
      t.style.color = "var(--color-evergreen)";
      t.textContent = scan.most_likely_problem;

      const meta = document.createElement("span");
      meta.className = "caption";
      meta.textContent = `${formatShortDate(scan.created_at)} · ${scan.plant_name || "Unlinked"}`;

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn--ghost btn--sm";
      delBtn.style.alignSelf = "flex-start";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const ok = await confirmAction({
          title: "Delete Diagnosis Scan?",
          message: `Remove "${scan.most_likely_problem}" and its follow-up logs?`,
          confirmLabel: "Delete Scan",
        });
        if (!ok) return;
        await deleteDiagnosisScan(scan.id);
        scansCache = scansCache.filter((s) => s.id !== scan.id);
        if (selectedScanId === scan.id) selectedScanId = null;
        renderScanList();
        showToast("Diagnosis scan removed.");
      });

      body.append(badgeRow, t, meta, delBtn);
      card.append(thumb, body);

      const selectThis = () => {
        selectedScanId = scan.id;
        renderScanList();
      };
      card.addEventListener("click", selectThis);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectThis();
        }
      });

      scanListEl.appendChild(card);
    });

    const activeScan = scansCache.find((s) => s.id === selectedScanId);
    renderDetail(activeScan || null);
  };

  const fetchScans = async () => {
    try {
      scansCache = await listFilteredDiagnosisScans({
        plant_id: plantSelect?.value || "",
        date_from: dateFromInput?.value || "",
        date_to: dateToInput?.value || "",
        tz: detectBrowserTimezone(),
      });
      renderScanList();
    } catch (err) {
      if (err.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      showToast(err.message, { variant: "terracotta" });
    }
  };

  filterForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    fetchScans();
  });

  resetBtn?.addEventListener("click", () => {
    if (plantSelect) plantSelect.value = "";
    if (dateFromInput) dateFromInput.value = "";
    if (dateToInput) dateToInput.value = "";
    fetchScans();
  });

  loadPlantOptions().then(fetchScans);
}
