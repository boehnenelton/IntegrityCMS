/* IntegrityCMS v4 - Mobile Hamburger Drawer, Feed Sorter & Tri-Color Palette Controller */
(function () {
  "use strict";

  var STORAGE_KEY = "becss-cms-theme";
  var root = document.documentElement;

  function syncBackdrops(theme) {
    var imgs = document.querySelectorAll("img[data-light-backdrop][data-dark-backdrop]");
    for (var i = 0; i < imgs.length; i++) {
      var img = imgs[i];
      var nextSrc = theme === "light" ? img.getAttribute("data-light-backdrop") : img.getAttribute("data-dark-backdrop");
      if (nextSrc && img.getAttribute("src") !== nextSrc) {
        img.setAttribute("src", nextSrc);
      }
      var media = img.parentElement;
      if (media) {
        media.classList.toggle("card-theme-light", theme === "light");
        media.classList.toggle("card-theme-dark", theme !== "light");
        media.classList.toggle("becss-card__media--light", theme === "light");
        media.classList.toggle("becss-card__media--dark", theme !== "light");
      }
    }
  }

  function applyTheme(theme, persist) {
    var normalized = theme === "light" ? "light" : "dark";
    root.setAttribute("data-theme", normalized);
    if (persist) {
      try {
        window.localStorage.setItem(STORAGE_KEY, normalized);
      } catch (err) {
        void err;
      }
    }
    var toggleBtn = document.querySelector("[data-becss-theme-toggle]");
    if (toggleBtn) {
      var label = toggleBtn.querySelector("[data-becss-theme-label]");
      if (label) {
        label.textContent = normalized === "light" ? "LIGHT" : "DARK";
      }
      toggleBtn.setAttribute("aria-pressed", normalized === "dark" ? "true" : "false");
    }
    var segBtns = document.querySelectorAll("[data-becss-set-theme]");
    for (var i = 0; i < segBtns.length; i++) {
      var target = segBtns[i].getAttribute("data-becss-set-theme");
      var active = target === normalized;
      segBtns[i].classList.toggle("is-active", active);
      segBtns[i].setAttribute("aria-pressed", active ? "true" : "false");
    }
    syncBackdrops(normalized);
  }


  function applyImageFallback(target) {
    if (!target || target.tagName !== "IMG") {
      return;
    }
    var fallback = target.getAttribute("data-fallback");
    if (!fallback) {
      return;
    }
    target.removeAttribute("data-fallback");
    target.setAttribute("src", fallback);
    if (target.parentElement) {
      target.parentElement.classList.add("is-fallback");
    }
  }

  document.addEventListener(
    "error",
    function (ev) {
      applyImageFallback(ev.target);
    },
    true
  );

  function initImageFallbacks() {
    var imgs = document.querySelectorAll("img[data-fallback]");
    for (var i = 0; i < imgs.length; i++) {
      if (imgs[i].complete && imgs[i].naturalWidth === 0) {
        applyImageFallback(imgs[i]);
      }
    }
  }

  function initTheme() {
    var saved = null;
    try {
      saved = window.localStorage.getItem(STORAGE_KEY);
    } catch (err) {
      void err;
    }
    var initial = saved === "light" || saved === "dark" ? saved : root.getAttribute("data-theme") || "dark";
    applyTheme(initial, false);

    var toggleBtn = document.querySelector("[data-becss-theme-toggle]");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", function () {
        var current = root.getAttribute("data-theme") === "light" ? "light" : "dark";
        applyTheme(current === "light" ? "dark" : "light", true);
      });
    }

    var segBtns = document.querySelectorAll("[data-becss-set-theme]");
    for (var i = 0; i < segBtns.length; i++) {
      segBtns[i].addEventListener("click", function (ev) {
        var next = ev.currentTarget.getAttribute("data-becss-set-theme");
        applyTheme(next, true);
      });
    }
  }

  function initDrawer() {
    var menuBtn = document.querySelector("[data-becss-menu-toggle]");
    var drawer = document.getElementById("becss-drawer");
    var backdrop = document.querySelector("[data-becss-drawer-backdrop]");
    var closeBtn = document.querySelector("[data-becss-drawer-close]");
    if (!menuBtn || !drawer || !backdrop) {
      return;
    }

    function setOpen(open) {
      drawer.classList.toggle("is-open", open);
      backdrop.classList.toggle("is-open", open);
      document.body.classList.toggle("is-drawer-open", open);
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
      drawer.setAttribute("aria-hidden", open ? "false" : "true");
      if (open && closeBtn) {
        closeBtn.focus();
      } else if (!open) {
        menuBtn.focus();
      }
    }

    menuBtn.addEventListener("click", function () {
      var isOpen = drawer.classList.contains("is-open");
      setOpen(!isOpen);
    });

    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        setOpen(false);
      });
    }

    backdrop.addEventListener("click", function () {
      setOpen(false);
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && drawer.classList.contains("is-open")) {
        setOpen(false);
      }
    });
  }

  function initFeedSort() {
    var selectEl = document.querySelector("[data-becss-feed-sort]");
    var gridEl = document.querySelector("[data-becss-feed-grid]");
    if (!selectEl || !gridEl) {
      return;
    }

    function applySort(mode) {
      var cards = Array.prototype.slice.call(gridEl.querySelectorAll(":scope > article.becss-card"));
      if (cards.length < 2) {
        return;
      }
      cards.sort(function (a, b) {
        var tsA = parseInt(a.getAttribute("data-timestamp") || "0", 10) || 0;
        var tsB = parseInt(b.getAttribute("data-timestamp") || "0", 10) || 0;
        var titleA = (a.getAttribute("data-title") || "").toLowerCase();
        var titleB = (b.getAttribute("data-title") || "").toLowerCase();
        var authorA = (a.getAttribute("data-author") || "").toLowerCase();
        var authorB = (b.getAttribute("data-author") || "").toLowerCase();

        if (mode === "timestamp_asc") {
          return tsA - tsB || titleA.localeCompare(titleB);
        }
        if (mode === "title_asc") {
          return titleA.localeCompare(titleB) || tsB - tsA;
        }
        if (mode === "title_desc") {
          return titleB.localeCompare(titleA) || tsB - tsA;
        }
        if (mode === "author_asc") {
          return authorA.localeCompare(authorB) || tsB - tsA;
        }
        // Default "0": Timestamp (Newest First)
        return tsB - tsA || titleA.localeCompare(titleB);
      });
      for (var i = 0; i < cards.length; i++) {
        gridEl.appendChild(cards[i]);
      }
    }

    selectEl.addEventListener("change", function () {
      applySort(selectEl.value || "0");
    });
    applySort(selectEl.value || "0");
  }

  function markActiveNav() {
    var path = window.location.pathname || "/";
    var links = document.querySelectorAll(".becss-topbar__nav a, .becss-drawer__nav a");
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute("href") || "";
      if (href && path.indexOf(href.replace(/^(\.\.\/)+/, "/")) !== -1) {
        links[i].classList.add("is-active");
      }
    }
  }

  function boot() {
    initImageFallbacks();
    initTheme();
    initDrawer();
    initFeedSort();
    markActiveNav();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
