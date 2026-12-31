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
    initQuickTaxonomyModals();
    initDebugAgentsModal();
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
      var headBar = document.createElement("div");
      headBar.className = "icms-fs-modal__head";
      var modalHeading = document.createElement("h3");
      modalHeading.className = "icms-fs-modal__title";
      modalHeading.setAttribute("data-fs-title", "");
      modalHeading.textContent = "Select Server File";
      var closeHeaderBtn = document.createElement("button");
      closeHeaderBtn.type = "button";
      closeHeaderBtn.className = "btn";
      closeHeaderBtn.setAttribute("data-fs-close", "");
      closeHeaderBtn.textContent = "Close";
      headBar.appendChild(modalHeading);
      headBar.appendChild(closeHeaderBtn);

      var toolbarBar = document.createElement("div");
      toolbarBar.className = "icms-fs-modal__toolbar";
      var rootsWrap = document.createElement("div");
      rootsWrap.className = "icms-fs-modal__roots";
      rootsWrap.setAttribute("data-fs-roots", "");
      var crumbsWrap = document.createElement("div");
      crumbsWrap.className = "icms-fs-modal__crumbs";
      crumbsWrap.setAttribute("data-fs-crumbs", "");
      var filterInput = document.createElement("input");
      filterInput.type = "search";
      filterInput.setAttribute("data-fs-search", "");
      filterInput.placeholder = "Filter filenames in this folder...";
      toolbarBar.appendChild(rootsWrap);
      toolbarBar.appendChild(crumbsWrap);
      toolbarBar.appendChild(filterInput);

      var modalBody = document.createElement("div");
      modalBody.className = "icms-fs-modal__body";
      var statusParagraph = document.createElement("p");
      statusParagraph.className = "muted";
      statusParagraph.setAttribute("data-fs-status", "");
      var gridWrap = document.createElement("div");
      gridWrap.className = "icms-fs-grid";
      gridWrap.setAttribute("data-fs-grid", "");
      modalBody.appendChild(statusParagraph);
      modalBody.appendChild(gridWrap);

      var footBar = document.createElement("div");
      footBar.className = "icms-fs-modal__foot";
      var selCountSpan = document.createElement("span");
      selCountSpan.className = "muted";
      selCountSpan.setAttribute("data-fs-sel-count", "");
      var footActions = document.createElement("div");
      footActions.className = "icms-row--sm";
      var cancelFootBtn = document.createElement("button");
      cancelFootBtn.type = "button";
      cancelFootBtn.className = "btn";
      cancelFootBtn.setAttribute("data-fs-cancel", "");
      cancelFootBtn.textContent = "Cancel";
      var confirmFootBtn = document.createElement("button");
      confirmFootBtn.type = "button";
      confirmFootBtn.className = "btn btn-red";
      confirmFootBtn.setAttribute("data-fs-confirm", "");
      confirmFootBtn.hidden = true;
      confirmFootBtn.textContent = "Use Selected";
      footActions.appendChild(cancelFootBtn);
      footActions.appendChild(confirmFootBtn);
      footBar.appendChild(selCountSpan);
      footBar.appendChild(footActions);

      modal.appendChild(headBar);
      modal.appendChild(toolbarBar);
      modal.appendChild(modalBody);
      modal.appendChild(footBar);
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


  function initQuickTaxonomyModals() {
    var triggers = document.querySelectorAll("[data-icms-quick-modal]");
    if (!triggers.length) {
      return;
    }

    var modalEl = null;
    var titleEl = null;
    var statusEl = null;
    var formTitleEl = null;
    var formEl = null;
    var formFieldsEl = null;
    var submitBtnEl = null;
    var resetBtnEl = null;
    var listEl = null;
    var activeKind = "category";
    var activeTargetSelectName = "";
    var activeTriggerEl = null;
    var editingRecordUuid = "";
    var currentItems = [];

    function getCsrfToken() {
      var metaEl = document.querySelector('meta[name="csrf-token"]');
      return metaEl ? (metaEl.getAttribute("content") || "") : "";
    }

    function setStatus(message, isError) {
      if (!statusEl) {
        return;
      }
      if (!message) {
        statusEl.hidden = true;
        statusEl.textContent = "";
        statusEl.classList.remove("is-error");
        return;
      }
      statusEl.hidden = false;
      statusEl.textContent = message;
      statusEl.classList.toggle("is-error", Boolean(isError));
    }

    function closeModal() {
      if (!modalEl || modalEl.hidden) {
        return;
      }
      modalEl.hidden = true;
      editingRecordUuid = "";
      setStatus("", false);
      if (activeTriggerEl && typeof activeTriggerEl.focus === "function") {
        activeTriggerEl.focus();
      }
    }

    function createFieldGroup(labelText, inputEl) {
      var wrapperEl = document.createElement("div");
      var labelEl = document.createElement("label");
      labelEl.textContent = labelText;
      wrapperEl.appendChild(labelEl);
      wrapperEl.appendChild(inputEl);
      return wrapperEl;
    }

    function populateParentSelect(selectEl, items, excludeUuid, selectedParentUuid) {
      selectEl.replaceChildren();
      var noneOpt = document.createElement("option");
      noneOpt.value = "";
      noneOpt.textContent = "None (Top Level)";
      selectEl.appendChild(noneOpt);
      items.forEach(function (catItem) {
        if (excludeUuid && catItem.record_uuid === excludeUuid) {
          return;
        }
        var optEl = document.createElement("option");
        optEl.value = catItem.record_uuid;
        optEl.textContent = catItem.label || catItem.cat_name || catItem.record_uuid;
        if (selectedParentUuid && catItem.record_uuid === selectedParentUuid) {
          optEl.selected = true;
        }
        selectEl.appendChild(optEl);
      });
    }

    function renderForm(recordItem) {
      formFieldsEl.replaceChildren();
      editingRecordUuid = recordItem ? (recordItem.record_uuid || "") : "";
      var isEditing = Boolean(editingRecordUuid);
      if (activeKind === "category") {
        formTitleEl.textContent = isEditing ? "Edit Category" : "Create Category";
        submitBtnEl.textContent = isEditing ? "Save Category" : "Create Category";
        resetBtnEl.hidden = !isEditing;

        var nameInput = document.createElement("input");
        nameInput.type = "text";
        nameInput.name = "cat_name";
        nameInput.required = true;
        nameInput.placeholder = "Category name";
        nameInput.value = recordItem ? (recordItem.cat_name || "") : "";
        formFieldsEl.appendChild(createFieldGroup("Name", nameInput));

        var slugInput = document.createElement("input");
        slugInput.type = "text";
        slugInput.name = "cat_slug";
        slugInput.placeholder = "Auto-generated from name if blank";
        slugInput.value = recordItem ? (recordItem.cat_slug || "") : "";
        if (recordItem && recordItem.is_default) {
          slugInput.readOnly = true;
        }
        formFieldsEl.appendChild(createFieldGroup("Slug", slugInput));

        var descInput = document.createElement("input");
        descInput.type = "text";
        descInput.name = "cat_description";
        descInput.placeholder = "Optional description";
        descInput.value = recordItem ? (recordItem.cat_description || "") : "";
        formFieldsEl.appendChild(createFieldGroup("Description", descInput));

        var parentSelect = document.createElement("select");
        parentSelect.name = "cat_parent_uuid_fk";
        populateParentSelect(
          parentSelect,
          currentItems,
          editingRecordUuid,
          recordItem ? (recordItem.cat_parent_uuid_fk || "") : ""
        );
        if (recordItem && recordItem.is_default) {
          parentSelect.disabled = true;
        }
        formFieldsEl.appendChild(createFieldGroup("Parent Category", parentSelect));

        var orderInput = document.createElement("input");
        orderInput.type = "number";
        orderInput.name = "cat_order";
        orderInput.value = recordItem ? String(recordItem.cat_order || 0) : "0";
        formFieldsEl.appendChild(createFieldGroup("Order", orderInput));

        var activeWrap = document.createElement("label");
        activeWrap.className = "icms-check-label icms-mb-12";
        var activeCheckbox = document.createElement("input");
        activeCheckbox.type = "checkbox";
        activeCheckbox.name = "cat_active";
        activeCheckbox.value = "1";
        activeCheckbox.className = "icms-check-input";
        activeCheckbox.checked = recordItem ? Boolean(recordItem.cat_active) : true;
        if (recordItem && recordItem.is_default) {
          activeCheckbox.disabled = true;
        }
        var activeText = document.createElement("span");
        activeText.textContent = "Active in Static Category Feeds";
        activeWrap.appendChild(activeCheckbox);
        activeWrap.appendChild(activeText);
        formFieldsEl.appendChild(activeWrap);
      } else {
        formTitleEl.textContent = isEditing ? "Edit Author" : "Create Author";
        submitBtnEl.textContent = isEditing ? "Save Author" : "Create Author";
        resetBtnEl.hidden = !isEditing;

        var authorNameInput = document.createElement("input");
        authorNameInput.type = "text";
        authorNameInput.name = "author_display_name";
        authorNameInput.required = true;
        authorNameInput.placeholder = "Author display name";
        authorNameInput.value = recordItem ? (recordItem.author_display_name || "") : "";
        formFieldsEl.appendChild(createFieldGroup("Display Name", authorNameInput));

        var authorBioInput = document.createElement("textarea");
        authorBioInput.name = "author_bio";
        authorBioInput.placeholder = "Short author bio";
        authorBioInput.value = recordItem ? (recordItem.author_bio || "") : "";
        formFieldsEl.appendChild(createFieldGroup("Bio", authorBioInput));

        var authorLinksInput = document.createElement("textarea");
        authorLinksInput.name = "author_links_text";
        authorLinksInput.placeholder = "Label | https://example.com (one per line)";
        authorLinksInput.value = recordItem ? (recordItem.author_links_text || "") : "";
        formFieldsEl.appendChild(createFieldGroup("External Links", authorLinksInput));
      }
    }

    function syncPageSelects(items, preferredUuid) {
      var selectorList = [];
      if (activeTargetSelectName) {
        selectorList.push('select[name="' + activeTargetSelectName + '"]');
      }
      if (activeKind === "category") {
        selectorList.push('select[name="page_cat_uuid_fk"]');
        selectorList.push('select[name="category"]');
      } else {
        selectorList.push('select[name="page_author_uuid_fk"]');
      }
      var seenSelects = [];
      selectorList.forEach(function (selectorStr) {
        var foundSelects = document.querySelectorAll(selectorStr);
        foundSelects.forEach(function (selectEl) {
          if (seenSelects.indexOf(selectEl) !== -1) {
            return;
          }
          seenSelects.push(selectEl);
          var previousVal = selectEl.value;
          var firstOpt = selectEl.options.length ? selectEl.options[0] : null;
          var keepFirst = firstOpt && firstOpt.value === "";
          var firstLabel = keepFirst ? firstOpt.textContent : "";
          selectEl.replaceChildren();
          if (keepFirst) {
            var emptyOpt = document.createElement("option");
            emptyOpt.value = "";
            emptyOpt.textContent = firstLabel;
            selectEl.appendChild(emptyOpt);
          }
          items.forEach(function (entryItem) {
            var optEl = document.createElement("option");
            optEl.value = entryItem.record_uuid;
            optEl.textContent = activeKind === "category"
              ? (entryItem.label || entryItem.cat_name || entryItem.record_uuid)
              : (entryItem.author_display_name || entryItem.record_uuid);
            selectEl.appendChild(optEl);
          });
          if (preferredUuid && (!activeTargetSelectName || selectEl.name === activeTargetSelectName)) {
            selectEl.value = preferredUuid;
          } else if (previousVal) {
            selectEl.value = previousVal;
          }
        });
      });
    }

    function renderList() {
      listEl.replaceChildren();
      if (!currentItems.length) {
        var emptyEl = document.createElement("p");
        emptyEl.className = "muted";
        emptyEl.textContent = activeKind === "category" ? "No categories yet." : "No authors yet.";
        listEl.appendChild(emptyEl);
        return;
      }
      currentItems.forEach(function (entryItem) {
        var rowEl = document.createElement("div");
        rowEl.className = "icms-quick-modal__item";
        if (editingRecordUuid && editingRecordUuid === entryItem.record_uuid) {
          rowEl.classList.add("is-editing");
        }
        var mainEl = document.createElement("div");
        mainEl.className = "icms-quick-modal__item-main";
        var itemTitleEl = document.createElement("div");
        itemTitleEl.className = "icms-quick-modal__item-title";
        itemTitleEl.textContent = activeKind === "category"
          ? (entryItem.label || entryItem.cat_name || entryItem.record_uuid)
          : (entryItem.author_display_name || entryItem.record_uuid);
        var itemMetaEl = document.createElement("div");
        itemMetaEl.className = "icms-quick-modal__item-meta";
        if (activeKind === "category") {
          itemMetaEl.textContent = "/" + (entryItem.cat_slug || "") + (entryItem.cat_active ? "" : " (HIDDEN)");
        } else {
          itemMetaEl.textContent = (entryItem.author_bio || "No bio").slice(0, 72);
        }
        mainEl.appendChild(itemTitleEl);
        mainEl.appendChild(itemMetaEl);

        var actionsEl = document.createElement("div");
        actionsEl.className = "row-actions";
        var editBtnEl = document.createElement("button");
        editBtnEl.type = "button";
        editBtnEl.className = "btn icms-btn-xs";
        editBtnEl.textContent = "Edit";
        editBtnEl.addEventListener("click", function () {
          setStatus("", false);
          renderForm(entryItem);
          renderList();
        });
        actionsEl.appendChild(editBtnEl);

        if (activeTargetSelectName) {
          var useBtnEl = document.createElement("button");
          useBtnEl.type = "button";
          useBtnEl.className = "btn icms-btn-xs";
          useBtnEl.textContent = "Use";
          useBtnEl.addEventListener("click", function () {
            syncPageSelects(currentItems, entryItem.record_uuid);
            closeModal();
          });
          actionsEl.appendChild(useBtnEl);
        }

        rowEl.appendChild(mainEl);
        rowEl.appendChild(actionsEl);
        listEl.appendChild(rowEl);
      });
    }

    function fetchRecords() {
      var endpointUrl = activeKind === "category" ? "/editorial/api/categories" : "/editorial/api/authors";
      setStatus("Loading...", false);
      window.fetch(endpointUrl, { headers: { Accept: "application/json" } })
        .then(function (resp) { return resp.json(); })
        .then(function (payload) {
          if (!payload || !payload.ok) {
            setStatus((payload && payload.error) || "Failed to load records.", true);
            return;
          }
          currentItems = activeKind === "category" ? (payload.categories || []) : (payload.authors || []);
          setStatus("", false);
          renderForm(null);
          renderList();
        })
        .catch(function () {
          setStatus("Network error while loading records.", true);
        });
    }

    function ensureModal() {
      if (modalEl) {
        return modalEl;
      }
      modalEl = document.createElement("div");
      modalEl.id = "icms-quick-taxonomy-modal";
      modalEl.className = "icms-fs-modal";
      modalEl.hidden = true;
      modalEl.setAttribute("role", "dialog");
      modalEl.setAttribute("aria-modal", "true");

      var headEl = document.createElement("div");
      headEl.className = "icms-fs-modal__head";
      titleEl = document.createElement("h3");
      titleEl.className = "icms-fs-modal__title";
      var closeBtnEl = document.createElement("button");
      closeBtnEl.type = "button";
      closeBtnEl.className = "btn";
      closeBtnEl.textContent = "Close";
      closeBtnEl.addEventListener("click", closeModal);
      headEl.appendChild(titleEl);
      headEl.appendChild(closeBtnEl);

      var bodyEl = document.createElement("div");
      bodyEl.className = "icms-fs-modal__body";

      statusEl = document.createElement("div");
      statusEl.className = "icms-quick-modal__status";
      statusEl.hidden = true;
      bodyEl.appendChild(statusEl);

      var gridEl = document.createElement("div");
      gridEl.className = "icms-quick-modal__body";

      var formPanelEl = document.createElement("div");
      formPanelEl.className = "icms-quick-modal__panel";
      formTitleEl = document.createElement("h4");
      formTitleEl.className = "icms-quick-modal__heading";
      formEl = document.createElement("form");
      formFieldsEl = document.createElement("div");
      var formActionsEl = document.createElement("div");
      formActionsEl.className = "icms-row--sm";
      submitBtnEl = document.createElement("button");
      submitBtnEl.type = "submit";
      submitBtnEl.className = "btn btn-red";
      resetBtnEl = document.createElement("button");
      resetBtnEl.type = "button";
      resetBtnEl.className = "btn";
      resetBtnEl.textContent = "New";
      resetBtnEl.hidden = true;
      resetBtnEl.addEventListener("click", function () {
        setStatus("", false);
        renderForm(null);
        renderList();
      });
      formActionsEl.appendChild(submitBtnEl);
      formActionsEl.appendChild(resetBtnEl);
      formEl.appendChild(formFieldsEl);
      formEl.appendChild(formActionsEl);
      formPanelEl.appendChild(formTitleEl);
      formPanelEl.appendChild(formEl);

      var listPanelEl = document.createElement("div");
      listPanelEl.className = "icms-quick-modal__panel";
      var listHeadingEl = document.createElement("h4");
      listHeadingEl.className = "icms-quick-modal__heading";
      listHeadingEl.textContent = "Existing";
      listEl = document.createElement("div");
      listEl.className = "icms-quick-modal__list";
      listPanelEl.appendChild(listHeadingEl);
      listPanelEl.appendChild(listEl);

      gridEl.appendChild(formPanelEl);
      gridEl.appendChild(listPanelEl);
      bodyEl.appendChild(gridEl);

      modalEl.appendChild(headEl);
      modalEl.appendChild(bodyEl);
      document.body.appendChild(modalEl);

      formEl.addEventListener("submit", function (submitEvent) {
        submitEvent.preventDefault();
        var baseEndpoint = activeKind === "category" ? "/editorial/api/categories" : "/editorial/api/authors";
        var targetEndpoint = editingRecordUuid
          ? (baseEndpoint + "/" + encodeURIComponent(editingRecordUuid))
          : baseEndpoint;
        var formData = new window.FormData(formEl);
        if (activeKind === "category") {
          var activeCheck = formEl.querySelector('input[name="cat_active"]');
          formData.set("cat_active", (activeCheck && activeCheck.checked) ? "1" : "0");
        }
        var csrfToken = getCsrfToken();
        if (csrfToken) {
          formData.set("_csrf_token", csrfToken);
        }
        submitBtnEl.disabled = true;
        window.fetch(targetEndpoint, {
          method: "POST",
          headers: csrfToken ? { "X-CSRF-Token": csrfToken, Accept: "application/json" } : { Accept: "application/json" },
          body: formData
        })
          .then(function (resp) { return resp.json(); })
          .then(function (payload) {
            submitBtnEl.disabled = false;
            if (!payload || !payload.ok) {
              setStatus((payload && payload.error) || "Save failed.", true);
              return;
            }
            currentItems = activeKind === "category" ? (payload.categories || []) : (payload.authors || []);
            var savedRecord = activeKind === "category" ? payload.category : payload.author;
            var savedUuid = savedRecord ? (savedRecord.record_uuid || "") : "";
            syncPageSelects(currentItems, savedUuid);
            setStatus(editingRecordUuid ? "Saved changes." : "Created and selected.", false);
            renderForm(null);
            renderList();
          })
          .catch(function () {
            submitBtnEl.disabled = false;
            setStatus("Network error while saving.", true);
          });
      });

      document.addEventListener("keydown", function (keyEvent) {
        if (keyEvent.key === "Escape" && modalEl && !modalEl.hidden) {
          closeModal();
        }
      });

      return modalEl;
    }

    triggers.forEach(function (triggerEl) {
      triggerEl.addEventListener("click", function () {
        activeKind = triggerEl.getAttribute("data-icms-quick-modal") === "author" ? "author" : "category";
        activeTargetSelectName = triggerEl.getAttribute("data-target-select") || "";
        activeTriggerEl = triggerEl;
        ensureModal();
        titleEl.textContent = activeKind === "category" ? "Editorial Categories" : "Editorial Authors";
        modalEl.setAttribute("aria-label", titleEl.textContent);
        modalEl.hidden = false;
        fetchRecords();
      });
    });
  }


  function initDebugAgentsModal() {
    var openBtn = document.getElementById("icms-agents-open-btn");
    var modalEl = document.getElementById("icms-agents-modal");
    var formEl = document.getElementById("icms-agents-form");
    var textareaEl = document.getElementById("icms-agents-textarea");
    var statusEl = document.getElementById("icms-agents-status");
    var metaEl = document.getElementById("icms-agents-meta");
    var saveBtn = document.getElementById("icms-agents-save-btn");
    if (!openBtn || !modalEl || !formEl || !textareaEl) {
      return;
    }

    function setStatus(message, isError) {
      if (!statusEl) {
        return;
      }
      statusEl.textContent = message || "";
      statusEl.hidden = !message;
      statusEl.classList.toggle("is-error", Boolean(isError));
    }

    function closeModal() {
      modalEl.hidden = true;
      openBtn.focus();
    }

    function loadAgentsFile() {
      setStatus("Loading AGENTS.md...", false);
      if (saveBtn) {
        saveBtn.disabled = true;
      }
      window.fetch("/build-config/debug/agents-md", {
        headers: { Accept: "application/json" }
      })
        .then(function (resp) { return resp.json(); })
        .then(function (payload) {
          if (saveBtn) {
            saveBtn.disabled = false;
          }
          if (!payload || !payload.ok) {
            setStatus((payload && payload.error) || "Failed to load AGENTS.md.", true);
            return;
          }
          textareaEl.value = payload.content || "";
          if (metaEl) {
            metaEl.textContent = "AGENTS.md (" + (payload.bytes || 0) + " bytes)";
          }
          setStatus("", false);
          textareaEl.focus();
        })
        .catch(function () {
          if (saveBtn) {
            saveBtn.disabled = false;
          }
          setStatus("Network error while loading AGENTS.md.", true);
        });
    }

    openBtn.addEventListener("click", function () {
      modalEl.hidden = false;
      loadAgentsFile();
    });

    var closeBtns = modalEl.querySelectorAll('[data-icms-agents-close="1"]');
    for (var idx = 0; idx < closeBtns.length; idx += 1) {
      closeBtns[idx].addEventListener("click", closeModal);
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !modalEl.hidden) {
        closeModal();
      }
    });

    formEl.addEventListener("submit", function (submitEvent) {
      submitEvent.preventDefault();
      var csrfInput = formEl.querySelector('input[name="_csrf_token"]');
      var csrfToken = csrfInput ? csrfInput.value : "";
      var formData = new window.FormData(formEl);
      if (saveBtn) {
        saveBtn.disabled = true;
      }
      setStatus("Saving AGENTS.md...", false);
      window.fetch("/build-config/debug/agents-md", {
        method: "POST",
        headers: csrfToken ? { "X-CSRF-Token": csrfToken, Accept: "application/json" } : { Accept: "application/json" },
        body: formData
      })
        .then(function (resp) { return resp.json(); })
        .then(function (payload) {
          if (saveBtn) {
            saveBtn.disabled = false;
          }
          if (!payload || !payload.ok) {
            setStatus((payload && payload.error) || "Save failed.", true);
            return;
          }
          if (metaEl) {
            metaEl.textContent = "AGENTS.md (" + (payload.bytes || 0) + " bytes)";
          }
          setStatus("Saved root AGENTS.md (" + (payload.bytes || 0) + " bytes).", false);
        })
        .catch(function () {
          if (saveBtn) {
            saveBtn.disabled = false;
          }
          setStatus("Network error while saving AGENTS.md.", true);
        });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initAdminShell);
  } else {
    initAdminShell();
  }
})();
