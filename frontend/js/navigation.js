/**
 * FLORACARE Navigation Controller
 * Handles sticky header elevation, responsive mobile drawer, keyboard Escape,
 * and active section highlighting via IntersectionObserver.
 */

export function initNavigation() {
  const header = document.querySelector("[data-site-header]");
  const toggleBtn = document.querySelector("[data-nav-toggle]");
  const drawer = document.querySelector("[data-mobile-drawer]");
  const navLinks = Array.from(document.querySelectorAll("[data-nav-link]"));

  const updateHeaderScroll = () => {
    if (!header) return;
    header.classList.toggle("is-scrolled", window.scrollY > 12);
  };

  updateHeaderScroll();
  window.addEventListener("scroll", updateHeaderScroll, { passive: true });

  const setDrawerOpen = (open) => {
    if (!drawer || !toggleBtn) return;
    toggleBtn.setAttribute("aria-expanded", String(open));
    drawer.hidden = !open;
    document.body.style.overflow = open ? "hidden" : "";
  };

  if (toggleBtn && drawer) {
    toggleBtn.addEventListener("click", () => {
      const isExpanded = toggleBtn.getAttribute("aria-expanded") === "true";
      setDrawerOpen(!isExpanded);
    });

    drawer.addEventListener("click", (event) => {
      if (event.target === drawer) {
        setDrawerOpen(false);
      }
    });

    drawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setDrawerOpen(false));
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !drawer.hidden) {
        setDrawerOpen(false);
        toggleBtn.focus();
      }
    });
  }

  // Highlight in-page section links cleanly on pages containing those section IDs
  const inPagePairs = navLinks
    .map((link) => {
      const href = link.getAttribute("href") || "";
      if (!href.startsWith("#")) return null;
      const target = document.querySelector(href);
      return target ? { link, target, hash: href } : null;
    })
    .filter(Boolean);

  if ("IntersectionObserver" in window && inPagePairs.length > 0) {
    const uniqueTargets = Array.from(new Set(inPagePairs.map((item) => item.target)));
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];

        if (!visible) return;
        const targetHash = `#${visible.target.id}`;
        inPagePairs.forEach(({ link, hash }) => {
          link.classList.toggle("is-active", hash === targetHash);
        });
      },
      { rootMargin: "-25% 0px -55% 0px", threshold: [0.1, 0.35, 0.6] }
    );

    uniqueTargets.forEach((section) => observer.observe(section));
  }
}
