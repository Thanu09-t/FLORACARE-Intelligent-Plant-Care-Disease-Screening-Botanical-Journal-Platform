/**
 * FLORACARE Module 4 Controller: Authenticated Gardening Community & Knowledge Centre
 */

import {
  addCommunityComment,
  createCommunityPost,
  deleteCommunityComment,
  deleteCommunityPost,
  fetchKnowledgeGuides,
  listCommunityPosts,
  toggleCommunityVote,
  updateCommunityPost,
} from "./api.js";
import { APP_CONFIG } from "./config.js";
import { formatShortDate } from "./plant-formatters.js";
import { confirmAction, setButtonLoading, showToast } from "./ui.js";

const TOPIC_LABELS = {
  question: "Question",
  care_tip: "Care Tip",
  recovery_story: "Recovery Story",
  plant_swap: "Propagation & Swap",
  pest_help: "Pest Help",
};

function resolveImg(url) {
  if (!url) return "";
  if (url.startsWith("http")) return url;
  return `${APP_CONFIG.apiBaseUrl}${url}`;
}

export function initCommunityPage() {
  const root = document.querySelector("#community-root");
  if (!root) return;

  const tabBtns = document.querySelectorAll("[data-community-tab]");
  const feedPanel = document.querySelector("#tab-panel-feed");
  const guidesPanel = document.querySelector("#tab-panel-guides");

  const authGate = document.querySelector("#community-auth-gate");
  const workspace = document.querySelector("#community-workspace");
  const searchIn = document.querySelector("#community-search");
  const topicSel = document.querySelector("#community-topic-filter");
  const postsFeed = document.querySelector("#community-posts-feed");

  const postForm = document.querySelector("#community-post-form");
  const cpTopic = document.querySelector("#cp-topic");
  const cpSpecies = document.querySelector("#cp-species");
  const cpTitle = document.querySelector("#cp-title");
  const cpBody = document.querySelector("#cp-body");
  const cpImage = document.querySelector("#cp-image");
  const cpSubmitBtn = document.querySelector("#cp-submit-btn");

  const guideSearch = document.querySelector("#guide-search");
  const guidesGrid = document.querySelector("#knowledge-guides-grid");

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-community-tab");
      tabBtns.forEach((b) => {
        const active = b === btn;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", String(active));
      });
      if (feedPanel) feedPanel.hidden = target !== "feed";
      if (guidesPanel) guidesPanel.hidden = target !== "guides";
    });
  });

  const renderGuides = (guides) => {
    if (!guidesGrid) return;
    guidesGrid.replaceChildren();
    if (!guides || guides.length === 0) {
      const p = document.createElement("p");
      p.className = "text-sm";
      p.textContent = "No guides match your filter.";
      guidesGrid.appendChild(p);
      return;
    }

    guides.forEach((g) => {
      const card = document.createElement("article");
      card.className = "card";
      const body = document.createElement("div");
      body.className = "card__body stack";

      const badge = document.createElement("span");
      badge.className = "badge badge--sage";
      badge.textContent = g.category;

      const title = document.createElement("h2");
      title.className = "card-title";
      title.textContent = g.title;

      const summary = document.createElement("p");
      summary.className = "text-sm";
      summary.textContent = g.summary;

      const ul = document.createElement("ul");
      ul.className = "report-list";
      (g.key_points || []).forEach((pt) => {
        const li = document.createElement("li");
        li.textContent = pt;
        ul.appendChild(li);
      });

      const src = document.createElement("span");
      src.className = "caption";
      src.textContent = `Reference: ${g.source_note}`;

      body.append(badge, title, summary, ul, src);
      card.appendChild(body);
      guidesGrid.appendChild(card);
    });
  };

  const loadGuides = async () => {
    try {
      const guides = await fetchKnowledgeGuides(guideSearch?.value || "");
      renderGuides(guides);
    } catch {
      // ignore if offline
    }
  };

  const renderPosts = (posts) => {
    if (!postsFeed) return;
    postsFeed.replaceChildren();

    if (posts.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.innerHTML = "<h2 class='card-title'>Start the conversation</h2><p class='text-sm'>No posts match this filter yet. Publish the first question or plant care story on the right.</p>";
      postsFeed.appendChild(empty);
      return;
    }

    posts.forEach((post) => {
      const card = document.createElement("article");
      card.className = "community-post-card";

      const head = document.createElement("div");
      head.className = "card__header";
      const metaLeft = document.createElement("div");
      metaLeft.className = "cluster";

      const badge = document.createElement("span");
      badge.className = "badge badge--forest";
      badge.textContent = TOPIC_LABELS[post.topic] || post.topic;

      if (post.plant_species) {
        const spBadge = document.createElement("span");
        spBadge.className = "badge badge--sage";
        spBadge.textContent = post.plant_species;
        metaLeft.appendChild(spBadge);
      }

      const authorMeta = document.createElement("span");
      authorMeta.className = "caption";
      authorMeta.textContent = `By ${post.author_name} · ${formatShortDate(post.created_at)}`;
      metaLeft.prepend(badge);
      metaLeft.appendChild(authorMeta);

      head.appendChild(metaLeft);

      if (post.is_owner) {
        const ownerBtns = document.createElement("div");
        ownerBtns.className = "cluster";
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "btn btn--secondary btn--sm";
        editBtn.textContent = "Edit";

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn--ghost btn--sm";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          const ok = await confirmAction({
            title: "Delete Post?",
            message: `Remove "${post.title}" from the Community?`,
            confirmLabel: "Delete Post",
          });
          if (!ok) return;
          await deleteCommunityPost(post.id);
          showToast("Post deleted.");
          await loadPosts();
        });

        ownerBtns.append(editBtn, delBtn);
        head.appendChild(ownerBtns);

        editBtn.addEventListener("click", () => {
          const existing = card.querySelector(".inline-edit-form");
          if (existing) {
            existing.remove();
            return;
          }
          const form = document.createElement("form");
          form.className = "form-stack inline-edit-form";
          const tIn = document.createElement("input");
          tIn.type = "text";
          tIn.className = "form-input";
          tIn.value = post.title;
          tIn.required = true;
          const bIn = document.createElement("textarea");
          bIn.className = "form-textarea";
          bIn.value = post.body;
          bIn.required = true;
          const save = document.createElement("button");
          save.type = "submit";
          save.className = "btn btn--primary btn--sm";
          save.textContent = "Save Changes";
          form.append(tIn, bIn, save);
          form.addEventListener("submit", async (e) => {
            e.preventDefault();
            await updateCommunityPost(post.id, {
              title: tIn.value.trim(),
              body: bIn.value.trim(),
            });
            showToast("Post updated.");
            await loadPosts();
          });
          card.insertBefore(form, card.children[2] || null);
        });
      }

      const title = document.createElement("h2");
      title.className = "subsection-title";
      title.textContent = post.title;

      const bodyP = document.createElement("p");
      bodyP.className = "body-text";
      bodyP.style.whiteSpace = "pre-line";
      bodyP.textContent = post.body;

      card.append(head, title, bodyP);

      if (post.image_url) {
        const img = document.createElement("img");
        img.className = "community-post-card__img";
        img.src = resolveImg(post.image_url);
        img.alt = post.title;
        img.loading = "lazy";
        card.appendChild(img);
      }

      const reactRow = document.createElement("div");
      reactRow.className = "cluster";
      const voteBtn = document.createElement("button");
      voteBtn.type = "button";
      voteBtn.className = `vote-btn ${post.viewer_has_voted ? "is-voted" : ""}`;
      voteBtn.textContent = `Helpful (${post.helpful_count})`;
      voteBtn.addEventListener("click", async () => {
        const updated = await toggleCommunityVote(post.id);
        post.helpful_count = updated.helpful_count;
        post.viewer_has_voted = updated.viewer_has_voted;
        voteBtn.className = `vote-btn ${updated.viewer_has_voted ? "is-voted" : ""}`;
        voteBtn.textContent = `Helpful (${updated.helpful_count})`;
      });
      const countLbl = document.createElement("span");
      countLbl.className = "caption";
      countLbl.textContent = `${post.comments_count} repl${post.comments_count === 1 ? "y" : "ies"}`;
      reactRow.append(voteBtn, countLbl);
      card.appendChild(reactRow);

      // Comments Thread
      const thread = document.createElement("div");
      thread.className = "comment-thread";

      (post.comments || []).forEach((c) => {
        const item = document.createElement("div");
        item.className = "comment-item stack stack--sm";
        const cHead = document.createElement("div");
        cHead.className = "card__header";
        const who = document.createElement("strong");
        who.className = "caption";
        who.textContent = `${c.author_name} · ${formatShortDate(c.created_at)}`;
        cHead.appendChild(who);
        if (c.is_owner) {
          const delC = document.createElement("button");
          delC.type = "button";
          delC.className = "btn btn--ghost btn--sm";
          delC.textContent = "Delete";
          delC.addEventListener("click", async () => {
            const ok = await confirmAction({
              title: "Delete Reply?",
              message: "Remove your reply from this discussion?",
              confirmLabel: "Delete Reply",
            });
            if (!ok) return;
            await deleteCommunityComment(post.id, c.id);
            showToast("Reply removed.");
            await loadPosts();
          });
          cHead.appendChild(delC);
        }
        const cBody = document.createElement("p");
        cBody.className = "text-sm";
        cBody.textContent = c.body;
        item.append(cHead, cBody);
        thread.appendChild(item);
      });

      const replyForm = document.createElement("form");
      replyForm.className = "cluster";
      const replyIn = document.createElement("input");
      replyIn.type = "text";
      replyIn.className = "form-input";
      replyIn.style.flex = "1";
      replyIn.placeholder = "Write a helpful reply...";
      replyIn.required = true;
      replyIn.minLength = 2;
      const replyBtn = document.createElement("button");
      replyBtn.type = "submit";
      replyBtn.className = "btn btn--sage btn--sm";
      replyBtn.textContent = "Reply";
      replyForm.append(replyIn, replyBtn);
      replyForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (replyIn.value.trim().length < 2) return;
        await addCommunityComment(post.id, replyIn.value.trim());
        showToast("Reply posted.");
        await loadPosts();
      });

      thread.appendChild(replyForm);
      card.appendChild(thread);
      postsFeed.appendChild(card);
    });
  };

  const loadPosts = async () => {
    try {
      const posts = await listCommunityPosts({
        topic: topicSel?.value || "all",
        q: searchIn?.value || "",
      });
      if (authGate) authGate.hidden = true;
      if (workspace) workspace.hidden = false;
      renderPosts(posts);
    } catch (err) {
      if (err.status === 401) {
        if (authGate) authGate.hidden = false;
        if (workspace) workspace.hidden = true;
        return;
      }
      showToast(err.message, { variant: "terracotta" });
    }
  };

  postForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("topic", cpTopic?.value || "question");
    if (cpSpecies?.value.trim()) fd.append("plant_species", cpSpecies.value.trim());
    fd.append("title", cpTitle.value.trim());
    fd.append("body", cpBody.value.trim());
    if (cpImage?.files?.[0]) fd.append("image", cpImage.files[0]);

    setButtonLoading(cpSubmitBtn, true, "Publishing...");
    try {
      await createCommunityPost(fd);
      postForm.reset();
      showToast("Discussion published to FLORACARE Community.");
      await loadPosts();
    } catch (err) {
      showToast(err.message, { variant: "terracotta" });
    } finally {
      setButtonLoading(cpSubmitBtn, false);
    }
  });

  let searchT = null;
  searchIn?.addEventListener("input", () => {
    window.clearTimeout(searchT);
    searchT = window.setTimeout(loadPosts, 220);
  });
  topicSel?.addEventListener("change", loadPosts);

  let guideT = null;
  guideSearch?.addEventListener("input", () => {
    window.clearTimeout(guideT);
    guideT = window.setTimeout(loadGuides, 200);
  });

  loadPosts();
  loadGuides();
}
