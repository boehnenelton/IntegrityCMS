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
    initServerFilePicker();
  }

  function initDocSourceToggle() {
    var radios = document.querySelectorAll('input[name="doc_source_mode"]');
    if (!radios.length) {
      return;
    }
    var importPanel = document.querySelector('[data-doc-panel="import"]');
    var externalPanel = document.querySelector('[data-doc-panel="external"]');
    var extInput = document.querySelector('input[name="doc_external_url"]');
    var fileInput = document.querySelector('input[name="doc_file_picked"]') || document.querySelector('input[name="doc_file"]');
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
        var rawVal = (fileInput.files && fileInput.files[0] && fileInput.files[0].name) || fileInput.value || "";
        var name = rawVal.indexOf("::") !== -1 ? rawVal.slice(rawVal.indexOf("::") + 2) : rawVal;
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



  function initServerFilePicker() {
    var widgets = document.querySelectorAll('[data-file-picker="1"]');
    if (!widgets.length) {
      return;
    }

    var modal = null;
    var activeWidget = null;
    var state = { root: "", path: "", accept: "", multiple: false, query: "", selected: {} };

    function fmtSize(bytes) {
      if (!bytes || bytes < 1024) {
        return (bytes || 0) + " B";
      }
      if (bytes < 1048576) {
        return (bytes / 1024).toFixed(1) + " KB";
      }
      return (bytes / 1048576).toFixed(1) + " MB";
    }

    function ensureModal() {
      if (modal) {
        return modal;
      }
      modal = document.createElement("div");
      modal.id = "icms-fs-picker-modal";
      modal.className = "icms-fs-modal";
      modal.hidden = true;
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      modal.setAttribute("aria-label", "Server File Browser");
      modal.innerHTML =
        '<div class="icms-fs-modal__head">' +
          '<h3 class="icms-fs-modal__title" data-fs-title>Select Server File</h3>' +
          '<button type="button" class="btn" data-fs-close>Close</button>' +
        '</div>' +
        '<div class="icms-fs-modal__toolbar">' +
          '<div class="icms-fs-modal__roots" data-fs-roots></div>' +
          '<div class="icms-fs-modal__crumbs" data-fs-crumbs></div>' +
          '<input type="search" data-fs-search placeholder="Filter filenames in this folder...">' +
        '</div>' +
        '<div class="icms-fs-modal__body">' +
          '<p class="muted" data-fs-status></p>' +
          '<div class="icms-fs-grid" data-fs-grid></div>' +
        '</div>' +
        '<div class="icms-fs-modal__foot">' +
          '<span class="muted" data-fs-sel-count></span>' +
          '<div class="icms-row--sm">' +
            '<button type="button" class="btn" data-fs-cancel>Cancel</button>' +
            '<button type="button" class="btn btn-red" data-fs-confirm hidden>Use Selected</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(modal);

      modal.querySelector("[data-fs-close]").addEventListener("click", closeModal);
      modal.querySelector("[data-fs-cancel]").addEventListener("click", closeModal);
      modal.querySelector("[data-fs-confirm]").addEventListener("click", commitSelection);

      var searchEl = modal.querySelector("[data-fs-search]");
      var timer = null;
      searchEl.addEventListener("input", function () {
        state.query = searchEl.value || "";
        if (timer) {
          window.clearTimeout(timer);
        }
        timer = window.setTimeout(loadDirectory, 180);
      });

      document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && modal && !modal.hidden) {
          closeModal();
        }
      });
      return modal;
    }

    function updateSummary(widget, tokens, names) {
      var input = widget.querySelector("[data-picker-input]");
      var summary = widget.querySelector("[data-picker-summary]");
      var clearBtn = widget.querySelector("[data-picker-clear]");
      input.value = tokens.join("\n");
      if (!tokens.length) {
        summary.textContent = "No file selected";
        if (clearBtn) {
          clearBtn.hidden = true;
        }
      } else if (tokens.length === 1) {
        summary.textContent = names[0] || tokens[0];
        if (clearBtn) {
          clearBtn.hidden = false;
        }
      } else {
        summary.textContent = tokens.length + " files selected: " + names.slice(0, 3).join(", ") + (names.length > 3 ? " ..." : "");
        if (clearBtn) {
          clearBtn.hidden = false;
        }
      }
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function closeModal() {
      if (modal) {
        modal.hidden = true;
      }
      activeWidget = null;
    }

    function commitSelection() {
      if (!activeWidget) {
        return;
      }
      var tokens = Object.keys(state.selected);
      var names = tokens.map(function (tok) { return state.selected[tok]; });
      updateSummary(activeWidget, tokens, names);
      closeModal();
    }

    function refreshFooter() {
      var count = Object.keys(state.selected).length;
      var countEl = modal.querySelector("[data-fs-sel-count]");
      var confirmBtn = modal.querySelector("[data-fs-confirm]");
      if (state.multiple) {
        countEl.textContent = count + " file(s) selected";
        confirmBtn.hidden = false;
        confirmBtn.disabled = count === 0;
      } else {
        countEl.textContent = "Tap any file to select immediately";
        confirmBtn.hidden = true;
      }
    }

    function loadDirectory() {
      var statusEl = modal.querySelector("[data-fs-status]");
      var gridEl = modal.querySelector("[data-fs-grid]");
      statusEl.textContent = "Loading...";
      gridEl.replaceChildren();

      var params = new URLSearchParams();
      if (state.root) { params.set("root", state.root); }
      if (state.path) { params.set("path", state.path); }
      if (state.accept) { params.set("accept", state.accept); }
      if (state.query) { params.set("q", state.query); }

      fetch("/media/fs-picker/list?" + params.toString(), { credentials: "same-origin" })
        .then(function (resp) { return resp.json(); })
        .then(function (data) {
          if (!data || !data.ok) {
            statusEl.textContent = (data && data.error) || "Unable to browse directory.";
            return;
          }
          state.root = data.active_root || "";
          state.path = data.rel_path || "";
          renderRoots(data.roots || [], state.root);
          renderCrumbs(data.breadcrumbs || []);
          renderItems(data.dirs || [], data.files || [], statusEl, gridEl, Boolean(data.truncated));
        })
        .catch(function () {
          statusEl.textContent = "Failed to load server directory.";
        });
    }

    function renderRoots(roots, activeRoot) {
      var wrap = modal.querySelector("[data-fs-roots]");
      wrap.replaceChildren();
      roots.forEach(function (root) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "icms-fs-root-btn" + (root.id === activeRoot ? " is-active" : "");
        btn.textContent = root.label;
        btn.addEventListener("click", function () {
          state.root = root.id;
          state.path = "";
          loadDirectory();
        });
        wrap.appendChild(btn);
      });
    }

    function renderCrumbs(crumbs) {
      var wrap = modal.querySelector("[data-fs-crumbs]");
      wrap.replaceChildren();
      crumbs.forEach(function (crumb) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "icms-fs-crumb";
        btn.textContent = crumb.label + " /";
        btn.addEventListener("click", function () {
          state.path = crumb.path;
          loadDirectory();
        });
        wrap.appendChild(btn);
      });
    }

    function renderItems(dirs, files, statusEl, gridEl, truncated) {
      if (!dirs.length && !files.length) {
        statusEl.textContent = "No matching folders or files in this directory.";
        return;
      }
      statusEl.textContent = dirs.length + " folder(s), " + files.length + " file(s)" + (truncated ? " (showing first batch; filter to narrow)" : "");

      dirs.forEach(function (dir) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "icms-fs-item";
        var badge = document.createElement("div");
        badge.className = "icms-fs-item__badge";
        badge.textContent = "DIR";
        var nameEl = document.createElement("span");
        nameEl.className = "icms-fs-item__name";
        nameEl.textContent = dir.name;
        btn.appendChild(badge);
        btn.appendChild(nameEl);
        btn.addEventListener("click", function () {
          state.path = dir.rel_path;
          loadDirectory();
        });
        gridEl.appendChild(btn);
      });

      files.forEach(function (file) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "icms-fs-item" + (state.selected[file.token] ? " is-selected" : "");
        if (file.is_image) {
          var img = document.createElement("img");
          img.className = "icms-fs-item__thumb";
          img.loading = "lazy";
          img.alt = file.name;
          img.src = "/media/fs-picker/thumb?token=" + encodeURIComponent(file.token);
          btn.appendChild(img);
        } else {
          var badge = document.createElement("div");
          badge.className = "icms-fs-item__badge";
          badge.textContent = (file.ext || "FILE").replace(".", "");
          btn.appendChild(badge);
        }
        var nameEl = document.createElement("span");
        nameEl.className = "icms-fs-item__name";
        nameEl.textContent = file.name;
        var metaEl = document.createElement("span");
        metaEl.className = "icms-fs-item__meta";
        metaEl.textContent = fmtSize(file.size);
        btn.appendChild(nameEl);
        btn.appendChild(metaEl);

        btn.addEventListener("click", function () {
          if (state.multiple) {
            if (state.selected[file.token]) {
              delete state.selected[file.token];
              btn.classList.remove("is-selected");
            } else {
              state.selected[file.token] = file.name;
              btn.classList.add("is-selected");
            }
            refreshFooter();
          } else {
            state.selected = {};
            state.selected[file.token] = file.name;
            commitSelection();
          }
        });
        gridEl.appendChild(btn);
      });
    }

    widgets.forEach(function (widget) {
      var openBtn = widget.querySelector("[data-picker-open]");
      var clearBtn = widget.querySelector("[data-picker-clear]");
      if (openBtn) {
        openBtn.addEventListener("click", function () {
          ensureModal();
          activeWidget = widget;
          state.accept = widget.getAttribute("data-accept") || "";
          state.multiple = widget.getAttribute("data-multiple") === "1";
          state.query = "";
          state.selected = {};
          modal.querySelector("[data-fs-search]").value = "";
          modal.querySelector("[data-fs-title]").textContent = state.multiple ? "Select Server Files" : "Select Server File";
          refreshFooter();
          modal.hidden = false;
          loadDirectory();
        });
      }
      if (clearBtn) {
        clearBtn.addEventListener("click", function () {
          updateSummary(widget, [], []);
        });
      }
      var parentForm = widget.closest("form");
      if (parentForm && widget.getAttribute("data-required") === "1") {
        parentForm.addEventListener("submit", function (ev) {
          var hiddenVal = (widget.querySelector("[data-picker-input]").value || "").trim();
          if (!hiddenVal) {
            ev.preventDefault();
            var summary = widget.querySelector("[data-picker-summary]");
            summary.textContent = "Please browse and select a file first.";
            if (openBtn) {
              openBtn.focus();
            }
          }
        });
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAdminShell);
  } else {
    initAdminShell();
  }
})();
