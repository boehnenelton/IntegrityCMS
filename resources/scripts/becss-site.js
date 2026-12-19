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


  function initDocFeedFilter() {
    var bar = document.querySelector("[data-becss-doc-filterbar]");
    if (!bar) {
      return;
    }
    var buttons = bar.querySelectorAll("[data-becss-doc-fmt]");
    var search = bar.querySelector("[data-becss-doc-search]");
    var rows = document.querySelectorAll("tbody tr[data-doc-format]");
    var activeFmt = "all";

    function applyFilter() {
      var q = search ? (search.value || "").trim().toLowerCase() : "";
      for (var i = 0; i < rows.length; i += 1) {
        var rowFmt = (rows[i].getAttribute("data-doc-format") || "").toLowerCase();
        var rowSearch = (rows[i].getAttribute("data-doc-search") || "").toLowerCase();
        var fmtOk = activeFmt === "all" || rowFmt === activeFmt;
        var textOk = !q || rowSearch.indexOf(q) !== -1;
        rows[i].hidden = !(fmtOk && textOk);
      }
    }

    for (var j = 0; j < buttons.length; j += 1) {
      buttons[j].addEventListener("click", function () {
        activeFmt = this.getAttribute("data-becss-doc-fmt") || "all";
        for (var k = 0; k < buttons.length; k += 1) {
          buttons[k].classList.toggle("is-active", buttons[k] === this);
        }
        applyFilter();
      });
    }
    if (search) {
      search.addEventListener("input", applyFilter);
    }
  }


  function initProjectTabs() {
    var tabBars = document.querySelectorAll("[data-becss-project-tabs]");
    for (var b = 0; b < tabBars.length; b += 1) {
      (function (bar) {
        var hub = bar.closest("[data-becss-project-hub]") || document;
        var tabs = bar.querySelectorAll("[data-becss-tab-target]");
        var panels = hub.querySelectorAll("[data-becss-tab-panel]");
        if (!tabs.length || !panels.length) {
          return;
        }

        function hasPanel(targetId) {
          for (var idx = 0; idx < panels.length; idx += 1) {
            if (panels[idx].getAttribute("data-becss-tab-panel") === targetId) {
              return true;
            }
          }
          return false;
        }

        function activateTab(targetId, updateHash) {
          var matched = false;
          for (var p = 0; p < panels.length; p += 1) {
            var isTarget = panels[p].getAttribute("data-becss-tab-panel") === targetId;
            panels[p].hidden = !isTarget;
            if (isTarget) {
              matched = true;
            }
          }
          if (!matched) {
            return;
          }
          for (var t = 0; t < tabs.length; t += 1) {
            var active = tabs[t].getAttribute("data-becss-tab-target") === targetId;
            tabs[t].classList.toggle("is-active", active);
            tabs[t].setAttribute("aria-selected", active ? "true" : "false");
          }
          if (updateHash && window.history && window.history.replaceState) {
            try {
              window.history.replaceState(null, "", "#tab-" + targetId);
            } catch (err) {
              void err;
            }
          }
        }

        for (var i = 0; i < tabs.length; i += 1) {
          tabs[i].addEventListener("click", function (ev) {
            var targetId = this.getAttribute("data-becss-tab-target");
            if (!targetId) {
              return;
            }
            if (hasPanel(targetId)) {
              ev.preventDefault();
              activateTab(targetId, true);
            }
          });
        }

        bar.addEventListener("keydown", function (ev) {
          if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") {
            return;
          }
          var idx = -1;
          for (var k = 0; k < tabs.length; k += 1) {
            if (tabs[k] === document.activeElement) {
              idx = k;
              break;
            }
          }
          if (idx === -1) {
            return;
          }
          ev.preventDefault();
          var nextIdx = ev.key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
          tabs[nextIdx].focus();
          var nextTarget = tabs[nextIdx].getAttribute("data-becss-tab-target");
          if (nextTarget && hasPanel(nextTarget)) {
            activateTab(nextTarget, true);
          }
        });

        var hash = window.location.hash || "";
        if (hash.indexOf("#tab-") === 0) {
          var hashTarget = hash.slice(5);
          if (hasPanel(hashTarget)) {
            activateTab(hashTarget, false);
          }
        }
      })(tabBars[b]);
    }
  }

  function boot() {
    initImageFallbacks();
    initTheme();
    initDrawer();
    initFeedSort();
    initDocFeedFilter();
    initProjectTabs();
    markActiveNav();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
