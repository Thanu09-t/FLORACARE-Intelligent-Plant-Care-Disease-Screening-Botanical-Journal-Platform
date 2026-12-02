/**
 * FLORACARE AI Plant Doctor Workspace Controller
 * Supports file upload, drag-and-drop, WebRTC device camera capture, retake/remove,
 * loading scan overlay, quality feedback, calibrated PyTorch report rendering, and DB history.
 */

import {
  deleteDiagnosisScan,
  diagnosePlantPhoto,
  fetchCurrentUser,
  fetchPlantDoctorStatus,
  listDiagnosisScans,
  listPlants,
} from "./api.js";
import { APP_CONFIG } from "./config.js";
import { formatShortDate } from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

const OUTCOME_BADGE_MAP = {
  diagnosed: { label: "Screening Complete", cls: "badge--forest" },
  uncertain: { label: "Uncertain · Not Forced", cls: "badge--terracotta" },
  unsuitable_image: { label: "Photo Unsuitable", cls: "badge--danger" },
  model_not_trained: { label: "Quality Check Only", cls: "badge--neutral" },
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

    const header = document.createElement("div");
    header.className = "card__header";
    const hWrap = document.createElement("div");
    hWrap.className = "stack stack--sm";
    const statusBadge = document.createElement("span");
    statusBadge.className = `badge ${badgeInfo.cls}`;
    statusBadge.textContent = badgeInfo.label;

    const title = document.createElement("h2");
    title.className = "subsection-title";
    title.textContent = scan.most_likely_problem;
    hWrap.append(statusBadge, title);

    if (scan.identified_plant) {
      const plantLine = document.createElement("span");
      plantLine.className = "text-sm";
      plantLine.style.fontWeight = "500";
      plantLine.textContent = `Identified plant: ${scan.identified_plant}`;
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

    // Calibrated confidence bar
    if (scan.calibrated_confidence !== null && scan.calibrated_confidence !== undefined) {
      const pct = Math.round(scan.calibrated_confidence * 1000) / 10;
      const confBox = document.createElement("div");
      confBox.className = "stack stack--sm";
      confBox.innerHTML = `
        <div class="card__header">
          <span class="caption">Calibrated Confidence Estimate</span>
          <strong class="text-sm mono">${pct}%</strong>
        </div>
        <div class="progress-track">
          <div class="progress-fill" style="width: ${Math.min(100, pct)}%;"></div>
        </div>
      `;
      reportContent.appendChild(confBox);
    }

    // Plain-Language Explanation Layer
    const expCallout = document.createElement("div");
    expCallout.className = `callout ${
      scan.outcome_status === "uncertain" || scan.outcome_status === "unsuitable_image"
        ? "callout--terracotta"
        : ""
    }`.trim();
    const expText = document.createElement("div");
    expText.className = "stack stack--sm";
    const expLabel = document.createElement("strong");
    expLabel.textContent = "Plain-Language Explanation";
    const expBody = document.createElement("span");
    expBody.textContent = scan.plain_summary;
    expText.append(expLabel, expBody);
    expCallout.appendChild(expText);
    reportContent.appendChild(expCallout);

    // Image Quality Feedback
    const qualSec = document.createElement("div");
    qualSec.className = "report-section stack stack--sm";
    qualSec.innerHTML = `<strong class="text-sm">Image Quality Assessment (${
      scan.quality.is_suitable ? "Suitable" : "Needs Retake"
    })</strong>`;
    const qualGrid = document.createElement("div");
    qualGrid.className = "quality-pill-grid";
    qualGrid.innerHTML = `
      <div class="quality-metric"><span class="caption">Photo Size</span><div class="text-sm">${scan.quality.width}×${scan.quality.height}</div></div>
      <div class="quality-metric"><span class="caption">Sharpness</span><div class="text-sm">${scan.quality.issues?.includes("blurry") ? "Blurry" : "Clear Focus"}</div></div>
      <div class="quality-metric"><span class="caption">Lighting</span><div class="text-sm">${scan.quality.issues?.includes("too_dark") ? "Too Dark" : scan.quality.issues?.includes("overexposed") ? "Too Bright" : "Balanced"}</div></div>
      <div class="quality-metric"><span class="caption">Leaf Visibility</span><div class="text-sm">${Math.round(scan.quality.foliage_ratio * 100)}%</div></div>
    `;
    qualSec.append(qualGrid, renderList(scan.quality.feedback || []));
    reportContent.appendChild(qualSec);

    // Alternative diagnoses
    if (scan.alternatives?.length) {
      const altSec = document.createElement("div");
      altSec.className = "report-section stack stack--sm";
      const altTitle = document.createElement("strong");
      altTitle.className = "text-sm";
      altTitle.textContent = "Alternative Possible Diagnoses";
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

    const detailBlocks = [
      ["Observed Symptoms", scan.symptoms],
      ["Possible Causes", scan.possible_causes],
      ["Recommended Solutions", scan.recommended_solutions],
      ["Preventive Measures", scan.preventive_measures],
    ];
    detailBlocks.forEach(([heading, items]) => {
      if (!items || items.length === 0) return;
      const sec = document.createElement("div");
      sec.className = "report-section stack stack--sm";
      const h = document.createElement("strong");
      h.className = "text-sm";
      h.textContent = heading;
      sec.append(h, renderList(items));
      reportContent.appendChild(sec);
    });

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
    actions.append(histLink, rescueLink);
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
      if (plantSelect) {
        plants.forEach((p) => {
          const opt = document.createElement("option");
          opt.value = String(p.id);
          opt.textContent = p.name;
          plantSelect.appendChild(opt);
        });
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
