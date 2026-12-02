/**
 * FLORACARE Module 1 Controller: Guided Plant Rescue Mode
 */

import {
  convertRescuePlanToReminders,
  createRescuePlan,
  listPlants,
  listRescuePlans,
  listRescuePlaybooks,
  updateRescuePlan,
} from "./api.js";
import { formatShortDate, TASK_TYPE_LABELS } from "./plant-formatters.js";
import { setButtonLoading, showToast } from "./ui.js";

export function initRescueModePage() {
  const root = document.querySelector("#rescue-mode-root");
  if (!root) return;

  const playbookGrid = document.querySelector("#rescue-playbook-grid");
  const playbookDetail = document.querySelector("#rescue-playbook-detail");
  const plansListEl = document.querySelector("#rescue-plans-list");
  const plansCountEl = document.querySelector("#rescue-plans-count");

  const params = new URLSearchParams(window.location.search);
  const queryProblem = params.get("problem");
  const queryPlantId = params.get("plant_id");
  const queryScanId = params.get("scan_id");

  let playbooks = [];
  let plants = [];
  let plans = [];
  let selectedKey = queryProblem || null;

  const makeList = (items) => {
    const ul = document.createElement("ul");
    ul.className = "report-list";
    items.forEach((txt) => {
      const li = document.createElement("li");
      li.textContent = txt;
      ul.appendChild(li);
    });
    return ul;
  };

  const renderPlaybookDetail = (pb) => {
    if (!playbookDetail) return;
    playbookDetail.replaceChildren();
    if (!pb) return;

    const head = document.createElement("div");
    head.className = "stack stack--sm";
    const eye = document.createElement("span");
    eye.className = "eyebrow";
    eye.textContent = "Guided Botanical Rescue Protocol";
    const h = document.createElement("h2");
    h.className = "subsection-title";
    h.textContent = pb.title;
    const sum = document.createElement("p");
    sum.className = "body-text";
    sum.textContent = pb.summary;
    head.append(eye, h, sum);

    const disc = document.createElement("div");
    disc.className = "disclaimer-box";
    disc.textContent = pb.uncertainty_disclaimer;

    const twoCol = document.createElement("div");
    twoCol.className = "grid grid--2";

    const addSection = (title, items) => {
      const box = document.createElement("div");
      box.className = "report-section stack stack--sm";
      const lbl = document.createElement("strong");
      lbl.className = "text-sm";
      lbl.textContent = title;
      box.append(lbl, makeList(items));
      return box;
    };

    twoCol.append(
      addSection("Possible Causes (Verify Before Treating)", pb.possible_causes),
      addSection("Immediate Actions (Today)", pb.immediate_steps),
      addSection("Short-Term Recovery Plan (Next 2–3 Weeks)", pb.short_term_plan),
      addSection("Long-Term Prevention", pb.long_term_prevention)
    );

    const schedBox = document.createElement("div");
    schedBox.className = "report-section stack stack--sm";
    const schedLbl = document.createElement("strong");
    schedLbl.className = "text-sm";
    schedLbl.textContent = "Follow-Up Inspection Schedule (Convertible to Reminders)";
    schedBox.append(
      schedLbl,
      makeList(
        pb.follow_up_schedule.map(
          (f) => `${f.title} (${TASK_TYPE_LABELS[f.task_type] || f.task_type}, starts in ${f.days_ahead}d) — ${f.rationale}`
        )
      )
    );

    // Start Rescue Plan Form
    const startForm = document.createElement("form");
    startForm.className = "form-stack";
    startForm.style.paddingTop = "var(--space-4)";
    startForm.style.borderTop = "1px solid var(--color-border-subtle)";

    const formHead = document.createElement("strong");
    formHead.className = "text-sm";
    formHead.textContent = "Start This Rescue Plan for One of Your Plants";

    const row = document.createElement("div");
    row.className = "grid grid--2";
    const plantSel = document.createElement("select");
    plantSel.className = "form-select";
    plantSel.required = true;
    if (plants.length === 0) {
      const o = document.createElement("option");
      o.value = "";
      o.textContent = "Add a plant in My Garden first";
      plantSel.appendChild(o);
    } else {
      plants.forEach((p) => {
        const o = document.createElement("option");
        o.value = String(p.id);
        o.textContent = `${p.name} (${p.species || p.category})`;
        plantSel.appendChild(o);
      });
      if (queryPlantId && plants.some((p) => String(p.id) === queryPlantId)) {
        plantSel.value = queryPlantId;
      }
    }

    const obsIn = document.createElement("input");
    obsIn.type = "text";
    obsIn.className = "form-input";
    obsIn.placeholder = "Initial symptom notes (optional)...";
    row.append(plantSel, obsIn);

    const startBtn = document.createElement("button");
    startBtn.type = "submit";
    startBtn.className = "btn btn--primary";
    startBtn.disabled = plants.length === 0;
    startBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Start Rescue Plan</span>';

    startForm.append(formHead, row, startBtn);
    startForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!plantSel.value) return;
      setButtonLoading(startBtn, true, "Starting...");
      try {
        await createRescuePlan({
          plant_id: Number(plantSel.value),
          problem_key: pb.problem_key,
          linked_scan_id: queryScanId ? Number(queryScanId) : null,
          observations: obsIn.value.trim() || null,
        });
        obsIn.value = "";
        showToast("Rescue plan created! Check steps below or convert follow-ups to reminders.");
        await refreshPlans();
      } catch (err) {
        showToast(err.message, { variant: "terracotta" });
      } finally {
        setButtonLoading(startBtn, false);
      }
    });

    playbookDetail.append(head, disc, twoCol, schedBox, startForm);
  };

  const renderPlaybookGrid = () => {
    if (!playbookGrid) return;
    playbookGrid.replaceChildren();
    if (!selectedKey && playbooks.length > 0) {
      selectedKey = playbooks[0].problem_key;
    }

    playbooks.forEach((pb) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `playbook-card ${pb.problem_key === selectedKey ? "is-selected" : ""}`;
      const title = document.createElement("strong");
      title.className = "text-sm";
      title.style.color = "var(--color-evergreen)";
      title.textContent = pb.title;
      const desc = document.createElement("span");
      desc.className = "caption";
      desc.textContent = pb.summary;
      btn.append(title, desc);
      btn.addEventListener("click", () => {
        selectedKey = pb.problem_key;
        renderPlaybookGrid();
      });
      playbookGrid.appendChild(btn);
    });

    const active = playbooks.find((p) => p.problem_key === selectedKey) || playbooks[0];
    renderPlaybookDetail(active);
  };

  const renderPlans = () => {
    if (!plansListEl) return;
    plansListEl.replaceChildren();
    if (plansCountEl) {
      plansCountEl.textContent = `${plans.length} ${plans.length === 1 ? "plan" : "plans"}`;
    }
    if (plans.length === 0) {
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = "No rescue plans started yet. Pick a playbook above and assign it to a plant.";
      plansListEl.appendChild(p);
      return;
    }

    plans.forEach((plan) => {
      const card = document.createElement("article");
      card.className = "card";
      const body = document.createElement("div");
      body.className = "card__body stack";

      const head = document.createElement("div");
      head.className = "card__header";
      const hLeft = document.createElement("div");
      hLeft.className = "stack stack--sm";
      const badge = document.createElement("span");
      badge.className = `badge ${plan.status === "resolved" ? "badge--sage" : "badge--terracotta"}`;
      badge.textContent = plan.status === "resolved" ? "Resolved" : "Active Rescue";
      const title = document.createElement("h3");
      title.className = "card-title";
      title.textContent = `${plan.plant_name}: ${plan.playbook.title}`;
      const meta = document.createElement("span");
      meta.className = "caption";
      meta.textContent = `Started ${formatShortDate(plan.created_at)} · Reminders scheduled: ${plan.reminders_created_count}`;
      hLeft.append(badge, title, meta);

      const hBtns = document.createElement("div");
      hBtns.className = "cluster";

      const convertBtn = document.createElement("button");
      convertBtn.type = "button";
      convertBtn.className = "btn btn--sage btn--sm";
      convertBtn.innerHTML = '<span class="btn__spinner" aria-hidden="true"></span><span class="btn__label">Add Follow-Ups to Calendar</span>';
      convertBtn.addEventListener("click", async () => {
        setButtonLoading(convertBtn, true, "Scheduling...");
        try {
          const res = await convertRescuePlanToReminders(plan.id);
          showToast(`Scheduled ${res.created_tasks.length} rescue care reminder(s) for ${plan.plant_name}.`);
          await refreshPlans();
        } catch (err) {
          showToast(err.message, { variant: "terracotta" });
        } finally {
          setButtonLoading(convertBtn, false);
        }
      });

      const statusBtn = document.createElement("button");
      statusBtn.type = "button";
      statusBtn.className = "btn btn--secondary btn--sm";
      statusBtn.textContent = plan.status === "resolved" ? "Reopen" : "Mark Resolved";
      statusBtn.addEventListener("click", async () => {
        const nextStatus = plan.status === "resolved" ? "active" : "resolved";
        await updateRescuePlan(plan.id, { status: nextStatus });
        showToast(nextStatus === "resolved" ? "Plant rescue marked resolved." : "Rescue plan reopened.");
        await refreshPlans();
      });

      hBtns.append(convertBtn, statusBtn);
      head.append(hLeft, hBtns);
      body.appendChild(head);

      const allSteps = [...plan.playbook.immediate_steps, ...plan.playbook.short_term_plan];
      const stepList = document.createElement("div");
      stepList.className = "stack stack--sm";
      const completedSet = new Set(plan.completed_steps || []);

      allSteps.forEach((stepTxt, idx) => {
        const lbl = document.createElement("label");
        lbl.className = "rescue-step-item";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = completedSet.has(idx);
        cb.addEventListener("change", async () => {
          const next = new Set(plan.completed_steps || []);
          if (cb.checked) next.add(idx);
          else next.delete(idx);
          const updated = await updateRescuePlan(plan.id, {
            completed_steps: Array.from(next).sort((a, b) => a - b),
          });
          plan.completed_steps = updated.completed_steps;
          showToast("Rescue checklist progress saved.");
        });
        const span = document.createElement("span");
        span.className = "text-sm";
        span.textContent = stepTxt;
        lbl.append(cb, span);
        stepList.appendChild(lbl);
      });
      body.appendChild(stepList);

      const obsRow = document.createElement("div");
      obsRow.className = "cluster";
      const obsIn = document.createElement("input");
      obsIn.type = "text";
      obsIn.className = "form-input";
      obsIn.style.flex = "1";
      obsIn.placeholder = "Recovery notes...";
      obsIn.value = plan.observations || "";
      const obsSave = document.createElement("button");
      obsSave.type = "button";
      obsSave.className = "btn btn--ghost btn--sm";
      obsSave.textContent = "Save Note";
      obsSave.addEventListener("click", async () => {
        await updateRescuePlan(plan.id, { observations: obsIn.value.trim() });
        showToast("Rescue notes saved.");
      });
      obsRow.append(obsIn, obsSave);
      body.appendChild(obsRow);

      card.appendChild(body);
      plansListEl.appendChild(card);
    });
  };

  const refreshPlans = async () => {
    try {
      plans = await listRescuePlans();
      renderPlans();
    } catch (err) {
      if (err.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
      }
    }
  };

  Promise.all([listRescuePlaybooks(), listPlants(), listRescuePlans()])
    .then(([pbs, userPlants, userPlans]) => {
      playbooks = pbs;
      plants = userPlants;
      plans = userPlans;
      renderPlaybookGrid();
      renderPlans();
    })
    .catch((err) => {
      if (err.status === 401) {
        window.location.href = `./login.html?next=${encodeURIComponent(window.location.pathname)}`;
        return;
      }
      showToast(err.message, { variant: "terracotta" });
    });
}
