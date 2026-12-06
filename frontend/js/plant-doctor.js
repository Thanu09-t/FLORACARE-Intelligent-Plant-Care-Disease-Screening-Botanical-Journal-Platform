/**
 * FLORACARE AI Plant Doctor Workspace Controller
 * Supports file upload, drag-and-drop, WebRTC device camera capture, retake/remove,
 * loading scan overlay, quality feedback, calibrated PyTorch report rendering, and DB history.
 */

import {
  addPlantCareTask,
  deleteDiagnosisScan,
  diagnosePlantPhoto,
  fetchCurrentUser,
  fetchPlantDoctorStatus,
  listDiagnosisScans,
  listPlants,
  updateDiagnosisObservation,
} from "./api.js";
import { APP_CONFIG } from "./config.js";
import { formatShortDate } from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

const OUTCOME_BADGE_MAP = {
  diagnosed: { label: "Screening Complete", cls: "badge--forest" },
  uncertain: { label: "Uncertain · Not Forced", cls: "badge--terracotta" },
  unsuitable_image: { label: "Photo Unsuitable", cls: "badge--danger" },
  model_not_trained: { label: "AI Screening Limited", cls: "badge--neutral" },
};

const HEALTH_LABEL_CLASS_MAP = {
  Healthy: "badge--forest",
  "Needs Attention": "badge--terracotta",
  "Possible Disease": "badge--danger",
  "Unable to Identify": "badge--neutral",
};

const SEVERITY_CLASS_MAP = {
  Low: "badge--sage",
  Moderate: "badge--terracotta",
  High: "badge--danger",
  "Unable to determine": "badge--neutral",
};

function resolveScanImageUrl(url) {
  if (!url) return "../assets/images/plant-doctor-leaf.jpg";
  if (url.startsWith("http")) return url;
  return `${APP_CONFIG.apiBaseUrl}${url}`;
}

export function initPlantDoctorWorkspace() {
  const root = document.querySelector("#plant-doctor-workspace");
  if (!root) return;

  // Status banner elements
  const modelStatusBadge = document.querySelector("#pd-model-badge");
  const modelStatusText = document.querySelector("#pd-model-text");
  const authCallout = document.querySelector("#pd-auth-callout");

  // Capture / upload controls
  const dropArea = document.querySelector("#pd-drop-area");
  const fileInput = document.querySelector("#pd-file-input");
  const nativeCamInput = document.querySelector("#pd-native-camera-input");
  const uploadBtn = document.querySelector("#pd-upload-btn");
  const cameraBtn = document.querySelector("#pd-camera-btn");
  const captureBtn = document.querySelector("#pd-capture-btn");
  const cancelCamBtn = document.querySelector("#pd-cancel-camera-btn");
  const retakeBtn = document.querySelector("#pd-retake-btn");
  const removeBtn = document.querySelector("#pd-remove-btn");
  const analyzeBtn = document.querySelector("#pd-analyze-btn");

  const emptyHint = document.querySelector("#pd-empty-hint");
  const previewImg = document.querySelector("#pd-preview-img");
  const cameraVideo = document.querySelector("#pd-camera-video");
  const cameraCanvas = document.querySelector("#pd-camera-canvas");
  const scanOverlay = document.querySelector("#pd-scan-overlay");
  const fileMetaEl = document.querySelector("#pd-file-meta");
  const plantSelect = document.querySelector("#pd-plant-select");

  // Report elements
  const reportEmpty = document.querySelector("#pd-report-empty");
  const reportContent = document.querySelector("#pd-report-content");
  const historyGrid = document.querySelector("#pd-history-grid");

  let selectedFile = null;
  let previewObjectUrl = null;
  let mediaStream = null;
  let isAuthenticated = false;
  let lastInputMode = "upload";
  let loadedPlants = [];

  const revokePreview = () => {
    if (previewObjectUrl) {
      URL.revokeObjectURL(previewObjectUrl);
      previewObjectUrl = null;
    }
  };

  const stopCameraStream = () => {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    if (cameraVideo) {
      cameraVideo.srcObject = null;
      cameraVideo.hidden = true;
    }
    if (captureBtn) captureBtn.hidden = true;
    if (cancelCamBtn) cancelCamBtn.hidden = true;
  };

  const syncButtons = () => {
    const hasFile = Boolean(selectedFile);
    if (retakeBtn) retakeBtn.disabled = !hasFile;
    if (removeBtn) removeBtn.disabled = !hasFile;
    if (analyzeBtn) analyzeBtn.disabled = !hasFile || !isAuthenticated;
  };

  const setSelectedFile = (file, mode = "upload") => {
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      showToast("Unsupported format. Choose a JPEG, PNG, or WebP photograph.", {
        variant: "terracotta",
      });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      showToast("Photograph must be 10 MB or smaller.", { variant: "terracotta" });
      return;
    }

    stopCameraStream();
    revokePreview();
    selectedFile = file;
    lastInputMode = mode;

    previewObjectUrl = URL.createObjectURL(file);
    if (previewImg) {
      previewImg.src = previewObjectUrl;
      previewImg.hidden = false;
      previewImg.onload = () => {
        if (fileMetaEl) {
          const kb = (file.size / 1024).toFixed(1);
          fileMetaEl.textContent = `${file.name} · ${previewImg.naturalWidth}×${previewImg.naturalHeight} px · ${kb} KB`;
        }
      };
    }
    if (emptyHint) emptyHint.hidden = true;
    syncButtons();
  };

  const clearSelection = () => {
    stopCameraStream();
    revokePreview();
    selectedFile = null;
    if (fileInput) fileInput.value = "";
    if (nativeCamInput) nativeCamInput.value = "";
    if (previewImg) {
      previewImg.removeAttribute("src");
      previewImg.hidden = true;
    }
    if (emptyHint) emptyHint.hidden = false;
    if (fileMetaEl) fileMetaEl.textContent = "No photograph selected";
    syncButtons();
  };

  const startCamera = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      // Fall back to mobile native camera file picker
      nativeCamInput?.click();
      return;
    }

    try {
      stopCameraStream();
      mediaStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      if (cameraVideo) {
        cameraVideo.srcObject = mediaStream;
        cameraVideo.hidden = false;
      }
      if (previewImg) previewImg.hidden = true;
      if (emptyHint) emptyHint.hidden = true;
      if (captureBtn) captureBtn.hidden = false;
      if (cancelCamBtn) cancelCamBtn.hidden = false;
      if (fileMetaEl) fileMetaEl.textContent = "Live camera active — center leaf and tap Capture";
    } catch {
      showToast("Camera permission unavailable; opening file capture fallback.", {
        variant: "terracotta",
      });
      nativeCamInput?.click();
    }
  };

  const captureFromCamera = () => {
    if (!cameraVideo || !cameraCanvas) return;
    const width = cameraVideo.videoWidth || 1280;
    const height = cameraVideo.videoHeight || 720;
    cameraCanvas.width = width;
    cameraCanvas.height = height;
    const ctx = cameraCanvas.getContext("2d");
    ctx?.drawImage(cameraVideo, 0, 0, width, height);

    cameraCanvas.toBlob(
      (blob) => {
        if (!blob) {
          showToast("Failed to capture frame from camera.", { variant: "terracotta" });
          return;
        }
        const capturedFile = new File([blob], `leaf-capture-${Date.now()}.jpg`, {
          type: "image/jpeg",
        });
        setSelectedFile(capturedFile, "camera");
      },
      "image/jpeg",
      0.92
    );
  };

  const renderList = (items) => {
    const ul = document.createElement("ul");
    ul.className = "report-list";
    items.forEach((txt) => {
      const li = document.createElement("li");
      li.textContent = txt;
      ul.appendChild(li);
    });
    return ul;
  };

  const renderDiagnosisReport = (scan) => {
    if (!reportContent || !reportEmpty) return;
    reportEmpty.hidden = true;
    reportContent.hidden = false;
    reportContent.replaceChildren();

    const badgeInfo = OUTCOME_BADGE_MAP[scan.outcome_status] || {
      label: scan.outcome_status,
      cls: "badge--neutral",
    };
    const healthStatusLabel =
      scan.health_status_label ||
      (scan.outcome_status === "diagnosed" && scan.disease_category === "healthy"
        ? "Healthy"
        : scan.outcome_status === "diagnosed"
        ? "Possible Disease"
        : "Unable to Identify");
    const severityLevel =
      scan.severity_level ||
      (healthStatusLabel === "Healthy" ? "Low" : "Unable to determine");

    const header = document.createElement("div");
    header.className = "card__header";
    const hWrap = document.createElement("div");
    hWrap.className = "stack stack--sm";

    const eyebrow = document.createElement("span");
    eyebrow.className = "eyebrow";
    eyebrow.textContent = "Plant Health Analysis";

    const badgeRow = document.createElement("div");
    badgeRow.className = "cluster";
    const statusBadge = document.createElement("span");
    statusBadge.className = `badge ${HEALTH_LABEL_CLASS_MAP[healthStatusLabel] || badgeInfo.cls}`;
    statusBadge.textContent = healthStatusLabel;

    const sevBadge = document.createElement("span");
    sevBadge.className = `badge ${SEVERITY_CLASS_MAP[severityLevel] || "badge--neutral"}`;
    sevBadge.textContent = `Severity: ${severityLevel}`;

    const modeBadge = document.createElement("span");
    modeBadge.className = `badge ${badgeInfo.cls}`;
    modeBadge.textContent = badgeInfo.label;
    badgeRow.append(statusBadge, sevBadge, modeBadge);

    const title = document.createElement("h2");
    title.className = "subsection-title";
    title.textContent = scan.most_likely_problem;
    hWrap.append(eyebrow, badgeRow, title);

    if (scan.identified_plant || scan.plant_name) {
      const plantLine = document.createElement("span");
      plantLine.className = "text-sm";
      plantLine.style.fontWeight = "500";
      plantLine.textContent = `Plant: ${scan.plant_name || scan.identified_plant}${
        scan.plant_name && scan.identified_plant ? ` (${scan.identified_plant})` : ""
      }`;
      hWrap.appendChild(plantLine);
    }

    const thumb = document.createElement("img");
    thumb.src = resolveScanImageUrl(scan.image_url);
    thumb.alt = "Analyzed leaf specimen";
    thumb.style.width = "108px";
    thumb.style.height = "84px";
    thumb.style.objectFit = "cover";
    thumb.style.borderRadius = "var(--radius-sm)";
    thumb.style.border = "1px solid var(--color-border-subtle)";

    header.append(hWrap, thumb);
    reportContent.appendChild(header);

    // 1. Health Status & Possible Problem overview tiles
    const statusGrid = document.createElement("div");
    statusGrid.className = "doctor-status-grid";

    const sTile1 = document.createElement("div");
    sTile1.className = "doctor-status-tile";
    sTile1.innerHTML = `<span class="doctor-status-tile__label">1. Plant Health Status</span><strong>${healthStatusLabel}</strong>`;

    const sTile2 = document.createElement("div");
    sTile2.className = "doctor-status-tile";
    sTile2.innerHTML = `<span class="doctor-status-tile__label">2. Possible Problem</span>`;
    const probText = document.createElement("strong");
    probText.className = "text-sm";
    probText.textContent = scan.most_likely_problem;
    sTile2.appendChild(probText);

    const sTile3 = document.createElement("div");
    sTile3.className = "doctor-status-tile";
    sTile3.innerHTML = `<span class="doctor-status-tile__label">3. Severity</span><strong>${severityLevel}</strong>`;

    statusGrid.append(sTile1, sTile2, sTile3);
    reportContent.appendChild(statusGrid);

    // Calibrated confidence bar (only when trained model ran)
    if (scan.calibrated_confidence !== null && scan.calibrated_confidence !== undefined) {
      const pct = Math.round(scan.calibrated_confidence * 1000) / 10;
      const confBox = document.createElement("div");
      confBox.className = "stack stack--sm";
      confBox.innerHTML = `
        <div class="card__header">
          <span class="caption">Calibrated Model Confidence</span>
          <strong class="text-sm mono">${pct}%</strong>
        </div>
        <div class="progress-track">
          <div class="progress-fill" style="width: ${Math.min(100, pct)}%;"></div>
        </div>
      `;
      reportContent.appendChild(confBox);
    }

    // Plain-Language Overview Callout
    const expCallout = document.createElement("div");
    expCallout.className = `callout ${
      scan.outcome_status === "uncertain" ||
      scan.outcome_status === "unsuitable_image" ||
      healthStatusLabel === "Needs Attention"
        ? "callout--terracotta"
        : ""
    }`.trim();
    const expText = document.createElement("div");
    expText.className = "stack stack--sm";
    const expLabel = document.createElement("strong");
    expLabel.textContent =
      scan.outcome_status === "model_not_trained"
        ? "Honest Analysis Notice (Trained Disease Classifier Not Loaded)"
        : "Assessment Overview";
    const expBody = document.createElement("span");
    expBody.textContent = scan.plain_summary;
    expText.append(expLabel, expBody);
    expCallout.appendChild(expText);
    reportContent.appendChild(expCallout);

    // Photo Clarity & Measured Foliage Signal Breakdown
    const greenPct = Math.round((scan.quality.healthy_green_ratio || 0) * 1000) / 10;
    const yellowPct = Math.round((scan.quality.yellow_chlorosis_ratio || 0) * 1000) / 10;
    const brownPct = Math.round((scan.quality.brown_necrosis_ratio || 0) * 1000) / 10;

    const qualSec = document.createElement("div");
    qualSec.className = "report-section stack stack--sm";
    qualSec.innerHTML = `<strong class="text-sm">Photo Clarity &amp; Measured Leaf Signals (${
      scan.quality.is_suitable ? "Clear & Suitable" : "Retake Recommended"
    })</strong>`;
    const qualGrid = document.createElement("div");
    qualGrid.className = "quality-pill-grid";
    qualGrid.innerHTML = `
      <div class="quality-metric"><span class="caption">Photo Size</span><div class="text-sm">${scan.quality.width}×${scan.quality.height}</div></div>
      <div class="quality-metric"><span class="caption">Sharpness</span><div class="text-sm">${scan.quality.issues?.includes("blurry") ? "Blurry" : "Clear Focus"}</div></div>
      <div class="quality-metric"><span class="caption">Lighting</span><div class="text-sm">${scan.quality.issues?.includes("too_dark") ? "Too Dark" : scan.quality.issues?.includes("overexposed") ? "Too Bright" : "Balanced"}</div></div>
      <div class="quality-metric"><span class="caption">Leaf Visibility</span><div class="text-sm">${Math.round(scan.quality.foliage_ratio * 100)}%</div></div>
    `;
    qualSec.appendChild(qualGrid);

    if (scan.quality.foliage_ratio > 0) {
      const bars = document.createElement("div");
      bars.className = "foliage-bars";
      bars.innerHTML = `
        <div class="foliage-bar-row"><span>Healthy Green</span><div class="foliage-bar-track"><div class="foliage-bar-fill foliage-bar-fill--green" style="width:${Math.min(100, greenPct)}%"></div></div><span class="mono">${greenPct}%</span></div>
        <div class="foliage-bar-row"><span>Yellowing</span><div class="foliage-bar-track"><div class="foliage-bar-fill foliage-bar-fill--yellow" style="width:${Math.min(100, yellowPct)}%"></div></div><span class="mono">${yellowPct}%</span></div>
        <div class="foliage-bar-row"><span>Brown / Dry</span><div class="foliage-bar-track"><div class="foliage-bar-fill foliage-bar-fill--brown" style="width:${Math.min(100, brownPct)}%"></div></div><span class="mono">${brownPct}%</span></div>
      `;
      qualSec.appendChild(bars);
    }
    qualSec.appendChild(renderList(scan.quality.feedback || []));
    reportContent.appendChild(qualSec);

    // Alternative diagnoses
    if (scan.alternatives?.length) {
      const altSec = document.createElement("div");
      altSec.className = "report-section stack stack--sm";
      const altTitle = document.createElement("strong");
      altTitle.className = "text-sm";
      altTitle.textContent = "Alternative Candidates";
      altSec.append(
        altTitle,
        renderList(
          scan.alternatives.map(
            (a) =>
              `${a.problem}${a.plant ? ` (${a.plant})` : ""} — ${Math.round(a.confidence * 1000) / 10}%`
          )
        )
      );
      reportContent.appendChild(altSec);
    }

    // 4. What Is Wrong With the Plant?
    const wrongSec = document.createElement("div");
    wrongSec.className = "report-section stack stack--sm";
    const wrongHeading = document.createElement("strong");
    wrongHeading.className = "text-sm";
    wrongHeading.textContent = "4. What Is Wrong With the Plant?";
    wrongSec.appendChild(wrongHeading);
    if (scan.issue_domain) {
      const domLine = document.createElement("p");
      domLine.className = "text-sm";
      domLine.innerHTML = `<strong>Likely Factor:</strong> `;
      domLine.append(document.createTextNode(scan.issue_domain));
      wrongSec.appendChild(domLine);
    }
    if (scan.symptoms?.length) {
      const sub = document.createElement("span");
      sub.className = "caption";
      sub.textContent = "Visible Symptoms & Signals";
      wrongSec.append(sub, renderList(scan.symptoms));
    }
    if (scan.possible_causes?.length) {
      const sub = document.createElement("span");
      sub.className = "caption";
      sub.textContent = "Possible Causes";
      wrongSec.append(sub, renderList(scan.possible_causes));
    }
    reportContent.appendChild(wrongSec);

    // 5. Recommended Solution
    const solSec = document.createElement("div");
    solSec.className = "report-section stack stack--sm";
    const solHeading = document.createElement("strong");
    solHeading.className = "text-sm";
    solHeading.textContent = "5. Recommended Solution";
    solSec.appendChild(solHeading);
    if (scan.recommended_solutions?.length) {
      const sub = document.createElement("span");
      sub.className = "caption";
      sub.textContent = "Step-by-Step Care Instructions";
      solSec.append(sub, renderList(scan.recommended_solutions));
    }
    if (scan.what_to_avoid?.length) {
      const sub = document.createElement("span");
      sub.className = "caption";
      sub.textContent = "What to Avoid";
      solSec.append(sub, renderList(scan.what_to_avoid));
    }
    if (scan.recheck_window) {
      const recLine = document.createElement("p");
      recLine.className = "text-sm";
      recLine.innerHTML = `<strong>When to Check Again:</strong> `;
      recLine.append(document.createTextNode(scan.recheck_window));
      solSec.appendChild(recLine);
    }
    if (scan.preventive_measures?.length) {
      const sub = document.createElement("span");
      sub.className = "caption";
      sub.textContent = "Prevention";
      solSec.append(sub, renderList(scan.preventive_measures));
    }
    reportContent.appendChild(solSec);

    // 6. Plant Care Recommendations
    if (scan.care_recommendations) {
      const careSec = document.createElement("div");
      careSec.className = "report-section stack stack--sm";
      const careH = document.createElement("strong");
      careH.className = "text-sm";
      careH.textContent = "6. Plant Care Recommendations";
      const careGrid = document.createElement("div");
      careGrid.className = "care-guidance-grid";
      const cards = [
        ["Watering Guidance", scan.care_recommendations.watering],
        ["Sunlight Requirements", scan.care_recommendations.sunlight],
        ["Soil Recommendations", scan.care_recommendations.soil],
        ["Fertilizer Guidance", scan.care_recommendations.fertilizer],
        ["Additional Care Notes", scan.care_recommendations.other],
      ];
      cards.forEach(([label, txt]) => {
        if (!txt) return;
        const item = document.createElement("div");
        item.className = "care-guidance-item";
        const h4 = document.createElement("h4");
        h4.textContent = label;
        const p = document.createElement("p");
        p.textContent = txt;
        item.append(h4, p);
        careGrid.appendChild(item);
      });
      careSec.append(careH, careGrid);
      reportContent.appendChild(careSec);
    }

    if (scan.when_to_seek_expert) {
      const exSec = document.createElement("div");
      exSec.className = "report-section stack stack--sm";
      const h = document.createElement("strong");
      h.className = "text-sm";
      h.textContent = "When to Seek Expert Inspection";
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = scan.when_to_seek_expert;
      exSec.append(h, p);
      reportContent.appendChild(exSec);
    }

    // Review & Confirm Suggested Reminders (Section 3 connection)
    if (scan.suggested_reminders?.length) {
      const remSec = document.createElement("div");
      remSec.className = "report-section stack stack--sm";
      const remTitle = document.createElement("strong");
      remTitle.className = "text-sm";
      remTitle.textContent = "Suggested Care Reminders (Review & Confirm Before Adding)";
      const remSub = document.createElement("p");
      remSub.className = "caption";
      remSub.textContent =
        "Review each recommended check or gentle care activity below. Nothing is added automatically until you confirm.";
      remSec.append(remTitle, remSub);

      const targetSelect = document.createElement("select");
      targetSelect.className = "form-select";
      targetSelect.setAttribute("aria-label", "Choose plant for suggested reminders");
      if (!loadedPlants.length) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "Add a plant in My Garden first to attach reminders";
        targetSelect.appendChild(opt);
      } else {
        const placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = "Select a plant from My Garden...";
        targetSelect.appendChild(placeholder);
        loadedPlants.forEach((p) => {
          const opt = document.createElement("option");
          opt.value = String(p.id);
          opt.textContent = p.name;
          targetSelect.appendChild(opt);
        });
        if (scan.plant_id) {
          targetSelect.value = String(scan.plant_id);
        } else if (plantSelect?.value) {
          targetSelect.value = plantSelect.value;
        } else if (loadedPlants.length === 1) {
          targetSelect.value = String(loadedPlants[0].id);
        }
      }
      remSec.appendChild(targetSelect);

      const checkboxes = [];
      scan.suggested_reminders.forEach((rem, idx) => {
        const row = document.createElement("label");
        row.className = "suggested-reminder-card";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = idx === 0;
        const info = document.createElement("div");
        info.className = "stack stack--sm";
        const strong = document.createElement("strong");
        strong.className = "text-sm";
        strong.textContent = `${rem.title} (in ${rem.due_in_days} day${rem.due_in_days === 1 ? "" : "s"})`;
        const desc = document.createElement("span");
        desc.className = "caption";
        desc.textContent = `${rem.reason}${rem.notes ? ` · ${rem.notes}` : ""}`;
        info.append(strong, desc);
        row.append(cb, info);
        remSec.appendChild(row);
        checkboxes.push({ cb, rem });
      });

      const addRemBtn = document.createElement("button");
      addRemBtn.type = "button";
      addRemBtn.className = "btn btn--primary btn--sm";
      addRemBtn.textContent = "Confirm & Add Selected Reminders";
      addRemBtn.disabled = !loadedPlants.length;
      addRemBtn.addEventListener("click", async () => {
        const pid = Number(targetSelect.value);
        if (!pid) {
          showToast("Choose a plant from My Garden first.", { variant: "terracotta" });
          return;
        }
        const selected = checkboxes.filter((c) => c.cb.checked).map((c) => c.rem);
        if (!selected.length) {
          showToast("Select at least one reminder to add.", { variant: "terracotta" });
          return;
        }
        setButtonLoading(addRemBtn, true, "Scheduling...");
        try {
          for (const rem of selected) {
            const due = new Date();
            due.setDate(due.getDate() + Math.max(0, Number(rem.due_in_days || 1)));
            due.setHours(9, 0, 0, 0);
            await addPlantCareTask(pid, {
              task_type: rem.task_type || "inspection",
              title: rem.title,
              due_at: due.toISOString(),
              recurrence_unit: rem.recurrence_unit || "none",
              recurrence_interval: Number(rem.recurrence_interval || 1),
              recurrence_days:
                rem.recurrence_unit === "custom_days" ? Number(rem.recurrence_interval || 3) : null,
              notes: rem.notes || rem.reason,
            });
          }
          showToast(`Added ${selected.length} reminder${selected.length > 1 ? "s" : ""} to Care Calendar.`);
        } catch (err) {
          showToast(err?.message || "Could not schedule reminders.", { variant: "terracotta" });
        } finally {
          setButtonLoading(addRemBtn, false);
        }
      });
      remSec.appendChild(addRemBtn);
      reportContent.appendChild(remSec);
    }

    // Personal Observation Notes (Save Diagnosis Notes)
    const obsSec = document.createElement("div");
    obsSec.className = "report-section stack stack--sm";
    const obsLabel = document.createElement("label");
    obsLabel.className = "text-sm";
    obsLabel.style.fontWeight = "600";
    obsLabel.textContent = "Personal Observation Notes";
    obsLabel.setAttribute("for", "pd-obs-notes");
    const obsInput = document.createElement("textarea");
    obsInput.id = "pd-obs-notes";
    obsInput.className = "form-textarea";
    obsInput.rows = 2;
    obsInput.placeholder = "Record leaf texture, soil moisture feel, or recent care changes...";
    obsInput.value = scan.observation_notes || "";
    const obsBtn = document.createElement("button");
    obsBtn.type = "button";
    obsBtn.className = "btn btn--secondary btn--sm";
    obsBtn.textContent = "Save Diagnosis Notes";
    obsBtn.addEventListener("click", async () => {
      setButtonLoading(obsBtn, true, "Saving...");
      try {
        const updated = await updateDiagnosisObservation(scan.id, obsInput.value.trim());
        scan.observation_notes = updated.observation_notes;
        showToast("Observation notes saved to Diagnosis History.");
      } catch (err) {
        showToast(err?.message || "Failed to save notes.", { variant: "terracotta" });
      } finally {
        setButtonLoading(obsBtn, false);
      }
    });
    obsSec.append(obsLabel, obsInput, obsBtn);
    reportContent.appendChild(obsSec);

    const actions = document.createElement("div");
    actions.className = "cluster";
    const histLink = document.createElement("a");
    histLink.className = "btn btn--secondary btn--sm";
    histLink.href = `./diagnosis-history.html?scan_id=${scan.id}`;
    histLink.textContent = "Log Follow-Up & Compare Symptoms";
    const rescueLink = document.createElement("a");
    rescueLink.className = "btn btn--terracotta btn--sm";
    const rQs = new URLSearchParams({ scan_id: String(scan.id) });
    if (scan.plant_id) rQs.set("plant_id", String(scan.plant_id));
    rescueLink.href = `./rescue.html?${rQs.toString()}`;
    rescueLink.textContent = "Launch Plant Rescue Mode";
    const calLink = document.createElement("a");
    calLink.className = "btn btn--ghost btn--sm";
    calLink.href = "./care-calendar.html";
    calLink.textContent = "Open Reminder Dashboard";
    actions.append(histLink, rescueLink, calLink);
    reportContent.appendChild(actions);
  };

  const loadHistory = async () => {
    if (!historyGrid || !isAuthenticated) return;
    try {
      const scans = await listDiagnosisScans();
      historyGrid.replaceChildren();
      if (scans.length === 0) {
        const p = document.createElement("p");
        p.className = "text-sm";
        p.textContent = "Your saved AI Plant Doctor diagnosis scans will appear here.";
        historyGrid.appendChild(p);
        return;
      }

      scans.forEach((scan) => {
        const card = document.createElement("article");
        card.className = "scan-history-card";

        const img = document.createElement("img");
        img.src = resolveScanImageUrl(scan.image_url);
        img.alt = scan.most_likely_problem;
        img.loading = "lazy";

        const body = document.createElement("div");
        body.className = "card__body";
        const badgeInfo = OUTCOME_BADGE_MAP[scan.outcome_status] || {
          label: scan.outcome_status,
          cls: "badge--neutral",
        };
        const badge = document.createElement("span");
        badge.className = `badge ${badgeInfo.cls}`;
        badge.textContent = badgeInfo.label;

        const title = document.createElement("h3");
        title.className = "card-title";
        title.textContent = scan.most_likely_problem;

        const meta = document.createElement("span");
        meta.className = "caption";
        meta.textContent = `${formatShortDate(scan.created_at)}${
          scan.plant_name ? ` · ${scan.plant_name}` : ""
        }`;

        const actions = document.createElement("div");
        actions.className = "cluster";

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "btn btn--secondary btn--sm";
        viewBtn.textContent = "View Report";
        viewBtn.addEventListener("click", () => {
          renderDiagnosisReport(scan);
          reportContent?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        });

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn--ghost btn--sm";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          const ok = await confirmAction({
            title: "Delete Diagnosis Scan?",
            message: `Remove "${scan.most_likely_problem}" and its photograph permanently?`,
            confirmLabel: "Delete Scan",
          });
          if (!ok) return;
          await deleteDiagnosisScan(scan.id);
          showToast("Diagnosis scan deleted.");
          await loadHistory();
        });

        actions.append(viewBtn, delBtn);
        body.append(badge, title, meta, actions);
        card.append(img, body);
        historyGrid.appendChild(card);
      });
    } catch {
      // Handled gracefully
    }
  };

  const initializeSessionAndModel = async () => {
    try {
      const statusData = await fetchPlantDoctorStatus();
      if (modelStatusBadge && modelStatusText) {
        if (statusData.model_loaded) {
          modelStatusBadge.className = "badge badge--sage";
          modelStatusBadge.textContent = "AI Screening Active";
          modelStatusText.textContent = `Ready to inspect uploaded leaf photographs across ${statusData.num_classes} plant condition profiles.`;
        } else {
          modelStatusBadge.className = "badge badge--neutral";
          modelStatusBadge.textContent = "Photo Quality Mode";
          modelStatusText.textContent =
            "Photo clarity and lighting checks are active. Automated disease screening is not enabled on this installation yet.";
        }
      }
    } catch {
      if (modelStatusBadge) modelStatusBadge.textContent = "Service Unavailable";
    }

    try {
      await fetchCurrentUser();
      isAuthenticated = true;
      if (authCallout) authCallout.hidden = true;
      const plants = await listPlants({ sort: "name_asc" });
      loadedPlants = plants;
      if (plantSelect) {
        plants.forEach((p) => {
          const opt = document.createElement("option");
          opt.value = String(p.id);
          opt.textContent = p.name;
          plantSelect.appendChild(opt);
        });
        const paramPlant = new URLSearchParams(window.location.search).get("plant_id");
        if (paramPlant) plantSelect.value = paramPlant;
      }
      await loadHistory();
    } catch {
      isAuthenticated = false;
      if (authCallout) authCallout.hidden = false;
    }
    syncButtons();
  };

  // Wire upload / camera / drag-drop
  uploadBtn?.addEventListener("click", () => fileInput?.click());
  cameraBtn?.addEventListener("click", startCamera);
  captureBtn?.addEventListener("click", captureFromCamera);
  cancelCamBtn?.addEventListener("click", clearSelection);
  removeBtn?.addEventListener("click", clearSelection);

  retakeBtn?.addEventListener("click", () => {
    if (lastInputMode === "camera") {
      startCamera();
    } else {
      fileInput?.click();
    }
  });

  fileInput?.addEventListener("change", () => {
    const f = fileInput.files?.[0];
    if (f) setSelectedFile(f, "upload");
  });

  nativeCamInput?.addEventListener("change", () => {
    const f = nativeCamInput.files?.[0];
    if (f) setSelectedFile(f, "camera");
  });

  if (dropArea) {
    ["dragenter", "dragover"].forEach((evt) => {
      dropArea.addEventListener(evt, (event) => {
        event.preventDefault();
        dropArea.classList.add("is-dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dropArea.addEventListener(evt, (event) => {
        event.preventDefault();
        dropArea.classList.remove("is-dragover");
      });
    });
    dropArea.addEventListener("drop", (event) => {
      const f = event.dataTransfer?.files?.[0];
      if (f) setSelectedFile(f, "upload");
    });
  }

  analyzeBtn?.addEventListener("click", async () => {
    if (!selectedFile) return;
    if (!isAuthenticated) {
      showToast("Sign in first to analyze and save diagnoses.", { variant: "terracotta" });
      return;
    }

    const fd = new FormData();
    fd.append("image", selectedFile);
    if (plantSelect?.value) {
      fd.append("plant_id", plantSelect.value);
    }

    setButtonLoading(analyzeBtn, true, "Analyzing leaf...");
    if (scanOverlay) scanOverlay.hidden = false;

    try {
      const scan = await diagnosePlantPhoto(fd);
      renderDiagnosisReport(scan);
      await loadHistory();
      showToast(
        scan.outcome_status === "diagnosed"
          ? `Diagnosis complete: ${scan.most_likely_problem}`
          : "Analysis complete — review image quality & status report."
      );
    } catch (error) {
      showToast(error.message, { variant: "terracotta" });
    } finally {
      if (scanOverlay) scanOverlay.hidden = true;
      setButtonLoading(analyzeBtn, false);
    }
  });

  window.addEventListener("beforeunload", stopCameraStream);
  initializeSessionAndModel();
}
