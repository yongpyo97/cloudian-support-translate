"use strict";

const sideRail = document.querySelector("[data-side-rail]");
if (sideRail) {
  const toggle = sideRail.querySelector(".u040-tog");
  const items = [...sideRail.querySelectorAll(".u040-it")];
  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    const wide = sideRail.classList.toggle("is-wide");
    toggle.setAttribute("aria-expanded", String(wide));
    toggle.setAttribute("aria-label", wide ? "메뉴 접기" : "메뉴 펼치기");
  });
  items.forEach((item, index) => {
    item.style.setProperty("--i", index);
    item.addEventListener("keydown", (event) => {
      const delta = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (!delta || window.matchMedia("(max-width: 740px)").matches) return;
      event.preventDefault();
      items[(index + delta + items.length) % items.length].focus();
    });
  });
  const highlight = sideRail.querySelector(".u040-hl");
  function alignHighlight() {
    const current = items.find((item) => item.hasAttribute("aria-current")) || items[0];
    highlight.style.setProperty("--y", current.parentElement.offsetTop + "px");
  }
  window.addEventListener("hashchange", alignHighlight);
  window.addEventListener("resize", alignHighlight);
  alignHighlight();
}

const consoleViews = [...document.querySelectorAll("[data-console-view]")];
if (consoleViews.length) {
  function showPane(moveFocus = false) {
    const hash = window.location.hash.slice(1);
    const target = document.getElementById(hash);
    const view = target?.closest("[data-console-view]") || consoleViews[0];
    for (const section of consoleViews) section.hidden = section !== view;
    const frame = view.querySelector("[data-frame-src]");
    if (frame) {
      frame.src = frame.dataset.frameSrc;
      frame.hidden = false;
      delete frame.dataset.frameSrc;
    }

    if (target && view.contains(target) && view !== target) {
      target.scrollIntoView();
    } else if (moveFocus || hash) {
      window.scrollTo(0, 0);
    }

    if (moveFocus) {
      const heading = (view.contains(target) && target.querySelector("h1, h2")) || view.querySelector("h1, h2");
      heading.tabIndex = -1;
      heading.focus({preventScroll: true});
    }
  }

  window.addEventListener("hashchange", () => {
    if (window.location.hash !== "#main") showPane(true);
  });
  showPane();
}

const activity = document.querySelector("[data-activity-filter]");
if (activity) {
  const button = activity.querySelector(".filter");
  const rows = [...activity.querySelectorAll(".log")];
  const empty = activity.querySelector(".activity-empty");
  const status = activity.querySelector(".status");
  button.hidden = rows.length === 0;
  button.addEventListener("click", () => {
    const errorsOnly = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", String(errorsOnly));
    let shown = 0;
    for (const row of rows) {
      row.hidden = errorsOnly && !["ERROR", "CRITICAL"].includes(row.dataset.level);
      if (!row.hidden) shown++;
    }
    empty.hidden = shown > 0;
    status.hidden = false;
    status.textContent = `기록 ${shown}개 표시`;
  });
}

const themeToggle = document.getElementById("theme-toggle");
if (themeToggle) {
  const root = document.documentElement;
  const darkPreference = window.matchMedia("(prefers-color-scheme: dark)");
  const key = "cloudian-preview-session-theme";
  try {
    const saved = sessionStorage.getItem(key);
    if (saved === "light" || saved === "dark") root.dataset.theme = saved;
  } catch { /* Storage can be unavailable in an embedded preview. */ }
  function syncTheme() {
    const dark = root.dataset.theme === "dark" || (root.dataset.theme === "system" && darkPreference.matches);
    themeToggle.setAttribute("aria-pressed", String(dark));
    return dark;
  }
  themeToggle.hidden = false;
  syncTheme();
  darkPreference.addEventListener("change", syncTheme);
  themeToggle.addEventListener("click", () => {
    root.dataset.theme = syncTheme() ? "light" : "dark";
    syncTheme();
    try { sessionStorage.setItem(key, root.dataset.theme); } catch { /* Theme still works on this page. */ }
  });
  document.querySelector("#appearance form")?.addEventListener("submit", () => {
    try { sessionStorage.removeItem(key); } catch { /* No stored override. */ }
  });
}
