/* IntegrityCMS v4 - Admin Dashboard Hamburger Drawer & Collapsible Sidebar Controller */
(function () {
  "use strict";

  var DESKTOP_BP = 1024;
  var STORAGE_KEY = "icms_sidebar_collapsed";

  function initAdminShell() {
    var toggleBtn = document.getElementById("icms-menu-toggle");
    var closeBtn = document.getElementById("icms-sidebar-close");
    var sidebar = document.getElementById("icms-sidebar");
    var backdrop = document.getElementById("icms-backdrop");
    var body = document.body;

    if (!toggleBtn || !sidebar) {
      return;
    }

    function isMobile() {
      return window.innerWidth <= DESKTOP_BP;
    }

    function setMobileOpen(open) {
      body.classList.toggle("icms-drawer-open", open);
      toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
      sidebar.setAttribute("aria-hidden", open ? "false" : "true");
      if (backdrop) {
        backdrop.setAttribute("aria-hidden", open ? "false" : "true");
      }
    }

    function setDesktopCollapsed(collapsed) {
      body.classList.toggle("icms-sidebar-collapsed", collapsed);
      toggleBtn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      sidebar.setAttribute("aria-hidden", collapsed ? "true" : "false");
      try {
        window.localStorage.setItem(STORAGE_KEY, collapsed ? "1" : "0");
      } catch (_err) {
        /* ignore storage quota/privacy errors */
      }
    }

    function syncLayout() {
      if (isMobile()) {
        body.classList.remove("icms-sidebar-collapsed");
        setMobileOpen(false);
      } else {
        body.classList.remove("icms-drawer-open");
        if (backdrop) {
          backdrop.setAttribute("aria-hidden", "true");
        }
        var saved = false;
        try {
          saved = window.localStorage.getItem(STORAGE_KEY) === "1";
        } catch (_err) {
          saved = false;
        }
        setDesktopCollapsed(saved);
      }
    }

    toggleBtn.addEventListener("click", function () {
      if (isMobile()) {
        var isOpen = body.classList.contains("icms-drawer-open");
        setMobileOpen(!isOpen);
      } else {
        var isCollapsed = body.classList.contains("icms-sidebar-collapsed");
        setDesktopCollapsed(!isCollapsed);
      }
    });

    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        if (isMobile()) {
          setMobileOpen(false);
        } else {
          setDesktopCollapsed(true);
        }
      });
    }

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setMobileOpen(false);
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && body.classList.contains("icms-drawer-open")) {
        setMobileOpen(false);
        toggleBtn.focus();
      }
    });

    var navLinks = sidebar.querySelectorAll("a.nav-link");
    for (var i = 0; i < navLinks.length; i += 1) {
      navLinks[i].addEventListener("click", function () {
        if (isMobile()) {
          setMobileOpen(false);
        }
      });
    }

    var resizeTimer = null;
    window.addEventListener("resize", function () {
      if (resizeTimer) {
        window.clearTimeout(resizeTimer);
      }
      resizeTimer = window.setTimeout(syncLayout, 120);
    });

    syncLayout();
    initDocSourceToggle();
  }

  function initDocSourceToggle() {
    var radios = document.querySelectorAll('input[name="doc_source_mode"]');
    if (!radios.length) {
      return;
    }
    var importPanel = document.querySelector('[data-doc-panel="import"]');
    var externalPanel = document.querySelector('[data-doc-panel="external"]');
    var extInput = document.querySelector('input[name="doc_external_url"]');
    var fileInput = document.querySelector('input[name="doc_file"]');
    var badge = document.querySelector('[data-doc-detected-format]');

    function syncSourceMode() {
      var mode = "import";
      for (var i = 0; i < radios.length; i += 1) {
        if (radios[i].checked) {
          mode = radios[i].value;
        }
      }
      var isExternal = mode === "external";
      if (importPanel) {
        importPanel.hidden = isExternal;
      }
      if (externalPanel) {
        externalPanel.hidden = !isExternal;
      }
      if (extInput) {
        extInput.required = isExternal;
      }
    }

    for (var j = 0; j < radios.length; j += 1) {
      radios[j].addEventListener("change", syncSourceMode);
    }
    if (fileInput && badge) {
      fileInput.addEventListener("change", function () {
        var name = (fileInput.files && fileInput.files[0] && fileInput.files[0].name) || "";
        var ext = name.indexOf(".") !== -1 ? name.slice(name.lastIndexOf(".")).toLowerCase() : "";
        var map = {
          ".pdf": "PDF", ".md": "MARKDOWN", ".markdown": "MARKDOWN",
          ".html": "HTML", ".htm": "HTML", ".bejson": "BEJSON", ".json": "BEJSON",
          ".txt": "TEXT", ".csv": "TEXT", ".log": "TEXT", ".xml": "TEXT", ".yaml": "TEXT", ".yml": "TEXT"
        };
        badge.textContent = name ? ("Detected: " + (map[ext] || "FILE")) : "";
      });
    }
    syncSourceMode();
  }


  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAdminShell);
  } else {
    initAdminShell();
  }
})();
