/* TaxPrep Local Desktop App Controller */
(function () {
  const state = {
    lang: "en",
    returns: [],
    activeReturnId: null,
    input: null,
    calc1040: null,
    calcW4: null,
    calc1040es: null,
    calc4868: null,
    calc9465: null,
    documents: [],
    toolsData: {},
    activeSubtab: "f1040",
    activeTab: "personal",
    activeFaqFilter: "all",
    modalContext: null,
    supportedTaxYears: [2026, 2027],
    taxYearMeta: [],
    theme: "light",
    termsAccepted: true,
    lastBootPayload: null,
    appVersion: "1.3.26",
    appReleaseDate: "2026-12-15",
    appReleaseNotesEn: "",
    appReleaseNotesEs: "",
    storeUrl: "https://apps.microsoft.com/detail/9P1TG0PH7JL8",
    revealedSsns: {},
    locked: false,
    authEnabled: false,
    authUsername: "",
    pdfPickerFilter: "",
    individualFormsExpanded: false,
    individualFormsFilter: "all",
    inspectorTabFilter: "with_data",
    inspectorHideZero: true,
    inspectorCopiedKeys: new Set(),
    inspectorRevealedKeys: new Set(),
    pdfViewer: {
      docId: null,
      previewTarget: null,
      pageIndex: 0,
      pageCount: 1,
      zoom: 1.0,
      docked: true,
      minimized: false,
      fullscreen: false,
      cursorMode: "select",
      spacePanActive: false,
      hasTextLayer: false,
      textBoxes: [],
      selectedBoxText: "",
    },
  };

  let saveTimer = null;
  let toastTimer = null;
  let saveInFlight = false;
  let saveDirtyVersion = 0;
  let savedVersion = 0;
  let saveFlushPromise = null;
  const dirtyTabs = new Set(["vault", "personal", "income", "sch1_1a", "deductions", "inspector", "export"]);

  function t(key) {
    const dict = window.I18N[state.lang] || window.I18N.en;
    return dict[key] || window.I18N.en[key] || key;
  }

  function fmtMoney(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? "-" : "";
    const abs = Math.abs(n);
    const str = state.input && !state.input.round_whole_dollars
      ? abs.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : Math.round(abs).toLocaleString("en-US");
    return `${sign}$${str}`;
  }

  function escHtml(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg, actionOpt = null) {
    const el = document.getElementById("toast");
    if (!el) return;
    const msgEl = document.getElementById("toastMsg");
    const actBtn = document.getElementById("toastActionBtn");
    if (toastTimer) clearTimeout(toastTimer);
    if (msgEl) msgEl.textContent = msg;
    else el.textContent = msg;
    if (actBtn) {
      if (actionOpt && actionOpt.label && typeof actionOpt.onClick === "function") {
        actBtn.textContent = actionOpt.label;
        actBtn.onclick = () => {
          el.classList.add("hidden");
          if (toastTimer) {
            clearTimeout(toastTimer);
            toastTimer = null;
          }
          actionOpt.onClick();
        };
        actBtn.classList.remove("hidden");
      } else {
        actBtn.classList.add("hidden");
        actBtn.onclick = null;
      }
    }
    el.classList.remove("hidden");
    const ms = (actionOpt && Number(actionOpt.durationMs)) || 3200;
    toastTimer = setTimeout(() => {
      el.classList.add("hidden");
      toastTimer = null;
    }, ms);
  }

  async function copyTextReliable(text) {
    const str = String(text ?? "");
    let ok = false;
    try {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.set_clipboard_text) {
        const res = await window.pywebview.api.set_clipboard_text(str);
        if (res && res.ok) ok = true;
      }
    } catch (_) {}
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(str);
        ok = true;
      }
    } catch (_) {}
    return ok;
  }

  function hideAllFloatingTools() {
    [
      "toolsMenu",
      "floatingCalcWin",
      "floatingNotesWin",
      "floatingAdderWin",
      "floatingDatesWin",
      "floatingValidatorWin",
      "plannerModal",
      "floatingTextoDocxWin",
      "floatingAiWin",
    ].forEach((id) => document.getElementById(id)?.classList.add("hidden"));
    document.getElementById("btnOpenTools")?.setAttribute("aria-expanded", "false");
    document.body.classList.remove("tools-menu-open");
  }

  function clearProfileToolsStorage(returnId) {
    if (!returnId) return;
    [
      `taxprep_quick_notes_${returnId}`,
      `taxprep_adder_${returnId}`,
      `taxprep_pending_${returnId}`,
      `taxprep_textodocx_${returnId}`,
    ].forEach((k) => {
      try { localStorage.removeItem(k); } catch (_) {}
    });
  }

  let pendingConfirmDeleteAction = null;
  function closeConfirmDeleteModal() {
    pendingConfirmDeleteAction = null;
    document.getElementById("confirmDeleteModal")?.classList.add("hidden");
  }
  function openConfirmDeleteModal({ title, message, confirmLabel, onConfirm }) {
    const modal = document.getElementById("confirmDeleteModal");
    const titleEl = document.getElementById("confirmDeleteTitle");
    const msgEl = document.getElementById("confirmDeleteMessage");
    const confirmBtn = document.getElementById("btnConfirmDeleteAction");
    if (!modal || !onConfirm) return;
    if (titleEl) titleEl.textContent = title;
    if (msgEl) msgEl.textContent = message;
    if (confirmBtn) confirmBtn.textContent = confirmLabel;
    pendingConfirmDeleteAction = onConfirm;
    modal.classList.remove("hidden");
    document.getElementById("btnCancelConfirmDelete")?.focus();
  }

  function getByPath(obj, path) {
    return path.split(".").reduce((acc, k) => (acc ? acc[k] : undefined), obj);
  }

  function setByPath(obj, path, value) {
    const keys = path.split(".");
    let cur = obj;
    for (let i = 0; i < keys.length - 1; i++) {
      if (!cur[keys[i]]) cur[keys[i]] = {};
      cur = cur[keys[i]];
    }
    cur[keys[keys.length - 1]] = value;
  }

  function populateTaxYearSelects() {
    const years = (state.taxYearMeta && state.taxYearMeta.length)
      ? state.taxYearMeta
      : (state.supportedTaxYears || [2026, 2027]).map((y) => ({ tax_year: y, is_provisional: y > 2026 }));
    const provLabel = state.lang === "es" ? "Provisional" : "Provisional";
    ["taxYearSelect", "newProfileTaxYearSelect"].forEach((id) => {
      const sel = document.getElementById(id);
      if (!sel) return;
      const prev = sel.value;
      sel.innerHTML = "";
      years.forEach((meta) => {
        const opt = document.createElement("option");
        opt.value = String(meta.tax_year);
        opt.textContent = meta.is_provisional ? `${meta.tax_year} (${provLabel})` : String(meta.tax_year);
        sel.appendChild(opt);
      });
      if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
        sel.value = prev;
      }
    });
  }

  function getTaxYear() {
    return Number((state.input && state.input.tax_year) || 2026);
  }

  function updateDynamicYearLabels() {
    const yr = getTaxYear();
    const prevYr = yr - 1;
    const nextYr = yr + 1;
    const yearKeys = [
      "navSch1_1A",
      "sch1_1aTitle",
      "sch1aLiveHead",
      "inspectorTitle",
      "w4esTitle",
      "w4Head",
      "esHead",
      "exportTitle",
      "exportDesc",
      "pktTitle",
      "mainHomeUs",
      "mfsLivedApart",
      "w2Sub",
      "s1aDesc",
      "esDesc",
      "sch2Head",
      "estPaid26",
      "charity12f",
      "apply2027",
      "esPriorTax",
      "esPriorAgi",
      "esOverpay",
    ];
    yearKeys.forEach((k) => {
      document.querySelectorAll(`[data-i18n="${k}"]`).forEach((el) => {
        let txt = t(k);
        if (k === "apply2027") {
          txt = txt.replace(/2027/g, String(nextYr));
        } else if (k === "esPriorTax" || k === "esPriorAgi") {
          txt = txt.replace(/2025/g, String(prevYr));
        } else if (k === "esOverpay") {
          txt = txt.replace(/2025/g, String(prevYr)).replace(/2026/g, String(yr));
        } else {
          txt = txt.replace(/2026/g, String(yr));
        }
        el.textContent = txt;
      });
    });
    document.querySelectorAll("#tab-export .export-item h3").forEach((h3) => {
      if (!h3.dataset.baseTitle) h3.dataset.baseTitle = h3.textContent;
      h3.textContent = h3.dataset.baseTitle.replace(/2026/g, String(yr));
    });
  }

  function formatSsnValue(raw) {
    const d = String(raw || "").replace(/\D/g, "").slice(0, 9);
    if (d.length <= 3) return d;
    if (d.length <= 5) return `${d.slice(0, 3)}-${d.slice(3)}`;
    return `${d.slice(0, 3)}-${d.slice(3, 5)}-${d.slice(5)}`;
  }

  function formatPhoneValue(raw) {
    const d = String(raw || "").replace(/\D/g, "").slice(0, 10);
    if (d.length <= 3) return d;
    if (d.length <= 6) return `${d.slice(0, 3)}-${d.slice(3)}`;
    return `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}`;
  }

  function updateSpouseVisibility() {
    if (!state.input) return;
    const fs = state.input.filing_status || "single";
    const spouseCard = document.getElementById("spouseCard");
    if (spouseCard) {
      const needsSpouse = fs === "mfj" || fs === "mfs";
      spouseCard.classList.toggle("hidden", !needsSpouse);
    }
    const spouseSignBox = document.getElementById("spouseSignBox");
    const sigGrid = document.getElementById("signaturesGrid");
    const needsSpouseSign = fs === "mfj";
    if (spouseSignBox) spouseSignBox.classList.toggle("hidden", !needsSpouseSign);
    if (sigGrid) sigGrid.classList.toggle("single-col", !needsSpouseSign);
  }

  function syncThirdPartyDesigneeUi() {
    const fieldsGrid = document.getElementById("thirdPartyFieldsGrid");
    if (!fieldsGrid || !state.input) return;
    fieldsGrid.classList.toggle("hidden", !Boolean(state.input.third_party_designee));
  }

  function applyTheme() {
    const isDark = state.theme === "dark";
    const themeVal = isDark ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", themeVal);
    document.documentElement.style.backgroundColor = isDark ? "#0e1526" : "#eef2f7";
    try {
      window.localStorage.setItem("taxprep_theme", themeVal);
    } catch (_) {}
    const bLight = document.getElementById("btnSetThemeLight");
    const bDark = document.getElementById("btnSetThemeDark");
    if (bLight) bLight.classList.toggle("active", !isDark);
    if (bDark) bDark.classList.toggle("active", isDark);
    document.querySelectorAll(".terms-theme-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.theme === (isDark ? "dark" : "light"));
    });
  }

  function renderSettingsAuthStatus() {
    const lockBtn = document.getElementById("btnLockApp");
    if (lockBtn) lockBtn.classList.toggle("hidden", !state.authEnabled);
    const badge = document.getElementById("authStatusBadge");
    if (badge) {
      badge.className = state.authEnabled ? "pill parsed" : "pill";
      badge.textContent = state.authEnabled
        ? `${t("authStatusProtected")}: ${state.authUsername}`
        : t("authStatusOpen");
    }
    const currWrap = document.getElementById("authCurrentPassWrap");
    if (currWrap) currWrap.classList.toggle("hidden", !state.authEnabled);
    const disBtn = document.getElementById("btnDisableAuth");
    if (disBtn) disBtn.classList.toggle("hidden", !state.authEnabled);
  }

  function applySsnPrivacy() {
    document.querySelectorAll("[data-ssn-field]").forEach((inp) => {
      const sid = inp.dataset.ssnId || "";
      const revealed = Boolean(state.revealedSsns && state.revealedSsns[sid]);
      inp.type = revealed ? "text" : "password";
      const wrap = inp.closest(".ssn-input-wrap");
      const eyeBtn = wrap ? wrap.querySelector(".ssn-eye-btn") : null;
      if (eyeBtn) {
        eyeBtn.textContent = revealed ? "🙈" : "👁️";
        eyeBtn.title = t(revealed ? "hideSsnBtn" : "showSsnBtn");
      }
    });
  }

  function applyI18n() {
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    document.querySelectorAll("[data-tooltip-i18n]").forEach((el) => {
      el.setAttribute("data-tooltip", t(el.dataset.tooltipI18n));
    });
    document.querySelectorAll("[data-title-i18n]").forEach((el) => {
      el.setAttribute("title", t(el.dataset.titleI18n));
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.setAttribute("placeholder", t(el.dataset.i18nPlaceholder));
    });
    populateTaxYearSelects();
    updateDynamicYearLabels();
    applyTheme();
    const lEn = document.getElementById("btnSetLangEn");
    const lEs = document.getElementById("btnSetLangEs");
    if (lEn) lEn.classList.toggle("active", state.lang === "en");
    if (lEs) lEs.classList.toggle("active", state.lang === "es");
    document.querySelectorAll(".terms-lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === state.lang);
    });
    renderSettingsAuthStatus();
    updatePdfDockBtnLabel();
    const rn = document.getElementById("settingsReleaseNotes");
    if (rn) {
      rn.textContent = state.lang === "es" ? state.appReleaseNotesEs : state.appReleaseNotesEn;
    }
    if (state.termsAccepted && !state.locked && state.input) {
      renderAll();
    }
    if (typeof window.refreshAllToolsI18n === "function") {
      window.refreshAllToolsI18n();
    }
    renderIndividualFormsSection();
  }

  async function flushSaves() {
    if (saveInFlight && saveFlushPromise) return saveFlushPromise;
    saveInFlight = true;
    saveFlushPromise = (async () => {
      try {
        while (savedVersion < saveDirtyVersion) {
          if (!state.activeReturnId || !state.input) {
            savedVersion = saveDirtyVersion;
            break;
          }
          const targetVer = saveDirtyVersion;
          const resp = await window.pywebview.api.save_and_calculate(state.activeReturnId, state.input);
          savedVersion = targetVer;
          const hasNewerEdits = saveDirtyVersion !== targetVer;
          applyBundle(resp, { preserveLocalInput: hasNewerEdits });
        }
      } finally {
        saveInFlight = false;
        saveFlushPromise = null;
      }
    })();
    return saveFlushPromise;
  }

  function scheduleSave() {
    saveDirtyVersion += 1;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      flushSaves();
    }, 220);
  }

  async function saveImmediate() {
    clearTimeout(saveTimer);
    saveDirtyVersion += 1;
    await flushSaves();
  }

  function applyBundle(resp, opts = {}) {
    if (resp.returns) state.returns = resp.returns;
    const prevReturnId = state.activeReturnId;
    if (resp.active) {
      state.activeReturnId = resp.active.return.id;
      if (prevReturnId && prevReturnId !== state.activeReturnId) {
        state.individualFormsExpanded = false;
        state.individualFormsFilter = "all";
        state.inspectorCopiedKeys.clear();
        state.inspectorRevealedKeys.clear();
        if (state.pdfViewer && state.pdfViewer.previewTarget) {
          closeFloatingPdfViewer();
        }
      }
      if (!opts.preserveLocalInput) {
        state.input = resp.active.return.input;
      }
      state.calc1040 = resp.active.calc_1040;
      state.calcW4 = resp.active.calc_w4;
      state.calc1040es = resp.active.calc_1040es;
      state.calc4868 = resp.active.calc_4868;
      state.calc9465 = resp.active.calc_9465;
      state.documents = resp.active.documents || [];
      if (!opts.preserveLocalInput) {
        state.toolsData = (resp.active.tools_data && typeof resp.active.tools_data === "object")
          ? resp.active.tools_data
          : {};
      }
    }
    renderAll(!opts.preserveLocalInput && opts.forceAll, Boolean(opts.preserveLocalInput));
    if (!opts.preserveLocalInput) {
      syncNotesForActiveProfile();
      if (typeof syncProfileToolsState === "function") syncProfileToolsState();
    }
  }

  const _toolSaveTimers = {};
  function persistToolStateEncrypted(toolKey, payload, debounceMs = 240, legacyKey = "") {
    const rid = state.activeReturnId;
    if (!rid) return;
    if (!state.toolsData || typeof state.toolsData !== "object") state.toolsData = {};
    state.toolsData[toolKey] = payload;
    if (legacyKey) {
      try { localStorage.removeItem(legacyKey); } catch (_) {}
    }
    const doSave = () => {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.save_tool_state) {
        window.pywebview.api.save_tool_state(rid, toolKey, payload).catch(() => {});
      }
    };
    clearTimeout(_toolSaveTimers[toolKey]);
    if (debounceMs <= 0) {
      doSave();
    } else {
      _toolSaveTimers[toolKey] = setTimeout(doSave, debounceMs);
    }
  }

  function deleteToolStateEncrypted(toolKey, legacyKey = "") {
    const rid = state.activeReturnId;
    if (state.toolsData && typeof state.toolsData === "object") {
      delete state.toolsData[toolKey];
    }
    clearTimeout(_toolSaveTimers[toolKey]);
    if (legacyKey) {
      try { localStorage.removeItem(legacyKey); } catch (_) {}
    }
    if (rid && window.pywebview && window.pywebview.api && window.pywebview.api.delete_tool_state) {
      window.pywebview.api.delete_tool_state(rid, toolKey).catch(() => {});
    }
  }

  function readToolStateWithMigration(toolKey, legacyKey) {
    if (state.toolsData && Object.prototype.hasOwnProperty.call(state.toolsData, toolKey) && state.toolsData[toolKey] !== null) {
      if (legacyKey) {
        try { localStorage.removeItem(legacyKey); } catch (_) {}
      }
      return state.toolsData[toolKey];
    }
    if (legacyKey) {
      try {
        const raw = localStorage.getItem(legacyKey);
        if (raw) {
          const parsed = JSON.parse(raw);
          persistToolStateEncrypted(toolKey, parsed, 0, legacyKey);
          return parsed;
        }
      } catch (_) {}
    }
    return null;
  }

  function getNotesStorageKey() {
    return `taxprep_quick_notes_${state.activeReturnId || "default"}`;
  }

  function syncNotesForActiveProfile() {
    const titleEl = document.getElementById("toolsNotesTitle");
    const areaEl = document.getElementById("toolsNotesArea");
    if (!titleEl && !areaEl) return;
    let saved = { title: "", body: "" };
    const parsed = readToolStateWithMigration("notes", getNotesStorageKey());
    if (parsed && typeof parsed === "object") {
      saved.title = String(parsed.title || "");
      saved.body = String(parsed.body || "");
    }
    if (titleEl) titleEl.value = saved.title;
    if (areaEl) areaEl.value = saved.body;
  }

  function renderProfileSelect() {
    const sel = document.getElementById("profileSelect");
    sel.innerHTML = "";
    state.returns.forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r.id;
      const yr = String(r.tax_year || 2026);
      const baseName = String(r.profile_name || "").trim() || `${yr} Return`;
      opt.textContent = baseName.includes(yr) ? baseName : `${baseName} (${yr})`;
      opt.title = `${baseName} (${yr} • ${String(r.filing_status || "single").toUpperCase()})`;
      opt.selected = r.id === state.activeReturnId;
      sel.appendChild(opt);
    });
    const activeRet = state.returns.find((r) => r.id === state.activeReturnId);
    if (activeRet) {
      const yr = String(activeRet.tax_year || 2026);
      const baseName = String(activeRet.profile_name || "").trim() || `${yr} Return`;
      const disp = baseName.includes(yr) ? baseName : `${baseName} (${yr})`;
      sel.title = `${activeRet.profile_name} (${yr} • ${String(activeRet.filing_status || "single").toUpperCase()})`;
      const miniProf = document.getElementById("topbarMiniProfile");
      if (miniProf) miniProf.textContent = disp;
    }
    const badge = document.getElementById("activeTaxYearBadge");
    if (badge) {
      badge.textContent = "1040";
    }
  }

  function openIrsPaymentModal() {
    const yr = Number((state.input && state.input.tax_year) || 2026);
    const dueYr = yr + 1;
    const owed = state.calc1040 ? (state.calc1040.line_37_amount_owed || 0) : 0;
    const banner = document.getElementById("irsPayModalAmountBanner");
    if (banner) {
      banner.innerHTML = state.lang === "es"
        ? `<div><strong>Año Fiscal ${yr} • Saldo a Pagar: ${fmtMoney(owed)}</strong><div class="muted-sm" style="color:#7f1d1d;margin-top:2px;">Fecha límite normal para declarar y pagar: 15 de abril de ${dueYr}. Plazo máximo del Plan a Corto Plazo (180 días): ~12 de octubre de ${dueYr}.</div></div>`
        : `<div><strong>Tax Year ${yr} • Balance Due: ${fmtMoney(owed)}</strong><div class="muted-sm" style="color:#7f1d1d;margin-top:2px;">Standard IRS filing &amp; payment deadline: April 15, ${dueYr}. 180-day Short-Term Plan cutoff: ~October 12, ${dueYr}.</div></div>`;
    }
    document.getElementById("irsPaymentModal").classList.remove("hidden");
  }

  function renderKpisAndAlerts() {
    const c = state.calc1040;
    if (!c) return;
    document.getElementById("kpiTotalIncome").textContent = fmtMoney(c.line_9_total_income);
    document.getElementById("kpiAgi").textContent = fmtMoney(c.line_11a_agi);
    document.getElementById("kpiTaxable").textContent = fmtMoney(c.line_15_taxable_income);
    document.getElementById("kpiTax").textContent = fmtMoney(c.line_24c_total_tax_with_1062);
    document.getElementById("kpiPayments").textContent = fmtMoney(c.line_33_total_payments);

    const card = document.getElementById("kpiOutcomeCard");
    const lbl = document.getElementById("kpiOutcomeLabel");
    const val = document.getElementById("kpiOutcomeVal");
    const oweHelpBtn = document.getElementById("btnKpiPaymentHelp");
    const refundBankBtn = document.getElementById("btnKpiRefundBank");
    card.classList.remove("refund", "owe");
    if (c.line_37_amount_owed > 0) {
      card.classList.add("owe");
      lbl.textContent = t("outcomeOwe");
      val.textContent = fmtMoney(c.line_37_amount_owed);
      if (oweHelpBtn) oweHelpBtn.classList.remove("hidden");
      if (refundBankBtn) refundBankBtn.classList.add("hidden");
    } else {
      card.classList.add("refund");
      lbl.textContent = t("outcomeRefund");
      val.textContent = fmtMoney(c.line_35a_refund);
      if (oweHelpBtn) oweHelpBtn.classList.add("hidden");
      if (refundBankBtn) {
        if ((c.line_35a_refund || 0) > 0) {
          const hasBank = Boolean(
            state.input
            && String(state.input.routing_number || "").trim()
            && String(state.input.account_number || "").trim()
            && (state.input.account_type === "checking" || state.input.account_type === "savings")
          );
          refundBankBtn.textContent = t(hasBank ? "kpiRefundBankReadyLink" : "kpiRefundBankLink");
          refundBankBtn.classList.remove("hidden");
        } else {
          refundBankBtn.classList.add("hidden");
        }
      }
    }

    // Alerts
    const alerts = document.getElementById("alertsArea");
    alerts.innerHTML = "";
    if (c.line_37_amount_owed > 0) {
      const dOwe = document.createElement("div");
      dOwe.className = "alert-box alert-owe";
      const txtSpan = document.createElement("span");
      txtSpan.innerHTML = `<strong>💳 ${t("oweAlertTitle")} ${fmtMoney(c.line_37_amount_owed)}</strong> — ${t("oweAlertSummary")}`;
      const actBtn = document.createElement("button");
      actBtn.type = "button";
      actBtn.className = "btn-secondary btn-owe-help";
      actBtn.textContent = t("oweAlertBtn");
      actBtn.onclick = openIrsPaymentModal;
      dOwe.appendChild(txtSpan);
      dOwe.appendChild(actBtn);
      alerts.appendChild(dOwe);
    }
    (c.warnings || []).forEach((w) => {
      const d = document.createElement("div");
      d.className = "alert-box alert-warn";
      d.textContent = "⚠️ " + (w[state.lang] || w.en);
      alerts.appendChild(d);
    });
    (c.notes || []).forEach((n) => {
      const d = document.createElement("div");
      d.className = "alert-box alert-note";
      d.textContent = "ℹ️ " + (n[state.lang] || n.en);
      alerts.appendChild(d);
    });

    // Schedule 1-A Live Summary
    const s1a = c.schedule_1a;
    document.getElementById("badgeSch1ATotal").textContent = fmtMoney(s1a.line_44_total_additional_deductions);
    document.getElementById("s1aTipsVal").textContent = fmtMoney(s1a.line_15_tips_deduction);
    document.getElementById("s1aOtVal").textContent = fmtMoney(s1a.line_27_overtime_deduction);
    document.getElementById("s1aCarVal").textContent = fmtMoney(s1a.line_36_car_interest_deduction);
    document.getElementById("s1aSeniorVal").textContent = fmtMoney(s1a.line_43_senior_deduction);

    // Rate badge in Inspector
    const rb = document.getElementById("taxRateBadgeRow");
    if (rb) {
      rb.textContent = state.lang === "es"
        ? `Tasa Efectiva: ${c.effective_tax_rate_pct}%  |  Tramo Marginal: ${c.marginal_tax_bracket_pct}%`
        : `Effective Tax Rate: ${c.effective_tax_rate_pct}%  |  Marginal Bracket: ${c.marginal_tax_bracket_pct}%`;
    }

    // Standard vs Schedule A Comparison Badge
    const dcb = document.getElementById("dedComparisonBadge");
    if (dcb && c.schedule_a && c.std_ded_detail) {
      const sd = c.std_ded_detail;
      const saTotal = c.schedule_a.line_18_total_itemized || 0;
      const usingSchA = !!sd.is_itemizing;
      dcb.className = usingSchA ? "pill parsed" : "pill";
      dcb.textContent = state.lang === "es"
        ? `Estándar: ${fmtMoney(sd.standard_deduction)} | Sch A: ${fmtMoney(saTotal)} → ${usingSchA ? "Schedule A" : "Estándar"}`
        : `Standard: ${fmtMoney(sd.standard_deduction)} | Sch A: ${fmtMoney(saTotal)} → ${usingSchA ? "Schedule A" : "Standard"}`;
    }

    // Form 8962 / 1095-A Status Badge
    const ptcBadge = document.getElementById("f8962StatusBadge");
    if (ptcBadge && c.form_8962) {
      const f8 = c.form_8962;
      if (!f8.has_1095a) {
        ptcBadge.className = "pill";
        ptcBadge.textContent = state.lang === "es" ? "Sin 1095-A" : "No 1095-A";
      } else if (f8.line_27_excess_aptc_to_sch2_1a > 0) {
        ptcBadge.className = "pill warn";
        ptcBadge.textContent = `${f8.line_5_fpl_pct}% FPL → Sch 2 L.1a: ${fmtMoney(f8.line_27_excess_aptc_to_sch2_1a)}`;
      } else {
        ptcBadge.className = "pill parsed";
        ptcBadge.textContent = `${f8.line_5_fpl_pct}% FPL → Sch 3 L.9: ${fmtMoney(f8.line_26_net_ptc_to_sch3_9)}`;
      }
    }
  }

  function sanitizeDateValue(val) {
    const s = String(val || "").trim();
    if (!s) return "";
    // Clear partial/corrupted pre-1900 years (like "0002-02-27") so date picker opens in current era
    return /^0\d{3}-/.test(s) ? "" : s;
  }

  function isValidDateInputValue(val) {
    const s = String(val || "").trim();
    return s === "" || /^(19|20)\d{2}-\d{2}-\d{2}$/.test(s);
  }

  function syncSimpleInputs() {
    if (!state.input) return;
    document.querySelectorAll("[data-bind]").forEach((el) => {
      if (document.activeElement === el) return;
      const val = getByPath(state.input, el.dataset.bind);
      if (el.tagName === "SELECT") {
        const strVal = String(val ?? "");
        const hasOpt = Array.from(el.options).some((o) => o.value === strVal);
        if (hasOpt) {
          el.value = strVal;
        } else if (el.id === "w4Step2ModeSelect") {
          const fallbackMode = state.input.w4_two_jobs_only_checkbox ? "2c_checkbox" : "auto";
          el.value = fallbackMode;
          state.input.w4_step2_mode = fallbackMode;
        } else if (el.options.length > 0) {
          el.value = el.options[0].value;
        }
      } else {
        el.value = el.type === "date" ? sanitizeDateValue(val) : (val ?? "");
      }
    });
    document.querySelectorAll("[data-bind-num]").forEach((el) => {
      if (document.activeElement === el) return;
      const val = getByPath(state.input, el.dataset.bindNum);
      el.value = val ?? 0;
    });
    document.querySelectorAll("[data-bind-int]").forEach((el) => {
      if (document.activeElement === el) return;
      const val = getByPath(state.input, el.dataset.bindInt);
      if (el.tagName === "SELECT") {
        const strVal = String(val ?? "");
        const hasOpt = Array.from(el.options).some((o) => o.value === strVal);
        if (hasOpt) {
          el.value = strVal;
        } else if (el.id === "w4PayPeriodsSelect") {
          el.value = "26";
        } else if (el.options.length > 0) {
          el.value = el.options[0].value;
        }
      } else {
        el.value = val ?? 0;
      }
    });
    document.querySelectorAll("[data-bind-bool]").forEach((el) => {
      if (document.activeElement === el) return;
      const val = getByPath(state.input, el.dataset.bindBool);
      el.value = val ? "true" : "false";
    });
    document.querySelectorAll("[data-bind-check]").forEach((el) => {
      el.checked = Boolean(getByPath(state.input, el.dataset.bindCheck));
    });
    const remEl = document.getElementById("w4RemainingPeriodsInput");
    if (remEl && document.activeElement !== remEl) {
      const remVal = state.input.w4_remaining_pay_periods;
      remEl.value = (remVal === null || remVal === undefined) ? "" : String(remVal);
      remEl.placeholder = String(state.input.w4_pay_periods_per_year || 26);
    }
    syncAccountTypeUi();
    syncThirdPartyDesigneeUi();
  }

  function syncAccountTypeUi() {
    const val = (state.input && state.input.account_type) || "";
    document.querySelectorAll("#accountTypeGroup .acct-type-btn").forEach((btn) => {
      const active = btn.dataset.acctType === val;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", active ? "true" : "false");
      const box = btn.querySelector(".acct-box");
      if (box) box.textContent = active ? "☑" : "☐";
    });
  }

  function getImportedSourceSet(inp) {
    const importedSources = new Set();
    if (!inp) return importedSources;
    [
      inp.w2s,
      inp.form_1099_ints,
      inp.form_1099_divs,
      inp.form_1099_rs,
      inp.form_1099_necs,
      inp.form_1099_bs,
      inp.vehicle_loans,
      inp.form_1098_mortgages,
      inp.form_1095as,
    ].forEach((arr) => {
      (arr || []).forEach((row) => {
        if (row && row.source_file) importedSources.add(row.source_file);
      });
    });
    return importedSources;
  }

  function getDocImportStatus(doc, inp, importedSources) {
    if (!doc) return "pending";
    if (doc.parse_status === "generated_1040") return "generated_1040";
    if (
      doc.parse_status === "manual_reference" ||
      doc.parse_status === "reference" ||
      doc.doc_type === "TEXTODOCX" ||
      doc.doc_type === "NOTE"
    ) return "manual_reference";
    if (doc.doc_type === "1095-B" || doc.doc_type === "1095-C") return "info";
    if (doc.doc_type === "SSA-1099" && ((inp && inp.ssa_1099_box5_total) || 0) > 0) return "imported";
    const srcSet = importedSources || getImportedSourceSet(inp);
    if (srcSet.has(doc.original_filename) || srcSet.has(doc.saved_filename)) return "imported";
    const revSet = new Set((inp && inp.reviewed_vault_docs) || []);
    if (revSet.has(doc.id) || revSet.has(doc.original_filename) || revSet.has(doc.saved_filename)) return "reviewed";
    return "pending";
  }

  function renderVault() {
    const wrap = document.getElementById("vaultList");
    wrap.innerHTML = "";
    if (!state.documents.length) {
      wrap.innerHTML = `<div class="vault-empty-state">${t("vaultEmpty")}</div>`;
      return;
    }
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);
    const importedSources = getImportedSourceSet(state.input);

    state.documents.forEach((doc) => {
      const importStatus = getDocImportStatus(doc, state.input, importedSources);
      const card = document.createElement("div");
      card.className = `vault-card${importStatus === "pending" ? " vault-card-pending" : ""}`;
      card.dataset.docId = String(doc.id);
      card.dataset.importStatus = importStatus;
      const efEntries = Object.entries(doc.extracted_fields || {})
        .filter(([, v]) => v !== null && v !== undefined && typeof v !== "object")
        .slice(0, 5)
        .map(([k, v]) => `<div><span class="muted-sm">${k}:</span> <strong class="mono">${v}</strong></div>`)
        .join("");

      const isTextoDocx = doc.doc_type === "TEXTODOCX";
      const isRefOnly =
        doc.parse_status === "manual_reference" ||
        doc.parse_status === "reference" ||
        isTextoDocx ||
        doc.doc_type === "NOTE" ||
        Object.keys(doc.extracted_fields || {}).length === 0;
      const isGen1040 = doc.parse_status === "generated_1040";

      // Single unified status badge (zero duplicate/redundant pills)
      const statusBadgeHtml = isGen1040
        ? `<span class="pill parsed">✅ ${L("Generated (1040)", "Generado (1040)")}</span>`
        : (isTextoDocx
            ? `<span class="pill pill-reference">🔒 ${L("Encrypted PDF", "PDF Cifrado")}</span>`
            : (importStatus === "pending"
                ? `<span class="pill pill-pending">⚠️ ${L("Pending Import", "Sin importar")}</span>`
                : (importStatus === "imported"
                    ? `<span class="pill parsed">✅ ${L("Imported", "Importado")}</span>`
                    : (importStatus === "reviewed"
                        ? `<span class="pill pill-reviewed">✅ ${L("Reviewed (Manual)", "Revisado (Manual)")}</span>`
                        : (importStatus === "manual_reference"
                            ? `<span class="pill pill-reference">📄 ${L("Reference Only", "Solo Referencia")}</span>`
                            : `<span class="pill pill-info">ℹ️ ${L("Info Only", "Informativo")}</span>`)))));

      const bodySubHtml = isGen1040
        ? `${L("Form 1040 draft saved encrypted in Vault. Open to verify, then Save to PC.", "Borrador Form 1040 cifrado en Bóveda. Ábrelo para verificar y luego guárdalo en tu PC.")}`
        : (isTextoDocx
            ? `${L("Encrypted TextoDocx PDF saved in this profile's Vault.", "Documento TextoDocx guardado cifrado (PDF) en la Bóveda de este perfil.")}`
            : (isRefOnly
                ? `${L("Encrypted local reference PDF (manual entry).", "PDF de referencia local cifrado (entrada manual).")}`
                : (efEntries || `${L("Manual entry / attachment", "Entrada manual / adjunto")}`)));

      const cleanBtnLabel = (s) => String(s || "").replace(/^[\s\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F]+/gu, "").trim();
      const viewPdfLbl = escHtml(cleanBtnLabel(t("viewPdfBtn")));
      const savePcLbl = escHtml(cleanBtnLabel(t("saveToPcBtn")));
      const removeLbl = escHtml(t("removeBtn"));
      const eyeSvg = `<svg class="vault-act-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"></path><circle cx="12" cy="12" r="3"></circle></svg>`;
      const saveSvg = `<svg class="vault-act-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"></path><path d="m7 10 5 5 5-5"></path><path d="M4 20h16"></path></svg>`;
      const trashSvg = `<svg class="vault-act-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"></path><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"></path><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path><line x1="10" y1="11" x2="10" y2="17"></line><line x1="14" y1="11" x2="14" y2="17"></line></svg>`;

      const actionBtnsHtml = (isGen1040 || isRefOnly)
        ? `
          <div class="vault-actions-row">
            <button type="button" class="btn-primary btn-view-float vault-act-btn">${eyeSvg}<span>${viewPdfLbl}</span></button>
            <button type="button" class="btn-secondary btn-save-pc vault-act-btn">${saveSvg}<span>${savePcLbl}</span></button>
            <button type="button" class="btn-danger-sm btn-del-doc vault-del-icon-btn" title="${removeLbl}" aria-label="${removeLbl}">${trashSvg}</button>
          </div>
        `
        : `
          <button type="button" class="btn-primary btn-review-doc vault-review-full-btn">${escHtml(t("reviewApplyBtn"))}</button>
          <div class="vault-actions-row">
            <button type="button" class="btn-secondary btn-view-float vault-act-btn">${eyeSvg}<span>${viewPdfLbl}</span></button>
            <button type="button" class="btn-secondary btn-save-pc vault-act-btn">${saveSvg}<span>${savePcLbl}</span></button>
            <button type="button" class="btn-danger-sm btn-del-doc vault-del-icon-btn" title="${removeLbl}" aria-label="${removeLbl}">${trashSvg}</button>
          </div>
        `;

      const isOtherDoc = doc.doc_type === "OTHER";
      const retagTypes = [
        "W-2", "W-2G", "1099-INT", "1099-DIV", "1099-R", "1099-NEC", "1099-MISC",
        "1099-K", "1099-B", "1099-DA", "1099-G", "1099-SA", "SSA-1099",
        "1098", "1098-E", "1098-T", "1098-VLI", "1095-A", "1095-B", "1095-C",
      ];
      const docTypePillHtml = isOtherDoc
        ? `<select class="vault-retag-sel" aria-label="${escHtml(t("vaultRetagPlaceholder"))}">
            <option value="OTHER" selected>${escHtml(t("vaultRetagPlaceholder"))}</option>
            ${retagTypes.map((ft) => `<option value="${ft}">${ft}</option>`).join("")}
          </select>`
        : `<span class="pill">${escHtml(doc.doc_type)}</span>`;

      card.innerHTML = `
        <div>
          <div class="vault-card-head">
            ${docTypePillHtml}
            ${statusBadgeHtml}
          </div>
          <div class="vault-card-title">${escHtml(doc.original_filename)}</div>
          <div class="vault-card-meta">${(doc.size_bytes / 1024).toFixed(1)} KB</div>
          <div class="vault-card-body">${bodySubHtml}</div>
        </div>
        <div class="vault-card-actions">
          ${actionBtnsHtml}
        </div>
      `;
      const retagSel = card.querySelector(".vault-retag-sel");
      if (retagSel) {
        retagSel.onchange = async () => {
          const newType = retagSel.value;
          if (!newType || newType === "OTHER") return;
          try {
            const res = await window.pywebview.api.update_document_type(state.activeReturnId, doc.id, newType);
            if (res && Array.isArray(res.documents)) {
              state.documents = res.documents;
              syncFloatingPdfDocSelect();
              renderVault();
              renderReadinessChecklist();
              showToast(`${t("vaultRetaggedMsg")} (${newType})`);
            }
          } catch (err) {
            showToast(String(err?.message || err || "Error"));
          }
        };
      }
      card.querySelector(".btn-view-float").onclick = () => openFloatingPdfViewer(doc.id, { docked: true });
      const savePcBtn = card.querySelector(".btn-save-pc");
      if (savePcBtn) savePcBtn.onclick = () => saveDocumentToPc(doc.id);
      card.querySelector(".btn-del-doc").onclick = () => {
        openConfirmDeleteModal({
          title: t("confirmRemovePdfTitle"),
          message: t("confirmRemovePdfMsg").replace("{name}", doc.original_filename || "PDF"),
          confirmLabel: t("confirmRemovePdfBtn"),
          onConfirm: async () => {
            const res = await window.pywebview.api.delete_document(state.activeReturnId, doc.id);
            state.documents = res.documents || [];
            if (state.pdfViewer.docId === doc.id) {
              closeFloatingPdfViewer();
            }
            syncFloatingPdfDocSelect();
            renderVault();
            renderReadinessChecklist();
          },
        });
      };
      const revBtn = card.querySelector(".btn-review-doc");
      if (revBtn) revBtn.onclick = () => openExtractModal(doc);
      wrap.appendChild(card);
    });
    syncFloatingPdfDocSelect();
  }

  function makeFieldHtml(label, key, idx, listName, val, type = "text", step = "0.01") {
    const cleanVal = type === "date" ? sanitizeDateValue(val) : val;
    const vAttr = cleanVal === undefined || cleanVal === null ? "" : String(cleanVal).replace(/"/g, "&quot;");
    if (key === "ssn") {
      const sid = `${listName}-${idx}`;
      return `
        <div class="field">
          <label>${label}</label>
          <div class="ssn-input-wrap">
            <input type="password" maxlength="11" data-ssn-field="1" data-ssn-id="${sid}" value="${vAttr}"
              data-list="${listName}" data-idx="${idx}" data-field="${key}" />
            <button type="button" class="ssn-eye-btn" data-ssn-toggle="${sid}" title="${t("showSsnBtn")}">👁️</button>
          </div>
        </div>
      `;
    }
    const extraAttr = type === "number"
      ? `step="${step}"`
      : (type === "date" ? 'min="1900-01-01" max="2099-12-31"' : "");
    return `
      <div class="field">
        <label>${label}</label>
        <input type="${type}" ${extraAttr} value="${vAttr}"
          data-list="${listName}" data-idx="${idx}" data-field="${key}" />
      </div>
    `;
  }

  function isEditingInside(el) {
    const active = document.activeElement;
    return Boolean(el && active && el.contains(active) && !active.dataset.remove);
  }

  function renderRepeaters() {
    if (!state.input) return;
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);

    // 1. Dependents
    const depEl = document.getElementById("dependentsList");
    const deps = state.input.dependents || [];
    if (!isEditingInside(depEl)) {
      depEl.innerHTML = deps.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      deps.forEach((d, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        const summary = (state.calc1040 && state.calc1040.dependent_summary[idx]) || {};
        const badge = summary.ctc ? "CTC $2,200" : (summary.odc ? "ODC $500" : "");
        box.innerHTML = `
          <div class="rep-item-head">
            <span>#${idx + 1} ${[d.first_name, d.last_name, d.second_last_name].filter(Boolean).join(" ")} ${badge ? `<span class="pill parsed">${badge}</span>` : ""}</span>
            <button class="btn-danger-sm" data-remove="dependents" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            ${makeFieldHtml(t("firstName"), "first_name", idx, "dependents", d.first_name)}
            ${makeFieldHtml(t("lastName"), "last_name", idx, "dependents", d.last_name)}
            ${makeFieldHtml(t("secondLastName"), "second_last_name", idx, "dependents", d.second_last_name)}
            ${makeFieldHtml("SSN", "ssn", idx, "dependents", d.ssn)}
            ${makeFieldHtml(L("Relationship", "Parentesco"), "relationship", idx, "dependents", d.relationship)}
            ${makeFieldHtml(t("dobLbl"), "dob", idx, "dependents", d.dob, "date")}
            ${makeFieldHtml(L("Months in US (EIC)", "Meses en EE.UU. (EIC)"), "months_lived_in_us_2026", idx, "dependents", d.months_lived_in_us_2026 ?? 12, "number", "1")}
            <div class="field check-stack">
              <label><input type="checkbox" ${d.has_valid_ssn ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="has_valid_ssn" /> ${L("Valid SSN", "SSN Válido")}</label>
              <label><input type="checkbox" ${d.lived_with_taxpayer_more_than_half_2026 ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="lived_with_taxpayer_more_than_half_2026" /> ${L("Lived > 1/2 yr", "Vivió > 1/2 año")}</label>
              <label><input type="checkbox" ${d.qualifies_eic ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="qualifies_eic" /> ${L("Qualifies EIC", "Califica EIC")}</label>
            </div>
            <div class="field check-stack">
              <label><input type="checkbox" ${d.full_time_student ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="full_time_student" /> ${L("Full-time student (4a)", "Estudiante 19–23 (4a)")}</label>
              <label><input type="checkbox" ${d.permanently_totally_disabled ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="permanently_totally_disabled" /> ${L("Perm. disabled (4b)", "Discap. perm. (4b)")}</label>
              <label><input type="checkbox" ${d.is_us_citizen_national_resident ? "checked" : ""} data-list-chk="dependents" data-idx="${idx}" data-field="is_us_citizen_national_resident" /> ${L("US Citizen/Res", "Ciudadano/Res. EE.UU.")}</label>
            </div>
          </div>
        `;
        depEl.appendChild(box);
      });
    }

    // 2. W-2s
    const w2El = document.getElementById("w2List");
    const w2s = state.input.w2s || [];
    if (!isEditingInside(w2El)) {
      w2El.innerHTML = w2s.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      w2s.forEach((w, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>W-2 #${idx + 1}: ${w.employer_name || L("Employer", "Empleador")}</span>
            <button class="btn-danger-sm" data-remove="w2s" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            <div class="field">
              <label>${L("Owner", "Titular")}</label>
              <select data-list="w2s" data-idx="${idx}" data-field="owner">
                <option value="taxpayer" ${w.owner === "taxpayer" ? "selected" : ""}>${L("Taxpayer", "Contribuyente")}</option>
                <option value="spouse" ${w.owner === "spouse" ? "selected" : ""}>${L("Spouse", "Cónyuge")}</option>
              </select>
            </div>
            ${makeFieldHtml(L("Employer Name", "Nombre del Empleador"), "employer_name", idx, "w2s", w.employer_name)}
            ${makeFieldHtml(L("Employer EIN", "EIN del Empleador"), "employer_ein", idx, "w2s", w.employer_ein)}
            ${makeFieldHtml(L("Box 1 Wages", "Casilla 1 Salarios"), "wages_box1", idx, "w2s", w.wages_box1, "number")}
            ${makeFieldHtml(L("Box 2 Fed Withheld", "Casilla 2 Retención Fed."), "fed_withheld_box2", idx, "w2s", w.fed_withheld_box2, "number")}
            ${makeFieldHtml(L("Box 4 SS Tax", "Casilla 4 Imp. Seg. Social"), "ss_tax_box4", idx, "w2s", w.ss_tax_box4, "number")}
            ${makeFieldHtml(L("Box 5 Medicare Wages", "Casilla 5 Salario Medicare"), "medicare_wages_box5", idx, "w2s", w.medicare_wages_box5, "number")}
            ${makeFieldHtml(L("Box 12 Code TP (Tips)", "Casilla 12 Cód. TP (Propinas)"), "qualified_tips_tp", idx, "w2s", w.qualified_tips_tp, "number")}
            ${makeFieldHtml(L("Box 12 Code TT (Overtime)", "Casilla 12 Cód. TT (Horas Extra)"), "qualified_overtime_tt", idx, "w2s", w.qualified_overtime_tt, "number")}
            ${makeFieldHtml(L("Box 12 Code II (Medicaid)", "Casilla 12 Cód. II (Medicaid)"), "medicaid_waiver_ii", idx, "w2s", w.medicaid_waiver_ii, "number")}
            ${makeFieldHtml(L("Box 12 Code Q (Combat)", "Casilla 12 Cód. Q (Combate)"), "combat_pay_q", idx, "w2s", w.combat_pay_q, "number")}
            <div class="field check-stack">
              <label><input type="checkbox" ${w.retirement_plan_box13 ? "checked" : ""} data-list-chk="w2s" data-idx="${idx}" data-field="retirement_plan_box13" /> ${L("Box 13 Retirement", "Casilla 13 Plan Retiro")}</label>
              <label><input type="checkbox" ${w.statutory_employee_box13 ? "checked" : ""} data-list-chk="w2s" data-idx="${idx}" data-field="statutory_employee_box13" /> ${L("Box 13 Statutory", "Casilla 13 Estatutario")}</label>
            </div>
          </div>
        `;
        w2El.appendChild(box);
      });
    }

    // 3. 1099-NEC / MISC / K
    const necEl = document.getElementById("necList");
    const necs = state.input.form_1099_necs || [];
    if (!isEditingInside(necEl)) {
      necEl.innerHTML = necs.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      necs.forEach((n, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>${n.form_type} #${idx + 1}: ${n.payer_name || n.business_name || L("Payer", "Pagador")}</span>
            <button class="btn-danger-sm" data-remove="form_1099_necs" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            <div class="field">
              <label>${L("Form Type", "Tipo de Formulario")}</label>
              <select data-list="form_1099_necs" data-idx="${idx}" data-field="form_type">
                <option value="1099-NEC" ${n.form_type === "1099-NEC" ? "selected" : ""}>1099-NEC</option>
                <option value="1099-MISC" ${n.form_type === "1099-MISC" ? "selected" : ""}>1099-MISC</option>
                <option value="1099-K" ${n.form_type === "1099-K" ? "selected" : ""}>1099-K</option>
              </select>
            </div>
            ${makeFieldHtml(L("Payer / Business", "Pagador / Negocio"), "payer_name", idx, "form_1099_necs", n.payer_name)}
            ${makeFieldHtml(L("Payer TIN", "TIN del Pagador"), "payer_tin", idx, "form_1099_necs", n.payer_tin)}
            ${makeFieldHtml(L("Gross Income", "Ingreso Bruto"), "nonemployee_comp_or_gross", idx, "form_1099_necs", n.nonemployee_comp_or_gross, "number")}
            ${makeFieldHtml(L("Schedule C Expenses", "Gastos Schedule C"), "other_expenses", idx, "form_1099_necs", n.other_expenses, "number")}
            ${makeFieldHtml(L("Fed Tax Withheld", "Retención Federal"), "fed_withheld", idx, "form_1099_necs", n.fed_withheld, "number")}
            ${makeFieldHtml(L("Qualified Tips", "Propinas Calificadas"), "qualified_tips", idx, "form_1099_necs", n.qualified_tips, "number")}
            ${makeFieldHtml(L("1099-K Personal Loss", "Pérdida Personal 1099-K"), "is_personal_item_loss_or_error_1099k", idx, "form_1099_necs", n.is_personal_item_loss_or_error_1099k, "number")}
          </div>
        `;
        necEl.appendChild(box);
      });
    }

    // 4. 1099-INT
    const intEl = document.getElementById("intList");
    const ints = state.input.form_1099_ints || [];
    if (!isEditingInside(intEl)) {
      intEl.innerHTML = ints.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      ints.forEach((item, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>1099-INT #${idx + 1}: ${item.payer_name || L("Bank", "Banco")}</span>
            <button class="btn-danger-sm" data-remove="form_1099_ints" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-3">
            ${makeFieldHtml(L("Payer", "Pagador / Banco"), "payer_name", idx, "form_1099_ints", item.payer_name)}
            ${makeFieldHtml(L("Box 1 Interest", "Casilla 1 Intereses"), "interest_box1", idx, "form_1099_ints", item.interest_box1, "number")}
            ${makeFieldHtml(L("Box 8 Tax-Exempt", "Casilla 8 Exento de Imp."), "tax_exempt_interest_box8", idx, "form_1099_ints", item.tax_exempt_interest_box8, "number")}
            ${makeFieldHtml(L("Box 2 Penalty", "Casilla 2 Penalidad"), "early_withdrawal_penalty_box2", idx, "form_1099_ints", item.early_withdrawal_penalty_box2, "number")}
            ${makeFieldHtml(L("Box 4 Withheld", "Casilla 4 Retención Fed."), "fed_withheld_box4", idx, "form_1099_ints", item.fed_withheld_box4, "number")}
            ${makeFieldHtml(L("Box 6 Foreign Tax", "Casilla 6 Imp. Extranjero"), "foreign_tax_paid_box6", idx, "form_1099_ints", item.foreign_tax_paid_box6, "number")}
          </div>
        `;
        intEl.appendChild(box);
      });
    }

    // 5. 1099-DIV
    const divEl = document.getElementById("divList");
    const divs = state.input.form_1099_divs || [];
    if (!isEditingInside(divEl)) {
      divEl.innerHTML = divs.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      divs.forEach((item, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>1099-DIV #${idx + 1}: ${item.payer_name || L("Broker", "Corredor")}</span>
            <button class="btn-danger-sm" data-remove="form_1099_divs" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-3">
            ${makeFieldHtml(L("Payer", "Pagador / Corredor"), "payer_name", idx, "form_1099_divs", item.payer_name)}
            ${makeFieldHtml(L("Box 1a Ordinary Div", "Casilla 1a Div. Ordinarios"), "ordinary_dividends_box1a", idx, "form_1099_divs", item.ordinary_dividends_box1a, "number")}
            ${makeFieldHtml(L("Box 1b Qualified Div", "Casilla 1b Div. Calificados"), "qualified_dividends_box1b", idx, "form_1099_divs", item.qualified_dividends_box1b, "number")}
            ${makeFieldHtml(L("Box 2a Cap Gain Dist", "Casilla 2a Dist. Gan. Capital"), "capital_gain_dist_box2a", idx, "form_1099_divs", item.capital_gain_dist_box2a, "number")}
            ${makeFieldHtml(L("Box 4 Withheld", "Casilla 4 Retención Fed."), "fed_withheld_box4", idx, "form_1099_divs", item.fed_withheld_box4, "number")}
            ${makeFieldHtml(L("Box 7 Foreign Tax", "Casilla 7 Imp. Extranjero"), "foreign_tax_paid_box7", idx, "form_1099_divs", item.foreign_tax_paid_box7, "number")}
          </div>
        `;
        divEl.appendChild(box);
      });
    }

    // 6. 1099-R
    const rEl = document.getElementById("rList");
    const rs = state.input.form_1099_rs || [];
    if (!isEditingInside(rEl)) {
      rEl.innerHTML = rs.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      rs.forEach((r, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>1099-R #${idx + 1}: ${r.payer_name || L("Custodian", "Custodio")}</span>
            <button class="btn-danger-sm" data-remove="form_1099_rs" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            ${makeFieldHtml(L("Payer", "Institución / Pagador"), "payer_name", idx, "form_1099_rs", r.payer_name)}
            ${makeFieldHtml(L("Box 1 Gross Dist", "Casilla 1 Distribución Bruta"), "gross_distribution_box1", idx, "form_1099_rs", r.gross_distribution_box1, "number")}
            ${makeFieldHtml(L("Box 2a Taxable Amt", "Casilla 2a Monto Tributable"), "taxable_amount_box2a", idx, "form_1099_rs", r.taxable_amount_box2a, "number")}
            ${makeFieldHtml(L("Box 4 Withheld", "Casilla 4 Retención Fed."), "fed_withheld_box4", idx, "form_1099_rs", r.fed_withheld_box4, "number")}
            ${makeFieldHtml(L("Box 7 Code", "Casilla 7 Código"), "dist_code_box7", idx, "form_1099_rs", r.dist_code_box7)}
            <div class="field check-stack">
              <label><input type="checkbox" ${r.is_ira ? "checked" : ""} data-list-chk="form_1099_rs" data-idx="${idx}" data-field="is_ira" /> ${L("IRA/SEP/SIMPLE (Line 4)", "IRA/SEP/SIMPLE (Línea 4)")}</label>
              <label><input type="checkbox" ${r.is_rollover ? "checked" : ""} data-list-chk="form_1099_rs" data-idx="${idx}" data-field="is_rollover" /> ${L("Rollover", "Reinversión (Rollover)")}</label>
            </div>
            <div class="field check-stack">
              <label><input type="checkbox" ${r.early_distribution_subject_to_10pct ? "checked" : ""} data-list-chk="form_1099_rs" data-idx="${idx}" data-field="early_distribution_subject_to_10pct" /> ${L("Early 10% Tax (Sch 2 L.5)", "Imp. 10% Retiro Anticipado")}</label>
            </div>
          </div>
        `;
        rEl.appendChild(box);
      });
    }

    // 7. Vehicle Loans (Schedule 1-A Part IV)
    const vEl = document.getElementById("vehicleList");
    const vs = state.input.vehicle_loans || [];
    if (!isEditingInside(vEl)) {
      vEl.innerHTML = vs.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      vs.forEach((v, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>${L("Vehicle", "Vehículo")} #${idx + 1}: ${v.vin || "VIN"}</span>
            <button class="btn-danger-sm" data-remove="vehicle_loans" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            ${makeFieldHtml(L("17-Char VIN", "VIN (17 Caracteres)"), "vin", idx, "vehicle_loans", v.vin)}
            ${makeFieldHtml(L("1098-VLI Interest Paid", "Interés Pagado 1098-VLI"), "interest_paid_1098vli", idx, "vehicle_loans", v.interest_paid_1098vli, "number")}
            ${makeFieldHtml(L("Deducted on Sch C/E/F", "Deducido en Sch C/E/F"), "deducted_elsewhere", idx, "vehicle_loans", v.deducted_elsewhere, "number")}
            <div class="field check-stack">
              <label><input type="checkbox" ${v.original_use_with_taxpayer ? "checked" : ""} data-list-chk="vehicle_loans" data-idx="${idx}" data-field="original_use_with_taxpayer" /> ${L("New Vehicle (Orig. Use)", "Vehículo Nuevo (Uso Orig.)")}</label>
              <label><input type="checkbox" ${v.final_assembly_in_us ? "checked" : ""} data-list-chk="vehicle_loans" data-idx="${idx}" data-field="final_assembly_in_us" /> ${L("Final Assembly in U.S.", "Ensamblaje Final en EE.UU.")}</label>
            </div>
          </div>
        `;
        vEl.appendChild(box);
      });
    }

    // 8. Form 1098 Mortgages (Schedule A)
    const mEl = document.getElementById("mortgage1098List");
    if (mEl && !isEditingInside(mEl)) {
      const ms = state.input.form_1098_mortgages || [];
      mEl.innerHTML = ms.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      ms.forEach((m, idx) => {
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>Form 1098 #${idx + 1}: ${m.lender_name || L("Mortgage Lender", "Banco Hipotecario")}</span>
            <button class="btn-danger-sm" data-remove="form_1098_mortgages" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            ${makeFieldHtml(L("Lender Name", "Nombre del Banco/Acreedor"), "lender_name", idx, "form_1098_mortgages", m.lender_name)}
            ${makeFieldHtml(L("Lender TIN", "TIN del Banco"), "lender_tin", idx, "form_1098_mortgages", m.lender_tin)}
            ${makeFieldHtml(L("Box 1 Mortgage Interest", "Casilla 1 Interés Hipotecario"), "mortgage_interest_box1", idx, "form_1098_mortgages", m.mortgage_interest_box1, "number")}
            ${makeFieldHtml(L("Box 2 Outstanding Principal", "Casilla 2 Principal Pendiente"), "outstanding_principal_box2", idx, "form_1098_mortgages", m.outstanding_principal_box2, "number")}
            ${makeFieldHtml(L("Box 3 Origination Date", "Casilla 3 Fecha Originación"), "origination_date_box3", idx, "form_1098_mortgages", m.origination_date_box3, "date")}
            ${makeFieldHtml(L("Box 4 Refunded Interest", "Casilla 4 Interés Reembolsado"), "refund_of_overpaid_interest_box4", idx, "form_1098_mortgages", m.refund_of_overpaid_interest_box4, "number")}
            ${makeFieldHtml(L("Box 5 Mortgage Ins. (PMI)", "Casilla 5 Seguro Hipoteca (PMI)"), "mortgage_insurance_premiums_box5", idx, "form_1098_mortgages", m.mortgage_insurance_premiums_box5, "number")}
            ${makeFieldHtml(L("Box 6 Points Paid", "Casilla 6 Puntos Pagados"), "points_paid_box6", idx, "form_1098_mortgages", m.points_paid_box6, "number")}
            ${makeFieldHtml(L("Box 10 Property Taxes (Escrow)", "Casilla 10 Imp. Propiedad"), "property_taxes_box10", idx, "form_1098_mortgages", m.property_taxes_box10, "number")}
            <div class="field check-stack">
              <label><input type="checkbox" ${m.all_used_to_buy_build_improve ? "checked" : ""} data-list-chk="form_1098_mortgages" data-idx="${idx}" data-field="all_used_to_buy_build_improve" /> ${L("Used to Buy/Build/Improve Home", "Usado p/ Comprar/Construir/Mejorar")}</label>
            </div>
          </div>
        `;
        mEl.appendChild(box);
      });
    }

    // 9. Form 1095-A Marketplace Statements (Form 8962)
    const m1095El = document.getElementById("f1095aList");
    if (m1095El && !isEditingInside(m1095El)) {
      const f1095s = state.input.form_1095as || [];
      m1095El.innerHTML = f1095s.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      const monthLbls = esLang
        ? ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
        : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      f1095s.forEach((f, idx) => {
        const rows = f.monthly_rows || Array.from({ length: 12 }, () => ({ a: 0, b: 0, c: 0 }));
        const box = document.createElement("div");
        box.className = "rep-item";
        const monthRowsHtml = monthLbls.map((ml, mIdx) => {
          const r = rows[mIdx] || { a: 0, b: 0, c: 0 };
          return `
            <tr>
              <td class="mono" style="padding:3px 6px">${ml}</td>
              <td style="padding:2px 4px"><input type="number" step="0.01" style="padding:4px 6px;width:100%" value="${r.a || 0}" data-mkt-idx="${idx}" data-mkt-m="${mIdx}" data-mkt-col="a" /></td>
              <td style="padding:2px 4px"><input type="number" step="0.01" style="padding:4px 6px;width:100%" value="${r.b || 0}" data-mkt-idx="${idx}" data-mkt-m="${mIdx}" data-mkt-col="b" /></td>
              <td style="padding:2px 4px"><input type="number" step="0.01" style="padding:4px 6px;width:100%" value="${r.c || 0}" data-mkt-idx="${idx}" data-mkt-m="${mIdx}" data-mkt-col="c" /></td>
            </tr>
          `;
        }).join("");
        box.innerHTML = `
          <div class="rep-item-head">
            <span>Form 1095-A #${idx + 1}: ${f.policy_number || L("Policy", "Póliza")}</span>
            <div class="btn-row">
              <button type="button" class="btn-secondary btn-copy-jan-1095" data-mkt-copy="${idx}" style="padding:3px 8px;font-size:11px">${L("Copy Jan → All 12 mo", "Copiar Ene → 12 meses")}</button>
              <button class="btn-danger-sm" data-remove="form_1095as" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
            </div>
          </div>
          <div class="form-grid cols-3" style="margin-bottom:8px">
            ${makeFieldHtml(L("Policy Number", "Número de Póliza"), "policy_number", idx, "form_1095as", f.policy_number)}
            ${makeFieldHtml(L("Marketplace ID", "ID del Mercado (Marketplace)"), "marketplace_id", idx, "form_1095as", f.marketplace_id)}
            ${makeFieldHtml(L("Coverage Start Date", "Fecha Inicio Cobertura"), "coverage_start_date", idx, "form_1095as", f.coverage_start_date)}
          </div>
          <table class="ledger-table" style="font-size:12px">
            <thead>
              <tr>
                <th style="width:60px">${L("Month", "Mes")}</th>
                <th>${L("Col A (Enrollment Prem.)", "Col A (Prima Mensual)")}</th>
                <th>${L("Col B (SLCSP Prem.)", "Col B (Prima Ref. SLCSP)")}</th>
                <th>${L("Col C (Advance PTC)", "Col C (Crédito Adelantado)")}</th>
              </tr>
            </thead>
            <tbody>${monthRowsHtml}</tbody>
          </table>
        `;
        m1095El.appendChild(box);
      });
      m1095El.querySelectorAll(".btn-copy-jan-1095").forEach((btn) => {
        btn.onclick = () => {
          const idx = Number(btn.dataset.mktCopy);
          const item = (state.input.form_1095as || [])[idx];
          if (!item || !item.monthly_rows || !item.monthly_rows[0]) return;
          const jan = item.monthly_rows[0];
          item.monthly_rows = Array.from({ length: 12 }, () => ({ a: Number(jan.a) || 0, b: Number(jan.b) || 0, c: Number(jan.c) || 0 }));
          saveImmediate();
        };
      });
    }

    // 10. Form 1099-B Stocks / Crypto Sales (Schedule D)
    const bEl = document.getElementById("f1099bList");
    if (bEl && !isEditingInside(bEl)) {
      const bs = state.input.form_1099_bs || [];
      bEl.innerHTML = bs.length ? "" : `<div class="muted-sm">${t("noItems")}</div>`;
      bs.forEach((b, idx) => {
        const net = (Number(b.proceeds) || 0) - (Number(b.cost_basis) || 0) + (Number(b.wash_sale_adj) || 0);
        const box = document.createElement("div");
        box.className = "rep-item";
        box.innerHTML = `
          <div class="rep-item-head">
            <span>1099-B #${idx + 1}: ${b.description || b.payer_name || L("Sale", "Venta")} <span class="pill ${net >= 0 ? "parsed" : "warn"}">${fmtMoney(net)}</span></span>
            <button class="btn-danger-sm" data-remove="form_1099_bs" data-idx="${idx}">🗑️ ${t("removeBtn")}</button>
          </div>
          <div class="form-grid cols-4">
            ${makeFieldHtml(L("Broker / Payer", "Corredor / Plataforma"), "payer_name", idx, "form_1099_bs", b.payer_name)}
            ${makeFieldHtml(L("Asset Description", "Descripción (ej. AAPL, BTC)"), "description", idx, "form_1099_bs", b.description)}
            ${makeFieldHtml(L("Date Acquired (8949)", "Fecha Compra (8949)"), "date_acquired", idx, "form_1099_bs", b.date_acquired || "")}
            ${makeFieldHtml(L("Date Sold (8949)", "Fecha Venta (8949)"), "date_sold", idx, "form_1099_bs", b.date_sold || "")}
            <div class="field">
              <label>${L("Holding Term", "Plazo")}</label>
              <select data-list="form_1099_bs" data-idx="${idx}" data-field="term">
                <option value="short" ${b.term !== "long" ? "selected" : ""}>${L("Short-Term (≤1 yr)", "Corto Plazo (≤1 año)")}</option>
                <option value="long" ${b.term === "long" ? "selected" : ""}>${L("Long-Term (>1 yr)", "Largo Plazo (>1 año)")}</option>
              </select>
            </div>
            ${makeFieldHtml(L("Proceeds (1d)", "Producto Venta (1d)"), "proceeds", idx, "form_1099_bs", b.proceeds, "number")}
            ${makeFieldHtml(L("Cost Basis (1e)", "Costo Base (1e)"), "cost_basis", idx, "form_1099_bs", b.cost_basis, "number")}
            ${makeFieldHtml(L("Wash Sale Disallowed (1g)", "Ajuste Wash Sale (1g)"), "wash_sale_adj", idx, "form_1099_bs", b.wash_sale_adj, "number")}
            ${makeFieldHtml(L("8949 Adj. Code (f)", "Cód. Ajuste 8949 (f)"), "adj_code", idx, "form_1099_bs", b.adj_code || "")}
            ${makeFieldHtml(L("Box 4 Fed Withheld", "Casilla 4 Retención Fed."), "fed_withheld_box4", idx, "form_1099_bs", b.fed_withheld_box4, "number")}
            <div class="field check-stack">
              <label><input type="checkbox" ${b.basis_reported_to_irs !== false ? "checked" : ""} data-list-chk="form_1099_bs" data-idx="${idx}" data-field="basis_reported_to_irs" /> ${L("Basis Reported to IRS", "Base Reportada al IRS")}</label>
            </div>
          </div>
        `;
        bEl.appendChild(box);
      });
    }
  }

  function renderInspector() {
    const c = state.calc1040;
    if (!c) return;
    const yr = getTaxYear();
    const prevYr = yr - 1;
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);
    const sa = c.schedule_a || {};
    const sc = c.schedule_c || {};
    const sd = c.schedule_d || {};
    const sse = c.schedule_se || {};
    const f8 = c.form_8962 || {};
    const s1 = c.schedule_1;
    const s1a = c.schedule_1a;
    const s2 = c.schedule_2;
    const s3 = c.schedule_3;

    const maps = {
      f1040: [
        ["1a", L("Total amount from Form(s) W-2, box 1", "Total de salarios en Form(s) W-2, casilla 1"), c.line_1a_w2_wages],
        ["1b–1h", L("Other Form 1040 Line 1 wages, tips, Medicaid waiver, Form 8919", "Otros salarios Línea 1 (propina no reportada, Medicaid, hogar)"), c.line_1z_total_wages - c.line_1a_w2_wages],
        ["1z", L("Add lines 1a through 1h (Total Wages)", "Suma de líneas 1a a 1h (Total Salarios)"), c.line_1z_total_wages, true],
        ["2a / 2b", L(`Tax-exempt (${fmtMoney(c.line_2a_tax_exempt_interest)}) / Taxable Interest`, `Interés Exento (${fmtMoney(c.line_2a_tax_exempt_interest)}) / Interés Tributable`), c.line_2b_taxable_interest],
        ["3a / 3b", L(`Qualified (${fmtMoney(c.line_3a_qualified_dividends)}) / Ordinary Dividends`, `Div. Calificados (${fmtMoney(c.line_3a_qualified_dividends)}) / Div. Ordinarios`), c.line_3b_ordinary_dividends],
        ["4b / 5b", L("Taxable IRA & Pension Distributions", "Distribuciones Tributables de IRA y Pensiones"), c.line_4b_ira_taxable + c.line_5b_pension_taxable],
        ["6a / 6b", L(`Social Security Benefits (${fmtMoney(c.line_6a_ss_gross)}) → Taxable`, `Beneficios Seguro Social (${fmtMoney(c.line_6a_ss_gross)}) → Tributable`), c.line_6b_ss_taxable],
        ["7a", L("Capital gain or (loss) (Schedule D / 1099-B)", "Ganancia o (pérdida) de capital (Schedule D / 1099-B)"), c.line_7a_cap_gain_or_loss],
        ["8", L("Additional income from Schedule 1, line 10", "Ingresos adicionales del Schedule 1, línea 10"), c.line_8_additional_income],
        ["9", L("Total Income", "Ingreso Total"), c.line_9_total_income, true],
        ["10", L("Adjustments to income from Schedule 1, line 26", "Ajustes al ingreso del Schedule 1, línea 26"), c.line_10_adjustments],
        ["11a / 11b", L("Adjusted Gross Income (AGI)", "Ingreso Bruto Ajustado (AGI)"), c.line_11a_agi, true],
        ["12e", L("Standard deduction or itemized deductions", "Deducción estándar o deducciones detalladas (Sch A)"), c.line_12e_deduction],
        ["12f", L(`Charitable contribution deduction for non-itemizers (${yr})`, `Deducción donativos sin detallar (${yr})`), c.line_12f_non_itemizer_charity],
        ["13a", L("Additional deductions from Schedule 1-A, line 44", "Deducciones adicionales del Schedule 1-A, línea 44"), c.line_13a_sch1a_deductions],
        ["13b", L("Qualified business income deduction (Form 8995)", "Deducción ingreso negocio calificado QBI (Form 8995)"), c.line_13b_qbi_deduction],
        ["14", L("Total Deductions (12e + 12f + 13a + 13b)", "Total Deducciones (12e + 12f + 13a + 13b)"), c.line_14_total_deductions, true],
        ["15", L("Taxable Income", "Ingreso Tributable"), c.line_15_taxable_income, true],
        ["16", c.used_cap_gain_worksheet ? L("Tax (Qualified Divs / Cap Gain Worksheet)", "Impuesto (Hoja Div. Calificados / Ganancia Capital)") : L(`Tax (${yr} Tax Table / Worksheet)`, `Impuesto (Tabla IRS ${yr} / Fórmula)`), c.line_16_tax],
        ["17", L("Amount from Schedule 2, line 3", "Impuestos del Schedule 2, línea 3"), c.line_17_sch2_part1],
        ["19", L("Child tax credit or credit for other dependents (Sch 8812)", "Crédito Tributario por Hijos / Otros Dependientes (Sch 8812)"), c.line_19_ctc_odc],
        ["20", L("Amount from Schedule 3, line 8", "Créditos no reembolsables del Schedule 3, línea 8"), c.line_20_sch3_part1],
        ["22", L("Tax after nonrefundable credits", "Impuesto después de créditos no reembolsables"), c.line_22_tax_after_credits],
        ["23", L("Other taxes (incl. SE tax) from Schedule 2, line 21", "Otros impuestos (incl. Trabajo Propio SE) del Schedule 2, lín. 21"), c.line_23_sch2_part2],
        ["24c", L("Total Tax (24a + Form 1062 line 15)", "Impuesto Total (24a + Form 1062 línea 15)"), c.line_24c_total_tax_with_1062, true],
        ["25d", L("Total Federal Income Tax Withheld (W-2 + 1099 + Other)", "Total Impuesto Federal Retenido (W-2 + 1099 + Otros)"), c.line_25d_total_withholding],
        ["26", L(`${yr} Estimated Tax Payments & ${prevYr} Applied`, `Pagos Estimados ${yr} y Sobrepago ${prevYr} Aplicado`), c.line_26_estimated_payments],
        ["27a", L("Earned Income Credit (EIC)", "Crédito por Ingreso del Trabajo (EIC)"), c.line_27a_eic],
        ["28", L("Additional Child Tax Credit (ACTC)", "Crédito Tributario Adicional por Hijos (ACTC Reembolsable)"), c.line_28_actc],
        ["31", L("Amount from Schedule 3, line 15", "Otros pagos y créditos del Schedule 3, línea 15"), c.line_31_sch3_part2],
        ["32c", L("Net Refundable Credits & Other Payments (after Sch 3-A L.32b)", "Total Créditos Reembolsables y Otros Pagos (tras Sch 3-A)"), c.line_32c_net_other_payments],
        ["33", L("Total Payments", "Pagos Totales"), c.line_33_total_payments, true],
        ["35a", L("Amount Refunded to You", "Reembolso Estimado a Recibir"), c.line_35a_refund, true],
        ["37", L("Amount You Owe", "Saldo Pendiente a Pagar"), c.line_37_amount_owed, true],
      ],
      scha: [
        ["1 / 4", L(`Medical Expenses (${fmtMoney(sa.line_1_medical_expenses || 0)}) → Deductible (>7.5% AGI)`, `Gastos Médicos (${fmtMoney(sa.line_1_medical_expenses || 0)}) → Deducible (>7.5% AGI)`), sa.line_4_deductible_medical || 0],
        ["5a", L("State & Local Income or General Sales Taxes", "Impuestos Estatales/Locales sobre Ingreso o Ventas"), sa.line_5a_state_local_tax || 0],
        ["5b / 5c", L("Real Estate Taxes (incl. 1098 Box 10) + Personal Property", "Impuestos Propiedad Inmueble (incl. 1098) + Prop. Personal"), (sa.line_5b_real_estate_tax || 0) + (sa.line_5c_personal_property_tax || 0)],
        ["5e", L(`Allowable SALT Deduction (Cap ${fmtMoney(sa.salt_effective_cap || 40400)})`, `Deducción SALT Permitida (Tope ${fmtMoney(sa.salt_effective_cap || 40400)})`), sa.line_5e_salt_limited || 0],
        ["7", L("Total Taxes You Paid (5e + 6)", "Total Impuestos Pagados (5e + 6)"), sa.line_7_total_taxes || 0, true],
        ["8a", L("Home Mortgage Interest & Points Reported on Form 1098", "Interés Hipotecario y Puntos Reportados en Form 1098"), sa.line_8a_form_1098_interest_points || 0],
        ["8b / 8c", L("Mortgage Interest / Points Not Reported on Form 1098", "Interés Hipotecario / Puntos No Reportados en Form 1098"), (sa.line_8b_not_1098_interest || 0) + (sa.line_8c_not_1098_points || 0)],
        ["8d", L("Mortgage Insurance Premiums (Form 1098 Box 5)", "Seguro Hipotecario PMI (Form 1098 Casilla 5)"), sa.line_8d_mortgage_insurance || 0],
        ["10", L("Total Interest You Paid (8e + 9)", "Total Intereses Pagados (8e + 9)"), sa.line_10_total_interest || 0, true],
        ["13 / 15", L(`Charity After 0.5% AGI Floor (${fmtMoney(sa.line_13_charity_after_floor || 0)}) + Carryover`, `Donativos tras Piso 0.5% AGI (${fmtMoney(sa.line_13_charity_after_floor || 0)}) + Arrastre`), sa.line_15_total_charity || 0],
        ["16 / 17z", L("Casualty Losses + Other Itemized Deductions", "Pérdidas por Desastre + Otras Deducciones Detalladas"), (sa.line_16_casualty_loss || 0) + (sa.line_17z_other_total || 0)],
        ["18", L("Total Itemized Deductions → 1040 Line 12e (if itemizing)", "Total Deducciones Detalladas → 1040 Línea 12e"), sa.line_18_total_itemized || 0, true],
      ],
      schc: [
        ["1 / 7", L("Gross Receipts / Sales (1099-NEC/K + Direct)", "Ingresos Brutos del Negocio (1099-NEC/K + Directos)"), sc.line_1_gross_receipts || 0, true],
        ["8 / 9", L("Advertising + Car & Truck Expenses", "Publicidad + Gastos de Auto y Camión"), (sc.line_8_advertising || 0) + (sc.line_9_car_truck || 0)],
        ["11 / 15", L("Contract Labor + Business Insurance", "Contratistas / Subcontrato + Seguros"), (sc.line_11_contract_labor || 0) + (sc.line_15_insurance || 0)],
        ["17 / 18", L("Legal & Professional + Office Expense", "Servicios Legales/Profesionales + Oficina"), (sc.line_17_legal_prof || 0) + (sc.line_18_office || 0)],
        ["22 / 24a", L("Supplies + Travel", "Suministros / Materiales + Viajes"), (sc.line_22_supplies || 0) + (sc.line_24a_travel || 0)],
        ["24b", L("Deductible Business Meals (50% limit)", "Comidas de Negocio Deducibles (límite 50%)"), sc.line_24b_meals_deductible || 0],
        ["25 / 27b", L("Utilities + Other Expenses", "Utilidades / Servicios + Otros Gastos"), (sc.line_25_utilities || 0) + (sc.line_27b_other_expenses || 0)],
        ["28", L("Total Business Expenses", "Total Gastos del Negocio"), sc.line_28_total_expenses || 0, true],
        ["29", L("Tentative Profit or (Loss) (Line 7 minus Line 28)", "Ganancia o Pérdida Tentativa (Línea 7 menos 28)"), sc.line_29_tentative_profit || 0],
        ["30", L("Business Use of Home (Form 8829)", "Deducción Oficina en Casa (Form 8829)"), sc.line_30_home_office || 0],
        ["31", L("Net Profit or (Loss) → Sch 1 Line 3 & Sch SE", "Ganancia Neta o (Pérdida) → Sch 1 Lín. 3 y Sch SE"), sc.line_31_net_profit_or_loss || 0, true],
      ],
      schd: [
        ["1a / 2", L("Short-Term Reported Proceeds / Basis", "Corto Plazo Reportado: Venta vs. Costo Base"), (sd.st_reported_proceeds || 0) - (sd.st_reported_basis || 0)],
        ["3 / 6", L(`Short-Term Unreported Net + Prior Carryover (-${fmtMoney(sd.line_6_st_carryover || 0)})`, `Corto Plazo No Reportado + Arrastre (-${fmtMoney(sd.line_6_st_carryover || 0)})`), (sd.st_unreported_gain || 0) - (sd.line_6_st_carryover || 0)],
        ["7", L("Net Short-Term Capital Gain or (Loss)", "Ganancia o Pérdida Neta Corto Plazo"), sd.line_7_net_st || 0, true],
        ["8a / 13", L(`Long-Term Net + Cap Gain Dist. (${fmtMoney(sd.line_13_cap_gain_dist || 0)})`, `Largo Plazo Neto + Dist. Gan. Capital (${fmtMoney(sd.line_13_cap_gain_dist || 0)})`), (sd.lt_reported_gain || 0) + (sd.lt_unreported_gain || 0) + (sd.line_13_cap_gain_dist || 0)],
        ["14", L("Long-Term Loss Carryover from Prior Year", "Pérdida Largo Plazo Arrastrada Año Anterior"), -(sd.line_14_lt_carryover || 0)],
        ["15", L("Net Long-Term Capital Gain or (Loss)", "Ganancia o Pérdida Neta Largo Plazo"), sd.line_15_net_lt || 0, true],
        ["16", L("Combined Net Gain or (Loss) (Line 7 + Line 15)", "Resultado Combinado Corto + Largo Plazo"), sd.line_16_combined || 0],
        ["21", L("Allowable Net Gain or Loss ($3,000 limit) → 1040 L.7a", "Monto Permitido al Form 1040 Lín. 7a (límite -$3,000)"), sd.line_21_allowable_to_1040 || 0, true],
      ],
      schse: [
        ["2", L("Net Profit from Schedule C / 1099-NEC", "Ganancia Neta de Schedule C / 1099-NEC"), sse.line_2_net_profit || 0],
        ["4a / 6", L("Taxable SE Earnings (92.35% of Net Profit)", "Ingresos Tributables Trabajo Propio (92.35%)"), sse.line_6_total_se_earnings || 0, true],
        ["7 / 8a", L(`SS Wage Base (${fmtMoney(sse.line_7_ss_wage_base || 0)}) minus W-2 SS Wages`, `Tope Salarial SS (${fmtMoney(sse.line_7_ss_wage_base || 0)}) menos W-2`), sse.line_9_remaining_ss_base || 0],
        ["10", L("Social Security Tax (12.4% up to remaining base)", "Impuesto Seguro Social (12.4% hasta el tope)"), sse.line_10_ss_tax || 0],
        ["11", L("Medicare Tax (2.9% of all SE earnings)", "Impuesto Medicare (2.9% sobre total SE)"), sse.line_11_medicare_tax || 0],
        ["12", L("Total Self-Employment Tax → Schedule 2 Line 4", "Impuesto Total Cuenta Propia → Schedule 2 Línea 4"), sse.line_12_total_se_tax || 0, true],
        ["13", L("Deductible Part (50%) → Schedule 1 Line 15", "Parte Deducible (50%) → Schedule 1 Línea 15"), sse.line_13_half_deduction || 0, true],
      ],
      sch1: [
        ["1", L("Taxable refunds of state/local income taxes", "Reembolsos tributables de impuestos estatales/locales"), s1.line_1_taxable_refunds],
        ["3", L("Business income or (loss) (Schedule C / 1099-NEC)", "Ingresos o pérdida de negocio (Schedule C / 1099-NEC)"), s1.line_3_business_income],
        ["5 / 6", L("Rental / Partnership (Sch E) + Farm (Sch F)", "Alquileres / Sociedades (Sch E) + Granja (Sch F)"), s1.line_5_rental_royalties_sch_e + s1.line_6_farm_income],
        ["7", L("Unemployment compensation", "Compensación por desempleo"), s1.line_7_unemployment],
        ["8s", L("Nontaxable Medicaid waiver payments excluded", "Pagos exentos por exención Medicaid"), s1.line_8s_medicaid_nontaxable],
        ["9", L("Total Other Income", "Total Otros Ingresos"), s1.line_9_total_other_income],
        ["10", L("Total Additional Income → Form 1040 Line 8", "Total Ingresos Adicionales → Form 1040 Línea 8"), s1.line_10_additional_income, true],
        ["11", L("Educator expenses", "Gastos de educador"), s1.line_11_educator_expenses],
        ["13", L("Health savings account (HSA) deduction", "Deducción Cuenta de Ahorro Médico (HSA)"), s1.line_13_hsa_8889],
        ["15", L("Deductible part of self-employment tax (50%)", "Parte deducible impuesto trabajo por cuenta propia (50%)"), s1.line_15_se_tax_deduction],
        ["16 / 17", L("SEP/SIMPLE + Self-employed health insurance", "SEP/SIMPLE + Seguro médico cuenta propia"), s1.line_16_se_retirement + s1.line_17_se_health_insurance],
        ["20", L("Traditional IRA deduction", "Deducción IRA Tradicional"), s1.line_20_ira_deduction],
        ["21", L("Student loan interest deduction", "Deducción intereses préstamo estudiantil"), s1.line_21_student_loan_interest],
        ["26", L("Total Adjustments to Income → Form 1040 Line 10", "Total Ajustes al Ingreso → Form 1040 Línea 10"), s1.line_26_total_adjustments, true],
      ],
      sch1a: [
        ["1", L("Form 1040 Line 11b (AGI)", "Form 1040 Línea 11b (AGI)"), s1a.line_1_agi],
        ["3", L("Modified Adjusted Gross Income (MAGI)", "Ingreso Bruto Ajustado Modificado (MAGI)"), s1a.line_3_magi, true],
        ["5 / 7", L("Qualified Tips (W-2 Employee + Business)", "Propinas Calificadas (W-2 + Negocio)"), s1a.line_8_total_tips],
        ["15", L("Part II: Qualified Tips Deduction", "Parte II: Deducción por Propinas Calificadas"), s1a.line_15_tips_deduction, true],
        ["17 / 19", L("Qualified Overtime (W-2 + 1099)", "Horas Extra Calificadas (W-2 + 1099)"), s1a.line_20_total_ot],
        ["27", L("Part III: Qualified Overtime Deduction", "Parte III: Deducción por Horas Extra Calificadas"), s1a.line_27_overtime_deduction, true],
        ["29", L("Qualifying U.S. Car Loan Interest", "Intereses Préstamo Auto Ensamblado en EE.UU."), s1a.line_29_total_car_interest],
        ["36", L("Part IV: Car Loan Interest Deduction", "Parte IV: Deducción Intereses de Auto"), s1a.line_36_car_interest_deduction, true],
        ["42a / 42b", L("Seniors 65+ Bonus (Taxpayer + Spouse)", "Bono Adultos Mayores 65+ (Contribuyente + Cónyuge)"), s1a.line_43_senior_deduction],
        ["44", L("Part VI: Total Additional Deductions → 1040 Line 13a", "Parte VI: Total Deducciones Adicionales → 1040 Lín. 13a"), s1a.line_44_total_additional_deductions, true],
      ],
      sch2: [
        ["1a", L("Excess advance premium tax credit repayment", "Reembolso exceso Crédito Prima Salud adelantado (8962)"), s2.line_1a_excess_aptc],
        ["2", L("Alternative minimum tax (Form 6251)", "Impuesto Mínimo Alternativo AMT (Form 6251)"), s2.line_2_amt],
        ["3", L("Part I Total → Form 1040 Line 17", "Total Parte I → Form 1040 Línea 17"), s2.line_3_to_1040_line17, true],
        ["4", L("Self-employment tax (Schedule SE)", "Impuesto trabajo por cuenta propia (Schedule SE)"), s2.line_4_se_tax],
        ["5", L("Additional tax on IRAs / early distributions (10%)", "Impuesto adicional retiros anticipados IRA/401k (10%)"), s2.line_5_early_ira_tax],
        ["6", L("Net investment income tax (Form 8960)", "Impuesto sobre ingresos netos de inversión NIIT (8960)"), s2.line_6_niit],
        ["11 / 17b", L("Additional Medicare Tax (Form 8959)", "Impuesto Medicare Adicional (Form 8959)"), s2.line_11_addl_medicare_se + s2.line_17b_addl_medicare_wages],
        ["21", L("Part II Total → Form 1040 Line 23", "Total Parte II → Form 1040 Línea 23"), s2.line_21_to_1040_line23, true],
      ],
      sch3: [
        ["1", L("Foreign tax credit", "Crédito por impuestos pagados en el extranjero"), s3.line_1_foreign_tax_credit],
        ["2 / 3 / 4", L("Child Care + Education + Saver's Credits", "Cuido Hijos + Educación + Crédito Ahorrador"), s3.line_2_child_dep_care + s3.line_3_education_nonref + s3.line_4_savers_credit],
        ["8", L("Part I Total Nonrefundable Credits → 1040 Line 20", "Total Parte I Créditos No Reembolsables → 1040 Lín. 20"), s3.line_8_to_1040_line20, true],
        ["9", L("Net premium tax credit (Form 8962)", "Crédito neto Prima de Salud (Form 8962)"), s3.line_9_net_ptc],
        ["10", L("Extension payment (Form 4868)", "Pago con prórroga (Form 4868)"), s3.line_10_extension_payment],
        ["11", L("Excess Social Security tax withheld", "Exceso de Seguro Social retenido (2+ empleos)"), s3.line_11_excess_ss_withheld],
        ["15", L("Part II Total Other Payments → 1040 Line 31", "Total Parte II Otros Pagos → 1040 Línea 31"), s3.line_15_to_1040_line31, true],
      ],
      f8962: [
        ["1", L("Tax Family Size", "Tamaño del Grupo Familiar Tributario"), f8.line_1_family_size || 1],
        ["2a / 3", L(`Household Income (MAGI) — ${f8.line_5_fpl_pct || 0}% of FPL`, `Ingreso Familiar (MAGI) — ${f8.line_5_fpl_pct || 0}% del FPL`), f8.line_3_household_income || 0],
        ["4", L(`Federal Poverty Line (${f8.fpl_table_used || "48_states"})`, `Nivel Federal de Pobreza (${f8.fpl_table_used || "48_states"})`), f8.line_4_fpl_amount || 0],
        ["8a / 8b", L(`Annual Contribution (${f8.line_7_applicable_figure ? (f8.line_7_applicable_figure * 100).toFixed(2) + "%" : "0%"}) → Monthly ${fmtMoney(f8.line_8b_monthly_contribution || 0)}`, `Contribución Anual (${f8.line_7_applicable_figure ? (f8.line_7_applicable_figure * 100).toFixed(2) + "%" : "0%"}) → Mensual ${fmtMoney(f8.line_8b_monthly_contribution || 0)}`), f8.line_8a_annual_contribution || 0],
        ["24", L("Total Premium Tax Credit (PTC)", "Crédito Total Prima de Salud (PTC)"), f8.line_24_total_ptc || 0, true],
        ["25", L("Total Advance Payment of PTC (APTC from 1095-A Col C)", "Total Adelantos Recibidos (APTC de 1095-A Col C)"), f8.line_25_total_aptc || 0],
        ["26", L("Net PTC → Schedule 3 Line 9", "Crédito Neto a Favor → Schedule 3 Línea 9"), f8.line_26_net_ptc_to_sch3_9 || 0, true],
        ["27", L(`Excess APTC Repayment (no cap in ${yr}) → Schedule 2 Line 1a`, `Devolución Exceso APTC (sin tope en ${yr}) → Schedule 2 Línea 1a`), f8.line_27_excess_aptc_to_sch2_1a || 0, true],
      ],
    };

    const agi = Number(c.line_11a_agi || 0);
    const agiAdviceEl = document.getElementById("freeFileAgiAdvice");
    if (agiAdviceEl) {
      const guidedLimit = 89000;
      if (agi <= guidedLimit) {
        agiAdviceEl.innerHTML = esLang
          ? `Tu AGI (Línea 11a) es <strong>${fmtMoney(agi)}</strong>: calificas para <strong>IRS Free File Software Guiado</strong> (límite típico ~$89,000) y también para <strong>Free File Fillable Forms</strong> (sin límite de ingresos).`
          : `Your AGI (Line 11a) is <strong>${fmtMoney(agi)}</strong>: you qualify for <strong>IRS Free File Guided Software</strong> (typical ~$89,000 limit) as well as <strong>Free File Fillable Forms</strong> (no income limit).`;
      } else {
        agiAdviceEl.innerHTML = esLang
          ? `Tu AGI (Línea 11a) es <strong>${fmtMoney(agi)}</strong> (supera el tope típico guiado ~$89,000): usa <strong>IRS Free File Fillable Forms</strong> (100% gratis para cualquier ingreso) copiando cada línea abajo.`
          : `Your AGI (Line 11a) is <strong>${fmtMoney(agi)}</strong> (above typical ~$89,000 guided cap): use <strong>IRS Free File Fillable Forms</strong> (100% free at any income) by copying each line below.`;
      }
    }

    const activeFormsRow = document.getElementById("freeFileActiveFormsRow");
    if (activeFormsRow) {
      const activeForms = ["Form 1040"];
      const hasS1 = Boolean(
        s1.top_1099k_error_or_loss || s1.line_10_additional_income || s1.line_26_total_adjustments ||
        s1.line_3_business_income || s1.line_7_unemployment || s1.line_8s_medicaid_nontaxable
      );
      if (hasS1) activeForms.push("Schedule 1");
      if ((s1a.line_44_total_additional_deductions || 0) > 0) activeForms.push("Schedule 1-A");
      if ((s2.line_3_to_1040_line17 || 0) > 0 || (s2.line_21_to_1040_line23 || 0) > 0) activeForms.push("Schedule 2");
      if ((s3.line_8_to_1040_line20 || 0) > 0 || (s3.line_15_to_1040_line31 || 0) > 0) activeForms.push("Schedule 3");
      if (c.std_ded_detail && c.std_ded_detail.is_itemizing) activeForms.push("Schedule A");
      if (c.schedule_b && c.schedule_b.has_schedule_b) activeForms.push("Schedule B");
      if (sc.has_schedule_c) activeForms.push("Schedule C");
      if (sd.has_schedule_d) activeForms.push("Schedule D");
      if (state.input && state.input.form_1099_bs && state.input.form_1099_bs.length) activeForms.push("Form 8949");
      if (sse.has_schedule_se) activeForms.push("Schedule SE");
      if (c.eic_detail && c.eic_detail.eligible && c.eic_detail.qualifying_children_count > 0) activeForms.push("Schedule EIC");
      if (c.schedule_8812 && c.schedule_8812.has_schedule_8812) activeForms.push("Schedule 8812");
      if (c.schedule_3a && c.schedule_3a.has_schedule_3a) activeForms.push("Schedule 3-A");
      if (f8.has_1095a) activeForms.push("Form 8962");
      const lbl = L("Forms needed in IRS Free File:", "Formularios necesarios en IRS Free File:");
      activeFormsRow.innerHTML = `<span class="muted-sm" style="font-weight:600">${lbl}</span>` +
        activeForms.map((fn) => `<span class="pill parsed">${fn}</span>`).join("");
    }

    const inp = state.input || {};
    const fmtCopyVal = (v) => {
      const num = Number(v || 0);
      if (state.input && !state.input.round_whole_dollars) {
        return num.toFixed(2);
      }
      return String(Math.round(num));
    };
    const maskSecretVal = (raw, kind = "ssn") => {
      const clean = String(raw || "").trim();
      if (!clean) return "";
      const digits = clean.replace(/\D/g, "");
      if (kind === "ssn" && digits.length >= 4) {
        return `•••-••-${digits.slice(-4)}`;
      }
      if (digits.length >= 4) {
        return `••••${digits.slice(-4)}`;
      }
      return "••••";
    };
    const filingStatusLabel = (fs) => {
      const map = {
        single: L("Single", "Soltero (Single)"),
        mfj: L("Married Filing Jointly (MFJ)", "Casado Declarando en Conjunto (MFJ)"),
        mfs: L("Married Filing Separately (MFS)", "Casado Declarando por Separado (MFS)"),
        hoh: L("Head of Household (HOH)", "Cabeza de Familia (HOH)"),
        qss: L("Qualifying Surviving Spouse (QSS)", "Cónyuge Sobreviviente Calificado (QSS)"),
      };
      return map[String(fs || "single").toLowerCase()] || String(fs || "single");
    };
    const ownerLabel = (ow) => (String(ow || "taxpayer") === "spouse" ? L("Spouse", "Cónyuge") : L("Taxpayer", "Contribuyente"));

    // Build Personal Info, Dependents & Direct Deposit rows
    const buildPersonalRows = () => {
      const out = [];
      const pushGroup = (title, items) => {
        const filtered = state.inspectorHideZero
          ? items.filter((it) => String(it.copyVal || "").trim() !== "")
          : items;
        if (!filtered.length) return;
        out.push({ group: title });
        filtered.forEach((it) => out.push(it));
      };
      const tp = inp.taxpayer || {};
      const sp = inp.spouse || {};
      const fs = String(inp.filing_status || "single").toLowerCase();

      pushGroup(L("Primary Taxpayer", "Contribuyente Principal"), [
        { key: "p_fs", line: L("Status", "Estado"), desc: L("Filing Status (Form 1040)", "Estado Civil (Form 1040)"), displayVal: filingStatusLabel(fs), copyVal: filingStatusLabel(fs) },
        { key: "p_fn", line: L("First", "Nombre"), desc: L("Taxpayer First Name", "Nombre del Contribuyente"), displayVal: tp.first_name || "", copyVal: tp.first_name || "" },
        { key: "p_mi", line: L("Initial", "Inicial"), desc: L("Middle Initial", "Inicial Segundo Nombre"), displayVal: tp.middle_initial || "", copyVal: tp.middle_initial || "" },
        { key: "p_ln", line: L("Last", "1er Apell."), desc: L("Last Name (Paternal)", "Primer Apellido (Paterno)"), displayVal: tp.last_name || "", copyVal: tp.last_name || "" },
        { key: "p_ln2", line: L("Last 2", "2do Apell."), desc: L("Second Last Name (Maternal)", "Segundo Apellido (Materno)"), displayVal: tp.second_last_name || "", copyVal: tp.second_last_name || "" },
        { key: "p_ssn", line: "SSN / ITIN", desc: L("Taxpayer SSN / ITIN", "SSN / ITIN del Contribuyente"), displayVal: tp.ssn || "", copyVal: tp.ssn || "", secret: "ssn" },
        { key: "p_dob", line: L("DOB", "Nacim."), desc: L("Date of Birth", "Fecha de Nacimiento"), displayVal: tp.dob || "", copyVal: tp.dob || "" },
        { key: "p_occ", line: L("Occup.", "Ocupac."), desc: L("Occupation", "Ocupación"), displayVal: tp.occupation || "", copyVal: tp.occupation || "" },
        { key: "p_pin", line: "IP PIN", desc: L("IRS Identity Protection PIN (6-digit)", "IP PIN del IRS (6 dígitos)"), displayVal: tp.ip_pin || "", copyVal: tp.ip_pin || "", secret: "acct" },
      ]);

      const hasSpouseData = Boolean(fs === "mfj" || fs === "mfs" || sp.first_name || sp.last_name || sp.ssn);
      if (hasSpouseData) {
        pushGroup(L("Spouse", "Cónyuge"), [
          { key: "s_fn", line: L("First", "Nombre"), desc: L("Spouse First Name", "Nombre del Cónyuge"), displayVal: sp.first_name || "", copyVal: sp.first_name || "" },
          { key: "s_mi", line: L("Initial", "Inicial"), desc: L("Spouse Middle Initial", "Inicial del Cónyuge"), displayVal: sp.middle_initial || "", copyVal: sp.middle_initial || "" },
          { key: "s_ln", line: L("Last", "1er Apell."), desc: L("Spouse Last Name", "Primer Apellido del Cónyuge"), displayVal: sp.last_name || "", copyVal: sp.last_name || "" },
          { key: "s_ln2", line: L("Last 2", "2do Apell."), desc: L("Spouse Second Last Name", "Segundo Apellido del Cónyuge"), displayVal: sp.second_last_name || "", copyVal: sp.second_last_name || "" },
          { key: "s_ssn", line: "SSN / ITIN", desc: L("Spouse SSN / ITIN", "SSN / ITIN del Cónyuge"), displayVal: sp.ssn || "", copyVal: sp.ssn || "", secret: "ssn" },
          { key: "s_dob", line: L("DOB", "Nacim."), desc: L("Spouse Date of Birth", "Fecha de Nacimiento del Cónyuge"), displayVal: sp.dob || "", copyVal: sp.dob || "" },
          { key: "s_occ", line: L("Occup.", "Ocupac."), desc: L("Spouse Occupation", "Ocupación del Cónyuge"), displayVal: sp.occupation || "", copyVal: sp.occupation || "" },
          { key: "s_pin", line: "IP PIN", desc: L("Spouse IRS IP PIN", "IP PIN del Cónyuge"), displayVal: sp.ip_pin || "", copyVal: sp.ip_pin || "", secret: "acct" },
        ]);
      }

      pushGroup(L("Address & Contact", "Dirección y Contacto"), [
        { key: "a_st", line: L("Street", "Calle"), desc: L("Street Address / P.O. Box", "Calle y Número / P.O. Box"), displayVal: inp.street_address || "", copyVal: inp.street_address || "" },
        { key: "a_apt", line: L("Apt", "Apto."), desc: L("Apartment / Unit", "Apartamento / Unidad"), displayVal: inp.apt_no || "", copyVal: inp.apt_no || "" },
        { key: "a_cty", line: L("City", "Ciudad"), desc: L("City", "Ciudad"), displayVal: inp.city || "", copyVal: inp.city || "" },
        { key: "a_sta", line: L("State", "Estado"), desc: L("State", "Estado"), displayVal: inp.state || "", copyVal: inp.state || "" },
        { key: "a_zip", line: "ZIP", desc: L("ZIP Code", "Código Postal (ZIP)"), displayVal: inp.zip_code || "", copyVal: inp.zip_code || "" },
        { key: "a_fc", line: L("Country", "País Ext."), desc: L("Foreign Country (if applicable)", "País Extranjero (si aplica)"), displayVal: inp.foreign_country || "", copyVal: inp.foreign_country || "" },
        { key: "a_ph", line: L("Phone", "Teléfono"), desc: L("Daytime Phone", "Teléfono"), displayVal: inp.daytime_phone || "", copyVal: inp.daytime_phone || "" },
        { key: "a_em", line: L("Email", "Correo"), desc: L("Email Address", "Correo Electrónico"), displayVal: inp.email || "", copyVal: inp.email || "" },
      ]);

      (inp.dependents || []).forEach((dep, idx) => {
        const depTitle = `${L("Dependent", "Dependiente")} #${idx + 1}${dep.first_name ? `: ${dep.first_name} ${dep.last_name || ""}`.trim() : ""}`;
        const depLast = [dep.last_name, dep.second_last_name].filter(Boolean).join(" ");
        pushGroup(depTitle, [
          { key: `d${idx}_fn`, line: L("First", "Nombre"), desc: L("Dependent First Name", "Nombre del Dependiente"), displayVal: dep.first_name || "", copyVal: dep.first_name || "" },
          { key: `d${idx}_ln`, line: L("Last", "Apellido"), desc: L("Dependent Last Name(s)", "Apellido(s) del Dependiente"), displayVal: depLast, copyVal: depLast },
          { key: `d${idx}_ssn`, line: "SSN / ITIN", desc: L("Dependent SSN / ITIN", "SSN / ITIN del Dependiente"), displayVal: dep.ssn || "", copyVal: dep.ssn || "", secret: "ssn" },
          { key: `d${idx}_rel`, line: L("Rel.", "Parent."), desc: L("Relationship to You", "Parentesco"), displayVal: dep.relationship || "", copyVal: dep.relationship || "" },
          { key: `d${idx}_dob`, line: L("DOB", "Nacim."), desc: L("Dependent Date of Birth", "Fecha de Nacimiento"), displayVal: dep.dob || "", copyVal: dep.dob || "" },
        ]);
      });

      if (inp.routing_number || inp.account_number) {
        const acctTypeLbl = inp.account_type === "savings"
          ? L("Savings", "Ahorros (Savings)")
          : (inp.account_type === "checking" ? L("Checking", "Cheques (Checking)") : "");
        pushGroup(L("Direct Deposit (Form 1040 Lines 35b–35d)", "Depósito Directo (Form 1040 Líneas 35b–35d)"), [
          { key: "b_rt", line: "35b", desc: L("Routing Number (9 digits)", "Número de Ruta Bancaria (9 dígitos)"), displayVal: inp.routing_number || "", copyVal: inp.routing_number || "" },
          { key: "b_tp", line: "35c", desc: L("Account Type", "Tipo de Cuenta"), displayVal: acctTypeLbl, copyVal: acctTypeLbl },
          { key: "b_ac", line: "35d", desc: L("Account Number", "Número de Cuenta Bancaria"), displayVal: inp.account_number || "", copyVal: inp.account_number || "", secret: "acct" },
        ]);
      }

      if (inp.third_party_designee && (inp.third_party_name || inp.third_party_phone || inp.third_party_pin)) {
        pushGroup(L("Third Party Designee", "Tercero Autorizado ante el IRS"), [
          { key: "t_nm", line: L("Name", "Nombre"), desc: L("Designee Name", "Nombre del Autorizado"), displayVal: inp.third_party_name || "", copyVal: inp.third_party_name || "" },
          { key: "t_ph", line: L("Phone", "Teléfono"), desc: L("Designee Phone", "Teléfono del Autorizado"), displayVal: inp.third_party_phone || "", copyVal: inp.third_party_phone || "" },
          { key: "t_pn", line: "PIN", desc: L("5-digit PIN", "PIN de 5 dígitos"), displayVal: inp.third_party_pin || "", copyVal: inp.third_party_pin || "", secret: "acct" },
        ]);
      }
      return out;
    };

    // Build Entered Forms (W-2, 1098, 1095-A, 1099-*, Schedule C, etc.) rows
    const buildFormsRows = () => {
      const out = [];
      const addMoneyRow = (arr, key, line, desc, amount) => {
        const num = Number(amount || 0);
        if (state.inspectorHideZero && Math.abs(num) < 0.005) return;
        arr.push({ key, line, desc, displayVal: fmtMoney(num), copyVal: fmtCopyVal(num), isNum: true });
      };
      const addTextRow = (arr, key, line, desc, val) => {
        const txt = String(val || "").trim();
        if (state.inspectorHideZero && !txt) return;
        arr.push({ key, line, desc, displayVal: txt, copyVal: txt });
      };
      const pushSection = (title, rowsArr) => {
        if (!rowsArr.length) return;
        out.push({ group: title });
        rowsArr.forEach((r) => out.push(r));
      };

      (inp.w2s || []).forEach((w, idx) => {
        const items = [];
        const p = `w2_${idx}`;
        addTextRow(items, `${p}_ow`, L("Owner", "Titular"), L("W-2 Owner", "Titular del W-2"), ownerLabel(w.owner));
        addTextRow(items, `${p}_nm`, L("Box c", "Cas. c"), L("Employer Name", "Nombre del Empleador"), w.employer_name);
        addTextRow(items, `${p}_ein`, L("Box b", "Cas. b"), L("Employer Identification Number (EIN)", "EIN del Empleador"), w.employer_ein);
        addMoneyRow(items, `${p}_b1`, L("Box 1", "Cas. 1"), L("Wages, tips, other compensation", "Salarios, propinas y otra compensación"), w.wages_box1);
        addMoneyRow(items, `${p}_b2`, L("Box 2", "Cas. 2"), L("Federal income tax withheld", "Impuesto federal retenido"), w.fed_withheld_box2);
        addMoneyRow(items, `${p}_b3`, L("Box 3", "Cas. 3"), L("Social security wages", "Salarios de Seguro Social"), w.ss_wages_box3);
        addMoneyRow(items, `${p}_b4`, L("Box 4", "Cas. 4"), L("Social security tax withheld", "Impuesto Seguro Social retenido"), w.ss_tax_box4);
        addMoneyRow(items, `${p}_b5`, L("Box 5", "Cas. 5"), L("Medicare wages and tips", "Salarios y propinas de Medicare"), w.medicare_wages_box5);
        addMoneyRow(items, `${p}_b6`, L("Box 6", "Cas. 6"), L("Medicare tax withheld", "Impuesto Medicare retenido"), w.medicare_tax_box6);
        addMoneyRow(items, `${p}_b10`, L("Box 10", "Cas. 10"), L("Dependent care benefits", "Beneficios de cuidado de dependientes"), w.dependent_care_box10);
        addMoneyRow(items, `${p}_b11`, L("Box 11", "Cas. 11"), L("Nonqualified plans", "Planes no calificados"), w.nonqualified_plan_box11);
        addMoneyRow(items, `${p}_tp`, "12 TP", L("Box 12 Code TP — Qualified Tips", "Casilla 12 Cód. TP — Propinas Calificadas"), w.qualified_tips_tp);
        addMoneyRow(items, `${p}_tt`, "12 TT", L("Box 12 Code TT — Qualified Overtime", "Casilla 12 Cód. TT — Horas Extra Calificadas"), w.qualified_overtime_tt);
        addMoneyRow(items, `${p}_ii`, "12 II", L("Box 12 Code II — Medicaid Waiver", "Casilla 12 Cód. II — Exención Medicaid"), w.medicaid_waiver_ii);
        addMoneyRow(items, `${p}_q`, "12 Q", L("Box 12 Code Q — Nontaxable Combat Pay", "Casilla 12 Cód. Q — Pago de Combate"), w.combat_pay_q);
        addMoneyRow(items, `${p}_ed`, "12 D/E", L("Box 12 Elective Deferrals (401k/403b)", "Casilla 12 Aportes Diferidos (401k/403b)"), w.elective_deferrals);
        addTextRow(items, `${p}_14b`, "14b", L("Box 14b Treasury Tipped Occupation Code (TTOC)", "Casilla 14b Código Ocupación Propinas (TTOC)"), w.ttoc_box14b);
        pushSection(`W-2 #${idx + 1}${w.employer_name ? `: ${w.employer_name}` : ""}`, items);
      });

      (inp.form_1098_mortgages || []).forEach((m, idx) => {
        const items = [];
        const p = `m1098_${idx}`;
        addTextRow(items, `${p}_nm`, L("Lender", "Banco"), L("Mortgage Lender / Recipient", "Nombre del Banco / Acreedor"), m.lender_name);
        addTextRow(items, `${p}_tin`, "TIN", L("Recipient's TIN", "TIN del Banco / Acreedor"), m.lender_tin);
        addMoneyRow(items, `${p}_b1`, L("Box 1", "Cas. 1"), L("Mortgage interest received", "Interés hipotecario pagado"), m.mortgage_interest_box1);
        addMoneyRow(items, `${p}_b2`, L("Box 2", "Cas. 2"), L("Outstanding mortgage principal", "Principal pendiente de la hipoteca"), m.outstanding_principal_box2);
        addTextRow(items, `${p}_b3`, L("Box 3", "Cas. 3"), L("Mortgage origination date", "Fecha de originación"), m.origination_date_box3);
        addMoneyRow(items, `${p}_b4`, L("Box 4", "Cas. 4"), L("Refund of overpaid interest", "Reembolso de interés pagado de más"), m.refund_of_overpaid_interest_box4);
        addMoneyRow(items, `${p}_b5`, L("Box 5", "Cas. 5"), L("Mortgage insurance premiums (PMI)", "Seguro hipotecario (PMI)"), m.mortgage_insurance_premiums_box5);
        addMoneyRow(items, `${p}_b6`, L("Box 6", "Cas. 6"), L("Points paid on purchase", "Puntos pagados al comprar"), m.points_paid_box6);
        addMoneyRow(items, `${p}_b10`, L("Box 10", "Cas. 10"), L("Property (real estate) taxes paid", "Impuestos prediales / propiedad (Escrow)"), m.property_taxes_box10);
        pushSection(`Form 1098 #${idx + 1}${m.lender_name ? `: ${m.lender_name}` : ""}`, items);
      });

      (inp.vehicle_loans || []).forEach((v, idx) => {
        const items = [];
        const p = `vli_${idx}`;
        addTextRow(items, `${p}_vin`, "VIN", L("Vehicle Identification Number (VIN)", "Número VIN del Vehículo"), v.vin);
        addMoneyRow(items, `${p}_int`, L("Box 1", "Cas. 1"), L("Qualifying U.S. vehicle loan interest", "Interés préstamo auto ensamblado en EE. UU."), v.interest_paid_1098vli);
        pushSection(`Form 1098-VLI #${idx + 1}`, items);
      });

      (inp.form_1095as || []).forEach((f, idx) => {
        const items = [];
        const p = `f1095a_${idx}`;
        const rows12 = Array.isArray(f.monthly_rows) ? f.monthly_rows : [];
        const sumA = rows12.reduce((acc, r) => acc + Number((r && r.a) || 0), 0);
        const sumB = rows12.reduce((acc, r) => acc + Number((r && r.b) || 0), 0);
        const sumC = rows12.reduce((acc, r) => acc + Number((r && r.c) || 0), 0);
        addTextRow(items, `${p}_mp`, L("Line 1", "Lín. 1"), L("Marketplace Identifier", "ID del Mercado de Salud"), f.marketplace_id);
        addTextRow(items, `${p}_pol`, L("Line 2", "Lín. 2"), L("Policy Number", "Número de Póliza"), f.policy_number);
        addTextRow(items, `${p}_rec`, L("Line 4", "Lín. 4"), L("Recipient's Name", "Nombre del Titular"), f.recipient_name);
        addMoneyRow(items, `${p}_ca`, "33 Col A", L("Annual Enrollment Premiums (Col A)", "Total Anual Primas de Inscripción (Col A)"), sumA);
        addMoneyRow(items, `${p}_cb`, "33 Col B", L("Annual SLCSP Premium (Col B)", "Total Anual Plan de Referencia SLCSP (Col B)"), sumB);
        addMoneyRow(items, `${p}_cc`, "33 Col C", L("Annual Advance PTC (Col C)", "Total Anual Adelanto de Crédito APTC (Col C)"), sumC);
        pushSection(`Form 1095-A #${idx + 1}${f.policy_number ? `: ${f.policy_number}` : ""}`, items);
      });

      (inp.form_1099_ints || []).forEach((it, idx) => {
        const items = [];
        const p = `int_${idx}`;
        addTextRow(items, `${p}_nm`, L("Payer", "Pagador"), L("Payer Name", "Nombre del Pagador / Banco"), it.payer_name);
        addMoneyRow(items, `${p}_b1`, L("Box 1", "Cas. 1"), L("Interest income", "Ingresos por intereses"), it.interest_box1);
        addMoneyRow(items, `${p}_b2`, L("Box 2", "Cas. 2"), L("Early withdrawal penalty", "Penalidad por retiro anticipado"), it.early_withdrawal_penalty_box2);
        addMoneyRow(items, `${p}_b4`, L("Box 4", "Cas. 4"), L("Federal income tax withheld", "Impuesto federal retenido"), it.fed_withheld_box4);
        addMoneyRow(items, `${p}_b6`, L("Box 6", "Cas. 6"), L("Foreign tax paid", "Impuesto extranjero pagado"), it.foreign_tax_paid_box6);
        addMoneyRow(items, `${p}_b8`, L("Box 8", "Cas. 8"), L("Tax-exempt interest", "Interés exento de impuesto"), it.tax_exempt_interest_box8);
        pushSection(`Form 1099-INT #${idx + 1}${it.payer_name ? `: ${it.payer_name}` : ""}`, items);
      });

      (inp.form_1099_divs || []).forEach((dv, idx) => {
        const items = [];
        const p = `div_${idx}`;
        addTextRow(items, `${p}_nm`, L("Payer", "Pagador"), L("Payer Name", "Nombre del Pagador"), dv.payer_name);
        addMoneyRow(items, `${p}_1a`, "1a", L("Total ordinary dividends", "Total dividendos ordinarios"), dv.ordinary_dividends_box1a);
        addMoneyRow(items, `${p}_1b`, "1b", L("Qualified dividends", "Dividendos calificados"), dv.qualified_dividends_box1b);
        addMoneyRow(items, `${p}_2a`, "2a", L("Total capital gain distributions", "Distribuciones de ganancia de capital"), dv.capital_gain_dist_box2a);
        addMoneyRow(items, `${p}_4`, L("Box 4", "Cas. 4"), L("Federal income tax withheld", "Impuesto federal retenido"), dv.fed_withheld_box4);
        addMoneyRow(items, `${p}_7`, L("Box 7", "Cas. 7"), L("Foreign tax paid", "Impuesto extranjero pagado"), dv.foreign_tax_paid_box7);
        pushSection(`Form 1099-DIV #${idx + 1}${dv.payer_name ? `: ${dv.payer_name}` : ""}`, items);
      });

      (inp.form_1099_rs || []).forEach((r, idx) => {
        const items = [];
        const p = `r1099_${idx}`;
        addTextRow(items, `${p}_nm`, L("Payer", "Pagador"), L("Payer Name", "Institución / Pagador"), r.payer_name);
        addMoneyRow(items, `${p}_1`, L("Box 1", "Cas. 1"), L("Gross distribution", "Distribución bruta"), r.gross_distribution_box1);
        addMoneyRow(items, `${p}_2a`, "2a", L("Taxable amount", "Monto tributable"), r.taxable_amount_box2a);
        addMoneyRow(items, `${p}_4`, L("Box 4", "Cas. 4"), L("Federal income tax withheld", "Impuesto federal retenido"), r.fed_withheld_box4);
        addTextRow(items, `${p}_7`, L("Box 7", "Cas. 7"), L("Distribution code", "Código de distribución"), r.dist_code_box7);
        pushSection(`Form 1099-R #${idx + 1}${r.payer_name ? `: ${r.payer_name}` : ""}`, items);
      });

      (inp.form_1099_necs || []).forEach((n, idx) => {
        const items = [];
        const p = `nec_${idx}`;
        const ftype = n.form_type || "1099-NEC";
        addTextRow(items, `${p}_nm`, L("Payer", "Pagador"), L("Payer Name", "Nombre del Pagador"), n.payer_name);
        addTextRow(items, `${p}_tin`, "TIN", L("Payer's TIN", "TIN del Pagador"), n.payer_tin);
        addMoneyRow(items, `${p}_g`, L("Box 1", "Cas. 1"), L("Gross / Nonemployee compensation", "Compensación / Monto bruto"), n.nonemployee_comp_or_gross);
        addMoneyRow(items, `${p}_wh`, L("Box 4", "Cas. 4"), L("Federal income tax withheld", "Impuesto federal retenido"), n.fed_withheld);
        addMoneyRow(items, `${p}_exp`, L("Exp.", "Gastos"), L("Related business expenses", "Gastos relacionados"), n.other_expenses);
        pushSection(`${ftype} #${idx + 1}${n.payer_name ? `: ${n.payer_name}` : ""}`, items);
      });

      (inp.form_1099_bs || []).forEach((b, idx) => {
        const items = [];
        const p = `b1099_${idx}`;
        addTextRow(items, `${p}_d`, L("Desc.", "Desc."), L("Property / Security Description", "Descripción del Activo / Acción"), b.description || b.payer_name);
        addTextRow(items, `${p}_t`, L("Term", "Plazo"), L("Holding Period", "Plazo"), b.term === "long" ? L("Long-Term", "Largo Plazo") : L("Short-Term", "Corto Plazo"));
        addTextRow(items, `${p}_da`, "1b", L("Date acquired", "Fecha de compra"), b.date_acquired);
        addTextRow(items, `${p}_ds`, "1c", L("Date sold", "Fecha de venta"), b.date_sold);
        addMoneyRow(items, `${p}_pr`, "1d", L("Proceeds", "Producto de venta"), b.proceeds);
        addMoneyRow(items, `${p}_cb`, "1e", L("Cost or other basis", "Costo base"), b.cost_basis);
        addMoneyRow(items, `${p}_ws`, "1g", L("Wash sale loss disallowed", "Ajuste Wash Sale"), b.wash_sale_adj);
        addMoneyRow(items, `${p}_wh`, L("Box 4", "Cas. 4"), L("Federal income tax withheld", "Impuesto federal retenido"), b.fed_withheld_box4);
        pushSection(`Form 1099-B #${idx + 1}${b.description ? `: ${b.description}` : ""}`, items);
      });

      if (Number(inp.ssa_1099_box5_total || 0) > 0 || Number(inp.ssa_fed_withheld || 0) > 0) {
        const items = [];
        addMoneyRow(items, "ssa_5", L("Box 5", "Cas. 5"), L("Net Social Security Benefits (SSA-1099)", "Beneficios Netos Seguro Social (SSA-1099)"), inp.ssa_1099_box5_total);
        addMoneyRow(items, "ssa_6", L("Box 6", "Cas. 6"), L("Voluntary Federal Tax Withheld", "Impuesto Federal Retenido Voluntario"), inp.ssa_fed_withheld);
        pushSection("Form SSA-1099", items);
      }

      if (inp.sch_c_business_name || inp.sch_c_ein || Number(inp.sch_c_gross_receipts || 0) > 0) {
        const items = [];
        addTextRow(items, "sc_nm", L("Name", "Nombre"), L("Business Name", "Nombre del Negocio"), inp.sch_c_business_name);
        addTextRow(items, "sc_pr", L("Prof.", "Actividad"), L("Principal Business / Profession", "Actividad Principal"), inp.sch_c_profession);
        addTextRow(items, "sc_cd", "NAICS", L("6-digit Business Code (NAICS)", "Código de Actividad (6 dígitos NAICS)"), inp.sch_c_business_code);
        addTextRow(items, "sc_ein", "EIN", L("Business EIN", "EIN del Negocio"), inp.sch_c_ein);
        addMoneyRow(items, "sc_gr", L("Line 1", "Lín. 1"), L("Direct Gross Receipts", "Ingresos Brutos Directos"), inp.sch_c_gross_receipts);
        pushSection(L("Schedule C — Business Details", "Schedule C — Datos del Negocio"), items);
      }

      const extraItems = [];
      addMoneyRow(extraItems, "ex_unemp", "1099-G", L("Unemployment compensation", "Compensación por desempleo (1099-G)"), inp.sch1_unemployment_comp);
      addMoneyRow(extraItems, "ex_gamb", "W-2G", L("Gambling winnings", "Ganancias de juegos/lotería (W-2G)"), inp.sch1_gambling_winnings);
      addMoneyRow(extraItems, "ex_debt", "1099-C", L("Canceled debt", "Deuda cancelada (1099-C)"), inp.sch1_canceled_debt);
      addMoneyRow(extraItems, "ex_stud", "1098-E", L("Student loan interest paid", "Intereses préstamo estudiantil (1098-E)"), inp.sch1_student_loan_interest_paid);
      addMoneyRow(extraItems, "ex_ira", "IRA", L("Traditional IRA contributions", "Aportes IRA Tradicional"), Number(inp.sch1_trad_ira_contrib_taxpayer || 0) + Number(inp.sch1_trad_ira_contrib_spouse || 0));
      addMoneyRow(extraItems, "ex_hsa", "8889", L("HSA deduction", "Deducción HSA (Form 8889)"), inp.sch1_hsa_deduction_8889);
      addMoneyRow(extraItems, "ex_est", "1040-ES", L("Estimated tax payments paid", "Pagos estimados 1040-ES pagados"), inp.estimated_tax_payments_2026);
      pushSection(L("Other Entered Forms & Adjustments", "Otros Formularios y Ajustes Ingresados"), extraItems);

      return out;
    };

    const personalRows = buildPersonalRows();
    const formsRows = buildFormsRows();
    const formsHasAny = Boolean(
      (inp.w2s && inp.w2s.length) ||
      (inp.form_1098_mortgages && inp.form_1098_mortgages.length) ||
      (inp.vehicle_loans && inp.vehicle_loans.length) ||
      (inp.form_1095as && inp.form_1095as.length) ||
      (inp.form_1099_ints && inp.form_1099_ints.length) ||
      (inp.form_1099_divs && inp.form_1099_divs.length) ||
      (inp.form_1099_rs && inp.form_1099_rs.length) ||
      (inp.form_1099_necs && inp.form_1099_necs.length) ||
      (inp.form_1099_bs && inp.form_1099_bs.length) ||
      Number(inp.ssa_1099_box5_total || 0) > 0 ||
      Boolean(inp.sch_c_business_name) ||
      Number(inp.sch_c_gross_receipts || 0) > 0 ||
      formsRows.some((r) => !r.group)
    );
    const hasNumericRows = (arr) => Array.isArray(arr) && arr.some((r) => Math.abs(Number(r[2] || 0)) > 0.004);
    const tabHasData = {
      personal: true,
      forms: formsHasAny,
      f1040: true,
      scha: hasNumericRows(maps.scha),
      schc: Boolean(sc.has_schedule_c) || hasNumericRows(maps.schc),
      schd: Boolean(sd.has_schedule_d) || hasNumericRows(maps.schd),
      schse: Boolean(sse.has_schedule_se) || Math.abs(Number(sse.line_2_net_profit || 0)) > 0.004 || Number(sse.line_12_total_se_tax || 0) > 0,
      sch1: hasNumericRows(maps.sch1),
      sch1a: Number(s1a.line_44_total_additional_deductions || 0) > 0 || Number(s1a.line_8_total_tips || 0) > 0 || Number(s1a.line_20_total_ot || 0) > 0 || Number(s1a.line_29_total_car_interest || 0) > 0 || Number(s1a.line_43_senior_deduction || 0) > 0,
      sch2: hasNumericRows(maps.sch2),
      sch3: hasNumericRows(maps.sch3),
      f8962: Boolean(f8.has_1095a),
    };

    const allSubtabBtns = Array.from(document.querySelectorAll("#inspectorSubtabs .subtab"));
    const withDataCount = allSubtabBtns.filter((b) => tabHasData[b.dataset.subtab]).length;
    const btnWithData = document.getElementById("btnInspectorTabsWithData");
    const btnAllTabs = document.getElementById("btnInspectorTabsAll");
    if (btnWithData) {
      btnWithData.textContent = esLang ? `Solo con datos (${withDataCount})` : `Only with data (${withDataCount})`;
      btnWithData.classList.toggle("active", state.inspectorTabFilter === "with_data");
    }
    if (btnAllTabs) {
      btnAllTabs.textContent = esLang ? `Todas (${allSubtabBtns.length})` : `All (${allSubtabBtns.length})`;
      btnAllTabs.classList.toggle("active", state.inspectorTabFilter === "all");
    }
    const hideZeroChk = document.getElementById("chkInspectorHideZero");
    if (hideZeroChk) hideZeroChk.checked = Boolean(state.inspectorHideZero);

    // Show/hide tabs based on active tab filter and place discreet green dot on tabs with data
    let activeTabVisible = false;
    allSubtabBtns.forEach((btn) => {
      const key = btn.dataset.subtab;
      const hasData = Boolean(tabHasData[key]);
      const shouldHide = state.inspectorTabFilter === "with_data" && !hasData;
      btn.classList.toggle("hidden", shouldHide);
      btn.classList.toggle("has-data-tab", hasData);
      let dot = btn.querySelector(".subtab-data-dot");
      if (hasData && !dot) {
        dot = document.createElement("span");
        dot.className = "subtab-data-dot";
        dot.setAttribute("aria-hidden", "true");
        btn.prepend(dot);
      } else if (!hasData && dot) {
        dot.remove();
      }
      if (!shouldHide && key === state.activeSubtab) {
        activeTabVisible = true;
      }
    });
    if (!activeTabVisible) {
      const fallbackBtn = allSubtabBtns.find((b) => !b.classList.contains("hidden") && b.dataset.subtab === "f1040")
        || allSubtabBtns.find((b) => !b.classList.contains("hidden"));
      if (fallbackBtn) state.activeSubtab = fallbackBtn.dataset.subtab;
    }
    allSubtabBtns.forEach((b) => b.classList.toggle("active", b.dataset.subtab === state.activeSubtab));

    // Update table header labels for text vs numeric tabs
    const isRichTab = state.activeSubtab === "personal" || state.activeSubtab === "forms";
    const colLineEl = document.getElementById("ledgerColLine");
    const colAmtEl = document.getElementById("ledgerColAmt");
    if (colLineEl) colLineEl.textContent = isRichTab ? t("colField") : t("colLine");
    if (colAmtEl) {
      colAmtEl.textContent = isRichTab ? t("colVal") : t("colAmt");
      colAmtEl.style.width = isRichTab ? "290px" : "165px";
    }

    // Reset checkmarks button visibility
    const resetCopiedBtn = document.getElementById("btnInspectorResetCopied");
    if (resetCopiedBtn) {
      const copiedCount = state.inspectorCopiedKeys.size;
      resetCopiedBtn.classList.toggle("hidden", copiedCount === 0);
      if (copiedCount > 0) {
        resetCopiedBtn.textContent = `${t("inspectorResetCopiedBtn")} (${copiedCount})`;
      }
    }

    const COPY_ICON_SVG = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.5"></rect><path d="M10.5 5.5V3.8A1.3 1.3 0 0 0 9.2 2.5H3.8A1.3 1.3 0 0 0 2.5 3.8v5.4a1.3 1.3 0 0 0 1.3 1.3h1.7"></path></svg>';
    const CHECK_ICON_SVG = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.2 8.4 6.5 11.7 12.8 4.8"></path></svg>';
    const EYE_OPEN_SVG = '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1.5 8s2.4-4 6.5-4 6.5 4 6.5 4-2.4 4-6.5 4-6.5-4-6.5-4Z"></path><circle cx="8" cy="8" r="1.8"></circle></svg>';
    const EYE_OFF_SVG = '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 2l12 12"></path><path d="M6.6 6.7a1.8 1.8 0 0 0 2.7 2.5"></path><path d="M3.8 4.9C2.4 6 1.5 8 1.5 8s2.4 4 6.5 4c1.3 0 2.4-.3 3.4-.9"></path><path d="M12.2 11.1C13.6 10 14.5 8 14.5 8s-2.4-4-6.5-4c-.7 0-1.4.1-2 .3"></path></svg>';
    const copyTip = L("Copy clean value to clipboard", "Copiar valor limpio al portapapeles");
    const copiedTip = L("Copied — click to copy again", "Ya copiado — clic para copiar de nuevo");

    const body = document.getElementById("ledgerBody");
    if (isRichTab) {
      const richRows = state.activeSubtab === "personal" ? personalRows : formsRows;
      if (!richRows.length) {
        const emptyMsg = state.activeSubtab === "forms"
          ? L("No entered W-2, 1098, or 1099 forms yet in this profile.", "Aún no hay formularios W-2, 1098 o 1099 ingresados en este perfil.")
          : L("No personal details entered yet.", "Aún no hay datos personales ingresados.");
        body.innerHTML = `<tr class="ledger-empty-row"><td colspan="4">${escHtml(emptyMsg)}</td></tr>`;
      } else {
        body.innerHTML = richRows
          .map((item) => {
            if (item.group) {
              return `<tr class="ledger-group-row"><td colspan="4">${escHtml(item.group)}</td></tr>`;
            }
            const rowKey = `${state.activeSubtab}:${item.key}`;
            const isCopied = state.inspectorCopiedKeys.has(rowKey);
            const hasVal = String(item.copyVal || "").trim() !== "";
            const isSecret = Boolean(item.secret && hasVal);
            const isRevealed = isSecret && state.inspectorRevealedKeys.has(rowKey);
            const shownText = isSecret
              ? (isRevealed ? item.displayVal : maskSecretVal(item.displayVal, item.secret))
              : (item.displayVal || "—");
            const eyeTip = isRevealed ? L("Hide value", "Ocultar valor") : L("Show value", "Mostrar valor");
            const valHtml = isSecret
              ? `<span class="ledger-secret-wrap"><span class="mono">${escHtml(shownText)}</span><button type="button" class="btn-eye-inline" data-eye-key="${escHtml(rowKey)}" title="${escHtml(eyeTip)}" aria-label="${escHtml(eyeTip)}">${isRevealed ? EYE_OFF_SVG : EYE_OPEN_SVG}</button></span>`
              : `<span class="${item.isNum ? "mono" : ""}">${escHtml(shownText)}</span>`;
            const safeToastLabel = isSecret ? maskSecretVal(item.copyVal, item.secret) : String(item.copyVal || "");
            return `
              <tr class="${isCopied ? "is-copied-row" : ""}">
                <td class="mono">${escHtml(item.line)}</td>
                <td>${escHtml(item.desc)}</td>
                <td class="ledger-val-cell">${valHtml}</td>
                <td style="text-align:center">
                  ${hasVal
                    ? `<button type="button" class="btn-copy-line ${isCopied ? "is-copied" : ""}" data-copy-key="${escHtml(rowKey)}" data-copy-val="${escHtml(item.copyVal)}" data-toast-label="${escHtml(safeToastLabel)}" title="${escHtml(isCopied ? copiedTip : copyTip)}" aria-label="${escHtml(copyTip)}">${isCopied ? CHECK_ICON_SVG : COPY_ICON_SVG}</button>`
                    : '<span class="muted-sm">—</span>'}
                </td>
              </tr>
            `;
          })
          .join("");
      }
    } else {
      const rawRows = maps[state.activeSubtab] || maps.f1040;
      const visibleRows = state.inspectorHideZero
        ? rawRows.filter(([, , val]) => Math.abs(Number(val || 0)) >= 0.005)
        : rawRows;
      if (!visibleRows.length) {
        body.innerHTML = `
          <tr class="ledger-empty-row">
            <td colspan="4">
              <div>${escHtml(L("All lines in this schedule are currently $0.", "Todas las líneas de este Schedule están actualmente en $0."))}</div>
              <button type="button" class="btn-secondary" id="btnInspectorShowZeroInline" style="margin-top:8px; padding:5px 12px; font-size:12px">${escHtml(L("Show all $0 lines", "Mostrar todas las líneas en $0"))}</button>
            </td>
          </tr>
        `;
      } else {
        body.innerHTML = visibleRows
          .map(([line, desc, val, isTotal], idx) => {
            const cleanCopy = fmtCopyVal(val);
            const rowKey = `${state.activeSubtab}:${line}:${idx}`;
            const isCopied = state.inspectorCopiedKeys.has(rowKey);
            return `
            <tr class="${isTotal ? "total-row" : ""} ${isCopied ? "is-copied-row" : ""}">
              <td class="mono">${escHtml(line)}</td>
              <td>${escHtml(desc)}</td>
              <td class="mono" style="text-align:right">${fmtMoney(val)}</td>
              <td style="text-align:center">
                <button type="button" class="btn-copy-line ${isCopied ? "is-copied" : ""}" data-copy-key="${escHtml(rowKey)}" data-copy-val="${escHtml(cleanCopy)}" data-toast-label="${escHtml(cleanCopy)}" title="${escHtml(isCopied ? copiedTip : copyTip)}" aria-label="${escHtml(copyTip)}">${isCopied ? CHECK_ICON_SVG : COPY_ICON_SVG}</button>
              </td>
            </tr>
          `;
          })
          .join("");
      }
    }

    const showZeroInlineBtn = document.getElementById("btnInspectorShowZeroInline");
    if (showZeroInlineBtn) {
      showZeroInlineBtn.onclick = () => {
        state.inspectorHideZero = false;
        renderInspector();
      };
    }

    body.querySelectorAll(".btn-eye-inline").forEach((eyeBtn) => {
      eyeBtn.onclick = () => {
        const k = eyeBtn.dataset.eyeKey;
        if (!k) return;
        if (state.inspectorRevealedKeys.has(k)) state.inspectorRevealedKeys.delete(k);
        else state.inspectorRevealedKeys.add(k);
        renderInspector();
      };
    });

    body.querySelectorAll(".btn-copy-line").forEach((btn) => {
      btn.onclick = async () => {
        const val = btn.dataset.copyVal || "";
        const rowKey = btn.dataset.copyKey || "";
        const toastLabel = btn.dataset.toastLabel || val;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(val);
          }
        } catch (_err) {
          // Ignore DOM error
        }
        try {
          await window.pywebview.api.set_clipboard_text(val);
        } catch (_err2) {
          // Ignore bridge error
        }
        if (rowKey) state.inspectorCopiedKeys.add(rowKey);
        renderInspector();
        showToast(esLang ? `✓ Copiado: ${toastLabel}` : `✓ Copied: ${toastLabel}`);
      };
    });
  }

  function renderW4AndES() {
    const w4 = state.calcW4;
    const es = state.calc1040es;
    const yr = getTaxYear();
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);
    const localizeIrsDate = (raw) => {
      const txt = String(raw || "");
      if (!esLang || !txt) return txt;
      const months = {
        January: "ene",
        February: "feb",
        March: "mar",
        April: "abr",
        May: "may",
        June: "jun",
        July: "jul",
        August: "ago",
        September: "sep",
        October: "oct",
        November: "nov",
        December: "dic",
      };
      return txt.replace(
        /\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s*(\d{4})\b/g,
        (_, m, d, y) => `${d} ${months[m] || m} ${y}`
      );
    };
    if (w4) {
      const fsNames = esLang
        ? {
            single: "Soltero / Casado por separado",
            mfs: "Soltero / Casado por separado",
            mfj: "Casado declaración conjunta",
            qss: "Cónyuge sobreviviente calificado",
            hoh: "Jefe de familia",
          }
        : {
            single: "Single / Married Filing Separately",
            mfs: "Single / Married Filing Separately",
            mfj: "Married Filing Jointly",
            qss: "Qualifying Surviving Spouse",
            hoh: "Head of Household",
          };
      const fsPill = document.getElementById("w4FilingStatusPill");
      if (fsPill) {
        const fsTxt = fsNames[w4.step1_filing_status] || w4.step1_filing_status;
        fsPill.textContent = w4.is_nonresident_alien
          ? `${fsTxt} • NRA (Notice 1392)`
          : fsTxt;
        fsPill.classList.toggle("is-nra", Boolean(w4.is_nonresident_alien));
      }

      // Step 1 W-2 explicit import bar + per-field origin badges + quick period buttons (Option A)
      const w2Bar = document.getElementById("w4W2ImportBar");
      const grossPerPeriodVal = Number((state.input && state.input.w4_gross_pay_per_period) || 0);
      const curJob1Val = Number((state.input && state.input.w4_job1_annual_wages) || 0);
      const curYtdVal = Number((state.input && state.input.w4_ytd_fed_withheld) || 0);
      const w2Jobs = Array.isArray(w4.w2_available_jobs) ? w4.w2_available_jobs : [];
      const w2Box1Top = Number(w2Jobs[0] || 0);
      const w2Box2Tot = Number(w4.w2_available_withheld || 0);
      const approxEq = (a, b) => Math.abs(Number(a || 0) - Number(b || 0)) < 0.01;

      if (w2Bar) {
        if ((w4.total_taxable_wages_annual || 0) <= 0 && (w4.w2_available_total || 0) > 0) {
          w2Bar.classList.remove("hidden");
          w2Bar.innerHTML = `
            <span>${L(
              `Your Form 1040 profile has W-2 data (Box 1: ${fmtMoney(w4.w2_available_total)} · Box 2: ${fmtMoney(w2Box2Tot)}). Step 1 is currently $0.`,
              `Tu perfil 1040 tiene W-2 (Casilla 1: ${fmtMoney(w4.w2_available_total)} · Casilla 2: ${fmtMoney(w2Box2Tot)}). El Paso 1 está en $0.`
            )}</span>
            <button type="button" id="btnImportW2ToW4" class="btn-ghost-sm">📥 ${L("Load from W-2s", "Cargar desde tus W-2")}</button>
          `;
        } else if (grossPerPeriodVal > 0) {
          w2Bar.classList.remove("hidden");
          w2Bar.innerHTML = `<span>${L(
            `Job 1 annualized from Gross/Period: ${fmtMoney(grossPerPeriodVal)} × ${w4.step2_pay_periods} = <strong>${fmtMoney(w4.job1_gross_annual)}/yr</strong> (overrides Job 1 annual field).`,
            `Empleo 1 anualizado desde Bruto/Periodo: ${fmtMoney(grossPerPeriodVal)} × ${w4.step2_pay_periods} = <strong>${fmtMoney(w4.job1_gross_annual)}/año</strong> (tiene prioridad sobre salario anual).`
          )}</span>`;
        } else {
          w2Bar.classList.add("hidden");
          w2Bar.innerHTML = "";
        }
      }

      // Per-field Step 1 origin labels
      const remHintEl = document.getElementById("w4RemPeriodsHint");
      if (remHintEl) {
        const isDefaultRem = state.input && (state.input.w4_remaining_pay_periods === null || state.input.w4_remaining_pay_periods === undefined);
        remHintEl.innerHTML = isDefaultRem
          ? `<span class="w4-origin-pill">${L(`Default: ${w4.step2_pay_periods}/${w4.step2_pay_periods} (no cutoff date set)`, `Por defecto: ${w4.step2_pay_periods}/${w4.step2_pay_periods} (sin fecha de corte)`)}</span>`
          : `<span class="w4-origin-pill is-manual">${L(`Custom: ${w4.step2_remaining_pay_periods}/${w4.step2_pay_periods} left`, `Personalizado: ${w4.step2_remaining_pay_periods}/${w4.step2_pay_periods} rest.`)}</span>`;
      }
      const grossBadgeEl = document.getElementById("w4GrossOriginBadge");
      if (grossBadgeEl) {
        grossBadgeEl.innerHTML = `<span class="w4-origin-pill">${L("Not included on W-2 — optional", "No incluido en W-2 — opcional")}</span>`;
      }
      const pretaxBadgeEl = document.getElementById("w4PretaxOriginBadge");
      if (pretaxBadgeEl) {
        pretaxBadgeEl.innerHTML = `<span class="w4-origin-pill">${L("Not included on W-2 — optional", "No incluido en W-2 — opcional")}</span>`;
      }
      const ytdBadgeEl = document.getElementById("w4YtdOriginBadge");
      if (ytdBadgeEl) {
        if (w2Box2Tot > 0 && approxEq(curYtdVal, w2Box2Tot)) {
          ytdBadgeEl.innerHTML = `<span class="w4-origin-pill is-w2">${L("From W-2 (Box 2)", "Desde W-2 (Casilla 2)")}</span>`;
        } else if (w2Box2Tot > 0 && curYtdVal > 0) {
          ytdBadgeEl.innerHTML = `<span class="w4-origin-pill is-manual">${L("Manually edited", "Editado manualmente")}</span><button type="button" class="w4-origin-restore-btn" data-w4-restore="ytd">↺ ${L("Restore W-2", "Restaurar W-2")}</button>`;
        } else if (w2Box2Tot > 0) {
          ytdBadgeEl.innerHTML = `<span class="w4-origin-pill">${L("Full-year $0 YTD", "Año completo $0 YTD")}</span><button type="button" class="w4-origin-restore-btn" data-w4-restore="ytd">↺ ${L(`Use W-2 (${fmtMoney(w2Box2Tot)})`, `Usar W-2 (${fmtMoney(w2Box2Tot)})`)}</button>`;
        } else {
          ytdBadgeEl.innerHTML = curYtdVal > 0
            ? `<span class="w4-origin-pill is-manual">${L("Manually edited", "Editado manualmente")}</span>`
            : "";
        }
      }
      const job1BadgeEl = document.getElementById("w4Job1OriginBadge");
      if (job1BadgeEl) {
        if (w2Box1Top > 0 && approxEq(curJob1Val, w2Box1Top) && grossPerPeriodVal <= 0) {
          job1BadgeEl.innerHTML = `<span class="w4-origin-pill is-w2">${L("From W-2 (Box 1)", "Desde W-2 (Casilla 1)")}</span>`;
        } else if (w2Box1Top > 0 && (curJob1Val > 0 || grossPerPeriodVal > 0)) {
          job1BadgeEl.innerHTML = `<span class="w4-origin-pill is-manual">${L("Manually edited", "Editado manualmente")}</span><button type="button" class="w4-origin-restore-btn" data-w4-restore="job1">↺ ${L("Restore W-2", "Restaurar W-2")}</button>`;
        } else {
          job1BadgeEl.innerHTML = curJob1Val > 0
            ? `<span class="w4-origin-pill is-manual">${L("Manually edited", "Editado manualmente")}</span>`
            : "";
        }
      }

      // Quick 1-click period helpers when YTD > 0 (Option A — prevents double-counting full-year W-2 Box 2)
      const quickBarEl = document.getElementById("w4QuickPeriodsBar");
      if (quickBarEl) {
        if (curYtdVal > 0) {
          quickBarEl.classList.remove("hidden");
          quickBarEl.innerHTML = `
            <span>${L("Quick YTD mode:", "Ajuste rápido YTD:")}</span>
            <div class="w4-quick-period-btns">
              <button type="button" id="btnW4QuickFullYear" class="btn-ghost-sm">${L(`Full year (YTD = $0, ${w4.step2_pay_periods}/${w4.step2_pay_periods})`, `Año completo (YTD = $0, ${w4.step2_pay_periods}/${w4.step2_pay_periods})`)}</button>
              <button type="button" id="btnW4QuickYearClosed" class="btn-ghost-sm">${L("Year closed (0 left vs. 1040)", "Año cerrado (0 rest. vs. 1040)")}</button>
            </div>
          `;
        } else {
          quickBarEl.classList.add("hidden");
          quickBarEl.innerHTML = "";
        }
      }

      // Secondary job export buttons visibility
      const showSec = (w4.active_jobs_count || 0) >= 2 || (w4.step2_mode && w4.step2_mode !== "none");
      document.getElementById("btnPreviewW4Secondary")?.classList.toggle("hidden", !showSec);
      document.getElementById("btnExportW4Secondary")?.classList.toggle("hidden", !showSec);

      // Step 2 business rule note
      const step2NoteEl = document.getElementById("w4Step2RuleNote");
      if (step2NoteEl) {
        if (w4.step2_mode === "2a_estimator") {
          step2NoteEl.classList.remove("hidden");
          step2NoteEl.innerHTML = L(
            `<strong>Option 2(a):</strong> Use the official IRS Tax Withholding Estimator at <code>www.irs.gov/W4App</code> (recommended if you have self-employment income, partial-year work, or mid-year changes).`,
            `<strong>Opción 2(a):</strong> Usa el Estimador oficial de Retención del IRS en <code>www.irs.gov/W4App</code> (recomendado si tienes ingresos por cuenta propia, trabajaste parte del año o hubo cambios a mitad de año).`
          );
        } else if (showSec) {
          step2NoteEl.classList.remove("hidden");
          step2NoteEl.innerHTML = L(
            `<strong>IRS Multiple Jobs Rule:</strong> Complete Steps 3 and 4(b) <u>only</u> on the highest-paying job's W-4. Leave Steps 3 and 4 blank on secondary jobs (use <em>Export 2nd Job W-4</em> above).`,
            `<strong>Regla IRS de Múltiples Empleos:</strong> Aplica los Pasos 3 y 4(b) <u>únicamente</u> en el empleo mejor pagado y déjalos en blanco/cero en empleos secundarios (usa <em>Exportar W-4 2do Empleo</em> arriba).`
          );
        } else {
          step2NoteEl.classList.add("hidden");
        }
      }

      // Step 3 breakdown strip (3a: $2,200 | 3b: $500) + Form 1040 inheritance badge & CTC age audit
      const s3OriginEl = document.getElementById("w4Step3OriginBadge");
      if (s3OriginEl) {
        s3OriginEl.innerHTML = w4.step3_from_profile_1040
          ? `<span class="w4-origin-pill is-profile">${L("From 1040 profile", "Desde perfil 1040")}</span>`
          : "";
      }
      const s3Strip = document.getElementById("w4Step3SummaryStrip");
      if (s3Strip) {
        s3Strip.innerHTML = `
          <div class="w4-chip-kv"><span>${L("3(a) Qualifying children <17 ($2,200)", "3(a) Hijos calificados <17 ($2,200)")}:</span><strong class="mono">${w4.step3_qualifying_children_count} × $2,200 = ${fmtMoney(w4.step3_qualifying_children_credit)}</strong></div>
          <div class="w4-chip-kv"><span>${L("3(b) Other dependents ($500)", "3(b) Otros dependientes ($500)")}:</span><strong class="mono">${w4.step3_other_dependents_count} × $500 = ${fmtMoney(w4.step3_other_dependents_credit)}</strong></div>
          <div class="w4-chip-kv"><span>${L("Step 3 Total", "Total Paso 3")}:</span><strong class="mono" style="color:var(--primary)">${fmtMoney(w4.step3_total)}</strong></div>
        `;
      }
      const s3AgeEl = document.getElementById("w4Step3AgeNotice");
      if (s3AgeEl) {
        const depAudit = Array.isArray(w4.step3_dependents_audit) ? w4.step3_dependents_audit : [];
        if (depAudit.length > 0) {
          s3AgeEl.classList.remove("hidden");
          const nextYr = Number(yr) + 1;
          const rowsHtml = depAudit.map((d) => {
            const safeName = escHtml(d.label || L("Dependent", "Dependiente"));
            const ageTxt = d.age_at_year_end !== null && d.age_at_year_end !== undefined
              ? L(`Age ${d.age_at_year_end} on Dec 31, ${yr}`, `${d.age_at_year_end} años al 31/12/${yr}`)
              : L("DOB not entered", "Sin fecha de nacimiento");
            let rowCls = "w4-dep-audit-row";
            let detailMsg = "";
            if (d.status === "ctc_last_year_16") {
              rowCls += " is-near-limit";
              detailMsg = L(
                `Qualifies for $2,200 CTC in ${yr} (under 17), but turns 17 in ${nextYr} — last eligible year; will move to $500 Step 3(b) in ${nextYr} (update W-4 next year).`,
                `Sí califica para CTC ($2,200) en ${yr} (menor de 17), pero cumple 17 en ${nextYr} — último año elegible; en ${nextYr} pasará a $500 en Paso 3(b) y convendrá actualizar tu W-4.`
              );
            } else if (d.status === "aged_out_to_odc") {
              rowCls += " is-aged-out";
              detailMsg = L(
                `Age 17+ at end of ${yr}: not eligible for $2,200 CTC in Step 3(a); classified as $500 Other Dependent in Step 3(b).`,
                `Tiene 17+ años al cierre de ${yr}: no califica para CTC ($2,200) en Paso 3(a); se clasifica en Paso 3(b) ($500 Otros dependientes).`
              );
            } else if (d.status === "missing_ssn") {
              rowCls += " is-aged-out";
              detailMsg = L(
                `Missing valid employment SSN: excluded from $2,200 Step 3(a) per 2026 W-4 instructions.`,
                `Sin SSN válido para empleo: excluido de $2,200 en Paso 3(a) según instrucciones del W-4 2026.`
              );
            } else if (d.status === "missing_dob") {
              rowCls += " is-near-limit";
              detailMsg = L(
                `Enter date of birth in Personal & Dependents to confirm the under-17 CTC age rule.`,
                `Ingresa la fecha de nacimiento en Datos Personales y Dependientes para confirmar la regla de edad (< 17 años).`
              );
            } else if (d.status === "ctc_ok") {
              detailMsg = L(`Qualifies for $2,200 CTC in Step 3(a) for ${yr}.`, `Califica para CTC ($2,200) en Paso 3(a) para ${yr}.`);
            } else {
              detailMsg = L(`Other Dependent credit ($500) in Step 3(b).`, `Crédito por Otros Dependientes ($500) en Paso 3(b).`);
            }
            return `
              <div class="${rowCls}">
                <div class="w4-dep-audit-meta">
                  <div><strong>${safeName}</strong> · <span>${ageTxt}</span></div>
                  <div class="w4-dep-audit-msg">${detailMsg}</div>
                </div>
                <strong class="mono">${fmtMoney(d.credit_amount || 0)}</strong>
              </div>
            `;
          }).join("");
          const inheritNote = `<div class="w4-step3-inherit-note">${L(
            "Inherited from Personal & Dependents (Form 1040). Clicking Clear resets only the W-4 draft and keeps your 1040 dependents intact.",
            "Heredado desde Datos Personales y Dependientes (Form 1040). Pulsar Limpiar solo reinicia el borrador W-4 y conserva tus dependientes del 1040."
          )}</div>`;
          s3AgeEl.innerHTML = inheritNote + rowsHtml;
        } else {
          s3AgeEl.classList.add("hidden");
          s3AgeEl.innerHTML = "";
        }
      }

      // Exempt verification sub-box
      const exBox = document.getElementById("w4ExemptVerifyBox");
      if (exBox) {
        exBox.classList.toggle("hidden", !w4.exempt_requested);
        const exNote = document.getElementById("w4ExemptRenewalNote");
        if (exNote) {
          exNote.textContent = L(
            "IRS 2026 Rule: Checking Exempt leaves Steps 2–4 blank on the PDF. Exempt status expires in February 2027 — you must submit a new Form W-4 for 2027.",
            "Regla IRS 2026: Al marcar Exento, los Pasos 2–4 quedan en blanco en el PDF. La exención vence en febrero de 2027 y deberás entregar un nuevo W-4 para 2027."
          );
        }
      }

      // Deductions Worksheet 15-Line breakdown (Step 4b)
      const syncHint = document.getElementById("w4ItemizedSyncHint");
      if (syncHint) {
        syncHint.innerHTML = w4.ws_itemized_auto_synced
          ? L(
              "Auto-synced Lines 6a–6e from your Schedule A / Form 1098 entries. Enter manual amounts below only if you want to override them for W-4 planning. Note: Line 1b overtime uses only the extra 'half-time' portion.",
              "Líneas 6a–6e sincronizadas automáticamente desde tu Schedule A / Form 1098. Llena los campos abajo solo si deseas sobrescribirlos para el W-4. Nota: Línea 1b de horas extra incluye solo la porción del 'medio tiempo' adicional."
            )
          : L(
              "Lines 1a–5 sync from W-2 / 1099 / Schedule 1 / 1-A. Standard deduction 2026: $16,100 (Single/MFS), $24,150 (HOH), $32,200 (MFJ). Note: Line 1b overtime covers only the extra 'half-time' premium.",
              "Líneas 1a–5 sincronizadas desde W-2 / 1099 / Schedule 1 / 1-A. Deducción estándar 2026: $16,100 (Soltero/MFS), $24,150 (Jefe de familia), $32,200 (Casado conjunta). Nota: Línea 1b horas extra cubre solo la porción del 'medio tiempo' extra."
            );
      }
      const ws15Box = document.getElementById("w4Worksheet15Box");
      if (ws15Box) {
        const wsRows = [
          ["1a", L("Qualified tips (up to $25,000)", "Propinas calificadas (hasta $25,000)"), w4.ws_line1a_tips],
          ["1b", L("Qualified overtime ('half-time' portion, up to $12.5k/$25k)", "Horas extra calificadas ('medio tiempo' extra, hasta $12.5k/$25k)"), w4.ws_line1b_overtime],
          ["1c", L("New passenger vehicle loan interest (up to $10,000)", "Intereses préstamo vehículo nuevo (hasta $10,000)"), w4.ws_line1c_car_interest],
          ["2", L("Subtotal Schedule 1-A deductions (1a+1b+1c)", "Subtotal deducciones Schedule 1-A (1a+1b+1c)"), w4.ws_line2_sch1a_subtotal],
          ["3a/3b", L("Age 65+ additional deduction ($6,000 / $12,000)", "Deducción adicional mayores de 65+ ($6,000 / $12,000)"), w4.ws_line4_senior_subtotal],
          ["5", L("Schedule 1 adjustments (IRA, student loan, HSA, educator $350)", "Ajustes Schedule 1 (IRA, préstamo estud., HSA, educador $350)"), w4.ws_line5_sch1_adjustments],
          ["7", L("Itemized deductions subtotal (6a–6e)", "Subtotal deducciones detalladas (6a–6e)"), w4.ws_line7_itemized_sum],
          ["10", L("Limited itemized deductions (37% cap / Line 8b rule)", "Detalladas tras límite (regla 37% / Línea 8b)"), w4.ws_line10_limited_itemized],
          ["11", L("2026 Standard Deduction", "Deducción Estándar 2026"), w4.ws_line11_std_ded],
          ["12", L("Non-itemizer cash charity ($1,000 / $2,000 MFJ)", "Caridad en efectivo sin detallar ($1,000 / $2,000 MFJ)"), w4.ws_line12_cash_charity],
          ["14", L("Excess over standard deduction (or Line 12)", "Excedente sobre deducción estándar (o Línea 12)"), w4.ws_line14_excess_deductions],
          ["15", L("Total Step 4(b) Deductions (2 + 4 + 5 + 14)", "Total Paso 4(b) Deducciones (2 + 4 + 5 + 14)"), w4.ws_line15_total_step4b, true],
        ];
        ws15Box.innerHTML = wsRows
          .map(
            ([ln, lbl, val, isTot]) =>
              `<div class="w4-ws-row${isTot ? " is-total" : ""}"><span><strong>L${ln}</strong> ${lbl}</span><span class="mono">${fmtMoney(val)}</span></div>`
          )
          .join("");
      }

      // Pub. 15-T Projection Panel
      const projBox = document.getElementById("w4ProjectionBox");
      if (projBox) {
        const balNoChg = Number(w4.projected_balance_no_changes || 0);
        const balWithW4 = Number(w4.projected_balance_with_w4 || 0);
        const fmtBal = (b) =>
          b > 0.5
            ? `${L("Deficit", "Déficit")}: ${fmtMoney(b)}`
            : b < -0.5
              ? `${L("Surplus", "Exceso")}: ${fmtMoney(Math.abs(b))}`
              : `${L("Balanced", "Equilibrado")} ($0)`;
        const balCls = (b) => (b > 50 ? " is-owe" : b < -50 ? " is-refund" : "");
        projBox.innerHTML = `
          <div class="w4-panel-head">
            <span>${L("2026 Pub. 15-T Withholding Projection", "Proyección Anual IRS Pub. 15-T (2026)")}</span>
            <span class="mono" style="font-size:11px; color:var(--muted)">${w4.step2_remaining_pay_periods}/${w4.step2_pay_periods} ${L("periods left", "periodos rest.")}</span>
          </div>
          <div class="w4-kpi-grid">
            <div class="w4-kpi">
              <div class="w4-kpi-lbl">${L("Projected 2026 Federal Tax", "Impuesto Federal Proyectado")}</div>
              <div class="w4-kpi-val mono">${fmtMoney(w4.projected_annual_tax)}</div>
            </div>
            <div class="w4-kpi">
              <div class="w4-kpi-lbl">${L("Withholding (No Changes)", "Retención (Sin Cambios)")}</div>
              <div class="w4-kpi-val mono">${fmtMoney(w4.projected_withholding_no_changes)}</div>
            </div>
            <div class="w4-kpi">
              <div class="w4-kpi-lbl">${L("Balance Without Changes", "Balance Sin Cambios")}</div>
              <div class="w4-kpi-val mono${balCls(balNoChg)}">${fmtBal(balNoChg)}</div>
            </div>
            <div class="w4-kpi">
              <div class="w4-kpi-lbl">${L("Projected Balance With This W-4", "Balance Con Este W-4")}</div>
              <div class="w4-kpi-val mono${balCls(balWithW4)}">${fmtBal(balWithW4)}</div>
            </div>
          </div>
          <div class="kv-row"><span>${L("Taxable Wages (After Pre-Tax Deductions)", "Salarios Gravables (Neto Pre-Tax)")}</span><strong class="mono">${fmtMoney(w4.total_taxable_wages_annual)}</strong></div>
          <div class="kv-row"><span>${L("Est. Withholding / Paycheck (Baseline → New W-4)", "Retención Est. / Cheque (Actual → Nuevo W-4)")}</span><strong class="mono">${fmtMoney(w4.baseline_withholding_per_period)} → ${fmtMoney(w4.w4_withholding_per_period)}</strong></div>
        `;
      }

      // Smart Adjustment Advisor (Deficit / Surplus / 0 Remaining Periods / Exempt)
      const advBox = document.getElementById("w4AdvisorBox");
      if (advBox) {
        let cls = "w4-advisor-box is-balanced";
        let html = "";
        const balLeftWithW4 = Number(w4.projected_balance_with_w4 || 0);
        const addlNeeded4c = (w4.step2_remaining_pay_periods > 0 && balLeftWithW4 > 50)
          ? Math.round((balLeftWithW4 / w4.step2_remaining_pay_periods) * 100) / 100
          : 0;
        if (w4.adjustment_direction === "no_periods_left") {
          cls = "w4-advisor-box is-warn";
          html = L(
            `<strong>0 Remaining Pay Periods in 2026:</strong> Payroll withholding can no longer be adjusted for 2026. If you have a projected deficit (${fmtMoney(Math.max(0, w4.projected_balance_no_changes))}), consider a quarterly estimated payment via <strong>Form 1040-ES</strong> below or IRS Direct Pay.`,
            `<strong>0 Periodos de Pago Restantes en 2026:</strong> Ya no quedan cheques en el año para ajustar retención vía W-4. Si tienes déficit proyectado (${fmtMoney(Math.max(0, w4.projected_balance_no_changes))}), usa <strong>Form 1040-ES</strong> abajo o IRS Direct Pay.`
          );
        } else if (w4.adjustment_direction === "exempt") {
          cls = "w4-advisor-box is-warn";
          html = L(
            `<strong>Exempt Status Active:</strong> Employer withholding is projected at <strong>$0/paycheck</strong>. Remember this expires February 2027.`,
            `<strong>Exención Activa:</strong> La retención patronal proyectada es <strong>$0/cheque</strong>. Recuerda renovar con un nuevo W-4 en febrero de 2027.`
          );
        } else if (w4.adjustment_direction === "deficit" && w4.recommended_step4c_adjustment > 0) {
          cls = balLeftWithW4 <= 50 ? "w4-advisor-box is-balanced" : "w4-advisor-box is-deficit";
          const coveredNote = balLeftWithW4 <= 50
            ? L(
                `<strong>✓ Shortfall Covered by This W-4:</strong> Without changes you had a ${fmtMoney(w4.projected_balance_no_changes)} deficit, which your current W-4 settings already resolve.`,
                `<strong>✓ Déficit Cubierto por Este W-4:</strong> Sin cambios tenías un déficit de ${fmtMoney(w4.projected_balance_no_changes)}, el cual ya queda cubierto con los ajustes actuales de tu W-4.`
              )
            : L(
                `<strong>Projected Withholding Shortfall (${fmtMoney(w4.projected_balance_no_changes)} without changes):</strong> To cover the remaining gap over <strong>${w4.step2_remaining_pay_periods}</strong> pay periods, add <strong class="mono">${fmtMoney(addlNeeded4c)}/period</strong> in <strong>Step 4(c)</strong> (total ${fmtMoney(w4.recommended_step4c_adjustment)}/period vs. baseline).`,
                `<strong>Déficit Proyectado de Retención (${fmtMoney(w4.projected_balance_no_changes)} sin cambios):</strong> Para cubrir el faltante restante en <strong>${w4.step2_remaining_pay_periods}</strong> periodos, agrega <strong class="mono">${fmtMoney(addlNeeded4c)}/periodo</strong> en el <strong>Paso 4(c)</strong> (total ${fmtMoney(w4.recommended_step4c_adjustment)}/periodo frente a línea base).`
              );
          html = `
            <div>${coveredNote}</div>
            ${addlNeeded4c > 0 ? `<div class="w4-advisor-actions"><button type="button" id="btnApplyRecommended4c" class="btn-secondary" data-add="${addlNeeded4c}">${L("Add to Step 4(c)", "Sumar al Paso 4(c)")}</button></div>` : ""}
          `;
        } else if (w4.adjustment_direction === "surplus") {
          const baseSurp = Math.abs(w4.projected_balance_no_changes || 0);
          const remSurp = balLeftWithW4 < -50 ? Math.abs(balLeftWithW4) : 0;
          const curStep3 = Number(w4.step3_total || 0);
          const curStep4b = Number(w4.step4b_deductions || 0);
          const addStep3 = Number(w4.remaining_step3_additional || 0);
          const addStep4b = Number(w4.remaining_step4b_additional || 0);
          const pdfOnlyNote = L(
            `<div style="margin-top:6px; font-size:11.3px; opacity:0.9">📄 <strong>Exported PDF:</strong> Form W-4 (2026) PDF stamps <em>only</em> the confirmed fields currently entered in this form, never hypothetical suggestions above.</div>`,
            `<div style="margin-top:6px; font-size:11.3px; opacity:0.9">📄 <strong>PDF exportado:</strong> El Formulario W-4 (2026) exportado solo refleja los campos confirmados actualmente en el formulario, no los escenarios hipotéticos sugeridos arriba.</div>`
          );
          if (remSurp <= 0) {
            cls = "w4-advisor-box is-balanced";
            html = L(
              `<strong>✓ Over-Withholding Covered by This W-4:</strong> Without changes you had a projected surplus of ${fmtMoney(baseSurp)}, which the values already applied in this form (Step 3: <strong class="mono">${fmtMoney(curStep3)}</strong> / Step 4(b): <strong class="mono">${fmtMoney(curStep4b)}</strong>) already resolve. <strong>No additional adjustment is needed.</strong>`,
              `<strong>✓ Exceso Cubierto por Este W-4:</strong> Sin cambios había un exceso proyectado de ${fmtMoney(baseSurp)}, pero los valores ya aplicados en este formulario (Paso 3: <strong class="mono">${fmtMoney(curStep3)}</strong> / Paso 4(b): <strong class="mono">${fmtMoney(curStep4b)}</strong>) ya lo corrigen. <strong>No necesitas agregar ajustes adicionales.</strong>`
            ) + pdfOnlyNote;
          } else {
            cls = "w4-advisor-box is-surplus";
            const margPct = Math.round((w4.marginal_tax_rate || 0) * 100);
            const totStep3 = curStep3 + addStep3;
            const totStep4b = curStep4b + addStep4b;
            html = L(
              `<strong>Remaining Over-Withholding (${fmtMoney(remSurp)} even with this W-4):</strong> Even after credits/deductions already loaded in this form, you are projected to overpay over the remaining ${w4.step2_remaining_pay_periods} periods. Choose <strong>only ONE</strong> of these <strong>additional</strong> adjustments (do not duplicate existing credits or apply both):<br>`
              + `• <strong>Step 3 (Credits):</strong> add <strong class="mono">+${fmtMoney(addStep3)}</strong> additional (from ${fmtMoney(curStep3)} → <strong class="mono">${fmtMoney(totStep3)}</strong> total, only if eligible for credits).<br>`
              + `• <strong>Step 4(b) (Deductions):</strong> add <strong class="mono">+${fmtMoney(addStep4b)}</strong> additional (from ${fmtMoney(curStep4b)} → <strong class="mono">${fmtMoney(totStep4b)}</strong> total, at ${margPct}% marginal rate).`,
              `<strong>Exceso Restante de Retención (${fmtMoney(remSurp)} aun con este W-4):</strong> Incluso con los créditos y deducciones ya cargados en el formulario, seguirías pagando de más en los ${w4.step2_remaining_pay_periods} periodos restantes. Elige <strong>solo UNA</strong> de estas opciones (son <strong>montos adicionales</strong> a lo ya cargado; no dupliques créditos ni apliques ambas):<br>`
              + `• <strong>Paso 3 (Créditos):</strong> sumar <strong class="mono">+${fmtMoney(addStep3)}</strong> adicionales (pasaría de ${fmtMoney(curStep3)} a <strong class="mono">${fmtMoney(totStep3)}</strong> total, solo si calificas a créditos).<br>`
              + `• <strong>Paso 4(b) (Deducciones):</strong> sumar <strong class="mono">+${fmtMoney(addStep4b)}</strong> adicionales (pasaría de ${fmtMoney(curStep4b)} a <strong class="mono">${fmtMoney(totStep4b)}</strong> total, tasa marginal ${margPct}%).`
            ) + pdfOnlyNote;
          }
        } else {
          cls = "w4-advisor-box is-balanced";
          html = L(
            `<strong>On Track:</strong> Your projected 2026 withholding is closely aligned with your estimated federal tax (within ±$50).`,
            `<strong>Retención Equilibrada:</strong> Tu retención proyectada 2026 está alineada con tu impuesto federal estimado (diferencia dentro de ±$50).`
          );
        }
        advBox.className = cls;
        advBox.innerHTML = html;
      }

      // Structured IRS Compliance Warnings
      const warnBox = document.getElementById("w4WarningsBox");
      if (warnBox) {
        const warnTextMap = {
          exempt_needs_confirm: [
            "danger",
            L(
              "⚠️ Exempt eligibility unconfirmed: You must confirm BOTH conditions ($0 tax in 2025 AND $0 expected in 2026) before claiming Exempt.",
              "⚠️ Elegibilidad Exento sin confirmar: Debes confirmar AMBAS condiciones ($0 impuesto en 2025 Y $0 esperado en 2026) antes de reclamar Exento."
            ),
          ],
          exempt_inconsistent_with_tax: [
            "danger",
            L(
              "⚠️ Warning: You checked Exempt, but your projected 2026 federal tax is greater than $0. Improperly claiming Exempt can cause IRS penalties.",
              "⚠️ Alerta: Marcaste Exento, pero tu impuesto federal proyectado 2026 es mayor a $0. Reclamar Exento sin calificar puede generar multas del IRS."
            ),
          ],
          exempt_blocked_nra: [
            "danger",
            L(
              "⚠️ IRS Notice 1392: Nonresident aliens generally cannot claim Exempt on Form W-4 (Exemption was disabled automatically).",
              "⚠️ Aviso 1392 del IRS: Los extranjeros no residentes generalmente no pueden reclamar Exento en el W-4 (la exención fue desactivada automáticamente)."
            ),
          ],
          nra_notice_1392: [
            "warn",
            L(
              "ℹ️ IRS Notice 1392 (Nonresident Alien): Step 1(c) is locked to Single/MFS, standard deduction is excluded from Pub. 15-T withholding, and 'NRA' will be stamped below Step 4(c) on the PDF.",
              "ℹ️ Aviso 1392 del IRS (No Residente Fiscal): El Paso 1(c) se fija en Soltero/MFS, no aplica deducción estándar en Pub. 15-T y se estampará 'NRA' debajo del Paso 4(c) en el PDF."
            ),
          ],
          over_3_jobs_or_120k: [
            "warn",
            L(
              "⚠️ More than 3 jobs or >1 job over $120,000: Per 2026 W-4 Page 3 instructions, use IRS Pub. 505 or the IRS Estimator (irs.gov/W4App) for higher precision.",
              "⚠️ Más de 3 empleos o más de 1 empleo >$120,000: Según la Pág. 3 del W-4 2026, usa la Pub. 505 o el Estimador del IRS (irs.gov/W4App) para mayor exactitud."
            ),
          ],
          se_income_use_estimator: [
            "warn",
            L(
              "ℹ️ Self-employment income detected: IRS W-4 Step 2(a) recommends using irs.gov/W4App or making Form 1040-ES quarterly payments to cover SE tax.",
              "ℹ️ Ingresos de trabajo independiente detectados: El Paso 2(a) del W-4 recomienda usar irs.gov/W4App o pagos trimestrales Form 1040-ES para cubrir el impuesto SE."
            ),
          ],
          step3_missing_ssn: [
            "warn",
            L(
              `⚠️ 2026 W-4 Caution: ${w4.step3_excluded_missing_ssn_count} child dependent(s) lacked a valid employment SSN and were excluded from the $2,200 Step 3(a) credit.`,
              `⚠️ Aviso W-4 2026: ${w4.step3_excluded_missing_ssn_count} dependiente(s) menor(es) sin SSN válido para empleo fueron excluidos del crédito de $2,200 del Paso 3(a).`
            ),
          ],
          step3_dep_aged_out: [
            "warn",
            L(
              `ℹ️ CTC Age Rule (<17): One or more dependents are age 17+ at end of ${yr} and were reclassified from $2,200 Step 3(a) to $500 Step 3(b) (consistent with the exported W-4 PDF).`,
              `ℹ️ Regla de edad CTC (<17): Uno o más dependientes tienen 17+ años al cierre de ${yr} y fueron reclasificados de $2,200 (Paso 3a) a $500 (Paso 3b), reflejado igual en el PDF del W-4.`
            ),
          ],
          pretax_no_double_count: [
            "warn",
            L(
              `✓ Pre-tax payroll deductions (${fmtMoney(w4.annual_pretax_deductions)}/yr) reduce federal taxable wages directly in Pub. 15-T and are NOT duplicated in Step 4(b).`,
              `✓ Deducciones pre-tax de nómina (${fmtMoney(w4.annual_pretax_deductions)}/año) reducen el salario gravable en Pub. 15-T y NO se duplican en el Paso 4(b).`
            ),
          ],
          ytd_with_full_year_periods: [
            "warn",
            L(
              `⚠️ You entered YTD withholding (${fmtMoney(w4.ytd_fed_withheld)}), while all ${w4.step2_pay_periods}/${w4.step2_pay_periods} pay periods are still marked as remaining. Update "Remaining Pay Periods in 2026" to the checks left this year (or set YTD to $0 for a full-year plan) so withholding is not double-counted.`,
              `⚠️ Ingresaste retención acumulada YTD (${fmtMoney(w4.ytd_fed_withheld)}) pero siguen marcados los ${w4.step2_pay_periods}/${w4.step2_pay_periods} periodos como restantes. Ajusta "Periodos de Pago Restantes en 2026" a los cheques que te faltan (o deja YTD en $0 para planificar el año completo) para no duplicar la retención.`
            ),
          ],
        };
        const activeWarnCodes = (w4.warnings || []).filter((code) => Boolean(warnTextMap[code]));
        warnBox.innerHTML = activeWarnCodes
          .map((code) => {
            const [sev, txt] = warnTextMap[code];
            return `<div class="w4-alert-item${sev === "danger" ? " is-danger" : ""}">${txt}</div>`;
          })
          .join("");
      }

      // Field-by-Field Mapping to Official 2026 Form W-4 PDF
      const blankTxt = L("Leave blank", "Dejar en blanco");
      const checkedTxt = L("☑ Checked", "☑ Marcada");
      const uncheckedTxt = L("☐ Unchecked", "☐ Sin marcar");
      const isEx = Boolean(w4.exempt_written);
      document.getElementById("w4ResultsBox").innerHTML = `
        <div class="w4-panel-head">
          <span>${L("Official 2026 Form W-4 PDF Field Map (Primary Job)", "Mapa Campo por Campo al PDF Oficial W-4 2026 (Empleo Principal)")}</span>
        </div>
        <div class="w4-pdf-map">
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 1(c)", "Paso 1(c)")}</span> ${L("Filing Status", "Estado civil")}</span><strong>${fsNames[w4.step1_filing_status] || w4.step1_filing_status}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 2(c)", "Paso 2(c)")}</span> ${L("Two Jobs Checkbox", "Casilla 2 empleos")}</span><strong>${isEx ? blankTxt : (w4.step2_checkbox ? checkedTxt : uncheckedTxt)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 3(a)", "Paso 3(a)")}</span> ${L("Qualifying children <17 ($2,200)", "Hijos calificados <17 ($2,200)")}</span><strong class="mono">${isEx ? blankTxt : fmtMoney(w4.step3_qualifying_children_credit)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 3(b)", "Paso 3(b)")}</span> ${L("Other dependents ($500)", "Otros dependientes ($500)")}</span><strong class="mono">${isEx ? blankTxt : fmtMoney(w4.step3_other_dependents_credit)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 3", "Paso 3")}</span> ${L("Total Dependents & Credits", "Total Créditos y Dependientes")}</span><strong class="mono">${isEx ? blankTxt : fmtMoney(w4.step3_total)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 4(a)", "Paso 4(a)")}</span> ${L("Other Income (Not from jobs)", "Otros ingresos sin retención")}</span><strong class="mono">${isEx ? blankTxt : fmtMoney(w4.step4a_other_income)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 4(b)", "Paso 4(b)")}</span> ${L("Deductions (Worksheet L15)", "Deducciones (Hoja Lín. 15)")}</span><strong class="mono">${isEx ? blankTxt : fmtMoney(w4.step4b_deductions)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Step 4(c)", "Paso 4(c)")}</span> ${L("Extra Withholding / Period", "Retención adicional / periodo")}</span><strong class="mono" style="color:var(--primary)">${isEx ? blankTxt : fmtMoney(w4.step4c_extra_withholding_per_period)}</strong></div>
          <div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">${L("Exempt", "Exento")}</span> ${L("2026 Checkbox (Step 4–5)", "Casilla 2026 (entre Paso 4 y 5)")}</span><strong>${isEx ? checkedTxt : uncheckedTxt}</strong></div>
          ${w4.nra_note_text ? `<div class="w4-pdf-row"><span><span class="w4-pdf-box-tag">Notice 1392</span> ${L("Below Step 4(c)", "Debajo del Paso 4(c)")}</span><strong class="mono">NRA</strong></div>` : ""}
        </div>
      `;

      // Privacy & Legal Estimate Disclaimer
      const discBox = document.getElementById("w4DisclaimerBox");
      if (discBox) {
        discBox.innerHTML = L(
          "🔒 <strong>100% Local &amp; Private:</strong> Salaries, SSNs, and withholding calculations stay strictly on this computer (zero internet transmission). <strong>Estimate Notice:</strong> Results are an informative estimate based on 2026 IRS Form W-4 &amp; Publication 15-T tables and do not replace professional tax advice or the official IRS Tax Withholding Estimator (irs.gov/W4App). Nonresident aliens must follow IRS Notice 1392.",
          "🔒 <strong>100 % Local y Privado:</strong> Tus salarios, SSN y cálculos se procesan únicamente en este equipo sin enviarse a internet. <strong>Aviso Legal:</strong> Este resultado es una estimación informativa basada en las tablas 2026 del Formulario W-4 y la Publicación 15-T del IRS; no constituye asesoría fiscal legal ni sustituye al Estimador oficial del IRS (irs.gov/W4App). Los extranjeros no residentes deben seguir el Aviso 1392 del IRS."
        );
      }
    }
    if (es) {
      // 1. Prior-year 2025 tax badge ("Not entered" / "2025 Safe Harbor active")
      const esPriorBadge = document.getElementById("esPriorTaxBadge");
      if (esPriorBadge) {
        esPriorBadge.innerHTML = es.prior_year_2025_tax_entered
          ? `<span class="w4-origin-pill is-w2">${L(
              es.safe_harbor_prior_multiplier > 1.0 ? "2025 entered (110% rule)" : "2025 entered (100% rule)",
              es.safe_harbor_prior_multiplier > 1.0 ? "Capturado (regla 110%)" : "Capturado (regla 100%)"
            )}</span>`
          : `<span class="w4-origin-pill">${L("Not entered", "No capturado")}</span>`;
      }

      // 2. Non-blocking $0 PDF draft notice
      const esZeroNote = document.getElementById("esZeroPdfNote");
      if (esZeroNote) {
        if (es.all_vouchers_zero) {
          esZeroNote.classList.remove("hidden");
          esZeroNote.innerHTML = L(
            `📄 <strong>$0 Vouchers Notice:</strong> There is no estimated payment due — <em>View</em> / <em>Export 1040-ES PDF</em> remains available and will generate a draft worksheet with <strong>$0</strong> payment vouchers.`,
            `📄 <strong>Aviso PDF en $0:</strong> No hay saldo trimestral a pagar — <em>Ver</em> y <em>Exportar 1040-ES PDF</em> siguen disponibles y generarán un borrador con comprobantes en <strong>$0</strong>.`
          );
        } else {
          esZeroNote.classList.add("hidden");
          esZeroNote.innerHTML = "";
        }
      }

      // 3. Safe Harbor basis explanation (90% / 66⅔% current vs 100%/110% prior)
      const basisLabels = {
        current_90pct: es.prior_year_2025_tax_entered
          ? L(`Safe Harbor basis: 90% of ${yr} tax (lower than 2025 rule).`, `Base Safe Harbor: 90% de ${yr} (menor que la regla 2025).`)
          : L(`Safe Harbor basis: 90% of ${yr} tax (2025 tax not entered — 100%/110% prior-year rule not applied).`, `Base Safe Harbor: 90% de ${yr} (impuesto 2025 no capturado — no aplica regla 100%/110% de 2025).`),
        current_66pct_farmer: es.prior_year_2025_tax_entered
          ? L(`Farmer/Fisherman Safe Harbor: 66⅔% of ${yr} tax (single payment due Jan 15, ${Number(yr) + 1}, or file & pay by Mar 1, ${Number(yr) + 1}).`, `Safe Harbor Agricultor/Pescador: 66⅔% de ${yr} (1 solo pago el 15 ene ${Number(yr) + 1}, o radicar y pagar antes del 1 mar ${Number(yr) + 1}).`)
          : L(`Farmer/Fisherman Safe Harbor: 66⅔% of ${yr} tax (2025 tax not entered; 1 payment due Jan 15, ${Number(yr) + 1}, or file & pay by Mar 1, ${Number(yr) + 1}).`, `Safe Harbor Agricultor/Pescador: 66⅔% de ${yr} (impuesto 2025 no capturado; 1 pago el 15 ene ${Number(yr) + 1}, o radicar y pagar al 1 mar ${Number(yr) + 1}).`),
        prior_100pct: L(`Safe Harbor basis: 100% of 2025 prior-year tax (lower than 90% of ${yr}).`, `Base Safe Harbor: 100% del impuesto de 2025 (menor que 90% de ${yr}).`),
        prior_110pct: L(`Safe Harbor basis: 110% of 2025 tax (2025 AGI > $150k / $75k MFS).`, `Base Safe Harbor: 110% del impuesto de 2025 (AGI 2025 > $150k / $75k MFS).`),
      };
      const shNoteTxt = basisLabels[es.safe_harbor_basis] || basisLabels.current_90pct;

      // 4. Vouchers with dynamic date badges (Past due vs Next due) + Farmer/Fisherman schedule tag
      const vRows = (es.vouchers || [])
        .map((v) => {
          const isPast = v.date_status === "past";
          const isNext = v.date_status === "next";
          const isFarmerSkip = Boolean(v.farmer_skipped);
          const rowCls = `es-voucher-row${isNext ? " is-next" : (isPast ? " is-past" : "")}`;
          let pillHtml = "";
          if (isFarmerSkip) {
            pillHtml = `<span class="es-date-pill is-farmer-skip">${L("Not required (66⅔% schedule)", "No requerido (calendario especial)")}</span>`;
          } else if (isPast) {
            pillHtml = `<span class="es-date-pill is-past">${L("Past due", "Fecha pasada")}</span>`;
          } else if (isNext) {
            pillHtml = `<span class="es-date-pill is-next">${L("Next due", "Próximo vencimiento")}</span>`;
          }
          return `
            <div class="${rowCls}">
              <div class="es-voucher-left">
                <span><strong>${v.label}</strong> (${localizeIrsDate(v.due_date)})</span>
                ${pillHtml}
              </div>
              <strong class="mono">${fmtMoney(v.amount_to_pay)}</strong>
            </div>
          `;
        })
        .join("");

      const netBalVal = Number(es.line_14b_remaining_balance || 0);
      const netBalTxt = netBalVal <= 0
        ? `${fmtMoney(0)} (${L("covered", "cubierto")})`
        : fmtMoney(netBalVal);
      const refCreditsRow = Number(es.line_11b_refundable_credits || 0) > 0
        ? `<div class="kv-row"><span>${L("Line 11b Refundable Credits (from 1040)", "Línea 11b Créditos Reembolsables (perfil 1040)")}</span><strong class="mono">−${fmtMoney(es.line_11b_refundable_credits)}</strong></div>`
        : "";

      const l11cTip = L(
        "IRS Form 1040-ES (p. 10) uses the continuous Tax Rate Schedules, whereas Form 1040 and Form 4868 use the IRS $50-bracket Tax Table — a $1–$2 difference is normal and follows official IRS instructions.",
        "El Formulario 1040-ES (pág. 10) usa las escalas continuas (Tax Rate Schedules), mientras que el Form 1040 y el Form 4868 usan la tabla por tramos de $50 del IRS (Tax Table); una diferencia de $1–$2 es normal y sigue las instrucciones oficiales del IRS."
      );
      document.getElementById("esVouchersBox").innerHTML = `
        <div class="kv-row"><span>${L(`Line 11c Total Estimated ${yr} Tax`, `Línea 11c Impuesto Total Estimado ${yr}`)} <span class="es-inline-tip" tabindex="0" title="${escHtml(l11cTip)}" aria-label="${escHtml(l11cTip)}">ⓘ</span></span><strong class="mono">${fmtMoney(es.line_11c_total_estimated_tax)}</strong></div>
        ${refCreditsRow}
        <div class="kv-row"><span>${L("Line 13 Expected Withholding (from 1040 profile)", "Línea 13 Retenciones Estimadas (desde perfil 1040)")}</span><strong class="mono">−${fmtMoney(es.line_13_expected_withholding)}</strong></div>
        <div class="kv-row"><span>${L("Line 14b Estimated Net Balance (11c − 13)", "Línea 14b Saldo Neto Estimado (Lín. 11c − Lín. 13)")}</span><strong class="mono">${netBalTxt}</strong></div>
        <div class="kv-row"><span>${L("Line 12c Required Annual Payment (Safe Harbor)", "Línea 12c Pago Anual Requerido (Safe Harbor)")}</span><strong class="mono">${fmtMoney(es.line_12c_required_annual_payment)}</strong></div>
        <div class="es-sh-note${es.prior_year_2025_tax_entered ? "" : " is-no-prior"}">${shNoteTxt}</div>
        <div class="kv-row"><span>${L("Estimated Payments Required?", "¿Requiere Pagos Trimestrales?")}</span><strong>${es.estimated_payments_required ? L("YES", "SÍ") : L("NO (<$1,000 or covered)", "NO (<$1,000 o cubierto)")}</strong></div>
        <div class="es-vouchers-list">${vRows}</div>
      `;
    }
    const f48 = state.calc4868;
    const f48Box = document.getElementById("f4868SummaryBox");
    const f48ZeroNote = document.getElementById("f4868ZeroPdfNote");
    if (f48 && f48Box) {
      if (f48ZeroNote) {
        if (f48.has_zero_balance_due) {
          f48ZeroNote.classList.remove("hidden");
          f48ZeroNote.innerHTML = L(
            `📄 <strong>$0 Balance Due:</strong> You owe <strong>$0</strong> (or expect a refund) — no payment is needed on Line 7, yet you can still file Form 4868 if you need more time until <strong>${escHtml(f48.extended_due_date)}</strong> to submit Form 1040.`,
            `📄 <strong>Saldo Pendiente $0:</strong> No debes saldo (o tienes reembolso) — no necesitas enviar pago en Línea 7, pero aún puedes presentar el Form 4868 si necesitas plazo hasta el <strong>${escHtml(localizeIrsDate(f48.extended_due_date))}</strong> para radicar.`
          );
        } else {
          f48ZeroNote.classList.add("hidden");
          f48ZeroNote.innerHTML = "";
        }
      }
      const f48Notes = [];
      if (f48.deadline_rule === "1040nr_no_withholding") {
        f48Notes.push(
          `<div class="f4868-note-box is-info">${L(
            `<strong>Line 9 (Form 1040-NR no wage withholding):</strong> Base due date is <strong>${escHtml(f48.filing_deadline)}</strong> and Form 4868 grants a 6-month filing extension to <strong>${escHtml(f48.extended_due_date)}</strong>.`,
            `<strong>Línea 9 (Form 1040-NR sin retención salarial):</strong> El vencimiento base es <strong>${escHtml(localizeIrsDate(f48.filing_deadline))}</strong> y el Form 4868 otorga 6 meses extra hasta el <strong>${escHtml(localizeIrsDate(f48.extended_due_date))}</strong>.`
          )}</div>`
        );
      } else if (f48.deadline_rule === "out_of_country") {
        f48Notes.push(
          `<div class="f4868-note-box is-info">${L(
            `<strong>Line 8 (Out of country):</strong> Automatic 2-month extension moves the base filing date to <strong>${escHtml(f48.filing_deadline)}</strong> (interest still accrues from April 15), and Form 4868 adds 4 more months to <strong>${escHtml(f48.extended_due_date)}</strong>.`,
            `<strong>Línea 8 (Fuera de EE. UU.):</strong> La prórroga automática de 2 meses mueve el vencimiento base al <strong>${escHtml(localizeIrsDate(f48.filing_deadline))}</strong> (los intereses corren desde el 15 abr) y el Form 4868 añade 4 meses más hasta el <strong>${escHtml(localizeIrsDate(f48.extended_due_date))}</strong>.`
          )}</div>`
        );
      }
      if (Number(f48.remaining_unpaid || 0) > 0) {
        f48Notes.push(
          `<div class="f4868-note-box is-warn">${L(
            `⚠️ <strong>Filing extension only — NOT a payment extension:</strong> Unpaid balance of <strong>${fmtMoney(f48.remaining_unpaid)}</strong> accrues IRS interest &amp; late-payment penalty after April 15.`,
            `⚠️ <strong>Prórroga solo para declarar, NO para pagar:</strong> El saldo remanente de <strong>${fmtMoney(f48.remaining_unpaid)}</strong> genera intereses y multa por pago tardío tras el 15 de abril.`
          )}</div>`
        );
      }
      if (Number(f48.overpayment_with_extension || 0) > 0) {
        f48Notes.push(
          `<div class="f4868-note-box is-info">${L(
            `ℹ️ Line 7 exceeds Line 6 by <strong>${fmtMoney(f48.overpayment_with_extension)}</strong> — any overpayment paid with an extension is credited/refunded on your filed Form 1040.`,
            `ℹ️ La Línea 7 supera la Línea 6 por <strong>${fmtMoney(f48.overpayment_with_extension)}</strong> — cualquier monto abonado de más se acredita o reembolsa al presentar tu Form 1040.`
          )}</div>`
        );
      }

      const f48DueDisp = state.lang === "es" ? localizeIrsDate(f48.filing_deadline) : f48.filing_deadline;
      const f48ExtDisp = state.lang === "es" ? localizeIrsDate(f48.extended_due_date) : f48.extended_due_date;
      f48Box.innerHTML = `
        <div class="kv-row"><span>${L("Line 4 Estimated Total Tax", "Línea 4 Impuesto Total Estimado")}</span><strong class="mono">${fmtMoney(f48.line_4_total_tax)}</strong></div>
        <div class="kv-row"><span>${L("Line 5 Total Payments & Credits", "Línea 5 Pagos y Retenciones Totales")}</span><strong class="mono">${fmtMoney(f48.line_5_total_payments)}</strong></div>
        <div class="kv-row"><span>${L(`Line 6 Balance Due (Due ${f48DueDisp})`, `Línea 6 Saldo Pendiente (Vence ${f48DueDisp})`)}</span><strong class="mono">${fmtMoney(f48.line_6_balance_due)}</strong></div>
        <div class="kv-row"><span>${L("Line 7 Amount Paying Now", "Línea 7 Monto Pagado con Prórroga")}</span><strong class="mono" style="color:var(--primary)">${fmtMoney(f48.line_7_amount_paying)}</strong></div>
        <div class="kv-row"><span>${L("Remaining Unpaid Balance", "Saldo Remanente sin Pagar")}</span><strong class="mono"${Number(f48.remaining_unpaid || 0) > 0 ? ' style="color:var(--amber, #d97706)"' : ""}>${fmtMoney(f48.remaining_unpaid)}</strong></div>
        <div class="kv-row"><span>${L("Extended Filing Deadline", "Nueva Fecha Límite para Declarar")}</span><strong>${escHtml(f48ExtDisp)}</strong></div>
        ${f48Notes.join("")}
      `;
    }
    const f94 = state.calc9465;
    const f94Box = document.getElementById("f9465SummaryBox");
    const f94ZeroNote = document.getElementById("f9465ZeroPdfNote");
    const f94AlertsBox = document.getElementById("f9465AlertsBox");
    const f94RoutingHint = document.getElementById("f9465RoutingHint");
    if (f94 && f94Box) {
      if (f94ZeroNote) {
        if (f94.has_zero_balance) {
          f94ZeroNote.classList.remove("hidden");
          f94ZeroNote.innerHTML = L(
            `📄 <strong>$0 Balance Owed:</strong> You do not need an IRS installment agreement right now — <em>View</em> and <em>Export 9465 PDF</em> remain available to generate a <strong>$0</strong> draft if desired (or add prior-year balances on Line 6).`,
            `📄 <strong>Saldo Adeudado $0:</strong> No necesitas un plan de pagos mensual en este momento — <em>Ver</em> y <em>Exportar 9465 PDF</em> siguen disponibles para generar un borrador en <strong>$0</strong> si lo deseas (o agrega saldos de años previos en Línea 6).`
          );
        } else {
          f94ZeroNote.classList.add("hidden");
          f94ZeroNote.innerHTML = "";
        }
      }
      if (f94RoutingHint) {
        if (f94.routing_partial) {
          f94RoutingHint.innerHTML = `<span class="w4-origin-pill is-manual">${L("Must be 9 digits", "Debe tener 9 dígitos")}</span>`;
        } else if (f94.direct_debit_configured) {
          f94RoutingHint.innerHTML = `<span class="w4-origin-pill is-w2">${L("Direct Debit ready ✓", "Débito directo listo ✓")}</span>`;
        } else if (f94.direct_debit_required) {
          f94RoutingHint.innerHTML = `<span class="w4-origin-pill is-manual">${L("Required >$25k (OPA)", "Requerido >$25k (OPA)")}</span>`;
        } else {
          f94RoutingHint.innerHTML = "";
        }
      }

      let opaTag = "";
      if (f94.opa_status === "zero_balance") {
        opaTag = L("Not applicable ($0 balance — no plan needed)", "No aplica (saldo $0 — no necesitas plan de pagos)");
      } else if (f94.opa_status === "eligible") {
        opaTag = L("Yes (≤$50k, Online OPA eligible)", "Sí (≤$50k, elegible Online OPA)");
      } else {
        opaTag = L("No (>$50k — requires Form 9465 + Form 433-F)", "No (>$50k — requiere Form 9465 + Form 433-F)");
      }

      let ddTag = L("Optional", "Opcional");
      if (f94.direct_debit_configured) {
        ddTag = L("Configured ✓ (Lines 12a/12b)", "Configurado ✓ (Líneas 12a/12b)");
      } else if (f94.direct_debit_required) {
        ddTag = L("Required for >$25k Online OPA", "Requerido para >$25k en Online OPA");
      }

      const shortTermRow = f94.eligible_180_day_short_term
        ? `<div class="kv-row"><span>${L("180-Day Short-Term Plan (<$100k)", "Plan Corto Plazo 180 Días (<$100k)")}</span><strong>${L("Eligible ($0 setup fee)", "Elegible ($0 tarifa apertura)")}</strong></div>`
        : "";
      const minBtnHtml = Number(f94.suggested_72_month_min || 0) > 0
        ? ` <button type="button" id="btnApply9465Min72" class="f9465-inline-btn btn-apply-9465-min72">${L("Apply", "Aplicar")}</button>`
        : "";

      f94Box.innerHTML = `
        <div class="kv-row"><span>${L("Line 5 Return Balance Owed (from 1040)", "Línea 5 Saldo de la Declaración (desde 1040)")}</span><strong class="mono">${fmtMoney(f94.line_5_return_amount_owed)}</strong></div>
        <div class="kv-row"><span>${L("Line 6 Additional Prior-Year Balances", "Línea 6 Saldos Adicionales Años Previos")}</span><strong class="mono">${fmtMoney(f94.line_6_additional_balances)}</strong></div>
        <div class="kv-row"><span>${L("Line 7 Total Combined Balance (5 + 6)", "Línea 7 Saldo Total Combinado (5 + 6)")}</span><strong class="mono">${fmtMoney(f94.line_7_total_balance)}</strong></div>
        <div class="kv-row"><span>${L("Line 9 Net Owed After Initial Payment", "Línea 9 Saldo Neto tras Pago Inicial")}</span><strong class="mono">${fmtMoney(f94.line_9_net_amount_owed)}</strong></div>
        <div class="kv-row"><span>${L("Suggested 72-Mo Minimum", "Mínimo Sugerido (72 meses)")}</span><strong class="mono" style="color:var(--primary)">${fmtMoney(f94.suggested_72_month_min)}/${L("mo", "mes")}${minBtnHtml}</strong></div>
        <div class="kv-row"><span>${L("Estimated Months to Pay", "Meses Estimados al Pago Propuesto")}</span><strong${f94.exceeds_72_months ? ' style="color:var(--amber, #d97706)"' : ""}>${f94.estimated_months_to_pay || 0}</strong></div>
        <div class="kv-row"><span>${L("Direct Debit (Lines 12a/12b)", "Débito Directo (Líneas 12a/12b)")}</span><strong>${ddTag}</strong></div>
        <div class="kv-row"><span>${L("Online OPA Eligible (No Paper)?", "¿Elegible Online OPA (sin papel)?")}</span><strong>${opaTag}</strong></div>
        ${shortTermRow}
      `;

      if (f94AlertsBox) {
        const alerts = [];
        if (f94.exceeds_72_months) {
          alerts.push(
            `<div class="f9465-alert-box is-warn"><span>⚠️ ${L(
              `Proposed monthly payment (${fmtMoney(f94.line_10_proposed_monthly)}) takes <strong>${f94.estimated_months_to_pay} months</strong> — IRS Simple Payment Plan / Online OPA requires paying within <strong>72 months</strong> (min. <strong>${fmtMoney(f94.suggested_72_month_min)}/mo</strong>).`,
              `La mensualidad propuesta (${fmtMoney(f94.line_10_proposed_monthly)}) toma <strong>${f94.estimated_months_to_pay} meses</strong> — el plan simplificado del IRS / Online OPA requiere liquidar en <strong>≤72 meses</strong> (mín. <strong>${fmtMoney(f94.suggested_72_month_min)}/mes</strong>).`
            )}</span><button type="button" class="f9465-inline-btn btn-apply-9465-min72">${L("Apply 72-mo minimum", "Aplicar mínimo 72 meses")}</button></div>`
          );
        }
        if (f94.direct_debit_required && !f94.direct_debit_configured) {
          alerts.push(
            `<div class="f9465-alert-box is-warn"><span>⚠️ ${L(
              `<strong>Balance exceeds $25,000:</strong> The IRS requires Direct Debit (enter 9-digit Routing # on Line 12a and Account # on Line 12b) to qualify for streamlined Online OPA without Form 433-F.`,
              `<strong>Saldo mayor a $25,000:</strong> El IRS exige Débito Directo (ingresa Ruta de 9 dígitos en Línea 12a y Cuenta en Línea 12b) para calificar al plan simplificado Online OPA sin Form 433-F.`
            )}</span></div>`
          );
        }
        if (f94.opa_status === "over_50k") {
          alerts.push(
            `<div class="f9465-alert-box is-warn"><span>⚠️ ${L(
              `<strong>Balance exceeds $50,000:</strong> Not eligible for simplified Online OPA — you must file Form 9465 with <strong>Form 433-F</strong> (Collection Information Statement).`,
              `<strong>Saldo mayor a $50,000:</strong> No califica para Online OPA simplificado — deberás presentar Form 9465 junto con el <strong>Form 433-F</strong> (declaración financiera).`
            )}</span></div>`
          );
        }
        if (f94.routing_partial) {
          alerts.push(
            `<div class="f9465-alert-box is-warn"><span>⚠️ ${L(
              "Line 12a Routing Number is incomplete — enter all <strong>9 digits</strong> for Direct Debit.",
              "El Número de Ruta (Línea 12a) está incompleto — escribe los <strong>9 dígitos</strong> para activar Débito Directo."
            )}</span></div>`
          );
        }
        f94AlertsBox.innerHTML = alerts.join("");
      }
    }
  }

  function openExtractModal(doc) {
    state.modalContext = { docId: doc.id, docType: doc.doc_type, originalFilename: doc.original_filename, fields: Object.assign({}, doc.extracted_fields || {}) };
    document.getElementById("modalTitle").textContent = `${doc.doc_type} — ${doc.original_filename}`;
    const body = document.getElementById("modalBody");
    const keysByType = {
      "W-2": ["owner", "employer_name", "employer_ein", "wages_box1", "fed_withheld_box2", "ss_wages_box3", "ss_tax_box4", "medicare_wages_box5", "medicare_tax_box6", "qualified_tips_tp", "qualified_overtime_tt", "medicaid_waiver_ii"],
      "W-2G": ["payer_name", "gambling_winnings_box1", "fed_withheld_box4"],
      "1099-INT": ["payer_name", "interest_box1", "early_withdrawal_penalty_box2", "fed_withheld_box4", "foreign_tax_paid_box6", "tax_exempt_interest_box8"],
      "1099-DIV": ["payer_name", "ordinary_dividends_box1a", "qualified_dividends_box1b", "capital_gain_dist_box2a", "fed_withheld_box4", "foreign_tax_paid_box7"],
      "1099-R": ["payer_name", "gross_distribution_box1", "taxable_amount_box2a", "fed_withheld_box4", "dist_code_box7", "is_ira"],
      "1099-NEC": ["payer_name", "payer_tin", "nonemployee_comp_or_gross", "fed_withheld", "qualified_tips"],
      "1099-MISC": ["payer_name", "payer_tin", "nonemployee_comp_or_gross", "fed_withheld", "qualified_tips"],
      "1099-K": ["payer_name", "payer_tin", "nonemployee_comp_or_gross", "fed_withheld", "qualified_tips"],
      "1099-B": ["payer_name", "description", "term", "proceeds", "cost_basis", "wash_sale_adj", "fed_withheld_box4", "basis_reported_to_irs"],
      "1099-DA": ["payer_name", "description", "term", "date_acquired", "date_sold", "proceeds", "cost_basis", "wash_sale_adj", "fed_withheld_box4", "basis_reported_to_irs"],
      "1099-G": ["payer_name", "unemployment_box1", "state_local_refund_box2", "fed_withheld_box4"],
      "1099-SA": ["payer_name", "gross_distribution_box1", "earnings_box2", "dist_code_box3", "taxable_hsa_8889"],
      "SSA-1099": ["ssa_1099_box5_total", "ssa_fed_withheld"],
      "1098": ["lender_name", "lender_tin", "mortgage_interest_box1", "outstanding_principal_box2", "origination_date_box3", "mortgage_insurance_premiums_box5", "points_paid_box6", "property_taxes_box10"],
      "1098-E": ["lender_name", "student_loan_interest_box1"],
      "1098-T": ["school_name", "tuition_payments_box1", "scholarships_box5"],
      "1098-VLI": ["vin", "interest_paid_1098vli"],
      "1095-A": ["marketplace_id", "policy_number", "coverage_start_date", "annual_enrollment_a", "annual_slcsp_b", "annual_aptc_c", "covered_months"],
      "1095-B": ["issuer_or_employer", "issuer_tin"],
      "1095-C": ["issuer_or_employer", "issuer_tin"],
    };
    const renderExtractGrid = (ftype) => {
      const keys = keysByType[ftype] || Object.keys(state.modalContext.fields);
      const grid = keys.map((k) => {
        const val = state.modalContext.fields[k] ?? "";
        return `
          <div class="field">
            <label>${k}</label>
            <input type="text" class="modal-ef-input" data-ef-key="${k}" value="${String(val).replace(/"/g, "&quot;")}" />
          </div>
        `;
      }).join("");
      let infoBanner = "";
      if (ftype === "1095-B" || ftype === "1095-C") {
        infoBanner = `<div class="alert-box alert-note" style="margin-top:8px">${state.lang === "es" ? "Form " + ftype + " es solo informativo para comprobar cobertura médica; no requiere ingresarse en el Form 1040 federal." : "Form " + ftype + " is informational proof of health coverage only; no Form 1040 entry is required."}</div>`;
      } else if (ftype === "1098-T") {
        infoBanner = `<div class="alert-box alert-note" style="margin-top:8px">${state.lang === "es" ? "Form 1098-T se guarda en Bóveda como referencia para Créditos de Educación (Form 8863 / AOTC / LLC) en Deducciones y Créditos." : "Form 1098-T is stored as a Vault reference for Education Credits (Form 8863 / AOTC / LLC) in Deductions & Credits."}</div>`;
      } else if (ftype === "1099-SA") {
        infoBanner = `<div class="alert-box alert-note" style="margin-top:8px">${state.lang === "es" ? "Las distribuciones de HSA usadas en gastos médicos calificados no son gravables. Ingresa en taxable_hsa_8889 solo el monto NO calificado sujeto a impuesto." : "HSA distributions used for qualified medical expenses are non-taxable. Enter in taxable_hsa_8889 only any non-qualified taxable distribution."}</div>`;
      }
      const wrap = document.getElementById("extractFieldsGrid");
      if (wrap) wrap.innerHTML = grid + infoBanner;
    };
    const typeSelect = `
      <div class="field" style="margin-bottom:12px">
        <label>Form Type</label>
        <select id="modalDocTypeSelect" class="input-ctrl">
          ${["W-2","W-2G","1099-INT","1099-DIV","1099-R","1099-NEC","1099-MISC","1099-K","1099-B","1099-DA","1099-G","1099-SA","SSA-1099","1098","1098-E","1098-T","1098-VLI","1095-A","1095-B","1095-C"].map(
            (ft) => `<option value="${ft}" ${ft === doc.doc_type ? "selected" : ""}>${ft}</option>`
          ).join("")}
        </select>
      </div>
    `;
    body.innerHTML = `<div class="alert-box alert-note" style="margin-bottom:12px">${t("extractVerifyHint")}</div>${typeSelect}<div id="extractFieldsGrid" class="form-grid cols-2"></div>`;
    renderExtractGrid(doc.doc_type === "OTHER" ? "1098" : doc.doc_type);
    document.getElementById("modalDocTypeSelect").onchange = (e) => renderExtractGrid(e.target.value);
    document.getElementById("extractModal").classList.remove("hidden");
  }

  function navigateToChecklistTarget(tabName, selector, focusSelector, missingSelectors = []) {
    document.querySelectorAll(".field-needs-attention").forEach((el) => {
      el.classList.remove("field-needs-attention");
    });
    if (tabName) switchTab(tabName);
    if (tabName && tabName !== "export") {
      document.getElementById("checklistReturnBar")?.classList.remove("hidden");
    }
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const targetEl = selector ? document.querySelector(selector) : null;
        if (targetEl) {
          targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
          targetEl.classList.remove("jump-highlight");
          void targetEl.offsetWidth;
          targetEl.classList.add("jump-highlight");
          setTimeout(() => targetEl.classList.remove("jump-highlight"), 3800);
        }
        (missingSelectors || []).forEach((sel) => {
          const mEl = sel ? document.querySelector(sel) : null;
          if (mEl) mEl.classList.add("field-needs-attention");
        });
        if (focusSelector) {
          const fEl = document.querySelector(focusSelector);
          if (fEl && typeof fEl.focus === "function") {
            try {
              fEl.focus({ preventScroll: true });
            } catch (_) {
              fEl.focus();
            }
          }
        }
      });
    });
  }

  function getInspectorReviewFingerprint() {
    if (!state.input || !state.calc1040) return "";
    const inp = state.input;
    const c = state.calc1040;
    const n = (v) => Number(v || 0).toFixed(2);
    return [
      inp.tax_year || 2026,
      inp.filing_status || "single",
      n(c.line_9_total_income),
      n(c.line_11a_agi),
      n(c.line_15_taxable_income),
      n(c.line_24_total_tax),
      n(c.line_33_total_payments),
      n(c.line_34_overpaid),
      n(c.line_37_amount_owed),
    ].join("|");
  }

  function markInspectorReviewedAndReturn() {
    const fp = getInspectorReviewFingerprint();
    if (!fp) return;
    persistToolStateEncrypted("inspector_review", {
      fingerprint: fp,
      reviewed_at: new Date().toISOString(),
    }, 0);
    renderReadinessChecklist();
    showToast(t("inspectorReviewedToast"));
    returnToPreExportChecklist();
  }

  function renderReadinessChecklist() {
    const box = document.getElementById("readinessChecklist");
    const badge = document.getElementById("readinessBadge");
    if (!box || !state.input || !state.calc1040) return;
    const inp = state.input;
    const c = state.calc1040;
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);

    const tp = inp.taxpayer || {};
    const tpSsnDigits = String(tp.ssn || "").replace(/\D/g, "");
    const tpMissing = [];
    if (!(tp.first_name || "").trim()) tpMissing.push('input[data-bind="taxpayer.first_name"]');
    if (!(tp.last_name || "").trim()) tpMissing.push('input[data-bind="taxpayer.last_name"]');
    if (tpSsnDigits.length !== 9) tpMissing.push('input[data-bind="taxpayer.ssn"]');
    if (!(tp.dob || "").trim()) tpMissing.push('input[data-bind="taxpayer.dob"]');
    const tpOk = tpMissing.length === 0;

    const needsSpouse = inp.filing_status === "mfj" || inp.filing_status === "mfs";
    const sp = inp.spouse || {};
    const spSsnDigits = String(sp.ssn || "").replace(/\D/g, "");
    const spMissing = [];
    if (needsSpouse) {
      if (!(sp.first_name || "").trim()) spMissing.push('input[data-bind="spouse.first_name"]');
      if (!(sp.last_name || "").trim()) spMissing.push('input[data-bind="spouse.last_name"]');
      if (spSsnDigits.length !== 9) spMissing.push('input[data-bind="spouse.ssn"]');
    }
    const spOk = !needsSpouse || spMissing.length === 0;

    const addrMissing = [];
    if (!(inp.street_address || "").trim()) addrMissing.push('input[data-bind="street_address"]');
    if (!(inp.city || "").trim()) addrMissing.push('input[data-bind="city"]');
    if (!(inp.state || "").trim()) addrMissing.push('input[data-bind="state"]');
    if (!(inp.zip_code || "").trim()) addrMissing.push('input[data-bind="zip_code"]');
    const addrOk = addrMissing.length === 0;

    const currentFp = getInspectorReviewFingerprint();
    const savedInsp = (state.toolsData && typeof state.toolsData.inspector_review === "object")
      ? state.toolsData.inspector_review
      : null;
    const inspReviewed = Boolean(savedInsp && savedInsp.fingerprint && savedInsp.fingerprint === currentFp);
    const inspStale = Boolean(savedInsp && savedInsp.fingerprint && savedInsp.fingerprint !== currentFp);

    const hasIncome = (c.line_9_total_income || 0) !== 0;
    const hasSig = Boolean((inp.tp_signature_image || "").trim() || (inp.tp_signature_text || "").trim());

    const checks = [
      {
        ok: tpOk,
        tab: "personal",
        target: "#taxpayerCard",
        focus: tpMissing[0] || 'input[data-bind="taxpayer.first_name"]',
        missing: tpMissing,
        text: tpOk
          ? L("Primary Taxpayer name, 9-digit SSN & DOB complete.", "Nombre, SSN (9 dígitos) y fecha nac. del Contribuyente completos.")
          : L("Complete Primary Taxpayer full name, 9-digit SSN & Date of Birth.", "Completa nombre, SSN (9 dígitos) y fecha de nacimiento en Datos Personales."),
      },
      {
        ok: spOk,
        tab: "personal",
        target: needsSpouse ? "#spouseCard" : 'select[data-bind="filing_status"]',
        focus: needsSpouse ? (spMissing[0] || 'input[data-bind="spouse.first_name"]') : 'select[data-bind="filing_status"]',
        missing: spMissing,
        text: !needsSpouse
          ? L("Filing status does not require spouse details.", "Tu estado civil no requiere datos de cónyuge.")
          : (spOk
              ? L("Spouse name & 9-digit SSN complete.", "Nombre y SSN (9 dígitos) del Cónyuge completos.")
              : L("Spouse name and 9-digit SSN are required for MFJ / MFS.", "Falta nombre o SSN del Cónyuge para MFJ / MFS.")),
      },
      {
        ok: addrOk,
        tab: "personal",
        target: "#addressCard",
        focus: addrMissing[0] || 'input[data-bind="street_address"]',
        missing: addrMissing,
        text: addrOk
          ? L("U.S. / PR mailing address complete.", "Dirección postal completa.")
          : L("Enter street address, city, 2-letter state, and ZIP code.", "Falta calle, ciudad, estado (2 letras) o código postal (ZIP)."),
      },
      {
        ok: inspReviewed,
        tab: "inspector",
        target: "#ledgerTable",
        focus: "#btnMarkInspectorReviewed",
        missing: [],
        text: inspReviewed
          ? L("Line-by-Line Form 1040 Summary verified.", "Resumen Línea por Línea 1040 verificado.")
          : (inspStale
              ? L("Your return numbers changed — review the Line-by-Line 1040 Summary again.", "Tus números cambiaron — revisa de nuevo el Resumen Línea por Línea 1040.")
              : L("Review the Line-by-Line Form 1040 Summary before exporting.", "Revisa el Resumen Línea por Línea 1040 antes de exportar.")),
      },
      {
        ok: hasIncome,
        tab: "income",
        target: "#tab-income .card",
        focus: hasIncome ? "" : "#btnAddW2",
        missing: hasIncome ? [] : ["#btnAddW2"],
        text: hasIncome
          ? L(`Total Income recorded: ${fmtMoney(c.line_9_total_income)}`, `Ingreso Total registrado: ${fmtMoney(c.line_9_total_income)}`)
          : L("No income recorded yet ($0 Total Income).", "Aún no hay ingresos ingresados (Ingreso Total $0)."),
      },
      {
        ok: hasSig,
        tab: "deductions",
        target: "#signaturesCard",
        focus: 'input[data-bind="tp_signature_text"]',
        missing: hasSig ? [] : ["#tpSignCanvas", 'input[data-bind="tp_signature_text"]'],
        text: hasSig
          ? L("Taxpayer signature ready for Form 1040 / W-4.", "Firma del contribuyente lista para Form 1040 / W-4.")
          : L("Optional: Draw or type signature in Deductions & Signatures (or sign printed paper).", "Opcional: Dibuja o escribe tu firma en Deducciones y Firmas (o firma al imprimir)."),
      },
    ];

    const readyCount = checks.filter((x) => x.ok).length;
    const allReady = readyCount === checks.length;
    if (badge) {
      badge.className = allReady ? "pill parsed" : "pill";
      badge.textContent = L(`${readyCount}/${checks.length} Ready`, `${readyCount}/${checks.length} Listos`);
    }
    const packetCard = document.getElementById("completePacketCard");
    if (packetCard) {
      packetCard.classList.toggle("export-ready-green", allReady);
    }
    const jumpTip = L("Click to go directly to this section", "Haz clic para ir directo a esta sección");
    box.innerHTML = checks.map((x, idx) => `
      <button type="button" class="chk-item chk-btn ${x.ok ? "chk-ok" : "chk-warn"}" data-chk-idx="${idx}" data-jump-tab="${x.tab}" title="${jumpTip}">
        <span>${x.ok ? "✅" : "⚠️"}</span>
        <span class="chk-text">${x.text}</span>
        <span class="chk-arrow" aria-hidden="true">→</span>
      </button>
    `).join("");
    box.querySelectorAll(".chk-btn").forEach((btn, idx) => {
      const item = checks[idx];
      btn.onclick = () => navigateToChecklistTarget(item.tab, item.target, item.focus, item.missing);
    });
  }

  function renderTabContent(tabName) {
    if (!state.input) return;
    dirtyTabs.delete(tabName);
    if (tabName === "vault") {
      renderVault();
    } else if (tabName === "personal") {
      renderRepeaters();
      applySsnPrivacy();
    } else if (tabName === "income") {
      renderRepeaters();
    } else if (tabName === "deductions") {
      renderSignaturePads();
    } else if (tabName === "inspector") {
      renderInspector();
    } else if (tabName === "export") {
      renderReadinessChecklist();
      renderIndividualFormsSection();
    }
  }

  function getIndividualFormsDataMap() {
    const inp = state.input || {};
    const c = state.calc1040 || {};
    const s1 = c.schedule_1 || {};
    const s2 = c.schedule_2 || {};
    const s3 = c.schedule_3 || {};
    const w4 = state.calcW4 || {};
    const es = state.calc1040es || {};
    const f48 = state.calc4868 || {};
    const f94 = state.calc9465 || {};
    return {
      "1040": Boolean(
        Number(c.line_9_total_income || 0) > 0 ||
        Number(c.line_33_total_payments || 0) > 0 ||
        (inp.taxpayer && (inp.taxpayer.first_name || inp.taxpayer.last_name)) ||
        (Array.isArray(inp.w2s) && inp.w2s.length > 0) ||
        (Array.isArray(inp.dependents) && inp.dependents.length > 0)
      ),
      schedule_a: Boolean(c.std_ded_detail && (c.std_ded_detail.is_itemizing || Number(c.std_ded_detail.itemized_total || 0) > 0)),
      schedule_b: Boolean(
        (c.schedule_b && c.schedule_b.has_schedule_b) ||
        (Array.isArray(inp.form_1099_ints) && inp.form_1099_ints.length > 0) ||
        (Array.isArray(inp.form_1099_divs) && inp.form_1099_divs.length > 0)
      ),
      schedule_c: Boolean(c.schedule_c && c.schedule_c.has_schedule_c),
      schedule_d: Boolean(c.schedule_d && c.schedule_d.has_schedule_d),
      "8949": Boolean(Array.isArray(inp.form_1099_bs) && inp.form_1099_bs.length > 0),
      schedule_se: Boolean(c.schedule_se && c.schedule_se.has_schedule_se),
      schedule_eic: Boolean(c.eic_detail && c.eic_detail.eligible && Number(c.eic_detail.qualifying_children_count || 0) > 0),
      schedule_8812: Boolean(c.schedule_8812 && c.schedule_8812.has_schedule_8812),
      schedule_1: Boolean(
        s1.top_1099k_error_or_loss ||
        s1.line_10_additional_income ||
        s1.line_26_total_adjustments ||
        s1.line_3_business_income ||
        s1.line_7_unemployment ||
        s1.line_8s_medicaid_nontaxable
      ),
      schedule_1a: Boolean(c.schedule_1a && Number(c.schedule_1a.line_44_total_additional_deductions || 0) > 0),
      schedule_2: Boolean(Number(s2.line_3_to_1040_line17 || 0) > 0 || Number(s2.line_21_to_1040_line23 || 0) > 0),
      schedule_3: Boolean(Number(s3.line_8_to_1040_line20 || 0) > 0 || Number(s3.line_15_to_1040_line31 || 0) > 0),
      schedule_3a: Boolean(c.schedule_3a && c.schedule_3a.has_schedule_3a),
      "8962": Boolean(c.form_8962 && c.form_8962.has_1095a),
      w4: Boolean(
        Number(w4.step2_extra_per_period || 0) > 0 ||
        Number(w4.step3_total || 0) > 0 ||
        Number(w4.step4b_deductions || 0) > 0 ||
        Number(w4.step4c_extra_withholding_per_period || 0) > 0
      ),
      "1040es": Boolean(es.estimated_payments_required),
      "4868": Boolean(
        Number(f48.line_7_amount_paying || 0) > 0 ||
        inp.f4868_out_of_country ||
        inp.f4868_form_1040nr_no_withholding
      ),
      "9465": Boolean(
        Number(inp.f9465_monthly_payment_line10 || 0) > 0 ||
        Number(inp.f9465_initial_payment_line8 || 0) > 0
      ),
    };
  }

  function renderIndividualFormsSection() {
    const toggleBtn = document.getElementById("btnToggleIndividualForms");
    const bodyEl = document.getElementById("individualFormsBody");
    const summaryPill = document.getElementById("individualFormsSummaryPill");
    const toggleLbl = document.getElementById("individualFormsToggleLbl");
    const btnAll = document.getElementById("btnIndFilterAll");
    const btnActive = document.getElementById("btnIndFilterActive");
    const emptyHint = document.getElementById("individualFormsEmptyHint");
    const cards = document.querySelectorAll("#individualFormsGrid .export-item[data-form-target]");
    if (!toggleBtn || !bodyEl || !cards.length) return;

    const dataMap = getIndividualFormsDataMap();
    const totalCount = cards.length;
    let activeCount = 0;
    let visibleCount = 0;

    cards.forEach((card) => {
      const target = card.dataset.formTarget || "";
      const hasData = Boolean(dataMap[target]);
      if (hasData) activeCount += 1;
      const pill = card.querySelector(".export-has-data-pill");
      if (pill) pill.classList.toggle("hidden", !hasData);
      card.classList.toggle("has-profile-data", hasData);
      const shouldShow = state.individualFormsFilter !== "active" || hasData;
      card.classList.toggle("hidden", !shouldShow);
      if (shouldShow) visibleCount += 1;
    });

    const expanded = Boolean(state.individualFormsExpanded);
    toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    bodyEl.classList.toggle("hidden", !expanded);
    if (toggleLbl) {
      toggleLbl.textContent = expanded ? t("indFormsHideBtn") : t("indFormsShowBtn");
    }
    if (summaryPill) {
      summaryPill.textContent = activeCount > 0
        ? `${totalCount} ${t("indFormsCountLbl")} • ${activeCount} ${t("indFormsWithDataLbl")}`
        : `${totalCount} ${t("indFormsCountLbl")}`;
    }
    if (btnAll) {
      btnAll.textContent = `${t("indFormsFilterAll")} (${totalCount})`;
      btnAll.classList.toggle("active", state.individualFormsFilter !== "active");
    }
    if (btnActive) {
      btnActive.textContent = `${t("indFormsFilterActive")} (${activeCount})`;
      btnActive.classList.toggle("active", state.individualFormsFilter === "active");
    }
    if (emptyHint) {
      emptyHint.classList.toggle("hidden", visibleCount > 0);
    }
  }

  function renderAll(forceAll = false, preserveLocalInput = false) {
    renderProfileSelect();
    updateDynamicYearLabels();
    updateSpouseVisibility();
    renderKpisAndAlerts();
    if (!preserveLocalInput) {
      syncSimpleInputs();
    }
    ["vault", "personal", "income", "sch1_1a", "deductions", "inspector", "export"].forEach((tb) => {
      dirtyTabs.add(tb);
    });
    if (forceAll) {
      renderVault();
      renderRepeaters();
      applySsnPrivacy();
      renderInspector();
      renderW4AndES();
      renderSignaturePads();
      renderReadinessChecklist();
      renderIndividualFormsSection();
      dirtyTabs.clear();
    } else {
      renderTabContent(state.activeTab || "personal");
      if (!document.getElementById("plannerModal")?.classList.contains("hidden")) {
        renderW4AndES();
      }
    }
    if (!document.getElementById("guideModal").classList.contains("hidden")) {
      renderGuideModal();
    }
    if (!document.getElementById("faqModal").classList.contains("hidden")) {
      renderFaqModal();
    }
    if (typeof window.refreshLocalAiNotice === "function") {
      window.refreshLocalAiNotice();
    }
  }

  function openPlannerModal() {
    const modal = document.getElementById("plannerModal");
    if (!modal) return;
    syncSimpleInputs();
    renderW4AndES();
    modal.classList.remove("hidden");
  }

  function closePlannerModal() {
    document.getElementById("plannerModal")?.classList.add("hidden");
  }

  function switchTab(tabName) {
    if (tabName === "w4_es") {
      openPlannerModal();
      return;
    }
    state.activeTab = tabName;
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${tabName}`);
    });
    if (dirtyTabs.has(tabName) && state.input) {
      renderTabContent(tabName);
    }
    if (tabName === "export") {
      document.getElementById("checklistReturnBar")?.classList.add("hidden");
    }
    const ws = document.getElementById("workspace");
    if (ws) ws.scrollTop = 0;
  }

  function returnToPreExportChecklist() {
    document.getElementById("checklistReturnBar")?.classList.add("hidden");
    document.getElementById("vaultReviewedBanner")?.classList.add("hidden");
    switchTab("export");
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const chkCard = document.querySelector("#tab-export .checklist-card");
        if (chkCard) {
          chkCard.scrollIntoView({ behavior: "smooth", block: "start" });
          chkCard.classList.remove("jump-highlight");
          void chkCard.offsetWidth;
          chkCard.classList.add("jump-highlight");
          setTimeout(() => chkCard.classList.remove("jump-highlight"), 2800);
        }
      });
    });
  }

  function openSettingsModal() {
    const settingsModal = document.getElementById("settingsModal");
    if (!settingsModal) return;
    document.getElementById("authCurrentPassInput").value = "";
    document.getElementById("authNewPassInput").value = "";
    document.getElementById("authConfirmPassInput").value = "";
    document.getElementById("authUsernameInput").value = state.authUsername || "";
    document.getElementById("authFeedbackBox").classList.add("hidden");
    renderSettingsAuthStatus();
    settingsModal.classList.remove("hidden");
  }

  function renderGuideModal() {
    const body = document.getElementById("guideBody");
    const searchEl = document.getElementById("guideSearchInput");
    const q = (searchEl && searchEl.value || "").trim().toLowerCase();
    const steps = (window.HELP_CONTENT && window.HELP_CONTENT.guideSteps) || [];
    const whatLbl = state.lang === "es" ? "Qué ingresar:" : "What to enter:";
    const autoLbl = state.lang === "es" ? "Qué hace automático:" : "Auto-calculated:";
    const filtered = q
      ? steps.filter((s) => {
          const txt = s[state.lang] || s.en;
          const hay = `${s.step} ${txt.title} ${txt.whatToEnter} ${txt.autoDoes}`.toLowerCase();
          return hay.includes(q);
        })
      : steps;

    if (!filtered.length) {
      body.innerHTML = `<div class="muted-sm" style="padding:18px; text-align:center">${escHtml(t("guideNoMatch"))}</div>`;
      return;
    }

    body.innerHTML = `<div class="guide-list">${filtered.map((s) => {
      const txt = s[state.lang] || s.en;
      const ico = s.icon ? `<span style="margin-right:6px">${s.icon}</span>` : "";
      return `
        <div class="guide-step">
          <div class="guide-step-head">
            <div><span class="guide-num">${s.step}</span>${ico}<strong>${txt.title}</strong></div>
            <button class="btn-secondary btn-jump-step" data-jump-tab="${s.tab}" style="padding:4px 10px;font-size:12px">${t("goToSectionBtn")} →</button>
          </div>
          <p class="guide-detail"><strong>${whatLbl}</strong> ${txt.whatToEnter}</p>
          <p class="guide-detail"><strong>${autoLbl}</strong> ${txt.autoDoes}</p>
        </div>
      `;
    }).join("")}</div>`;

    body.querySelectorAll(".btn-jump-step").forEach((btn) => {
      btn.onclick = () => {
        document.getElementById("guideModal").classList.add("hidden");
        const dest = btn.dataset.jumpTab;
        if (dest === "new_profile") {
          setTimeout(() => document.getElementById("btnNewProfile")?.click(), 0);
        } else if (dest === "settings") {
          openSettingsModal();
        } else if (dest === "tools") {
          setTimeout(() => document.getElementById("btnOpenTools")?.click(), 0);
        } else {
          switchTab(dest);
        }
      };
    });
  }

  function renderFaqModal() {
    const wrap = document.getElementById("faqList");
    const searchEl = document.getElementById("faqSearchInput");
    const q = (searchEl && searchEl.value || "").trim().toLowerCase();
    const faqs = (window.HELP_CONTENT && window.HELP_CONTENT.faqs) || [];
    const filter = state.activeFaqFilter || "all";
    document.querySelectorAll("#faqFilters .faq-pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.status === filter);
    });
    let visible = filter === "all"
      ? faqs
      : (filter === "dates"
          ? faqs.filter((f) => f.status === "dates")
          : faqs.filter((f) => f.status === filter || f.status === "all"));
    if (q) {
      visible = visible.filter((f) => {
        const item = f[state.lang] || f.en;
        const hay = `${item.tag || ""} ${item.q || ""} ${item.a || ""}`.toLowerCase();
        return hay.includes(q);
      });
    }
    if (!visible.length) {
      wrap.innerHTML = `<div class="muted-sm" style="padding:18px; text-align:center">${escHtml(t("faqNoMatch"))}</div>`;
      return;
    }
    wrap.innerHTML = visible.map((f) => {
      const item = f[state.lang] || f.en;
      const linksHtml = (item.links && item.links.length)
        ? `<div class="btn-row" style="margin-top:10px">${item.links.map((lnk) => `<button type="button" class="btn-secondary faq-ext-link-btn" data-url="${lnk.url}" style="padding:5px 10px;font-size:12px">${lnk.label}</button>`).join("")}</div>`
        : "";
      return `
        <div class="faq-card">
          <span class="pill">${item.tag}</span>
          <div class="faq-q">${item.q}</div>
          <p class="faq-a">${item.a}</p>
          ${linksHtml}
        </div>
      `;
    }).join("");
    wrap.querySelectorAll(".faq-ext-link-btn").forEach((btn) => {
      btn.onclick = () => window.pywebview.api.open_external_url(btn.dataset.url);
    });
  }

  function bindStaticEvents() {
    // Collapsible Left Sidebar (Manual Toggle + Auto-Collapse < 880px + Ctrl+B)
    const SIDEBAR_NARROW_BP = 880;
    const SIDEBAR_STORAGE_KEY = "taxprep_sidebar_collapsed";
    let sidebarManualCollapsed = false;
    try {
      sidebarManualCollapsed = window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
    } catch (_) {}
    let sidebarNarrowOpen = false;
    let lastWasNarrow = window.innerWidth < SIDEBAR_NARROW_BP;

    const syncSidebarState = () => {
      const shell = document.getElementById("appShell");
      const btn = document.getElementById("btnToggleSidebar");
      const backdrop = document.getElementById("sidebarBackdrop");
      if (!shell) return;
      document.documentElement.removeAttribute("data-sidebar-boot-collapsed");
      const isNarrow = window.innerWidth < SIDEBAR_NARROW_BP;
      if (isNarrow !== lastWasNarrow) {
        sidebarNarrowOpen = false;
        lastWasNarrow = isNarrow;
      }
      const isCollapsed = isNarrow ? !sidebarNarrowOpen : sidebarManualCollapsed;
      const isOverlayOpen = isNarrow && sidebarNarrowOpen;
      shell.classList.toggle("sidebar-narrow", isNarrow);
      shell.classList.toggle("sidebar-collapsed", isCollapsed);
      shell.classList.toggle("sidebar-overlay-open", isOverlayOpen);
      if (backdrop) backdrop.classList.toggle("hidden", !isOverlayOpen);
      if (btn) {
        btn.setAttribute("aria-expanded", isCollapsed ? "false" : "true");
        btn.classList.toggle("is-collapsed", isCollapsed);
      }
    };

    const toggleSidebar = () => {
      const isNarrow = window.innerWidth < SIDEBAR_NARROW_BP;
      if (isNarrow) {
        sidebarNarrowOpen = !sidebarNarrowOpen;
      } else {
        sidebarManualCollapsed = !sidebarManualCollapsed;
        try {
          window.localStorage.setItem(SIDEBAR_STORAGE_KEY, sidebarManualCollapsed ? "1" : "0");
        } catch (_) {}
      }
      syncSidebarState();
    };

    const closeSidebarOverlayIfNarrow = () => {
      if (window.innerWidth < SIDEBAR_NARROW_BP && sidebarNarrowOpen) {
        sidebarNarrowOpen = false;
        syncSidebarState();
      }
    };

    document.getElementById("btnToggleSidebar")?.addEventListener("click", toggleSidebar);
    document.getElementById("btnCloseSidebarOverlay")?.addEventListener("click", closeSidebarOverlayIfNarrow);
    document.getElementById("sidebarBackdrop")?.addEventListener("click", closeSidebarOverlayIfNarrow);
    window.addEventListener("resize", syncSidebarState);
    document.addEventListener("keydown", (e) => {
      if (state.locked || !state.termsAccepted) return;
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "b") {
        // Preserve Ctrl+B (Bold) whenever TextoDocx editor is focused
        const tdxWin = document.getElementById("floatingTextoDocxWin");
        if (
          tdxWin &&
          !tdxWin.classList.contains("hidden") &&
          (tdxWin.contains(e.target) || tdxWin.contains(document.activeElement))
        ) {
          return;
        }
        e.preventDefault();
        toggleSidebar();
      } else if (e.key === "Escape" && sidebarNarrowOpen) {
        closeSidebarOverlayIfNarrow();
      }
    });
    syncSidebarState();

    // Navigation tabs & Guided Wizard buttons
    document.getElementById("navList").addEventListener("click", (e) => {
      const btn = e.target.closest(".nav-item");
      if (!btn) return;
      switchTab(btn.dataset.tab);
      closeSidebarOverlayIfNarrow();
    });
    document.getElementById("workspace").addEventListener("click", (e) => {
      const eyeBtn = e.target.closest(".ssn-eye-btn");
      if (eyeBtn) {
        const sid = eyeBtn.dataset.ssnToggle;
        if (sid) {
          state.revealedSsns[sid] = !state.revealedSsns[sid];
          applySsnPrivacy();
        }
        return;
      }
      const nextBtn = e.target.closest(".wizard-next-btn");
      if (nextBtn) {
        switchTab(nextBtn.dataset.nextTab);
        return;
      }
      const prevBtn = e.target.closest(".wizard-prev-btn");
      if (prevBtn) {
        switchTab(prevBtn.dataset.prevTab);
      }
    });

    // Step-by-Step Guide & FAQ Help Modals
    const closeGuide = () => document.getElementById("guideModal").classList.add("hidden");
    const closeFaq = () => document.getElementById("faqModal").classList.add("hidden");
    const closeIrsPay = () => document.getElementById("irsPaymentModal").classList.add("hidden");
    const btnKpiPay = document.getElementById("btnKpiPaymentHelp");
    if (btnKpiPay) btnKpiPay.onclick = openIrsPaymentModal;
    const btnKpiRefundBank = document.getElementById("btnKpiRefundBank");
    if (btnKpiRefundBank) {
      btnKpiRefundBank.onclick = () => {
        const inp = state.input || {};
        const missingBank = [];
        let focusSel = 'input[data-bind="routing_number"]';
        if (!String(inp.routing_number || "").trim()) {
          missingBank.push('input[data-bind="routing_number"]');
        }
        if (inp.account_type !== "checking" && inp.account_type !== "savings") {
          missingBank.push("#accountTypeGroup");
          if (missingBank.length === 1) focusSel = '#accountTypeGroup .acct-type-btn[data-acct-type="checking"]';
        }
        if (!String(inp.account_number || "").trim()) {
          missingBank.push('input[data-bind="account_number"]');
          if (missingBank.length === 1) focusSel = 'input[data-bind="account_number"]';
        }
        navigateToChecklistTarget(
          "deductions",
          "#directDepositCard",
          focusSel,
          missingBank
        );
      };
    }
    document.querySelectorAll("#accountTypeGroup .acct-type-btn").forEach((btn) => {
      btn.onclick = () => {
        if (!state.input) return;
        state.input.account_type = btn.dataset.acctType;
        document.getElementById("accountTypeGroup")?.classList.remove("field-needs-attention");
        syncAccountTypeUi();
        renderKpisAndAlerts();
        saveImmediate();
      };
    });
    document.getElementById("btnCloseIrsPay").onclick = closeIrsPay;
    document.getElementById("btnDoneIrsPay").onclick = closeIrsPay;
    document.querySelectorAll(".irs-pay-ext-btn").forEach((btn) => {
      btn.onclick = () => window.pywebview.api.open_external_url(btn.dataset.url);
    });
    const btnM9465 = document.getElementById("btnModalExport9465");
    if (btnM9465) btnM9465.onclick = async () => { closeIrsPay(); await triggerExport("9465"); };
    const btnM4868 = document.getElementById("btnModalExport4868");
    if (btnM4868) btnM4868.onclick = async () => { closeIrsPay(); await triggerExport("4868"); };
    const btnMJmp = document.getElementById("btnModalJumpW4Es");
    if (btnMJmp) {
      btnMJmp.onclick = () => {
        closeIrsPay();
        openPlannerModal();
      };
    }
    document.getElementById("guideSearchInput")?.addEventListener("input", () => renderGuideModal());
    document.getElementById("btnOpenGuide").onclick = () => {
      document.getElementById("faqModal")?.classList.add("hidden");
      const gs = document.getElementById("guideSearchInput");
      if (gs) gs.value = "";
      renderGuideModal();
      document.getElementById("guideModal").classList.remove("hidden");
    };
    document.getElementById("btnCloseGuide").onclick = closeGuide;
    document.getElementById("btnDoneGuide").onclick = closeGuide;

    document.getElementById("faqSearchInput")?.addEventListener("input", () => renderFaqModal());
    document.getElementById("btnOpenFaq").onclick = () => {
      const fs = document.getElementById("faqSearchInput");
      if (fs) fs.value = "";
      renderFaqModal();
      document.getElementById("faqModal").classList.remove("hidden");
    };
    document.getElementById("btnCloseFaq").onclick = closeFaq;
    document.getElementById("btnDoneFaq").onclick = closeFaq;
    document.getElementById("btnFaqOpenAi")?.addEventListener("click", () => {
      closeFaq();
      if (typeof window.openLocalAiAssistant === "function") {
        window.openLocalAiAssistant();
      }
    });
    document.getElementById("btnSidebarOpenAi")?.addEventListener("click", () => {
      closeSidebarOverlayIfNarrow();
      if (typeof window.openLocalAiAssistant === "function") {
        window.openLocalAiAssistant();
      }
    });

    document.getElementById("faqFilters").addEventListener("click", (e) => {
      const pill = e.target.closest(".faq-pill");
      if (!pill) return;
      state.activeFaqFilter = pill.dataset.status;
      renderFaqModal();
    });

    // Close guide/faq modals when clicking backdrop
    document.getElementById("guideModal").addEventListener("click", (e) => {
      if (e.target.id === "guideModal") closeGuide();
    });
    document.getElementById("faqModal").addEventListener("click", (e) => {
      if (e.target.id === "faqModal") closeFaq();
    });

    // Password Peek Buttons (Login & Settings)
    document.body.addEventListener("click", (e) => {
      const peek = e.target.closest(".pass-peek-btn");
      if (!peek) return;
      const target = document.getElementById(peek.dataset.peekTarget || "");
      if (!target) return;
      const show = target.type === "password";
      target.type = show ? "text" : "password";
      peek.textContent = show ? "🙈" : "👁️";
    });

    // First-Run Terms & Conditions Gate (Store / unseeded installs)
    const chkTermsGate = document.getElementById("chkAcceptTermsGate");
    const btnAcceptTerms = document.getElementById("btnAcceptTermsGate");
    const btnDeclineTerms = document.getElementById("btnDeclineTermsGate");
    if (chkTermsGate && btnAcceptTerms) {
      chkTermsGate.onchange = () => {
        btnAcceptTerms.disabled = !chkTermsGate.checked;
      };
      btnAcceptTerms.onclick = async () => {
        if (!chkTermsGate.checked) return;
        const res = await window.pywebview.api.accept_terms_and_conditions();
        if (res && res.accepted) {
          state.termsAccepted = true;
          document.getElementById("termsGateScreen")?.classList.add("hidden");
          if (state.lastBootPayload) {
            state.lastBootPayload.terms_accepted = true;
            state.lastBootPayload.language = state.lang;
            state.lastBootPayload.theme = state.theme;
            applyBootPayload(state.lastBootPayload);
          } else {
            const boot = await window.pywebview.api.bootstrap();
            applyBootPayload(boot);
          }
        }
      };
    }
    if (btnDeclineTerms) {
      btnDeclineTerms.onclick = () => {
        window.pywebview.api.decline_terms_and_exit();
      };
    }
    document.querySelectorAll(".terms-lang-btn").forEach((btn) => {
      btn.onclick = async () => {
        state.lang = btn.dataset.lang === "es" ? "es" : "en";
        await window.pywebview.api.set_language(state.lang);
        applyI18n();
      };
    });
    document.querySelectorAll(".terms-theme-btn").forEach((btn) => {
      btn.onclick = async () => {
        state.theme = btn.dataset.theme === "dark" ? "dark" : "light";
        applyTheme();
        await window.pywebview.api.set_theme(state.theme);
      };
    });

    // Login Screen Actions
    const performLogin = async () => {
      const u = (document.getElementById("loginUsername").value || "").trim();
      const p = document.getElementById("loginPassword").value || "";
      const errBox = document.getElementById("loginErrorBox");
      if (errBox) errBox.classList.add("hidden");
      const res = await window.pywebview.api.login(u, p);
      if (res && res.ok && res.bundle) {
        document.getElementById("loginPassword").value = "";
        applyBootPayload(res.bundle);
      } else if (errBox) {
        if (res && res.error === "too_many_attempts") {
          const sec = res.retry_after || 15;
          errBox.textContent = state.lang === "es"
            ? `Demasiados intentos fallidos. Espera ${sec}s antes de reintentar.`
            : `Too many failed attempts. Wait ${sec}s before retrying.`;
        } else {
          errBox.textContent = t("loginBadMsg");
        }
        errBox.classList.remove("hidden");
      }
    };
    const btnLogin = document.getElementById("btnLoginSubmit");
    if (btnLogin) btnLogin.onclick = performLogin;
    ["loginUsername", "loginPassword"].forEach((id) => {
      const inp = document.getElementById(id);
      if (inp) {
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Enter") performLogin();
        });
      }
    });

    // Lock Button (Topbar next to Gear)
    const btnLock = document.getElementById("btnLockApp");
    if (btnLock) {
      btnLock.onclick = async () => {
        await saveImmediate();
        const res = await window.pywebview.api.lock_session();
        if (res && res.locked) {
          closeFloatingPdfViewer();
          hideAllFloatingTools();
          state.locked = true;
          state.input = null;
          state.calc1040 = null;
          state.revealedSsns = {};
          applySsnPrivacy();
          document.getElementById("appShell").classList.add("hidden");
          document.getElementById("loginScreen").classList.remove("hidden");
          document.getElementById("loginPassword").value = "";
          document.getElementById("loginErrorBox").classList.add("hidden");
          setTimeout(() => {
            const pInp = document.getElementById("loginPassword");
            if (pInp) pInp.focus();
          }, 40);
        }
      };
    }

    // Settings Modal (Gear Icon)
    const settingsModal = document.getElementById("settingsModal");
    const closeSettings = () => settingsModal.classList.add("hidden");
    const showAuthFeedback = (msg, isErr) => {
      const fb = document.getElementById("authFeedbackBox");
      if (!fb) return;
      fb.textContent = msg;
      fb.className = `alert-box ${isErr ? "alert-owe" : "alert-note"}`;
      fb.classList.remove("hidden");
    };
    document.getElementById("btnOpenSettings").onclick = openSettingsModal;
    document.getElementById("btnCloseSettings").onclick = closeSettings;

    // Tools Menu & Independent Floating Windows (Calculator + Per-Profile Notes)
    const btnOpenTools = document.getElementById("btnOpenTools");
    const toolsMenu = document.getElementById("toolsMenu");
    const floatingCalcWin = document.getElementById("floatingCalcWin");
    const floatingNotesWin = document.getElementById("floatingNotesWin");
    const calcDisplayEl = document.getElementById("calcDisplay");
    const calcExprEl = document.getElementById("calcExpr");
    const calcHistoryPanel = document.getElementById("calcHistoryPanel");
    const calcHistoryList = document.getElementById("calcHistoryList");
    const toolsNotesTitle = document.getElementById("toolsNotesTitle");
    const toolsNotesArea = document.getElementById("toolsNotesArea");
    let toolTopZ = 625;
    const bringToolToFront = (winEl) => {
      if (!winEl) return;
      toolTopZ += 1;
      winEl.style.zIndex = String(toolTopZ);
    };
    const trackedFloatingTools = [];
    const clampFloatingToolPosition = (winEl) => {
      if (!winEl || winEl.classList.contains("hidden") || winEl.classList.contains("fullscreen")) return;
      const rect = winEl.getBoundingClientRect();
      const keepVisible = 110;
      const minX = -(winEl.offsetWidth - keepVisible);
      const maxX = Math.max(0, window.innerWidth - keepVisible);
      const maxY = Math.max(0, window.innerHeight - 40);
      const nx = Math.min(maxX, Math.max(minX, rect.left));
      const ny = Math.min(maxY, Math.max(0, rect.top));
      if (Math.abs(nx - rect.left) > 1 || Math.abs(ny - rect.top) > 1) {
        winEl.style.left = `${nx}px`;
        winEl.style.top = `${ny}px`;
        winEl.style.right = "auto";
        winEl.style.bottom = "auto";
      }
    };
    window.addEventListener("resize", () => {
      trackedFloatingTools.forEach(clampFloatingToolPosition);
    });

    const makeToolDraggable = (winEl, handleEl) => {
      if (!winEl || !handleEl) return;
      trackedFloatingTools.push(winEl);
      winEl.addEventListener("mousedown", () => bringToolToFront(winEl));
      let dragging = false;
      let startX = 0;
      let startY = 0;
      let origLeft = 0;
      let origTop = 0;
      handleEl.addEventListener("mousedown", (e) => {
        if (winEl.classList.contains("fullscreen")) return;
        if (e.target.closest("button, input, select, textarea, a")) return;
        const rect = winEl.getBoundingClientRect();
        winEl.style.left = `${rect.left}px`;
        winEl.style.top = `${rect.top}px`;
        winEl.style.right = "auto";
        winEl.style.bottom = "auto";
        dragging = true;
        startX = e.clientX;
        startY = e.clientY;
        origLeft = rect.left;
        origTop = rect.top;
        bringToolToFront(winEl);
        e.preventDefault();
      });
      document.addEventListener("mousemove", (e) => {
        if (!dragging) return;
        const keepVisible = 110;
        const minX = -(winEl.offsetWidth - keepVisible);
        const maxX = Math.max(0, window.innerWidth - keepVisible);
        const maxY = Math.max(0, window.innerHeight - 40);
        const nx = Math.min(maxX, Math.max(minX, origLeft + (e.clientX - startX)));
        const ny = Math.min(maxY, Math.max(0, origTop + (e.clientY - startY)));
        winEl.style.left = `${nx}px`;
        winEl.style.top = `${ny}px`;
      });
      document.addEventListener("mouseup", () => {
        dragging = false;
      });
    };
    makeToolDraggable(floatingCalcWin, document.getElementById("floatingCalcHeader"));
    makeToolDraggable(floatingNotesWin, document.getElementById("floatingNotesHeader"));

    const closeToolsMenu = () => {
      toolsMenu?.classList.add("hidden");
      btnOpenTools?.setAttribute("aria-expanded", "false");
      document.body.classList.remove("tools-menu-open");
    };
    btnOpenTools?.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = toolsMenu?.classList.contains("hidden");
      if (willOpen) {
        toolsMenu.classList.remove("hidden");
        btnOpenTools.setAttribute("aria-expanded", "true");
        document.body.classList.add("tools-menu-open");
      } else {
        closeToolsMenu();
      }
    });
    document.addEventListener("click", (e) => {
      if (toolsMenu && !toolsMenu.classList.contains("hidden")) {
        if (!e.target.closest(".tools-menu-wrap")) closeToolsMenu();
      }
    });

    const calcState = {
      current: "0",
      prev: null,
      op: null,
      resetNext: false,
      error: false,
      history: [],
    };
    const opLabel = (op) => ({ "/": "÷", "*": "×", "-": "−", "+": "+" }[op] || "");
    const formatCalcNum = (num) => {
      if (!Number.isFinite(num)) return "Error";
      const rounded = Math.round(num * 1e10) / 1e10;
      return Object.is(rounded, -0) || rounded === 0 ? "0" : String(rounded);
    };
    const renderCalcHistory = () => {
      if (!calcHistoryList) return;
      if (!calcState.history.length) {
        calcHistoryList.innerHTML = `<div class="muted-sm" style="text-align:center;padding:4px">${escHtml(t("toolsCalcHistoryEmpty"))}</div>`;
        return;
      }
      calcHistoryList.innerHTML = calcState.history
        .map(
          (item, idx) =>
            `<button type="button" class="calc-history-item mono" data-hist-idx="${idx}">${escHtml(item.expr)} = <strong>${escHtml(item.result)}</strong></button>`
        )
        .join("");
    };
    const renderCalc = () => {
      if (calcDisplayEl) calcDisplayEl.textContent = calcState.current;
      if (calcExprEl) {
        calcExprEl.textContent = calcState.prev !== null && calcState.op
          ? `${calcState.prev} ${opLabel(calcState.op)}`
          : "\u00A0";
      }
    };
    const computeCalc = (a, b, op) => {
      if (op === "+") return a + b;
      if (op === "-") return a - b;
      if (op === "*") return a * b;
      if (op === "/") return b === 0 ? NaN : a / b;
      return b;
    };
    const handleCalcAction = (action, val) => {
      if (calcState.error && action !== "clear") {
        calcState.current = "0";
        calcState.prev = null;
        calcState.op = null;
        calcState.resetNext = false;
        calcState.error = false;
      }
      if (action === "clear") {
        calcState.current = "0";
        calcState.prev = null;
        calcState.op = null;
        calcState.resetNext = false;
        calcState.error = false;
      } else if (action === "digit") {
        if (calcState.resetNext || calcState.current === "0") {
          calcState.current = String(val);
          calcState.resetNext = false;
        } else if (calcState.current.length < 16) {
          calcState.current += String(val);
        }
      } else if (action === "dot") {
        if (calcState.resetNext) {
          calcState.current = "0.";
          calcState.resetNext = false;
        } else if (!calcState.current.includes(".")) {
          calcState.current += ".";
        }
      } else if (action === "back") {
        if (!calcState.resetNext) {
          calcState.current = calcState.current.length > 1 ? calcState.current.slice(0, -1) : "0";
          if (calcState.current === "-") calcState.current = "0";
        }
      } else if (action === "sign") {
        if (calcState.current !== "0") {
          calcState.current = calcState.current.startsWith("-")
            ? calcState.current.slice(1)
            : `-${calcState.current}`;
        }
      } else if (action === "percent") {
        const cur = parseFloat(calcState.current) || 0;
        const pct = calcState.prev !== null && (calcState.op === "+" || calcState.op === "-")
          ? (calcState.prev * cur) / 100
          : cur / 100;
        calcState.current = formatCalcNum(pct);
        calcState.resetNext = true;
      } else if (action === "op") {
        const cur = parseFloat(calcState.current);
        if (calcState.prev !== null && calcState.op && !calcState.resetNext) {
          const res = computeCalc(calcState.prev, cur, calcState.op);
          const out = formatCalcNum(res);
          calcState.current = out;
          if (out === "Error") {
            calcState.error = true;
            calcState.prev = null;
            calcState.op = null;
            renderCalc();
            return;
          }
          calcState.prev = parseFloat(out);
        } else {
          calcState.prev = Number.isFinite(cur) ? cur : 0;
        }
        calcState.op = val;
        calcState.resetNext = true;
      } else if (action === "eq") {
        if (calcState.prev !== null && calcState.op) {
          const cur = parseFloat(calcState.current);
          const expr = `${calcState.prev} ${opLabel(calcState.op)} ${Number.isFinite(cur) ? cur : 0}`;
          const out = formatCalcNum(computeCalc(calcState.prev, cur, calcState.op));
          if (out !== "Error") {
            calcState.history.unshift({ expr, result: out });
            if (calcState.history.length > 6) calcState.history.pop();
            renderCalcHistory();
          }
          calcState.current = out;
          calcState.error = out === "Error";
          calcState.prev = null;
          calcState.op = null;
          calcState.resetNext = true;
        }
      }
      renderCalc();
    };

    document.getElementById("btnMenuOpenCalc")?.addEventListener("click", () => {
      closeToolsMenu();
      renderCalc();
      renderCalcHistory();
      floatingCalcWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingCalcWin);
    });
    document.getElementById("btnMenuOpenNotes")?.addEventListener("click", () => {
      closeToolsMenu();
      syncNotesForActiveProfile();
      floatingNotesWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingNotesWin);
      toolsNotesArea?.focus();
    });
    document.getElementById("btnCalcMinimize")?.addEventListener("click", () => {
      floatingCalcWin?.classList.toggle("minimized");
    });
    document.getElementById("btnCalcClose")?.addEventListener("click", () => {
      floatingCalcWin?.classList.add("hidden");
    });
    document.getElementById("btnNotesMinimize")?.addEventListener("click", () => {
      floatingNotesWin?.classList.toggle("minimized");
    });
    document.getElementById("btnNotesClose")?.addEventListener("click", () => {
      floatingNotesWin?.classList.add("hidden");
    });
    document.getElementById("btnCalcHistory")?.addEventListener("click", () => {
      renderCalcHistory();
      calcHistoryPanel?.classList.toggle("hidden");
    });
    calcHistoryList?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-hist-idx]");
      if (!btn) return;
      const item = calcState.history[Number(btn.dataset.histIdx)];
      if (!item) return;
      calcState.current = item.result;
      calcState.prev = null;
      calcState.op = null;
      calcState.resetNext = true;
      calcState.error = false;
      renderCalc();
      calcHistoryPanel?.classList.add("hidden");
    });
    document.getElementById("calcKeypad")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-calc]");
      if (!btn) return;
      handleCalcAction(btn.dataset.calc, btn.dataset.val);
    });
    document.getElementById("btnCalcCopy")?.addEventListener("click", async () => {
      const val = calcState.current || "0";
      if (val === "Error") return;
      await copyTextReliable(val);
      showToast(t("toolsCalcCopiedMsg"));
    });
    const saveNotesLocalDraft = () => {
      persistToolStateEncrypted(
        "notes",
        {
          title: (toolsNotesTitle && toolsNotesTitle.value) || "",
          body: (toolsNotesArea && toolsNotesArea.value) || "",
        },
        260,
        getNotesStorageKey()
      );
    };
    toolsNotesTitle?.addEventListener("input", saveNotesLocalDraft);
    toolsNotesArea?.addEventListener("input", saveNotesLocalDraft);
    document.getElementById("btnNotesCopy")?.addEventListener("click", async () => {
      const txt = (toolsNotesArea && toolsNotesArea.value) || "";
      await copyTextReliable(txt);
      showToast(t("toolsCalcCopiedMsg"));
    });
    document.getElementById("btnNotesClear")?.addEventListener("click", () => {
      if (toolsNotesTitle) toolsNotesTitle.value = "";
      if (toolsNotesArea) toolsNotesArea.value = "";
      deleteToolStateEncrypted("notes", getNotesStorageKey());
      showToast(t("toolsNotesClearedMsg"));
    });
    const notesResizeHandle = document.getElementById("notesResizeHandle");
    if (notesResizeHandle && floatingNotesWin) {
      let resizing = false;
      let startX = 0;
      let startY = 0;
      let startW = 0;
      let startH = 0;
      notesResizeHandle.addEventListener("pointerdown", (e) => {
        if (floatingNotesWin.classList.contains("minimized")) return;
        e.preventDefault();
        e.stopPropagation();
        bringToolToFront(floatingNotesWin);
        const rect = floatingNotesWin.getBoundingClientRect();
        floatingNotesWin.style.left = `${rect.left}px`;
        floatingNotesWin.style.top = `${rect.top}px`;
        floatingNotesWin.style.right = "auto";
        floatingNotesWin.style.bottom = "auto";
        resizing = true;
        startX = e.clientX;
        startY = e.clientY;
        startW = rect.width;
        startH = rect.height;
        notesResizeHandle.setPointerCapture?.(e.pointerId);
      });
      notesResizeHandle.addEventListener("pointermove", (e) => {
        if (!resizing) return;
        const maxW = Math.round(window.innerWidth * 0.92);
        const maxH = Math.round(window.innerHeight * 0.85);
        const nextW = Math.max(300, Math.min(maxW, Math.round(startW + (e.clientX - startX))));
        const nextH = Math.max(270, Math.min(maxH, Math.round(startH + (e.clientY - startY))));
        floatingNotesWin.style.width = `${nextW}px`;
        floatingNotesWin.style.height = `${nextH}px`;
      });
      const stopResize = (e) => {
        if (!resizing) return;
        resizing = false;
        if (e && notesResizeHandle.hasPointerCapture?.(e.pointerId)) {
          notesResizeHandle.releasePointerCapture(e.pointerId);
        }
      };
      notesResizeHandle.addEventListener("pointerup", stopResize);
      notesResizeHandle.addEventListener("pointercancel", stopResize);
    }
    let calcPointerInside = false;
    floatingCalcWin?.addEventListener("mouseenter", () => { calcPointerInside = true; });
    floatingCalcWin?.addEventListener("mouseleave", () => { calcPointerInside = false; });
    document.addEventListener("keydown", (e) => {
      if (!floatingCalcWin || floatingCalcWin.classList.contains("hidden") || floatingCalcWin.classList.contains("minimized")) return;
      const activeTag = (document.activeElement && document.activeElement.tagName) || "";
      if (["INPUT", "TEXTAREA", "SELECT"].includes(activeTag)) return;
      if (!calcPointerInside && !floatingCalcWin.contains(document.activeElement)) return;
      if (/^[0-9]$/.test(e.key)) {
        e.preventDefault();
        handleCalcAction("digit", e.key);
      } else if (e.key === ".") {
        e.preventDefault();
        handleCalcAction("dot");
      } else if (["+", "-", "*", "/"].includes(e.key)) {
        e.preventDefault();
        handleCalcAction("op", e.key);
      } else if (e.key === "%") {
        e.preventDefault();
        handleCalcAction("percent");
      } else if (e.key === "Enter" || e.key === "=") {
        e.preventDefault();
        handleCalcAction("eq");
      } else if (e.key === "Backspace") {
        e.preventDefault();
        handleCalcAction("back");
      } else if (e.key === "Delete") {
        e.preventDefault();
        handleCalcAction("clear");
      }
    });

    // 3) Amount / Mileage Adder (Per-Profile + Save PDF to Vault)
    const floatingAdderWin = document.getElementById("floatingAdderWin");
    const adderDescInput = document.getElementById("adderDescInput");
    const adderAmountInput = document.getElementById("adderAmountInput");
    const adderMileageChk = document.getElementById("adderMileageChk");
    const adderRateInput = document.getElementById("adderRateInput");
    const adderListEl = document.getElementById("adderList");
    const adderTotalVal = document.getElementById("adderTotalVal");
    makeToolDraggable(floatingAdderWin, document.getElementById("floatingAdderHeader"));
    const getAdderKey = () => `taxprep_adder_${state.activeReturnId || "default"}`;
    let adderItems = [];
    const saveAdderLocal = () => {
      persistToolStateEncrypted("adder", adderItems, 120, getAdderKey());
    };
    const renderAdder = () => {
      if (!adderListEl) return;
      if (!adderItems.length) {
        adderListEl.innerHTML = `<div class="muted-sm" style="text-align:center; padding:8px">${escHtml(t("toolsAdderEmptyMsg"))}</div>`;
      } else {
        adderListEl.innerHTML = adderItems
          .map(
            (it, idx) =>
              `<div class="adder-row"><span>${escHtml(it.desc || `#${idx + 1}`)}</span><span class="btn-row" style="gap:6px"><strong class="mono">$${Number(it.amount || 0).toFixed(2)}</strong><button type="button" class="btn-ghost-sm" data-adder-del="${idx}" aria-label="Remove">✕</button></span></div>`
          )
          .join("");
      }
      const total = adderItems.reduce((acc, it) => acc + (Number(it.amount) || 0), 0);
      if (adderTotalVal) adderTotalVal.textContent = `$${total.toFixed(2)}`;
    };
    const addAdderEntry = () => {
      const rawNum = parseFloat((adderAmountInput && adderAmountInput.value) || "");
      if (!Number.isFinite(rawNum) || rawNum === 0) return;
      const useRate = Boolean(adderMileageChk && adderMileageChk.checked);
      const rate = parseFloat((adderRateInput && adderRateInput.value) || "0.725") || 0.725;
      const finalAmt = Math.round((useRate ? rawNum * rate : rawNum) * 100) / 100;
      const baseDesc = (adderDescInput && adderDescInput.value.trim()) || "";
      const desc = useRate ? `${baseDesc || "Miles"} (${rawNum} × $${rate})` : baseDesc;
      adderItems.push({ desc, amount: finalAmt });
      if (adderDescInput) adderDescInput.value = "";
      if (adderAmountInput) adderAmountInput.value = "";
      saveAdderLocal();
      renderAdder();
      adderAmountInput?.focus();
    };
    document.getElementById("btnMenuOpenAdder")?.addEventListener("click", () => {
      closeToolsMenu();
      renderAdder();
      floatingAdderWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingAdderWin);
      adderAmountInput?.focus();
    });
    document.getElementById("btnAdderMinimize")?.addEventListener("click", () => floatingAdderWin?.classList.toggle("minimized"));
    document.getElementById("btnAdderClose")?.addEventListener("click", () => floatingAdderWin?.classList.add("hidden"));
    document.getElementById("btnAdderAdd")?.addEventListener("click", addAdderEntry);
    const syncAdderRatePills = () => {
      const cur = parseFloat((adderRateInput && adderRateInput.value) || "") || 0;
      document.querySelectorAll(".adder-rate-pill").forEach((btn) => {
        const v = parseFloat(btn.dataset.adderRate || "0");
        btn.classList.toggle("active", Math.abs(cur - v) < 0.0005);
      });
    };
    document.querySelectorAll(".adder-rate-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (adderRateInput) adderRateInput.value = btn.dataset.adderRate || "0.725";
        if (adderMileageChk) adderMileageChk.checked = true;
        syncAdderRatePills();
        adderAmountInput?.focus();
      });
    });
    adderRateInput?.addEventListener("input", syncAdderRatePills);
    adderAmountInput?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addAdderEntry();
      }
    });
    adderListEl?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-adder-del]");
      if (!btn) return;
      adderItems.splice(Number(btn.dataset.adderDel), 1);
      saveAdderLocal();
      renderAdder();
    });
    document.getElementById("btnAdderClear")?.addEventListener("click", () => {
      adderItems = [];
      saveAdderLocal();
      renderAdder();
    });
    document.getElementById("btnAdderCopy")?.addEventListener("click", async () => {
      const total = adderItems.reduce((acc, it) => acc + (Number(it.amount) || 0), 0).toFixed(2);
      await copyTextReliable(total);
      showToast(t("toolsCalcCopiedMsg"));
    });
    document.getElementById("btnAdderSaveVault")?.addEventListener("click", async () => {
      if (!state.activeReturnId) return;
      if (!adderItems.length) {
        showToast(t("toolsAdderEmptyMsg"));
        return;
      }
      const total = adderItems.reduce((acc, it) => acc + (Number(it.amount) || 0), 0);
      const lines = adderItems.map((it, i) => `${i + 1}. ${it.desc || "Item"}: $${Number(it.amount).toFixed(2)}`);
      lines.push("", `TOTAL: $${total.toFixed(2)}`);
      const res = await window.pywebview.api.save_note_to_vault(state.activeReturnId, "Itemized_Sum", lines.join("\n"));
      if (res && res.saved) {
        state.documents = res.documents || [];
        syncFloatingPdfDocSelect();
        renderVault();
        renderReadinessChecklist();
        showToast(t("toolsAdderSavedVaultMsg").replace("{profile}", res.profile_name || ""));
      }
    });

    // 4) Days & Months Calculator (100% Local)
    const floatingDatesWin = document.getElementById("floatingDatesWin");
    const toolsDateStart = document.getElementById("toolsDateStart");
    const toolsDateEnd = document.getElementById("toolsDateEnd");
    const toolsDatesDaysVal = document.getElementById("toolsDatesDaysVal");
    const toolsDatesMonthsVal = document.getElementById("toolsDatesMonthsVal");
    const toolsDatesHalfYearBadge = document.getElementById("toolsDatesHalfYearBadge");
    makeToolDraggable(floatingDatesWin, document.getElementById("floatingDatesHeader"));
    const updateDatesTool = () => {
      const sVal = toolsDateStart?.value || "";
      const eVal = toolsDateEnd?.value || "";
      if (!sVal || !eVal) return;
      const d1 = new Date(`${sVal}T00:00:00`);
      const d2 = new Date(`${eVal}T00:00:00`);
      if (Number.isNaN(d1.getTime()) || Number.isNaN(d2.getTime()) || d2 < d1) {
        if (toolsDatesDaysVal) toolsDatesDaysVal.textContent = "—";
        if (toolsDatesMonthsVal) toolsDatesMonthsVal.textContent = "—";
        if (toolsDatesHalfYearBadge) {
          toolsDatesHalfYearBadge.className = "pill";
          toolsDatesHalfYearBadge.textContent = t("toolsDatesInvalid");
        }
        return;
      }
      const days = Math.round((d2 - d1) / 86400000) + 1;
      let months = (d2.getFullYear() - d1.getFullYear()) * 12 + (d2.getMonth() - d1.getMonth());
      if (d2.getDate() >= d1.getDate()) months += 1;
      months = Math.max(0, months);
      if (toolsDatesDaysVal) toolsDatesDaysVal.textContent = String(days);
      if (toolsDatesMonthsVal) toolsDatesMonthsVal.textContent = String(months);
      if (toolsDatesHalfYearBadge) {
        const ok = days >= 183;
        toolsDatesHalfYearBadge.className = `pill ${ok ? "parsed" : "ocr_parsed"}`;
        toolsDatesHalfYearBadge.textContent = ok ? t("toolsDatesHalfYearOk") : t("toolsDatesHalfYearNo");
      }
    };
    document.getElementById("btnMenuOpenDates")?.addEventListener("click", () => {
      closeToolsMenu();
      updateDatesTool();
      floatingDatesWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingDatesWin);
    });
    document.getElementById("btnDatesMinimize")?.addEventListener("click", () => floatingDatesWin?.classList.toggle("minimized"));
    document.getElementById("btnDatesClose")?.addEventListener("click", () => floatingDatesWin?.classList.add("hidden"));
    toolsDateStart?.addEventListener("change", updateDatesTool);
    toolsDateEnd?.addEventListener("change", updateDatesTool);
    document.getElementById("btnDatesCopyDays")?.addEventListener("click", async () => {
      const daysTxt = toolsDatesDaysVal?.textContent || "0";
      if (daysTxt === "—") return;
      await copyTextReliable(daysTxt);
      showToast(t("toolsCalcCopiedMsg"));
    });

    // 5) Routing / SSN / ITIN / EIN Format Validator (100% Local, Zero Storage)
    const floatingValidatorWin = document.getElementById("floatingValidatorWin");
    const toolsValType = document.getElementById("toolsValType");
    const toolsValInput = document.getElementById("toolsValInput");
    const btnValPeek = document.getElementById("btnValPeek");
    const valInputWrap = toolsValInput?.closest(".val-input-wrap");
    const toolsValResult = document.getElementById("toolsValResult");
    const valTypeDropdown = document.getElementById("valTypeDropdown");
    const valTypeTrigger = document.getElementById("valTypeTrigger");
    const valTypeTriggerLbl = document.getElementById("valTypeTriggerLbl");
    const valTypeMenu = document.getElementById("valTypeMenu");
    let valSensitiveVisible = false;
    makeToolDraggable(floatingValidatorWin, document.getElementById("floatingValidatorHeader"));
    const isSensitiveValKind = (k) => k === "ssn" || k === "itin";
    const syncValPrivacyMask = (resetHidden = false) => {
      if (!toolsValInput) return;
      const sensitive = isSensitiveValKind(toolsValType?.value || "routing");
      if (!sensitive || resetHidden) valSensitiveVisible = false;
      toolsValInput.type = sensitive && !valSensitiveVisible ? "password" : "text";
      valInputWrap?.classList.toggle("val-masked", sensitive);
      if (btnValPeek) {
        btnValPeek.classList.toggle("hidden", !sensitive);
        btnValPeek.textContent = valSensitiveVisible ? "🙈" : "👁️";
        btnValPeek.setAttribute("aria-pressed", valSensitiveVisible ? "true" : "false");
      }
    };
    const closeValTypeMenu = () => {
      valTypeMenu?.classList.add("hidden");
      valTypeDropdown?.classList.remove("open");
      valTypeTrigger?.setAttribute("aria-expanded", "false");
    };
    const setValTypeChoice = (val) => {
      if (toolsValType) toolsValType.value = val;
      const optBtn = valTypeMenu?.querySelector(`.val-select-opt[data-val="${val}"]`);
      const i18nKey = optBtn?.dataset.valI18n || "toolsValOptRouting";
      if (valTypeTriggerLbl) {
        valTypeTriggerLbl.dataset.i18n = i18nKey;
        valTypeTriggerLbl.textContent = t(i18nKey);
      }
      valTypeMenu?.querySelectorAll(".val-select-opt").forEach((btn) => {
        const isSel = btn.dataset.val === val;
        btn.classList.toggle("active", isSel);
        btn.setAttribute("aria-selected", isSel ? "true" : "false");
      });
      syncValPrivacyMask(true);
      closeValTypeMenu();
      runFormatCheck();
    };
    const runFormatCheck = () => {
      if (!toolsValResult) return;
      const kind = toolsValType?.value || "routing";
      const digits = (toolsValInput?.value || "").replace(/\D/g, "");
      if (!digits) {
        toolsValResult.className = "alert-box alert-note val-result-box";
        toolsValResult.textContent = t("toolsValHint");
        return;
      }
      let valid = false;
      if (digits.length === 9) {
        if (kind === "routing") {
          const d = digits.split("").map(Number);
          const sum = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8]);
          valid = sum % 10 === 0 && Number(digits.slice(0, 2)) > 0;
        } else if (kind === "ssn") {
          const area = Number(digits.slice(0, 3));
          const grp = Number(digits.slice(3, 5));
          const ser = Number(digits.slice(5, 9));
          valid = area !== 0 && area !== 666 && area < 900 && grp !== 0 && ser !== 0;
        } else if (kind === "itin") {
          const mid = Number(digits.slice(3, 5));
          valid = digits.startsWith("9") && ((mid >= 50 && mid <= 65) || (mid >= 70 && mid <= 88) || (mid >= 90 && mid <= 92) || (mid >= 94 && mid <= 99));
        } else if (kind === "ein") {
          const p = digits.slice(0, 2);
          const bad = new Set(["00", "07", "08", "09", "17", "18", "19", "28", "29", "49", "69", "70", "78", "79", "89"]);
          valid = !bad.has(p);
        }
      }
      const label = kind.toUpperCase();
      toolsValResult.className = `alert-box val-result-box ${valid ? "chk-ok" : "alert-owe"}`;
      toolsValResult.textContent = (valid ? t("toolsValValid") : t("toolsValInvalid")).replace("{kind}", label);
    };
    valTypeTrigger?.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = valTypeMenu?.classList.contains("hidden");
      if (willOpen) {
        valTypeMenu?.classList.remove("hidden");
        valTypeDropdown?.classList.add("open");
        valTypeTrigger.setAttribute("aria-expanded", "true");
      } else {
        closeValTypeMenu();
      }
    });
    valTypeMenu?.addEventListener("click", (e) => {
      const btn = e.target.closest(".val-select-opt");
      if (!btn) return;
      setValTypeChoice(btn.dataset.val || "routing");
      toolsValInput?.focus();
    });
    document.addEventListener("click", (e) => {
      if (valTypeDropdown && !valTypeDropdown.contains(e.target)) closeValTypeMenu();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeValTypeMenu();
    });
    document.getElementById("btnMenuOpenValidator")?.addEventListener("click", () => {
      closeToolsMenu();
      closeValTypeMenu();
      syncValPrivacyMask(true);
      runFormatCheck();
      floatingValidatorWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingValidatorWin);
      toolsValInput?.focus();
    });
    document.getElementById("btnValMinimize")?.addEventListener("click", () => {
      closeValTypeMenu();
      floatingValidatorWin?.classList.toggle("minimized");
    });
    document.getElementById("btnValClose")?.addEventListener("click", () => {
      closeValTypeMenu();
      if (toolsValInput) toolsValInput.value = "";
      syncValPrivacyMask(true);
      runFormatCheck();
      floatingValidatorWin?.classList.add("hidden");
    });
    btnValPeek?.addEventListener("click", () => {
      if (!isSensitiveValKind(toolsValType?.value || "routing")) return;
      valSensitiveVisible = !valSensitiveVisible;
      syncValPrivacyMask(false);
      toolsValInput?.focus();
    });
    toolsValType?.addEventListener("change", () => {
      syncValPrivacyMask(true);
      runFormatCheck();
    });
    toolsValInput?.addEventListener("input", runFormatCheck);
    document.getElementById("btnValClear")?.addEventListener("click", () => {
      closeValTypeMenu();
      if (toolsValInput) toolsValInput.value = "";
      syncValPrivacyMask(true);
      runFormatCheck();
      toolsValInput?.focus();
    });

    // 6) W-4, 1040-ES, Form 4868 & Form 9465 Wide Planner Modal (Tools Menu)
    const plannerModalEl = document.getElementById("plannerModal");
    document.getElementById("btnMenuOpenPlanner")?.addEventListener("click", () => {
      closeToolsMenu();
      openPlannerModal();
    });
    document.getElementById("btnClosePlannerModal")?.addEventListener("click", closePlannerModal);
    plannerModalEl?.addEventListener("click", (e) => {
      if (e.target && e.target.id === "plannerModal") {
        closePlannerModal();
        return;
      }
      const infoBtn = e.target.closest(".planner-info-toggle");
      if (infoBtn) {
        const card = infoBtn.closest(".planner-card");
        const box = card?.querySelector(".planner-info-box");
        const nextOpen = infoBtn.getAttribute("aria-expanded") !== "true";
        infoBtn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
        box?.classList.toggle("hidden", !nextOpen);
        return;
      }
      const resetEsBtn = e.target.closest("#btnResetEs");
      if (resetEsBtn && state.input) {
        Object.assign(state.input, {
          es_prior_year_2025_tax: 0,
          es_prior_year_2025_agi: 0,
          es_2025_overpayment_applied: 0,
          es_farming_or_fishing: false,
        });
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Campos del Form 1040-ES restablecidos (tu Form 1040 sigue intacto)"
            : "✓ Form 1040-ES fields cleared (your Form 1040 data is untouched)"
        );
        return;
      }
      const reset4868Btn = e.target.closest("#btnReset4868");
      if (reset4868Btn && state.input) {
        Object.assign(state.input, {
          f4868_amount_paying: 0,
          f4868_out_of_country: false,
          f4868_form_1040nr_no_withholding: false,
          f4868_total_tax_override: null,
          f4868_payments_override: null,
        });
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Campos del Form 4868 restablecidos (tu Form 1040 sigue intacto)"
            : "✓ Form 4868 fields cleared (your Form 1040 data is untouched)"
        );
        return;
      }
      const reset9465Btn = e.target.closest("#btnReset9465");
      if (reset9465Btn && state.input) {
        Object.assign(state.input, {
          f9465_forms_text: "Form 1040",
          f9465_additional_balances_line6: 0,
          f9465_initial_payment_line8: 0,
          f9465_monthly_payment_line10: 0,
          f9465_payment_day_line11: 15,
          f9465_best_time_home_3: "",
          f9465_work_phone_4: "",
          f9465_routing_12a: "",
          f9465_account_12b: "",
          f9465_new_address_1b: false,
          f9465_low_income_12c: false,
          f9465_amount_owed_override: null,
        });
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Campos del Form 9465 restablecidos (tu Form 1040 sigue intacto)"
            : "✓ Form 9465 fields cleared (your Form 1040 data is untouched)"
        );
        return;
      }
      const apply9465MinBtn = e.target.closest(".btn-apply-9465-min72");
      if (apply9465MinBtn && state.input && state.calc9465 && Number(state.calc9465.suggested_72_month_min || 0) > 0) {
        state.input.f9465_monthly_payment_line10 = Number(state.calc9465.suggested_72_month_min);
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? `✓ Mensualidad mínima de 72 meses aplicada (${fmtMoney(state.calc9465.suggested_72_month_min)}/mes)`
            : `✓ Suggested 72-month minimum applied (${fmtMoney(state.calc9465.suggested_72_month_min)}/mo)`
        );
        return;
      }
      const resetW4Btn = e.target.closest("#btnResetW4");
      if (resetW4Btn && state.input) {
        Object.assign(state.input, {
          w4_two_jobs_only_checkbox: false,
          w4_step2_mode: "auto",
          w4_job1_annual_wages: 0,
          w4_job2_annual_wages: 0,
          w4_job3_annual_wages: 0,
          w4_pay_periods_per_year: 26,
          w4_remaining_pay_periods: null,
          w4_gross_pay_per_period: 0,
          w4_pretax_deductions_per_period: 0,
          w4_ytd_fed_withheld: 0,
          w4_other_income_step4a: 0,
          w4_extra_withholding_step4c: 0,
          w4_other_credits_step3: 0,
          w4_exempt: false,
          w4_exempt_prior_zero_tax: false,
          w4_exempt_current_zero_tax: false,
          w4_is_nonresident_alien: false,
          w4_more_than_3_jobs: false,
          w4_itemized_medical: 0,
          w4_itemized_salt: 0,
          w4_itemized_mortgage_interest: 0,
          w4_itemized_charity: 0,
          w4_itemized_other: 0,
        });
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Campos del W-4 restablecidos (tu Form 1040 sigue intacto)"
            : "✓ W-4 fields cleared (your Form 1040 data is untouched)"
        );
        return;
      }
      const importW2Btn = e.target.closest("#btnImportW2ToW4");
      if (importW2Btn && state.input && state.calcW4) {
        const jobs = Array.isArray(state.calcW4.w2_available_jobs) ? state.calcW4.w2_available_jobs : [];
        state.input.w4_gross_pay_per_period = 0;
        state.input.w4_job1_annual_wages = Number(jobs[0] || 0);
        state.input.w4_job2_annual_wages = Number(jobs[1] || 0);
        state.input.w4_job3_annual_wages = Number(jobs[2] || 0);
        state.input.w4_ytd_fed_withheld = Number(state.calcW4.w2_available_withheld || 0);
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Casilla 1 y Casilla 2 del W-2 cargadas en el Paso 1"
            : "✓ W-2 Box 1 and Box 2 loaded into Step 1"
        );
        return;
      }
      const restoreBtn = e.target.closest("[data-w4-restore]");
      if (restoreBtn && state.input && state.calcW4) {
        const which = restoreBtn.dataset.w4Restore;
        const jobs = Array.isArray(state.calcW4.w2_available_jobs) ? state.calcW4.w2_available_jobs : [];
        if (which === "job1") {
          state.input.w4_gross_pay_per_period = 0;
          state.input.w4_job1_annual_wages = Number(jobs[0] || 0);
        } else if (which === "ytd") {
          state.input.w4_ytd_fed_withheld = Number(state.calcW4.w2_available_withheld || 0);
        }
        syncSimpleInputs();
        saveImmediate();
        showToast(state.lang === "es" ? "✓ Valor restaurado desde tu W-2" : "✓ Value restored from W-2");
        return;
      }
      const quickFullBtn = e.target.closest("#btnW4QuickFullYear");
      if (quickFullBtn && state.input) {
        state.input.w4_ytd_fed_withheld = 0;
        state.input.w4_remaining_pay_periods = null;
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Modo Año Completo aplicado (YTD = $0, periodos completos)"
            : "✓ Full-Year mode applied (YTD = $0, full periods)"
        );
        return;
      }
      const quickClosedBtn = e.target.closest("#btnW4QuickYearClosed");
      if (quickClosedBtn && state.input) {
        state.input.w4_remaining_pay_periods = 0;
        syncSimpleInputs();
        saveImmediate();
        showToast(
          state.lang === "es"
            ? "✓ Modo Año Cerrado aplicado (0 periodos restantes)"
            : "✓ Year-Closed mode applied (0 remaining periods)"
        );
        return;
      }
      const apply4cBtn = e.target.closest("#btnApplyRecommended4c");
      if (apply4cBtn && state.input) {
        const addVal = parseFloat(apply4cBtn.dataset.add || "0") || 0;
        if (addVal > 0) {
          const curVal = parseFloat(state.input.w4_extra_withholding_step4c || "0") || 0;
          const nextVal = Math.round((curVal + addVal) * 100) / 100;
          setByPath(state.input, "w4_extra_withholding_step4c", nextVal);
          syncSimpleInputs();
          saveImmediate();
          showToast(state.lang === "es" ? `✓ Paso 4(c) ajustado a ${fmtMoney(nextVal)}` : `✓ Step 4(c) updated to ${fmtMoney(nextVal)}`);
        }
        return;
      }
      const prevBtn = e.target.closest(".export-preview-btn");
      if (prevBtn) {
        openFormPdfPreview(prevBtn.dataset.target);
        return;
      }
      const expBtn = e.target.closest(".export-trigger");
      if (expBtn) {
        triggerExport(expBtn.dataset.target);
      }
    });
    plannerModalEl?.addEventListener("input", (e) => {
      if (!state.input) return;
      const el = e.target;
      if (el.id === "w4RemainingPeriodsInput") {
        const raw = String(el.value || "").trim();
        if (raw === "") {
          state.input.w4_remaining_pay_periods = null;
        } else {
          const parsed = Math.max(0, parseInt(raw, 10) || 0);
          state.input.w4_remaining_pay_periods = parsed;
        }
        scheduleSave();
        return;
      }
      if (el.dataset.bind) {
        setByPath(state.input, el.dataset.bind, el.value);
        scheduleSave();
      } else if (el.dataset.bindNum) {
        const v = parseFloat(el.value || "0") || 0;
        setByPath(state.input, el.dataset.bindNum, Math.max(0, v));
        scheduleSave();
      } else if (el.dataset.bindInt) {
        const v = parseInt(el.value || "0", 10) || 0;
        setByPath(state.input, el.dataset.bindInt, Math.max(0, v));
        scheduleSave();
      }
    });
    plannerModalEl?.addEventListener("change", (e) => {
      if (!state.input) return;
      const el = e.target;
      if (el.id === "w4Step2ModeSelect") {
        state.input.w4_step2_mode = el.value;
        state.input.w4_two_jobs_only_checkbox = (el.value === "2c_checkbox");
        saveImmediate();
        return;
      }
      if (el.id === "w4PayPeriodsSelect") {
        const periods = parseInt(el.value || "26", 10) || 26;
        state.input.w4_pay_periods_per_year = periods;
        if (state.input.w4_remaining_pay_periods !== null && state.input.w4_remaining_pay_periods > periods) {
          state.input.w4_remaining_pay_periods = periods;
        }
        saveImmediate();
        return;
      }
      if (el.dataset.bindCheck) {
        setByPath(state.input, el.dataset.bindCheck, el.checked);
        saveImmediate();
      } else if (el.tagName === "SELECT" && el.dataset.bind) {
        setByPath(state.input, el.dataset.bind, el.value);
        saveImmediate();
      } else if (el.tagName === "SELECT" && el.dataset.bindInt) {
        setByPath(state.input, el.dataset.bindInt, parseInt(el.value || "0", 10) || 0);
        saveImmediate();
      }
    });
    document.getElementById("btnMarkInspectorReviewed")?.addEventListener("click", markInspectorReviewedAndReturn);
    document.getElementById("btnMarkInspectorReviewedBottom")?.addEventListener("click", markInspectorReviewedAndReturn);

    window.syncProfileToolsState = () => {
      const parsedA = readToolStateWithMigration("adder", getAdderKey());
      adderItems = Array.isArray(parsedA) ? parsedA : [];
      renderAdder();
      if (typeof window.syncTextoDocxForProfile === "function") window.syncTextoDocxForProfile();
      if (typeof window.refreshLocalAiNotice === "function") window.refreshLocalAiNotice();
    };

    // 6b) Local Offline IRS AI Assistant (Floating, Draggable, Resizable, RAM-Only Chat)
    const floatingAiWin = document.getElementById("floatingAiWin");
    const aiChatThread = document.getElementById("aiChatThread");
    const aiComposerForm = document.getElementById("aiComposerForm");
    const aiPromptInput = document.getElementById("aiPromptInput");
    const aiOfflinePill = document.getElementById("aiOfflinePill");
    const aiNoticeModal = document.getElementById("aiNoticeModal");
    const aiNoticeYearPill = document.getElementById("aiNoticeYearPill");
    const aiResizeHandle = document.getElementById("aiResizeHandle");
    let aiChatHistory = [];
    let aiBusy = false;
    let aiNoticeAcceptedThisSession = false;
    let aiPendingOpenAfterNotice = false;
    let aiActiveTypingFinish = null;

    const finishActiveAiTyping = () => {
      if (typeof aiActiveTypingFinish === "function") {
        const fn = aiActiveTypingFinish;
        aiActiveTypingFinish = null;
        fn();
      }
    };

    const updateAiYearDisplays = (meta) => {
      const yr = meta?.tax_year || (state.input && state.input.tax_year) || 2026;
      const isProv = Boolean(meta?.is_provisional);
      const isEs = (state.lang || "en").startsWith("es");
      if (aiOfflinePill) {
        const offlineTxt = isEs ? "100 % Offline" : "100% Offline";
        aiOfflinePill.textContent = `${offlineTxt} • IRS ${yr}${isProv ? (isEs ? " (Prov.)" : " (Prov.)") : ""}`;
      }
      if (aiNoticeYearPill) {
        aiNoticeYearPill.textContent = meta?.notice || (
          isEs
            ? `Reglas Federales del IRS cargadas: Año Fiscal ${yr}${isProv ? " (Provisional)" : ""}.`
            : `Loaded IRS Federal Rules: Tax Year ${yr}${isProv ? " (Provisional)" : ""}.`
        );
      }
    };

    const AI_ICON_COPY_SVG = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>`;
    const AI_ICON_CHECK_SVG = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>`;
    const AI_ICON_EYE_SVG = `<svg class="ai-inline-icon" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"></path><circle cx="12" cy="12" r="3"></circle></svg>`;

    const formatAiRichText = (rawText) => {
      const escaped = escHtml(String(rawText || ""));
      return escaped
        .replace(/👁️|👁/g, AI_ICON_EYE_SVG)
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>")
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\n\n+/g, "<br><br>")
        .replace(/\n/g, "<br>");
    };

    const stripAiMarkdown = (rawText) =>
      String(rawText || "")
        .replace(/\*\*([^*]+)\*\*/g, "$1")
        .replace(/\*([^*]+)\*/g, "$1")
        .replace(/`([^`]+)`/g, "$1");

    const buildAiPlainCopyText = (res) => {
      const lines = [];
      if (res.title) lines.push(stripAiMarkdown(res.title));
      if (res.profile_note) lines.push(stripAiMarkdown(res.profile_note));
      if (res.summary) lines.push(stripAiMarkdown(res.summary));
      if (Array.isArray(res.bullets) && res.bullets.length) {
        res.bullets.forEach((b) => lines.push(`• ${stripAiMarkdown(b)}`));
      }
      if (res.source) lines.push(`${t("toolsAiSourceLbl")} ${res.source}`);
      return lines.join("\n");
    };

    const scrollAiToBottom = () => {
      if (aiChatThread) aiChatThread.scrollTop = aiChatThread.scrollHeight;
    };

    const clearPreviousAiTurnChips = () => {
      if (!aiChatThread) return;
      aiChatThread.querySelectorAll(".ai-turn-chips").forEach((el) => el.remove());
    };

    const buildAiChipsHtml = (chips, maxItems = 3, extraCls = "ai-turn-chips") => {
      if (!Array.isArray(chips) || !chips.length) return "";
      const items = chips
        .slice(0, maxItems)
        .map((q) => `<button type="button" class="ai-chip" data-ai-query="${escHtml(q)}">${escHtml(q)}</button>`)
        .join("");
      return `<div class="ai-chips-wrap ${extraCls}">${items}</div>`;
    };

    const renderAiWelcome = (suggestions) => {
      if (!aiChatThread) return;
      aiChatThread.innerHTML = "";
      const stage = document.createElement("div");
      stage.className = "ai-welcome-stage";
      stage.innerHTML = `
        <div class="ai-welcome-head">
          <div class="ai-welcome-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"></path>
              <path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15z"></path>
            </svg>
          </div>
          <div class="ai-welcome-title">${escHtml(t("toolsAiWelcomeTitle"))}</div>
          <p class="ai-welcome-sub">${escHtml(t("toolsAiWelcomeMsg"))}</p>
        </div>
        ${buildAiChipsHtml(suggestions, 4, "ai-welcome-chips")}
      `;
      aiChatThread.appendChild(stage);
      scrollAiToBottom();
    };

    const appendAiUserBubble = (text) => {
      if (!aiChatThread) return;
      aiChatThread.querySelectorAll(".ai-welcome-stage").forEach((el) => el.remove());
      clearPreviousAiTurnChips();
      const row = document.createElement("div");
      row.className = "ai-msg-row is-user";
      row.innerHTML = `<div class="ai-bubble ai-bubble-user">${escHtml(text)}</div>`;
      aiChatThread.appendChild(row);
      scrollAiToBottom();
    };

    const appendAiBotBubble = (res, animateTyping = true) => {
      if (!aiChatThread) return;
      finishActiveAiTyping();
      clearPreviousAiTurnChips();
      const row = document.createElement("div");
      row.className = "ai-msg-row is-bot";
      const bulletList = Array.isArray(res.bullets) ? res.bullets : [];
      const isNumberedList = bulletList.length > 0 && bulletList.every((b) => /^\s*(?:\*\*)?\d+\.\s+/.test(String(b || "")));
      const bullets = bulletList.length
        ? `<ul class="ai-bot-bullets${isNumberedList ? " is-numbered" : ""}">${bulletList.map((b) => `<li>${formatAiRichText(b)}</li>`).join("")}</ul>`
        : "";
      const badgeHtml = res.is_simulation
        ? `<span class="ai-sim-badge">${escHtml(t("toolsAiSimBadge"))}</span>`
        : res.is_glossary
          ? `<span class="ai-glossary-badge">${escHtml(t("toolsAiGlossaryBadge"))}</span>`
          : res.live_diagnostic
            ? `<span class="ai-live-badge">${escHtml(t("toolsAiLiveBadge"))}</span>`
            : "";
      const profileNoteHtml = res.profile_note
        ? `<div class="ai-profile-note">${formatAiRichText(res.profile_note)}</div>`
        : "";
      let actionBtnHtml = "";
      if (res.action && res.action.label) {
        const aType = res.action.tab ? "tab" : res.action.modal ? "modal" : res.action.tool ? "tool" : "";
        const aVal = res.action.tab || res.action.modal || res.action.tool || "";
        if (aType && aVal) {
          actionBtnHtml = `<button type="button" class="ai-action-btn" data-ai-act-type="${escHtml(aType)}" data-ai-act-val="${escHtml(aVal)}">${escHtml(res.action.label)} →</button>`;
        }
      }
      const relatedHtml = res.related_title && res.related_query
        ? `<div class="ai-related-row">${escHtml(t("toolsAiRelatedLbl"))} <button type="button" class="ai-related-link" data-ai-query="${escHtml(res.related_query)}">${escHtml(res.related_title)}</button></div>`
        : "";
      const plainCopy = buildAiPlainCopyText(res);
      const copyBtnHtml = plainCopy
        ? `<button type="button" class="ai-copy-btn" data-ai-copy="1" title="${escHtml(t("toolsAiCopyBtn"))}" aria-label="${escHtml(t("toolsAiCopyBtn"))}">${AI_ICON_COPY_SVG}<span>${escHtml(t("toolsAiCopyShort"))}</span></button>`
        : "";
      const footActionsHtml = copyBtnHtml || actionBtnHtml
        ? `<div class="ai-foot-actions">${copyBtnHtml}${actionBtnHtml}</div>`
        : "";
      const sourceHtml = res.source || footActionsHtml
        ? `<div class="ai-meta-foot"><span class="ai-source-txt">${res.source ? `<strong>${escHtml(t("toolsAiSourceLbl"))}</strong> ${escHtml(res.source)}` : ""}</span>${footActionsHtml}</div>`
        : "";
      const turnChipsHtml = buildAiChipsHtml(res.followups, 3, "ai-turn-chips");
      const rawSummary = String(res.summary || "");
      const prefersReduced = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
      const shouldType = Boolean(animateTyping && rawSummary.length > 0 && !prefersReduced);
      const extrasCls = shouldType ? "ai-bot-extras ai-extras-pending" : "ai-bot-extras";

      row.innerHTML = `
        <div class="ai-bubble ai-bubble-bot">
          <div class="ai-bot-head">
            <span class="ai-bot-title">${escHtml(res.title || t("toolsAiTitle"))}</span>
            ${badgeHtml}
          </div>
          ${profileNoteHtml}
          <p class="ai-bot-summary">${shouldType ? "" : formatAiRichText(rawSummary)}</p>
          <div class="${extrasCls}">
            ${bullets}
            ${relatedHtml}
            ${sourceHtml}
          </div>
        </div>
        ${turnChipsHtml ? `<div class="${extrasCls} ai-chips-reveal">${turnChipsHtml}</div>` : ""}
      `;
      const copyBtnEl = row.querySelector(".ai-copy-btn");
      if (copyBtnEl) copyBtnEl.dataset.copyPayload = plainCopy;
      aiChatThread.appendChild(row);
      scrollAiToBottom();

      if (shouldType) {
        const sumEl = row.querySelector(".ai-bot-summary");
        const extrasEls = row.querySelectorAll(".ai-bot-extras");
        const plainSummary = stripAiMarkdown(rawSummary);
        const totalSteps = Math.max(12, Math.min(28, Math.ceil(plainSummary.length / 8)));
        const stepSize = Math.max(3, Math.ceil(plainSummary.length / totalSteps));
        let pos = 0;
        let timerId = null;

        const completeNow = () => {
          if (timerId !== null) {
            clearInterval(timerId);
            timerId = null;
          }
          if (aiActiveTypingFinish === completeNow) aiActiveTypingFinish = null;
          if (sumEl) sumEl.innerHTML = formatAiRichText(rawSummary);
          extrasEls.forEach((el) => el.classList.remove("ai-extras-pending"));
          scrollAiToBottom();
        };

        aiActiveTypingFinish = completeNow;
        timerId = setInterval(() => {
          pos = Math.min(plainSummary.length, pos + stepSize);
          if (sumEl) {
            sumEl.innerHTML = `${escHtml(plainSummary.slice(0, pos))}<span class="ai-typing-cursor"></span>`;
          }
          scrollAiToBottom();
          if (pos >= plainSummary.length) {
            completeNow();
          }
        }, 16);
      }
    };

    const syncAiBootstrap = async (forceWelcomeIfEmpty = false) => {
      try {
        const res = await window.pywebview.api.get_assistant_bootstrap(
          state.activeReturnId || "",
          state.lang || "en",
          state.activeTab || "personal"
        );
        updateAiYearDisplays(res?.meta);
        if (forceWelcomeIfEmpty && aiChatHistory.length === 0) {
          renderAiWelcome(res?.suggestions || []);
        }
      } catch (_err) {
        updateAiYearDisplays(null);
        if (forceWelcomeIfEmpty && aiChatHistory.length === 0) {
          renderAiWelcome([]);
        }
      }
    };

    const centerAiWindowOverWorkspace = () => {
      if (!floatingAiWin || floatingAiWin.classList.contains("is-expanded")) return;
      const ws = document.getElementById("workspace");
      const wsRect = ws ? ws.getBoundingClientRect() : { left: 0, width: window.innerWidth, top: 64 };
      const winW = floatingAiWin.offsetWidth || Math.min(740, Math.round(window.innerWidth * 0.86));
      const winH = floatingAiWin.offsetHeight || Math.min(630, Math.round(window.innerHeight * 0.82));
      const targetLeft = Math.round(wsRect.left + Math.max(12, (wsRect.width - winW) / 2));
      const targetTop = Math.round(Math.max(66, Math.min(window.innerHeight - winH - 18, wsRect.top + 18)));
      floatingAiWin.style.left = `${Math.max(12, Math.min(window.innerWidth - winW - 12, targetLeft))}px`;
      floatingAiWin.style.top = `${targetTop}px`;
      floatingAiWin.style.right = "auto";
    };

    const revealAiWindow = async () => {
      if (!floatingAiWin) return;
      floatingAiWin.classList.remove("hidden", "minimized");
      if (!floatingAiWin.dataset.aiCenteredOnce) {
        floatingAiWin.dataset.aiCenteredOnce = "1";
        centerAiWindowOverWorkspace();
      }
      bringToolToFront(floatingAiWin);
      clampFloatingToolPosition(floatingAiWin);
      await syncAiBootstrap(true);
      aiPromptInput?.focus();
    };

    const openAiNoticeModal = async (pendingOpen = false) => {
      aiPendingOpenAfterNotice = pendingOpen;
      await syncAiBootstrap(false);
      aiNoticeModal?.classList.remove("hidden");
    };

    const closeAiNoticeModal = () => {
      aiPendingOpenAfterNotice = false;
      aiNoticeModal?.classList.add("hidden");
    };

    const sendAiQuestion = async (rawQuestion) => {
      const q = String(rawQuestion || "").trim();
      if (!q || aiBusy) return;
      finishActiveAiTyping();
      aiBusy = true;
      if (aiPromptInput) aiPromptInput.value = "";
      appendAiUserBubble(q);

      const thinkingRow = document.createElement("div");
      thinkingRow.className = "ai-msg-row is-bot";
      thinkingRow.innerHTML = `<div class="ai-bubble ai-bubble-bot muted-sm ai-thinking-bubble"><span class="ai-thinking-dots" aria-hidden="true"><span></span><span></span><span></span></span><span>${escHtml(t("toolsAiThinking"))}</span></div>`;
      aiChatThread?.appendChild(thinkingRow);
      scrollAiToBottom();

      const startedAt = performance.now();
      try {
        const res = await window.pywebview.api.ask_local_assistant(
          state.activeReturnId || "",
          q,
          state.lang || "en",
          aiChatHistory.slice(-6)
        );
        const prefersReduced = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
        const elapsed = performance.now() - startedAt;
        if (!prefersReduced && elapsed < 150) {
          await new Promise((resolve) => setTimeout(resolve, Math.round(150 - elapsed)));
        }
        thinkingRow.remove();
        updateAiYearDisplays(res?.meta);
        aiChatHistory.push({ role: "user", text: q });
        aiChatHistory.push({
          role: "assistant",
          topic_id: res?.topic_id || "",
          sim_context: res?.sim_context || null,
        });
        if (aiChatHistory.length > 24) aiChatHistory = aiChatHistory.slice(-24);
        appendAiBotBubble(res || {}, true);
      } catch (err) {
        thinkingRow.remove();
        appendAiBotBubble({
          title: t("toolsAiTitle"),
          summary: String(err?.message || err || "Error"),
          bullets: [],
          source: "TaxPrep Local",
        }, false);
      } finally {
        aiBusy = false;
        aiPromptInput?.focus();
      }
    };

    window.refreshLocalAiNotice = () => {
      if (
        (floatingAiWin && !floatingAiWin.classList.contains("hidden")) ||
        (aiNoticeModal && !aiNoticeModal.classList.contains("hidden"))
      ) {
        syncAiBootstrap(aiChatHistory.length === 0);
      }
    };

    window.openLocalAiAssistant = async () => {
      if (!floatingAiWin) return;
      if (!aiNoticeAcceptedThisSession && aiNoticeModal) {
        await openAiNoticeModal(true);
        return;
      }
      await revealAiWindow();
    };

    document.getElementById("btnAiNoticeInfo")?.addEventListener("click", () => {
      openAiNoticeModal(false);
    });
    document.getElementById("btnAiNoticeClose")?.addEventListener("click", closeAiNoticeModal);
    document.getElementById("btnAiNoticeAccept")?.addEventListener("click", async () => {
      const shouldOpen = aiPendingOpenAfterNotice;
      aiNoticeAcceptedThisSession = true;
      aiPendingOpenAfterNotice = false;
      aiNoticeModal?.classList.add("hidden");
      if (shouldOpen || (floatingAiWin && floatingAiWin.classList.contains("hidden"))) {
        await revealAiWindow();
      } else {
        aiPromptInput?.focus();
      }
    });
    aiNoticeModal?.addEventListener("click", (e) => {
      if (e.target.id === "aiNoticeModal") closeAiNoticeModal();
    });

    makeToolDraggable(floatingAiWin, document.getElementById("floatingAiHeader"));

    if (aiResizeHandle && floatingAiWin) {
      let resizingAi = false;
      let sX = 0;
      let sY = 0;
      let sW = 0;
      let sH = 0;
      aiResizeHandle.addEventListener("pointerdown", (e) => {
        if (floatingAiWin.classList.contains("minimized")) return;
        e.preventDefault();
        e.stopPropagation();
        bringToolToFront(floatingAiWin);
        const rect = floatingAiWin.getBoundingClientRect();
        floatingAiWin.style.left = `${rect.left}px`;
        floatingAiWin.style.top = `${rect.top}px`;
        floatingAiWin.style.right = "auto";
        floatingAiWin.style.bottom = "auto";
        resizingAi = true;
        sX = e.clientX;
        sY = e.clientY;
        sW = rect.width;
        sH = rect.height;
        aiResizeHandle.setPointerCapture?.(e.pointerId);
      });
      aiResizeHandle.addEventListener("pointermove", (e) => {
        if (!resizingAi) return;
        const maxW = Math.round(window.innerWidth * 0.92);
        const maxH = Math.round(window.innerHeight * 0.86);
        const nextW = Math.max(340, Math.min(maxW, Math.round(sW + (e.clientX - sX))));
        const nextH = Math.max(360, Math.min(maxH, Math.round(sH + (e.clientY - sY))));
        floatingAiWin.style.width = `${nextW}px`;
        floatingAiWin.style.height = `${nextH}px`;
      });
      const stopAiResize = (e) => {
        if (!resizingAi) return;
        resizingAi = false;
        aiResizeHandle.releasePointerCapture?.(e.pointerId);
      };
      aiResizeHandle.addEventListener("pointerup", stopAiResize);
      aiResizeHandle.addEventListener("pointercancel", stopAiResize);
    }

    document.getElementById("btnMenuOpenAi")?.addEventListener("click", () => {
      closeToolsMenu();
      window.openLocalAiAssistant();
    });
    const btnAiExpand = document.getElementById("btnAiExpand");
    const syncAiExpandBtn = () => {
      if (!btnAiExpand || !floatingAiWin) return;
      const expanded = floatingAiWin.classList.contains("is-expanded");
      btnAiExpand.setAttribute("aria-pressed", expanded ? "true" : "false");
      btnAiExpand.innerHTML = expanded
        ? `<svg class="ai-ico-expand" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="4 14 10 14 10 20"></polyline><polyline points="20 10 14 10 14 4"></polyline><line x1="14" y1="10" x2="21" y2="3"></line><line x1="3" y1="21" x2="10" y2="14"></line></svg>`
        : `<svg class="ai-ico-expand" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 3 21 3 21 9"></polyline><polyline points="9 21 3 21 3 15"></polyline><line x1="21" y1="3" x2="14" y2="10"></line><line x1="3" y1="21" x2="10" y2="14"></line></svg>`;
    };
    btnAiExpand?.addEventListener("click", () => {
      if (!floatingAiWin) return;
      floatingAiWin.classList.remove("minimized");
      floatingAiWin.classList.toggle("is-expanded");
      syncAiExpandBtn();
      if (!floatingAiWin.classList.contains("is-expanded")) {
        clampFloatingToolPosition(floatingAiWin);
      }
      bringToolToFront(floatingAiWin);
      aiPromptInput?.focus();
    });
    document.getElementById("btnAiMinimize")?.addEventListener("click", () => {
      if (floatingAiWin?.classList.contains("is-expanded")) {
        floatingAiWin.classList.remove("is-expanded");
        syncAiExpandBtn();
      }
      floatingAiWin?.classList.toggle("minimized");
    });
    document.getElementById("btnAiClose")?.addEventListener("click", () => {
      floatingAiWin?.classList.add("hidden");
    });
    document.getElementById("btnAiClear")?.addEventListener("click", async () => {
      finishActiveAiTyping();
      aiChatHistory = [];
      await syncAiBootstrap(true);
      showToast(t("toolsAiClearedMsg"));
      aiPromptInput?.focus();
    });
    const launchWindowsVoiceTyping = (focusFn, expectedLang = "") => {
      try {
        if (typeof focusFn === "function") focusFn();
      } catch (_e) {}
      const exp = expectedLang === "en" || expectedLang === "es" ? expectedLang : (state.lang === "es" ? "es" : "en");
      const openWinLangOpt = {
        label: t("voiceOpenWinLangBtn"),
        durationMs: 8500,
        onClick: () => {
          window.pywebview?.api?.open_windows_language_settings?.();
        },
      };
      setTimeout(async () => {
        try {
          const res = await window.pywebview?.api?.trigger_windows_voice_typing?.(exp);
          if (res && res.unsupported_spanish_layout) {
            showToast(t("voiceDictateUnsupportedEsToast"), openWinLangOpt);
          } else if (res && res.ok && res.language_mismatch) {
            const winLbl = res.lang_label || (res.win_lang === "es" ? "Español" : "English");
            const tpl = exp === "es" ? t("voiceDictateMismatchEs") : t("voiceDictateMismatchEn");
            showToast(tpl.replace("{winLang}", winLbl), openWinLangOpt);
          } else if (res && res.ok) {
            const lbl = res.lang_label ? ` [${res.lang_label}]` : "";
            showToast(`${t("voiceDictateToast")}${lbl}`);
          } else {
            showToast(t("voiceDictateTitle"));
          }
        } catch (_err) {
          showToast(t("voiceDictateTitle"));
        }
      }, 90);
    };
    const btnAiDictate = document.getElementById("btnAiDictate");
    btnAiDictate?.addEventListener("mousedown", (e) => {
      e.preventDefault();
    });
    btnAiDictate?.addEventListener("click", () => {
      launchWindowsVoiceTyping(() => {
        if (!aiPromptInput) return;
        aiPromptInput.focus();
        const len = aiPromptInput.value.length;
        try { aiPromptInput.setSelectionRange(len, len); } catch (_e) {}
      }, state.lang === "es" ? "es" : "en");
    });
    aiComposerForm?.addEventListener("submit", (e) => {
      e.preventDefault();
      sendAiQuestion(aiPromptInput?.value || "");
    });
    aiChatThread?.addEventListener("click", async (e) => {
      const copyBtn = e.target.closest("[data-ai-copy]");
      if (copyBtn) {
        const payload = copyBtn.dataset.copyPayload || "";
        if (payload) {
          await copyTextReliable(payload);
          copyBtn.classList.add("copied");
          copyBtn.innerHTML = `${AI_ICON_CHECK_SVG}<span>${escHtml(t("toolsAiCopiedShort"))}</span>`;
          showToast(t("toolsAiCopiedMsg"));
          setTimeout(() => {
            copyBtn.classList.remove("copied");
            copyBtn.innerHTML = `${AI_ICON_COPY_SVG}<span>${escHtml(t("toolsAiCopyShort"))}</span>`;
          }, 1500);
        }
        return;
      }
      const chip = e.target.closest("[data-ai-query]");
      if (chip) {
        sendAiQuestion(chip.dataset.aiQuery || "");
        return;
      }
      const actBtn = e.target.closest("[data-ai-act-type]");
      if (actBtn) {
        const aType = actBtn.dataset.aiActType;
        const aVal = actBtn.dataset.aiActVal;
        if (aType === "tab" && aVal) {
          switchTab(aVal);
        } else if (aType === "modal" && aVal === "settings") {
          openSettingsModal();
        } else if (aType === "modal" && aVal === "guide") {
          document.getElementById("btnOpenGuide")?.click();
        } else if (aType === "tool" && aVal === "textodocx") {
          document.getElementById("btnMenuOpenTextoDocx")?.click();
        } else if (aType === "tool" && aVal === "planner") {
          openPlannerModal();
        } else if (aType === "tool" && aVal === "calculator") {
          document.getElementById("btnMenuOpenCalc")?.click();
        }
      }
    });

    // 7) TextoDocx — Upgraded Structured Document Studio (Per-Profile, Offline ES/EN Hunspell Zigzag, Side-Text Images, Open .docx, Recents, PDF Viewer + Vault)
    const floatingTextoDocxWin = document.getElementById("floatingTextoDocxWin");
    const tdxRailEl = document.getElementById("tdxRail");
    const tdxBlocksEl = document.getElementById("tdxBlocks");
    const tdxOutlineEl = document.getElementById("tdxOutline");
    const tdxCanvasEl = document.getElementById("tdxCanvas");
    const tdxDeskEl = document.getElementById("tdxDesk");
    const tdxToolbarEl = document.getElementById("tdxToolbar");
    const tdxFontSelect = document.getElementById("tdxFontSelect");
    const tdxSizeSelect = document.getElementById("tdxSizeSelect");
    const tdxSpacingSelect = document.getElementById("tdxSpacingSelect");
    const tdxLinkBar = document.getElementById("tdxLinkBar");
    const tdxLinkInput = document.getElementById("tdxLinkInput");
    const tdxWordCountEl = document.getElementById("tdxWordCount");
    const tdxBlockCountEl = document.getElementById("tdxBlockCount");
    const tdxZoomLbl = document.getElementById("tdxZoomLbl");
    const tdxSpellCountEl = document.getElementById("tdxSpellCount");
    const tdxSpellToggleBtn = document.getElementById("btnTdxSpellToggle");
    const tdxSpellOverlayEl = document.getElementById("tdxSpellOverlay");
    const tdxSpellHoverCard = document.getElementById("tdxSpellHoverCard");
    const tdxImagePicker = document.getElementById("tdxImagePicker");
    const tdxRecentsPopover = document.getElementById("tdxRecentsPopover");
    const tdxRecentsBtn = document.getElementById("btnTdxRecentsToggle");
    const tdxRecentsListEl = document.getElementById("tdxRecentsList");
    makeToolDraggable(floatingTextoDocxWin, document.getElementById("floatingTextoDocxHeader"));

    const newTdxBlock = (type = "paragraph") => {
      const id = `blk_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      if (type === "table") {
        const hdr = state.lang === "en" ? ["Item", "Details", "Amount"] : ["Concepto", "Detalle", "Monto"];
        return { id, type: "table", align: "left", rows: [hdr, ["", "", ""]] };
      }
      if (type === "image") {
        return { id, type: "image", align: "center", textAlign: "left", src: "", alt: "Image", widthPct: 65, content: "" };
      }
      if (type === "ul" || type === "ol") {
        return { id, type, align: "left", items: [""] };
      }
      return { id, type, align: "left", content: "" };
    };

    const defaultTdxDoc = () => ({
      id: `tdx_${Date.now()}`,
      title: "",
      lang: state.lang === "en" ? "en" : "es",
      spacing: "normal",
      fontFamily: "Arial",
      fontSize: 11,
      blocks: [newTdxBlock("paragraph")],
    });

    let tdxDoc = defaultTdxDoc();
    let tdxActiveBlockId = tdxDoc.blocks[0].id;
    let tdxZoom = 1.0;
    let tdxCurrentPath = "";
    let tdxDirty = false;
    let tdxLastPdfPath = "";
    let tdxRecents = [];
    let tdxSavedRange = null;
    let tdxOnSaveCallbacks = [];
    let tdxUndoStack = [];
    let tdxRedoStack = [];
    let tdxLastSnapJson = JSON.stringify(tdxDoc);
    let tdxSnapDebounce = null;
    const getTdxKey = () => `taxprep_textodocx_${state.activeReturnId || "default"}`;

    const updateTdxDocBadge = () => {
      const nameEl = document.getElementById("tdxActiveDocName");
      const badgeEl = document.getElementById("tdxDocBadge");
      const dotEl = document.getElementById("tdxUnsavedDot");
      const displayName = tdxCurrentPath
        ? tdxCurrentPath.split(/[\\/]/).pop()
        : (tdxDoc.title ? `${tdxDoc.title}.docx` : t("tdxUntitledDoc"));
      if (nameEl) nameEl.textContent = displayName;
      if (badgeEl) badgeEl.title = tdxCurrentPath || displayName;
      if (dotEl) dotEl.classList.toggle("hidden", !tdxDirty);
    };

    const updateTdxUndoButtons = () => {
      const uBtn = document.getElementById("btnTdxUndo");
      const rBtn = document.getElementById("btnTdxRedo");
      if (uBtn) uBtn.disabled = tdxUndoStack.length === 0;
      if (rBtn) rBtn.disabled = tdxRedoStack.length === 0;
    };

    const recordTdxUndoSnapshot = (immediate = true) => {
      const commitSnap = () => {
        const curJson = JSON.stringify(tdxDoc);
        if (curJson === tdxLastSnapJson) return;
        tdxUndoStack.push(tdxLastSnapJson);
        if (tdxUndoStack.length > 60) tdxUndoStack.shift();
        tdxRedoStack = [];
        tdxLastSnapJson = curJson;
        updateTdxUndoButtons();
      };
      if (tdxSnapDebounce) {
        clearTimeout(tdxSnapDebounce);
        tdxSnapDebounce = null;
      }
      if (immediate) {
        commitSnap();
      } else {
        tdxSnapDebounce = setTimeout(() => {
          tdxSnapDebounce = null;
          commitSnap();
        }, 500);
      }
    };

    const resetTdxUndoHistory = () => {
      if (tdxSnapDebounce) {
        clearTimeout(tdxSnapDebounce);
        tdxSnapDebounce = null;
      }
      tdxUndoStack = [];
      tdxRedoStack = [];
      tdxLastSnapJson = JSON.stringify(tdxDoc);
      updateTdxUndoButtons();
    };

    const saveTdxLocal = (debounceUndo = false, markDirty = true) => {
      if (markDirty) {
        tdxDirty = true;
        updateTdxDocBadge();
      }
      recordTdxUndoSnapshot(!debounceUndo);
      persistToolStateEncrypted("textodocx", tdxDoc, debounceUndo ? 300 : 80, getTdxKey());
      tdxOnSaveCallbacks.forEach((cb) => {
        try { cb(JSON.parse(JSON.stringify(tdxDoc))); } catch (_) {}
      });
    };

    const getBlockPlainText = (blk) => {
      if (!blk) return "";
      if (blk.type === "table") return (blk.rows || []).flat().join(" ");
      if (blk.type === "ul" || blk.type === "ol") {
        const arr = Array.isArray(blk.items) ? blk.items : String(blk.content || "").split("\n");
        return arr.map((x) => String(x || "").replace(/<[^>]+>/g, " ")).join(" ");
      }
      return String(blk.content || "").replace(/<[^>]+>/g, " ");
    };

    const isTdxDocBlank = () => {
      const blks = tdxDoc.blocks || [];
      return blks.length === 1 && blks[0].type === "paragraph" && !getBlockPlainText(blks[0]).trim();
    };

    const syncTdxBlankPageState = () => {
      tdxCanvasEl?.classList.toggle("tdx-is-blank", isTdxDocBlank());
    };

    const updateTdxStats = () => {
      const allTxt = (tdxDoc.blocks || []).map(getBlockPlainText).join(" ").trim();
      const words = allTxt ? allTxt.split(/\s+/).filter(Boolean).length : 0;
      const bCount = (tdxDoc.blocks || []).length;
      const isEs = state.lang === "es";
      const wordLbl = isEs ? (words === 1 ? "palabra" : "palabras") : (words === 1 ? "word" : "words");
      const blockLbl = isEs ? (bCount === 1 ? "bloque" : "bloques") : (bCount === 1 ? "block" : "blocks");
      if (tdxWordCountEl) tdxWordCountEl.textContent = `${words} ${wordLbl}`;
      if (tdxBlockCountEl) tdxBlockCountEl.textContent = `${bCount} ${blockLbl}`;
      syncTdxBlankPageState();
    };

    const updateTdxToolbarState = () => {
      const blank = isTdxDocBlank();
      const blk = (tdxDoc.blocks || []).find((b) => b.id === tdxActiveBlockId) || (tdxDoc.blocks || [])[0];
      const activeType = blk ? blk.type : "paragraph";
      const editingImgText =
        blk &&
        blk.type === "image" &&
        document.activeElement &&
        document.activeElement.closest &&
        document.activeElement.closest(`[data-tdx-edit="${blk.id}"]`);
      const activeAlign = editingImgText
        ? blk.textAlign || "left"
        : (blk && blk.align) || (activeType === "image" ? "center" : "left");
      floatingTextoDocxWin?.querySelectorAll("[data-tdx-style]").forEach((btn) => {
        btn.classList.toggle("active", !blank && btn.dataset.tdxStyle === activeType);
      });
      tdxToolbarEl?.querySelectorAll("[data-tdx-align-active]").forEach((btn) => {
        btn.classList.toggle("active", !blank && btn.dataset.tdxAlignActive === activeAlign);
      });
    };

    let tdxSpellIssues = [];
    let tdxSpellTimer = null;
    let tdxSpellReqSeq = 0;
    const tdxIgnoredWords = new Set();
    const TDX_WORD_RE = /[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:['’][A-Za-z]+)?/g;
    let tdxSpellMarks = [];
    let tdxSpellMarksByEditable = new Map();
    let tdxActiveHoverMark = null;
    let tdxHoverOpenTimer = null;
    let tdxHoverCloseTimer = null;
    let tdxSpellNavIdx = -1;
    let tdxSpellRepositionRaf = null;

    const setTdxHoveredWaveVisual = (mark, hovered) => {
      if (!mark || !Array.isArray(mark.waveEls)) return;
      mark.waveEls.forEach((el) => el.classList.toggle("is-hovered", Boolean(hovered)));
    };

    const hideTdxSpellHoverCard = () => {
      if (tdxHoverOpenTimer) {
        clearTimeout(tdxHoverOpenTimer);
        tdxHoverOpenTimer = null;
      }
      if (tdxHoverCloseTimer) {
        clearTimeout(tdxHoverCloseTimer);
        tdxHoverCloseTimer = null;
      }
      if (tdxActiveHoverMark) {
        setTdxHoveredWaveVisual(tdxActiveHoverMark, false);
        tdxActiveHoverMark = null;
      }
      tdxSpellHoverCard?.classList.add("hidden");
    };

    const scheduleHideTdxSpellHoverCard = (delayMs = 240) => {
      if (tdxHoverCloseTimer) clearTimeout(tdxHoverCloseTimer);
      tdxHoverCloseTimer = setTimeout(() => {
        tdxHoverCloseTimer = null;
        hideTdxSpellHoverCard();
      }, delayMs);
    };

    const getTdxMarkClientRects = (mark) => {
      if (!mark || !mark.textNode || !mark.textNode.isConnected) return [];
      const data = mark.textNode.data || "";
      if (mark.endOffset > data.length || data.slice(mark.startOffset, mark.endOffset) !== mark.word) {
        return [];
      }
      try {
        const range = document.createRange();
        range.setStart(mark.textNode, mark.startOffset);
        range.setEnd(mark.textNode, mark.endOffset);
        return Array.from(range.getClientRects()).filter((r) => r.width > 0.5 && r.height > 0.5);
      } catch (_) {
        return [];
      }
    };

    const showTdxSpellHoverCardForMark = (mark, anchorRect = null) => {
      if (!tdxSpellHoverCard || !mark) return;
      if (tdxHoverCloseTimer) {
        clearTimeout(tdxHoverCloseTimer);
        tdxHoverCloseTimer = null;
      }
      if (tdxActiveHoverMark && tdxActiveHoverMark !== mark) {
        setTdxHoveredWaveVisual(tdxActiveHoverMark, false);
      }
      tdxActiveHoverMark = mark;
      setTdxHoveredWaveVisual(mark, true);

      const rects = anchorRect ? [anchorRect] : getTdxMarkClientRects(mark);
      if (!rects.length) {
        hideTdxSpellHoverCard();
        return;
      }
      const targetRect = rects[0];
      const iss = mark.issue || {};
      const sugs = Array.isArray(iss.suggestions) ? iss.suggestions : [];
      const langTag = tdxDoc.lang === "en" ? "EN" : "ES";
      const sugsHtml = sugs.length
        ? sugs
            .map(
              (s, idx) =>
                `<button type="button" class="tdx-spell-sug-btn ${idx === 0 ? "is-primary" : ""}" data-tdx-hover-rep="${escHtml(s)}">${escHtml(s)}</button>`
            )
            .join("")
        : `<span class="muted-sm" style="font-size:11.5px">${escHtml(t("tdxSpellNoSug"))}</span>`;

      tdxSpellHoverCard.innerHTML = `
        <div class="tdx-spell-hover-head">
          <span class="tdx-spell-hover-word">${escHtml(mark.word)}</span>
          <span class="tdx-spell-hover-lang">${langTag}</span>
        </div>
        <div class="tdx-spell-hover-sugs">${sugsHtml}</div>
        <div class="tdx-spell-hover-foot">
          <button type="button" class="tdx-spell-ignore-btn" data-tdx-hover-ignore="${escHtml(mark.word)}">${escHtml(t("tdxSpellIgnoreBtn"))}</button>
        </div>
      `;
      tdxSpellHoverCard.classList.remove("hidden");

      const cardW = tdxSpellHoverCard.offsetWidth || 220;
      const cardH = tdxSpellHoverCard.offsetHeight || 86;
      const margin = 10;
      let left = targetRect.left;
      if (left + cardW > window.innerWidth - margin) left = window.innerWidth - cardW - margin;
      left = Math.max(margin, left);

      let top = targetRect.bottom + 6;
      if (top + cardH > window.innerHeight - margin) {
        const above = targetRect.top - cardH - 6;
        if (above >= margin) top = above;
      }
      tdxSpellHoverCard.style.left = `${Math.round(left)}px`;
      tdxSpellHoverCard.style.top = `${Math.round(top)}px`;
    };

    const renderTdxSpellUnderlines = () => {
      const issues = tdxSpellIssues || [];
      if (tdxSpellCountEl) tdxSpellCountEl.textContent = String(issues.length);
      if (tdxSpellToggleBtn) tdxSpellToggleBtn.classList.toggle("has-issues", issues.length > 0);
      if (!tdxSpellOverlayEl || !tdxCanvasEl || !tdxBlocksEl) return;

      tdxSpellOverlayEl.innerHTML = "";
      tdxSpellMarks = [];
      tdxSpellMarksByEditable = new Map();

      if (!issues.length || floatingTextoDocxWin?.classList.contains("hidden")) {
        hideTdxSpellHoverCard();
        tdxSpellNavIdx = -1;
        return;
      }

      const byBlock = new Map();
      issues.forEach((iss) => {
        if (!iss || !iss.blockId || !iss.word) return;
        let wordMap = byBlock.get(iss.blockId);
        if (!wordMap) {
          wordMap = new Map();
          byBlock.set(iss.blockId, wordMap);
        }
        wordMap.set(iss.word, iss);
        wordMap.set(iss.word.replace(/\u2019/g, "'").toLowerCase(), iss);
      });

      const canvasRect = tdxCanvasEl.getBoundingClientRect();
      if (canvasRect.width <= 0 || canvasRect.height <= 0) return;
      const scaleX = tdxCanvasEl.offsetWidth > 0 ? canvasRect.width / tdxCanvasEl.offsetWidth : (tdxZoom || 1);
      const scaleY = tdxCanvasEl.offsetHeight > 0 ? canvasRect.height / tdxCanvasEl.offsetHeight : (tdxZoom || 1);
      const frag = document.createDocumentFragment();

      byBlock.forEach((wordMap, blockId) => {
        const blkEl = tdxBlocksEl.querySelector(`[data-tdx-block-id="${blockId}"]`);
        if (!blkEl) return;
        const editables = blkEl.querySelectorAll("[data-tdx-edit], [data-tdx-li], [data-tdx-cell]");
        editables.forEach((ed) => {
          const walker = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT);
          let node = walker.nextNode();
          while (node) {
            const txt = node.data || "";
            if (txt.length >= 2) {
              TDX_WORD_RE.lastIndex = 0;
              let match;
              while ((match = TDX_WORD_RE.exec(txt)) !== null) {
                const tok = match[0];
                const low = tok.replace(/\u2019/g, "'").toLowerCase();
                const iss = wordMap.get(tok) || wordMap.get(low);
                if (!iss) continue;
                const startOffset = match.index;
                const endOffset = startOffset + tok.length;
                try {
                  const range = document.createRange();
                  range.setStart(node, startOffset);
                  range.setEnd(node, endOffset);
                  const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0.5 && r.height > 0.5);
                  if (!rects.length) continue;
                  const waveEls = [];
                  rects.forEach((r) => {
                    const wave = document.createElement("span");
                    wave.className = "tdx-spell-wave";
                    const left = (r.left - canvasRect.left) / scaleX;
                    const top = (r.bottom - canvasRect.top) / scaleY - 1.5;
                    const width = r.width / scaleX;
                    wave.style.left = `${left.toFixed(1)}px`;
                    wave.style.top = `${top.toFixed(1)}px`;
                    wave.style.width = `${width.toFixed(1)}px`;
                    frag.appendChild(wave);
                    waveEls.push(wave);
                  });
                  const mark = {
                    issue: iss,
                    blockId,
                    editableEl: ed,
                    textNode: node,
                    startOffset,
                    endOffset,
                    word: tok,
                    waveEls,
                  };
                  tdxSpellMarks.push(mark);
                  let arr = tdxSpellMarksByEditable.get(ed);
                  if (!arr) {
                    arr = [];
                    tdxSpellMarksByEditable.set(ed, arr);
                  }
                  arr.push(mark);
                } catch (_) {}
              }
            }
            node = walker.nextNode();
          }
        });
      });

      tdxSpellOverlayEl.appendChild(frag);
      if (tdxActiveHoverMark && !tdxSpellMarks.some((m) => m.blockId === tdxActiveHoverMark.blockId && m.word === tdxActiveHoverMark.word)) {
        hideTdxSpellHoverCard();
      }
    };

    const scheduleRepositionTdxSpellUnderlines = () => {
      if (tdxSpellRepositionRaf) cancelAnimationFrame(tdxSpellRepositionRaf);
      tdxSpellRepositionRaf = requestAnimationFrame(() => {
        tdxSpellRepositionRaf = null;
        renderTdxSpellUnderlines();
      });
    };

    const applyTdxPageTypography = () => {
      if (!tdxCanvasEl) return;
      const fam = tdxDoc.fontFamily || "Arial";
      const szPt = Number(tdxDoc.fontSize || 11);
      tdxCanvasEl.style.fontFamily = `"${fam}", sans-serif`;
      tdxCanvasEl.style.fontSize = `${Math.round(szPt * 1.333 * 10) / 10}px`;
      tdxCanvasEl.dataset.spacing = tdxDoc.spacing || "normal";
      tdxCanvasEl.style.transform = "none";
      tdxCanvasEl.style.zoom = String(tdxZoom);
      if (tdxZoomLbl) tdxZoomLbl.textContent = `${Math.round(tdxZoom * 100)}%`;
      if (tdxFontSelect) tdxFontSelect.value = fam;
      if (tdxSizeSelect) tdxSizeSelect.value = String(szPt);
      if (tdxSpacingSelect) tdxSpacingSelect.value = tdxDoc.spacing || "normal";
      if (tdxSpellIssues && tdxSpellIssues.length) scheduleRepositionTdxSpellUnderlines();
    };

    const runBackendSpellcheckNow = async () => {
      if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.spellcheck_textodocx) {
        tdxSpellIssues = [];
        renderTdxSpellUnderlines();
        return;
      }
      const seq = ++tdxSpellReqSeq;
      try {
        const res = await window.pywebview.api.spellcheck_textodocx(
          tdxDoc,
          tdxDoc.lang || "es",
          Array.from(tdxIgnoredWords)
        );
        if (seq !== tdxSpellReqSeq) return;
        tdxSpellIssues = (res && Array.isArray(res.issues)) ? res.issues : [];
        renderTdxSpellUnderlines();
      } catch (_) {
        if (seq !== tdxSpellReqSeq) return;
        tdxSpellIssues = [];
        renderTdxSpellUnderlines();
      }
    };

    const updateSpellUI = (immediate = false) => {
      if (tdxSpellTimer) {
        clearTimeout(tdxSpellTimer);
        tdxSpellTimer = null;
      }
      if (immediate) {
        runBackendSpellcheckNow();
      } else {
        tdxSpellTimer = setTimeout(() => {
          tdxSpellTimer = null;
          runBackendSpellcheckNow();
        }, 360);
      }
    };

    const renderTdxOutline = () => {
      if (!tdxOutlineEl) return;
      const headings = (tdxDoc.blocks || []).filter((b) => ["h1", "h2", "subtitle"].includes(b.type));
      if (!headings.length) {
        tdxOutlineEl.innerHTML = `<div class="muted-sm" style="font-size:11px">—</div>`;
        return;
      }
      tdxOutlineEl.innerHTML = headings
        .map((b) => {
          const txt = String(b.content || "").replace(/<[^>]+>/g, "").trim() || (b.type === "h1" ? "H1" : b.type === "h2" ? "H2" : "Sub");
          const pad = b.type === "h1" ? 7 : 15;
          return `<button type="button" class="tdx-outline-item" style="padding-left:${pad}px" data-tdx-jump="${b.id}">${escHtml(txt)}</button>`;
        })
        .join("");
    };

    const placeholderForType = (btype) => {
      if (btype === "h1") return t("tdxPlaceholderH1");
      if (btype === "h2") return t("tdxPlaceholderH2");
      if (btype === "subtitle") return t("tdxPlaceholderSub");
      if (btype === "quote") return t("tdxPlaceholderQuote");
      return t("tdxPlaceholderText");
    };

    const focusTdxBlock = (blockId, itemIdx = 0) => {
      const blkEl = tdxBlocksEl?.querySelector(`[data-tdx-block-id="${blockId}"]`);
      if (!blkEl) return;
      const target = blkEl.querySelector(`[data-tdx-li="${itemIdx}"]`) || blkEl.querySelector("[data-tdx-edit]") || blkEl.querySelector("[data-tdx-cell]");
      if (target) {
        target.focus();
        try {
          const range = document.createRange();
          range.selectNodeContents(target);
          range.collapse(false);
          const sel = window.getSelection();
          sel.removeAllRanges();
          sel.addRange(range);
        } catch (_) {}
      }
    };

    const sanitizeTdxInlineHtml = (rawHtml) => {
      const tmp = document.createElement("div");
      tmp.innerHTML = String(rawHtml || "");
      const walk = (node) => {
        if (node.nodeType === Node.TEXT_NODE) return escHtml(node.data || "");
        if (node.nodeType !== Node.ELEMENT_NODE) return "";
        const tag = node.tagName.toLowerCase();
        if (tag === "br") return "<br>";
        const children = Array.from(node.childNodes).map(walk).join("");
        if (tag === "b" || tag === "strong") return `<b>${children}</b>`;
        if (tag === "i" || tag === "em") return `<i>${children}</i>`;
        if (tag === "u") return `<u>${children}</u>`;
        if (tag === "a") {
          const href = String(node.getAttribute("href") || "").trim();
          if (/^(?:https?:\/\/|mailto:)/i.test(href)) {
            return `<a href="${escHtml(href)}">${children}</a>`;
          }
          return children;
        }
        if (tag === "div" || tag === "p") return children ? `${children}<br>` : "";
        return children;
      };
      return Array.from(tmp.childNodes).map(walk).join("").replace(/(?:<br>)+$/i, "");
    };

    const renderTdxBlocks = (focusId = null, focusLi = 0) => {
      if (!tdxBlocksEl) return;
      applyTdxPageTypography();
      document.getElementById("btnTdxLangEs")?.classList.toggle("active", tdxDoc.lang !== "en");
      document.getElementById("btnTdxLangEn")?.classList.toggle("active", tdxDoc.lang === "en");

      const langAttr = tdxDoc.lang === "en" ? "en" : "es";

      tdxBlocksEl.innerHTML = (tdxDoc.blocks || [])
        .map((blk, idx) => {
          const activeCls = blk.id === tdxActiveBlockId ? "active" : "";
          let innerHtml = "";
          if (blk.type === "table") {
            const rows = blk.rows || [["", ""]];
            innerHtml = `
              <table class="tdx-table" data-tdx-blk="${blk.id}">
                ${rows
                  .map(
                    (row, rIdx) =>
                      `<tr>${row
                        .map(
                          (cell, cIdx) =>
                            `<td contenteditable="true" lang="${langAttr}" spellcheck="false" data-tdx-cell="${rIdx}:${cIdx}">${sanitizeTdxInlineHtml(cell || "")}</td>`
                        )
                        .join("")}</tr>`
                  )
                  .join("")}
              </table>
              <div class="tdx-tbl-ctrls">
                <button type="button" class="tdx-mini-btn" data-tdx-tbl="addRow" data-id="${blk.id}">${escHtml(t("tdxTblAddRow"))}</button>
                <button type="button" class="tdx-mini-btn" data-tdx-tbl="delRow" data-id="${blk.id}">${escHtml(t("tdxTblDelRow"))}</button>
                <button type="button" class="tdx-mini-btn" data-tdx-tbl="addCol" data-id="${blk.id}">${escHtml(t("tdxTblAddCol"))}</button>
                <button type="button" class="tdx-mini-btn" data-tdx-tbl="delCol" data-id="${blk.id}">${escHtml(t("tdxTblDelCol"))}</button>
              </div>
            `;
          } else if (blk.type === "image") {
            const imgAlign = ["left", "center", "right"].includes(blk.align) ? blk.align : "center";
            const isWrapped = imgAlign === "left" || imgAlign === "right";
            const maxW = isWrapped ? 75 : 100;
            const wPct = Math.max(20, Math.min(maxW, Number(blk.widthPct || (isWrapped ? 42 : 65))));
            const txtAlign = blk.textAlign || "left";
            const figureHtml = `
              <div class="tdx-img-figure" data-tdx-imgfig="${blk.id}" style="width:${wPct}%">
                <img src="${blk.src}" alt="${escHtml(blk.alt || "Image")}" class="tdx-img-preview" draggable="false" />
                <span class="tdx-img-resizer" data-tdx-resize="${blk.id}" title="${escHtml(t("tdxTipImgResize"))}"></span>
                <span class="tdx-img-size-badge">${Math.round(wPct)}%</span>
              </div>
            `;
            if (!blk.src) {
              innerHtml = `<div style="text-align:center; padding:12px 0"><button type="button" class="btn-secondary" style="font-size:12px; padding:6px 12px" data-tdx-pickimg="${blk.id}">🖼 ${escHtml(t("tdxBlkImg"))}</button></div>`;
            } else if (isWrapped) {
              const ph = imgAlign === "left" ? t("tdxPlaceholderImgRight") : t("tdxPlaceholderImgLeft");
              innerHtml = `
                <div class="tdx-img-flow tdx-img-${imgAlign}" data-tdx-imgflow="${blk.id}">
                  ${figureHtml}
                  <div class="tdx-editable tdx-img-side-text" contenteditable="true" lang="${langAttr}" spellcheck="false" data-btype="image-text" data-tdx-edit="${blk.id}" data-placeholder="${escHtml(ph)}" style="text-align:${txtAlign}">${blk.content || ""}</div>
                </div>
              `;
            } else {
              innerHtml = `
                <div class="tdx-img-wrap tdx-img-center">${figureHtml}</div>
                <div class="tdx-editable tdx-img-caption-text" contenteditable="true" lang="${langAttr}" spellcheck="false" data-btype="image-text" data-tdx-edit="${blk.id}" data-placeholder="${escHtml(t("tdxPlaceholderImgBelow"))}" style="text-align:${txtAlign}">${blk.content || ""}</div>
              `;
            }
          } else if (blk.type === "ul" || blk.type === "ol") {
            if (!Array.isArray(blk.items)) {
              const split = String(blk.content || "").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, "").split("\n");
              blk.items = split.length ? split : [""];
            }
            const tag = blk.type === "ol" ? "ol" : "ul";
            innerHtml = `
              <${tag} class="tdx-list-wrap" data-tdx-list="${blk.id}" style="text-align:${blk.align || "left"}">
                ${blk.items
                  .map(
                    (it, liIdx) =>
                      `<li contenteditable="true" lang="${langAttr}" spellcheck="false" data-tdx-li="${liIdx}" data-placeholder="${escHtml(t("tdxPlaceholderList"))}">${it || ""}</li>`
                  )
                  .join("")}
              </${tag}>
            `;
          } else {
            innerHtml = `<div class="tdx-editable" contenteditable="true" lang="${langAttr}" spellcheck="false" data-btype="${blk.type}" data-tdx-edit="${blk.id}" data-placeholder="${escHtml(placeholderForType(blk.type))}" style="text-align:${blk.align || "left"}">${blk.content || ""}</div>`;
          }

          let imgPillHtml = "";
          if (blk.type === "image") {
            const imgAlign = ["left", "center", "right"].includes(blk.align) ? blk.align : "center";
            const isWrapped = imgAlign === "left" || imgAlign === "right";
            const curW = Number(blk.widthPct || (isWrapped ? 42 : 65));
            const sVal = isWrapped ? 28 : 35;
            const mVal = isWrapped ? 42 : 65;
            const lVal = isWrapped ? 58 : 100;
            const isS = curW <= (isWrapped ? 34 : 45);
            const isM = !isS && curW < (isWrapped ? 52 : 85);
            const isL = curW >= (isWrapped ? 52 : 85);
            imgPillHtml = `
              <div class="tdx-actions-divider"></div>
              <div class="tdx-actions-row">
                <button type="button" class="tdx-edge-btn ${imgAlign === "left" ? "active" : ""}" data-tdx-imgalign="left" data-id="${blk.id}" aria-pressed="${imgAlign === "left"}" title="${escHtml(t("tdxTipImgAlignLeft"))}">
                  <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
                    <rect x="1.5" y="2.5" width="5.5" height="6" rx="1" fill="currentColor" stroke="none"></rect>
                    <line x1="9.5" y1="3.5" x2="14.5" y2="3.5"></line>
                    <line x1="9.5" y1="7" x2="14.5" y2="7"></line>
                    <line x1="1.5" y1="12" x2="14.5" y2="12"></line>
                  </svg>
                </button>
                <button type="button" class="tdx-edge-btn ${imgAlign === "center" ? "active" : ""}" data-tdx-imgalign="center" data-id="${blk.id}" aria-pressed="${imgAlign === "center"}" title="${escHtml(t("tdxTipImgAlignCenter"))}">
                  <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
                    <rect x="4" y="2.5" width="8" height="6" rx="1" fill="currentColor" stroke="none"></rect>
                    <line x1="2" y1="12" x2="14" y2="12"></line>
                  </svg>
                </button>
                <button type="button" class="tdx-edge-btn ${imgAlign === "right" ? "active" : ""}" data-tdx-imgalign="right" data-id="${blk.id}" aria-pressed="${imgAlign === "right"}" title="${escHtml(t("tdxTipImgAlignRight"))}">
                  <svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
                    <rect x="9" y="2.5" width="5.5" height="6" rx="1" fill="currentColor" stroke="none"></rect>
                    <line x1="1.5" y1="3.5" x2="6.5" y2="3.5"></line>
                    <line x1="1.5" y1="7" x2="6.5" y2="7"></line>
                    <line x1="1.5" y1="12" x2="14.5" y2="12"></line>
                  </svg>
                </button>
              </div>
              <div class="tdx-actions-row">
                <button type="button" class="tdx-edge-btn ${isS ? "active" : ""}" data-tdx-imgsize="${sVal}" data-id="${blk.id}" title="${escHtml(t("tdxTipImgSmall"))} (${sVal}%)">${escHtml(t("tdxImgSizeS"))}</button>
                <button type="button" class="tdx-edge-btn ${isM ? "active" : ""}" data-tdx-imgsize="${mVal}" data-id="${blk.id}" title="${escHtml(t("tdxTipImgMedium"))} (${mVal}%)">${escHtml(t("tdxImgSizeM"))}</button>
                <button type="button" class="tdx-edge-btn ${isL ? "active" : ""}" data-tdx-imgsize="${lVal}" data-id="${blk.id}" title="${escHtml(t("tdxTipImgLarge"))} (${lVal}%)">${escHtml(t("tdxImgSizeL"))}</button>
                <button type="button" class="tdx-edge-btn" data-tdx-pickimg="${blk.id}" title="${escHtml(t("tdxTipImgChange"))}">🖼</button>
              </div>
            `;
          }

          return `
            <div class="tdx-block ${activeCls}" data-tdx-block-id="${blk.id}" data-tdx-idx="${idx}" data-blk-kind="${blk.type}">
              <div class="tdx-block-actions ${blk.type === "image" ? "tdx-block-actions-img" : ""}">
                <div class="tdx-actions-row">
                  <span role="button" tabindex="0" draggable="true" class="tdx-edge-btn tdx-drag-grip" data-tdx-grip="${idx}" title="${escHtml(t("tdxTipDragBlock"))}">⋮⋮</span>
                  <button type="button" class="tdx-edge-btn" data-tdx-move="up" data-idx="${idx}" title="${escHtml(t("tdxTipMoveUp"))}">↑</button>
                  <button type="button" class="tdx-edge-btn" data-tdx-move="down" data-idx="${idx}" title="${escHtml(t("tdxTipMoveDown"))}">↓</button>
                  <button type="button" class="tdx-edge-btn tdx-del-btn" data-tdx-del="${idx}" title="${escHtml(t("tdxTipDeleteBlock"))}">✕</button>
                </div>
                ${imgPillHtml}
              </div>
              ${innerHtml}
            </div>
          `;
        })
        .join("");

      renderTdxOutline();
      hideTdxSpellHoverCard();
      if (tdxSpellIssues && tdxSpellIssues.length) scheduleRepositionTdxSpellUnderlines();
      else renderTdxSpellUnderlines();
      updateSpellUI();
      updateTdxStats();
      updateTdxToolbarState();
      updateTdxDocBadge();
      if (focusId) focusTdxBlock(focusId, focusLi);
    };

    const loadTdxDocModel = (loadedDoc, filePath = "", markDirty = false) => {
      tdxDoc = {
        id: (loadedDoc && loadedDoc.id) || `tdx_${Date.now()}`,
        title: String((loadedDoc && loadedDoc.title) || ""),
        lang: loadedDoc && loadedDoc.lang === "en" ? "en" : "es",
        spacing: (loadedDoc && loadedDoc.spacing) || "normal",
        fontFamily: (loadedDoc && loadedDoc.fontFamily) || "Arial",
        fontSize: Number((loadedDoc && loadedDoc.fontSize) || 11),
        blocks:
          loadedDoc && Array.isArray(loadedDoc.blocks) && loadedDoc.blocks.length
            ? loadedDoc.blocks
            : [newTdxBlock("paragraph")],
      };
      tdxActiveBlockId = tdxDoc.blocks[0].id;
      tdxCurrentPath = String(filePath || "");
      tdxLastPdfPath = "";
      tdxDirty = Boolean(markDirty);
      tdxIgnoredWords.clear();
      resetTdxUndoHistory();
      saveTdxLocal(false, markDirty);
      renderTdxBlocks(tdxActiveBlockId);
    };

    const loadTextoDocxForProfile = () => {
      try {
        const parsed = readToolStateWithMigration("textodocx", getTdxKey());
        if (parsed && Array.isArray(parsed.blocks) && parsed.blocks.length) {
          tdxDoc = {
            id: parsed.id || `tdx_${Date.now()}`,
            title: String(parsed.title || ""),
            lang: parsed.lang === "en" ? "en" : "es",
            spacing: parsed.spacing || "normal",
            fontFamily: parsed.fontFamily || "Arial",
            fontSize: Number(parsed.fontSize || 11),
            blocks: parsed.blocks,
          };
          tdxActiveBlockId = tdxDoc.blocks[0].id;
          tdxCurrentPath = "";
          tdxLastPdfPath = "";
          tdxDirty = false;
          resetTdxUndoHistory();
          renderTdxBlocks();
          return;
        }
      } catch (_) {}
      tdxDoc = defaultTdxDoc();
      tdxActiveBlockId = tdxDoc.blocks[0].id;
      tdxCurrentPath = "";
      tdxLastPdfPath = "";
      tdxDirty = false;
      resetTdxUndoHistory();
      renderTdxBlocks();
    };
    window.syncTextoDocxForProfile = loadTextoDocxForProfile;
    window.syncProfileToolsState();

    const fitTdxZoomToDesk = () => {
      if (!tdxDeskEl) return;
      const availW = tdxDeskEl.clientWidth - 76;
      if (availW > 200 && availW < 816) {
        tdxZoom = Math.max(0.65, Math.min(1.0, Math.floor((availW / 816) * 20) / 20));
      } else {
        tdxZoom = 1.0;
      }
      applyTdxPageTypography();
    };

    // Recents Popover inside TextoDocx Header
    const closeTdxRecentsPopover = () => {
      tdxRecentsPopover?.classList.add("hidden");
      tdxRecentsBtn?.setAttribute("aria-expanded", "false");
    };
    const renderTdxRecentsList = () => {
      if (!tdxRecentsListEl) return;
      const list = tdxRecents || [];
      if (!list.length) {
        tdxRecentsListEl.innerHTML = `<div class="muted-sm" style="padding:10px 4px; text-align:center">${escHtml(t("tdxRecentsEmpty"))}</div>`;
        return;
      }
      tdxRecentsListEl.innerHTML = list
        .map(
          (item) => `
            <div class="tdx-recent-row">
              <button type="button" class="tdx-recent-open" data-tdx-recent-open="${escHtml(item.path)}" title="${escHtml(item.path)}">
                <span class="tdx-recent-title">📘 ${escHtml(item.name || item.title)}</span>
                <span class="tdx-recent-meta">${escHtml(t("tdxRecentWordCount").replace("{n}", String(item.word_count || 0)))} • ${escHtml(item.path)}</span>
              </button>
              <button type="button" class="btn-ghost-sm" data-tdx-recent-del="${escHtml(item.path)}" title="${escHtml(t("tipClose"))}">✕</button>
            </div>
          `
        )
        .join("");
    };
    const refreshTdxRecents = async () => {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.list_textodocx_recents) {
        try {
          tdxRecents = (await window.pywebview.api.list_textodocx_recents()) || [];
        } catch (_) {}
      }
      renderTdxRecentsList();
    };
    tdxRecentsBtn?.addEventListener("mousedown", (e) => e.stopPropagation());
    tdxRecentsBtn?.addEventListener("click", async (e) => {
      e.stopPropagation();
      closeTdxSavePopover();
      const willOpen = tdxRecentsPopover?.classList.contains("hidden");
      if (willOpen) {
        await refreshTdxRecents();
        tdxRecentsPopover?.classList.remove("hidden");
        tdxRecentsBtn.setAttribute("aria-expanded", "true");
      } else {
        closeTdxRecentsPopover();
      }
    });
    document.getElementById("btnTdxCloseRecents")?.addEventListener("click", closeTdxRecentsPopover);
    document.getElementById("btnTdxClearRecents")?.addEventListener("click", async () => {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.clear_textodocx_recents) {
        tdxRecents = (await window.pywebview.api.clear_textodocx_recents()) || [];
        renderTdxRecentsList();
      }
    });
    tdxRecentsListEl?.addEventListener("click", async (e) => {
      const delBtn = e.target.closest("[data-tdx-recent-del]");
      if (delBtn) {
        if (window.pywebview && window.pywebview.api && window.pywebview.api.remove_textodocx_recent) {
          tdxRecents = (await window.pywebview.api.remove_textodocx_recent(delBtn.dataset.tdxRecentDel)) || [];
          renderTdxRecentsList();
        }
        return;
      }
      const openBtn = e.target.closest("[data-tdx-recent-open]");
      if (openBtn) {
        const targetPath = openBtn.dataset.tdxRecentOpen;
        closeTdxRecentsPopover();
        await openTdxDocxByPath(targetPath);
      }
    });

    // Open .docx from PC
    const openTdxDocxByPath = async (filePath = "") => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_textodocx_docx) return;
      try {
        const res = await window.pywebview.api.open_textodocx_docx(filePath);
        if (!res || res.cancelled) return;
        if (res.ok && res.doc) {
          tdxRecents = res.recents || tdxRecents;
          loadTdxDocModel(res.doc, res.path || filePath, false);
          renderTdxRecentsList();
          showToast(t("tdxOpenedMsg").replace("{file}", res.filename || ""));
        } else if (res.error === "file_not_found") {
          showToast(t("tdxFileMissingMsg").replace("{path}", filePath));
        } else {
          showToast(t("tdxOpenErrMsg"));
        }
      } catch (err) {
        showToast(String(err || t("tdxOpenErrMsg")));
      }
    };
    document.getElementById("btnTdxOpenDocx")?.addEventListener("click", () => openTdxDocxByPath(""));

    // Integrated Offline PDF Viewer Modal for TextoDocx (ONLY opens on click)
    const tdxPdfModal = document.getElementById("tdxPdfViewerModal");
    const tdxPdfTitleEl = document.getElementById("tdxPdfViewerTitle");
    const tdxPdfPageInfoEl = document.getElementById("tdxPdfViewerPageInfo");
    const tdxPdfZoomLblEl = document.getElementById("tdxPdfViewerZoomLbl");
    const tdxPdfBodyEl = document.getElementById("tdxPdfViewerBody");
    const tdxPdfImgEl = document.getElementById("tdxPdfViewerImg");
    const tdxPdfLoadingEl = document.getElementById("tdxPdfViewerLoading");
    const btnTdxPdfPrev = document.getElementById("btnTdxPdfPrev");
    const btnTdxPdfNext = document.getElementById("btnTdxPdfNext");
    const btnTdxPdfImportText = document.getElementById("btnTdxPdfImportText");
    const btnTdxPdfReveal = document.getElementById("btnTdxPdfReveal");
    const tdxPdfState = { path: "", filename: "", pageIndex: 0, pageCount: 1, zoom: 1.0, reqSeq: 0, isLivePreview: false };

    const closeTdxPdfViewer = () => tdxPdfModal?.classList.add("hidden");
    const updateTdxPdfChrome = () => {
      if (tdxPdfTitleEl) tdxPdfTitleEl.textContent = tdxPdfState.filename || t("tdxPdfViewerTitle");
      if (tdxPdfPageInfoEl) {
        tdxPdfPageInfoEl.textContent = t("tdxPdfPageOf")
          .replace("{cur}", String(tdxPdfState.pageIndex + 1))
          .replace("{total}", String(tdxPdfState.pageCount));
      }
      if (tdxPdfZoomLblEl) tdxPdfZoomLblEl.textContent = `${Math.round(tdxPdfState.zoom * 100)}%`;
      if (btnTdxPdfPrev) btnTdxPdfPrev.disabled = tdxPdfState.pageIndex <= 0;
      if (btnTdxPdfNext) btnTdxPdfNext.disabled = tdxPdfState.pageIndex >= tdxPdfState.pageCount - 1;
      const hideDiskActions = Boolean(tdxPdfState.isLivePreview || !tdxPdfState.path);
      btnTdxPdfImportText?.classList.toggle("hidden", hideDiskActions);
      btnTdxPdfReveal?.classList.toggle("hidden", hideDiskActions);
    };
    const applyTdxPdfResult = (res) => {
      if (!res || !res.ok) {
        showToast(res && res.error === "file_not_found" ? t("tdxFileMissingMsg").replace("{path}", res.path || "") : t("tdxPdfOpenErrMsg"));
        return false;
      }
      tdxPdfState.isLivePreview = Boolean(res.is_preview);
      tdxPdfState.path = res.is_preview ? "" : (res.path || tdxPdfState.path);
      tdxPdfState.filename = res.filename || tdxPdfState.filename;
      tdxPdfState.pageIndex = Number(res.page_index || 0);
      tdxPdfState.pageCount = Math.max(1, Number(res.page_count || 1));
      if (!res.is_preview && tdxPdfState.path) tdxLastPdfPath = tdxPdfState.path;
      if (tdxPdfImgEl && res.image_src) {
        tdxPdfImgEl.src = res.image_src;
        tdxPdfImgEl.style.width = `${Math.round(760 * tdxPdfState.zoom)}px`;
      }
      updateTdxPdfChrome();
      tdxPdfModal?.classList.remove("hidden");
      if (tdxPdfBodyEl) tdxPdfBodyEl.scrollTop = 0;
      return true;
    };
    const renderActiveTdxPdfPage = async () => {
      const renderScale = Math.max(1.0, Math.min(2.6, 1.5 * tdxPdfState.zoom));
      if (tdxPdfState.isLivePreview) {
        if (!window.pywebview?.api?.preview_textodocx_pdf_page) return;
        const seq = ++tdxPdfState.reqSeq;
        tdxPdfLoadingEl?.classList.remove("hidden");
        try {
          const res = await window.pywebview.api.preview_textodocx_pdf_page(tdxDoc, tdxPdfState.pageIndex, renderScale);
          if (seq !== tdxPdfState.reqSeq) return;
          applyTdxPdfResult(res);
        } catch (_) {
          if (seq === tdxPdfState.reqSeq) showToast(t("tdxPdfOpenErrMsg"));
        } finally {
          if (seq === tdxPdfState.reqSeq) tdxPdfLoadingEl?.classList.add("hidden");
        }
        return;
      }
      if (!window.pywebview?.api?.render_textodocx_pdf_page_api || !tdxPdfState.path) return;
      const seq = ++tdxPdfState.reqSeq;
      tdxPdfLoadingEl?.classList.remove("hidden");
      try {
        const res = await window.pywebview.api.render_textodocx_pdf_page_api(tdxPdfState.path, tdxPdfState.pageIndex, renderScale);
        if (seq !== tdxPdfState.reqSeq) return;
        applyTdxPdfResult(res);
      } catch (_) {
        if (seq === tdxPdfState.reqSeq) showToast(t("tdxPdfOpenErrMsg"));
      } finally {
        if (seq === tdxPdfState.reqSeq) tdxPdfLoadingEl?.classList.add("hidden");
      }
    };
    const openTdxLivePdfPreview = async () => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      if (!window.pywebview?.api?.preview_textodocx_pdf_page) {
        await openTdxPdfViewerDialog();
        return;
      }
      tdxPdfState.isLivePreview = true;
      tdxPdfState.path = "";
      tdxPdfState.pageIndex = 0;
      tdxPdfState.zoom = 1.0;
      await renderActiveTdxPdfPage();
    };
    const openTdxPdfViewerByPath = async (filePath) => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      if (!filePath) return;
      tdxPdfState.isLivePreview = false;
      tdxPdfState.path = filePath;
      tdxPdfState.pageIndex = 0;
      tdxPdfState.zoom = 1.0;
      await renderActiveTdxPdfPage();
    };
    const openTdxPdfViewerDialog = async () => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      if (!window.pywebview?.api?.open_textodocx_pdf_dialog) return;
      try {
        const res = await window.pywebview.api.open_textodocx_pdf_dialog();
        if (!res || res.cancelled) return;
        tdxPdfState.isLivePreview = false;
        tdxPdfState.zoom = 1.0;
        applyTdxPdfResult(res);
      } catch (_) {
        showToast(t("tdxPdfOpenErrMsg"));
      }
    };
    document.getElementById("btnTdxViewPdf")?.addEventListener("click", () => {
      const hasDocContent = (tdxDoc.blocks || []).some((b) => Boolean(getBlockPlainText(b).trim()) || Boolean(b && b.src));
      if (hasDocContent && window.pywebview?.api?.preview_textodocx_pdf_page) {
        openTdxLivePdfPreview();
      } else if (tdxLastPdfPath) {
        openTdxPdfViewerByPath(tdxLastPdfPath);
      } else {
        openTdxPdfViewerDialog();
      }
    });
    document.getElementById("btnTdxPdfClose")?.addEventListener("click", closeTdxPdfViewer);
    tdxPdfModal?.addEventListener("click", (e) => {
      if (e.target === tdxPdfModal) closeTdxPdfViewer();
    });
    btnTdxPdfPrev?.addEventListener("click", () => {
      if (tdxPdfState.pageIndex > 0) {
        tdxPdfState.pageIndex -= 1;
        renderActiveTdxPdfPage();
      }
    });
    btnTdxPdfNext?.addEventListener("click", () => {
      if (tdxPdfState.pageIndex < tdxPdfState.pageCount - 1) {
        tdxPdfState.pageIndex += 1;
        renderActiveTdxPdfPage();
      }
    });
    document.getElementById("btnTdxPdfZoomOut")?.addEventListener("click", () => {
      tdxPdfState.zoom = Math.max(0.6, Math.round((tdxPdfState.zoom - 0.15) * 100) / 100);
      renderActiveTdxPdfPage();
    });
    document.getElementById("btnTdxPdfZoomIn")?.addEventListener("click", () => {
      tdxPdfState.zoom = Math.min(2.0, Math.round((tdxPdfState.zoom + 0.15) * 100) / 100);
      renderActiveTdxPdfPage();
    });
    document.getElementById("btnTdxPdfOpenOther")?.addEventListener("click", openTdxPdfViewerDialog);
    document.getElementById("btnTdxPdfReveal")?.addEventListener("click", async () => {
      if (window.pywebview?.api?.reveal_file_in_explorer && tdxPdfState.path) {
        await window.pywebview.api.reveal_file_in_explorer(tdxPdfState.path);
      }
    });
    document.getElementById("btnTdxPdfImportText")?.addEventListener("click", async () => {
      if (!window.pywebview?.api?.import_textodocx_pdf_api || !tdxPdfState.path) return;
      const doImport = async () => {
        try {
          const res = await window.pywebview.api.import_textodocx_pdf_api(tdxPdfState.path);
          if (res && res.ok && res.doc) {
            closeTdxPdfViewer();
            loadTdxDocModel(res.doc, "", true);
            showToast(t("tdxPdfImportedMsg").replace("{file}", res.filename || ".pdf"));
          } else {
            showToast(t("tdxPdfOpenErrMsg"));
          }
        } catch (_) {
          showToast(t("tdxPdfOpenErrMsg"));
        }
      };
      const hasContent = (tdxDoc.blocks || []).some((b) => Boolean(getBlockPlainText(b).trim()) || Boolean(b && b.src));
      if (hasContent) {
        openConfirmDeleteModal({
          title: t("tdxPdfImportConfirmTitle"),
          message: t("tdxPdfImportConfirmMsg"),
          confirmLabel: t("tdxPdfImportConfirmBtn"),
          onConfirm: doImport,
        });
      } else {
        await doImport();
      }
    });

    document.getElementById("btnMenuOpenTextoDocx")?.addEventListener("click", () => {
      closeToolsMenu();
      loadTextoDocxForProfile();
      refreshTdxRecents();
      floatingTextoDocxWin?.classList.remove("hidden", "minimized");
      bringToolToFront(floatingTextoDocxWin);
      requestAnimationFrame(() => {
        fitTdxZoomToDesk();
        focusTdxBlock(tdxActiveBlockId);
        renderTdxSpellUnderlines();
      });
    });
    document.getElementById("btnTdxMinimize")?.addEventListener("click", () => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      hideTdxSpellHoverCard();
      floatingTextoDocxWin?.classList.toggle("minimized");
    });
    document.getElementById("btnTdxFullscreen")?.addEventListener("click", () => {
      floatingTextoDocxWin?.classList.toggle("fullscreen");
      requestAnimationFrame(() => {
        fitTdxZoomToDesk();
        scheduleRepositionTdxSpellUnderlines();
      });
    });
    document.getElementById("btnTdxClose")?.addEventListener("click", () => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      hideTdxSpellHoverCard();
      floatingTextoDocxWin?.classList.add("hidden");
    });

    document.getElementById("btnTdxNewDoc")?.addEventListener("click", () => {
      closeTdxSavePopover();
      closeTdxRecentsPopover();
      const hasContent = (tdxDoc.blocks || []).some((b) => Boolean(getBlockPlainText(b).trim()) || Boolean(b && b.src));
      const resetNow = () => {
        loadTdxDocModel(defaultTdxDoc(), "", false);
      };
      if (hasContent) {
        openConfirmDeleteModal({
          title: t("tdxNewConfirmTitle"),
          message: t("tdxNewConfirmMsg"),
          confirmLabel: t("tdxNewConfirmBtn"),
          onConfirm: resetNow,
        });
      } else {
        resetNow();
      }
    });
    tdxFontSelect?.addEventListener("change", () => {
      tdxDoc.fontFamily = tdxFontSelect.value || "Arial";
      applyTdxPageTypography();
      saveTdxLocal();
    });
    tdxSizeSelect?.addEventListener("change", () => {
      tdxDoc.fontSize = parseInt(tdxSizeSelect.value || "11", 10) || 11;
      applyTdxPageTypography();
      saveTdxLocal();
    });
    tdxSpacingSelect?.addEventListener("change", () => {
      tdxDoc.spacing = tdxSpacingSelect.value || "normal";
      applyTdxPageTypography();
      saveTdxLocal();
    });
    document.getElementById("btnTdxZoomOut")?.addEventListener("click", () => {
      tdxZoom = Math.max(0.55, Math.round((tdxZoom - 0.1) * 100) / 100);
      applyTdxPageTypography();
    });
    document.getElementById("btnTdxZoomIn")?.addEventListener("click", () => {
      tdxZoom = Math.min(1.5, Math.round((tdxZoom + 0.1) * 100) / 100);
      applyTdxPageTypography();
    });
    document.querySelectorAll("[data-tdx-lang]").forEach((btn) => {
      btn.addEventListener("click", () => {
        tdxDoc.lang = btn.dataset.tdxLang === "en" ? "en" : "es";
        saveTdxLocal();
        renderTdxBlocks();
        updateSpellUI(true);
        showToast(tdxDoc.lang === "en" ? t("tdxSpellLangChangedEn") : t("tdxSpellLangChangedEs"));
      });
    });

    // Status bar badge: click to jump to the next red-underlined word and open its inline card
    tdxSpellToggleBtn?.addEventListener("click", async () => {
      if (!tdxSpellMarks.length) {
        await runBackendSpellcheckNow();
      }
      if (!tdxSpellMarks.length) {
        showToast(t("tdxSpellCleanMsg"));
        return;
      }
      tdxSpellNavIdx = (tdxSpellNavIdx + 1) % tdxSpellMarks.length;
      const targetMark = tdxSpellMarks[tdxSpellNavIdx];
      targetMark.editableEl?.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(() => {
        renderTdxSpellUnderlines();
        const refreshed = tdxSpellMarks[Math.min(tdxSpellNavIdx, tdxSpellMarks.length - 1)] || targetMark;
        if (refreshed) showTdxSpellHoverCardForMark(refreshed);
      }, 180);
    });

    const performTdxUndo = () => {
      if (tdxSnapDebounce) {
        clearTimeout(tdxSnapDebounce);
        tdxSnapDebounce = null;
        const curJson = JSON.stringify(tdxDoc);
        if (curJson !== tdxLastSnapJson) {
          tdxUndoStack.push(tdxLastSnapJson);
          tdxLastSnapJson = curJson;
        }
      }
      if (!tdxUndoStack.length) return;
      tdxRedoStack.push(JSON.stringify(tdxDoc));
      const prevJson = tdxUndoStack.pop();
      try {
        tdxDoc = JSON.parse(prevJson);
        tdxLastSnapJson = prevJson;
        if (!tdxDoc.blocks || !tdxDoc.blocks.length) tdxDoc.blocks = [newTdxBlock("paragraph")];
        tdxActiveBlockId = tdxDoc.blocks[0].id;
        tdxDirty = true;
        persistToolStateEncrypted("textodocx", tdxDoc, 80, getTdxKey());
        renderTdxBlocks(tdxActiveBlockId);
        updateTdxUndoButtons();
      } catch (_) {}
    };

    const performTdxRedo = () => {
      if (!tdxRedoStack.length) return;
      tdxUndoStack.push(JSON.stringify(tdxDoc));
      const nextJson = tdxRedoStack.pop();
      try {
        tdxDoc = JSON.parse(nextJson);
        tdxLastSnapJson = nextJson;
        if (!tdxDoc.blocks || !tdxDoc.blocks.length) tdxDoc.blocks = [newTdxBlock("paragraph")];
        tdxActiveBlockId = tdxDoc.blocks[0].id;
        tdxDirty = true;
        persistToolStateEncrypted("textodocx", tdxDoc, 80, getTdxKey());
        renderTdxBlocks(tdxActiveBlockId);
        updateTdxUndoButtons();
      } catch (_) {}
    };

    document.getElementById("btnTdxUndo")?.addEventListener("click", performTdxUndo);
    document.getElementById("btnTdxRedo")?.addEventListener("click", performTdxRedo);
    let tdxIsComposing = false;
    let tdxVoiceSessionActive = false;
    let tdxVoiceIdleTimer = null;
    const armTdxVoiceQuietWindow = (ms = 1400) => {
      tdxVoiceSessionActive = true;
      if (tdxSpellTimer) {
        clearTimeout(tdxSpellTimer);
        tdxSpellTimer = null;
      }
      if (tdxVoiceIdleTimer) clearTimeout(tdxVoiceIdleTimer);
      tdxVoiceIdleTimer = setTimeout(() => {
        tdxVoiceIdleTimer = null;
        tdxVoiceSessionActive = false;
        if (!tdxIsComposing) {
          saveTdxLocal(true);
          renderTdxOutline();
          updateTdxStats();
          updateTdxToolbarState();
          updateSpellUI(false);
        }
      }, ms);
    };
    const ensureTdxEditableFocus = () => {
      const activeEl = document.activeElement;
      const focusedEditable =
        activeEl &&
        activeEl.closest &&
        activeEl.closest("[contenteditable='true']") &&
        tdxBlocksEl?.contains(activeEl);
      if (focusedEditable) return;
      let targetBlk = (tdxDoc.blocks || []).find((b) => b.id === tdxActiveBlockId && b.type !== "image");
      if (!targetBlk) {
        targetBlk = [...(tdxDoc.blocks || [])].reverse().find((b) => b.type !== "image" && b.type !== "table");
      }
      if (!targetBlk) {
        targetBlk = newTdxBlock("paragraph");
        tdxDoc.blocks.push(targetBlk);
        renderTdxBlocks(targetBlk.id);
      }
      tdxActiveBlockId = targetBlk.id;
      focusTdxBlock(targetBlk.id, targetBlk.items ? Math.max(0, targetBlk.items.length - 1) : 0);
    };
    const btnTdxDictate = document.getElementById("btnTdxDictate");
    btnTdxDictate?.addEventListener("mousedown", (e) => {
      e.preventDefault();
    });
    btnTdxDictate?.addEventListener("click", () => {
      armTdxVoiceQuietWindow(3500);
      launchWindowsVoiceTyping(ensureTdxEditableFocus, tdxDoc.lang === "en" ? "en" : "es");
    });
    floatingTextoDocxWin?.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey) {
        const k = e.key.toLowerCase();
        if (k === "z" && !e.shiftKey) {
          if (tdxUndoStack.length > 0 || tdxSnapDebounce) {
            e.preventDefault();
            performTdxUndo();
          }
        } else if (k === "y" || (k === "z" && e.shiftKey)) {
          if (tdxRedoStack.length > 0) {
            e.preventDefault();
            performTdxRedo();
          }
        } else if (k === "s") {
          e.preventDefault();
          if (e.shiftKey || !tdxCurrentPath) openTdxSavePopover();
          else exportTdxDocx(false);
        } else if (k === "o") {
          e.preventDefault();
          openTdxDocxByPath("");
        }
      } else if (e.key === "Escape") {
        hideTdxSpellHoverCard();
        closeTdxRecentsPopover();
        const sp = document.getElementById("tdxSavePopover");
        if (sp && !sp.classList.contains("hidden")) {
          e.stopPropagation();
          closeTdxSavePopover();
        }
      }
    });

    const syncTdxEditableBackToModel = (ed, blockId) => {
      const blk = tdxDoc.blocks.find((b) => b.id === blockId);
      if (!blk || !ed) return;
      if (ed.hasAttribute("data-tdx-edit")) {
        blk.content = ed.innerHTML;
      } else if (ed.hasAttribute("data-tdx-li")) {
        const idx = Number(ed.dataset.tdxLi);
        if (Array.isArray(blk.items)) blk.items[idx] = ed.innerHTML;
      } else if (ed.hasAttribute("data-tdx-cell")) {
        const [r, c] = String(ed.dataset.tdxCell || "0:0").split(":").map(Number);
        if (blk.rows && blk.rows[r]) blk.rows[r][c] = sanitizeTdxInlineHtml(ed.innerHTML || "");
      }
    };

    const applyWordCorrectionInBlock = (blk, word, replacement) => {
      if (!blk || !word || !replacement) return;
      const escapedW = word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const rx = new RegExp(`(^|[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ])(${escapedW})(?=$|[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ])`, "g");
      const applyRep = (txt) => String(txt || "").replace(rx, `$1${replacement}`);
      if (blk.type === "table") {
        blk.rows = (blk.rows || []).map((r) => r.map((c) => applyRep(c)));
      } else if (blk.type === "ul" || blk.type === "ol") {
        blk.items = (blk.items || []).map((it) => applyRep(it));
      } else {
        blk.content = applyRep(blk.content);
      }
    };

    const applyTdxHoverCorrection = (mark, replacement) => {
      if (!mark || !replacement) return;
      const blk = tdxDoc.blocks.find((b) => b.id === mark.blockId);
      if (!blk) return;
      recordTdxUndoSnapshot(true);
      const canPatchInPlace =
        mark.textNode &&
        mark.textNode.isConnected &&
        (mark.textNode.data || "").slice(mark.startOffset, mark.endOffset) === mark.word;
      hideTdxSpellHoverCard();
      if (canPatchInPlace) {
        mark.textNode.replaceData(mark.startOffset, mark.endOffset - mark.startOffset, replacement);
        syncTdxEditableBackToModel(mark.editableEl, mark.blockId);
        saveTdxLocal(false);
        renderTdxOutline();
        updateTdxStats();
        runBackendSpellcheckNow();
      } else {
        applyWordCorrectionInBlock(blk, mark.word, replacement);
        saveTdxLocal(false);
        renderTdxBlocks();
        updateSpellUI(true);
      }
    };

    // Hover detection over red-underlined misspelled words inside the page
    tdxBlocksEl?.addEventListener("mousemove", (e) => {
      if (!tdxSpellMarks.length) return;
      const ed = e.target.closest("[data-tdx-edit], [data-tdx-li], [data-tdx-cell]");
      const candidates = ed ? tdxSpellMarksByEditable.get(ed) : null;
      if (!candidates || !candidates.length) {
        if (tdxActiveHoverMark && !tdxHoverCloseTimer) scheduleHideTdxSpellHoverCard(220);
        return;
      }
      const mx = e.clientX;
      const my = e.clientY;
      let foundMark = null;
      let foundRect = null;
      for (let i = 0; i < candidates.length; i += 1) {
        const m = candidates[i];
        const rects = getTdxMarkClientRects(m);
        for (let j = 0; j < rects.length; j += 1) {
          const r = rects[j];
          if (mx >= r.left - 2 && mx <= r.right + 2 && my >= r.top - 2 && my <= r.bottom + 5) {
            foundMark = m;
            foundRect = r;
            break;
          }
        }
        if (foundMark) break;
      }
      if (foundMark) {
        if (tdxHoverCloseTimer) {
          clearTimeout(tdxHoverCloseTimer);
          tdxHoverCloseTimer = null;
        }
        if (tdxActiveHoverMark === foundMark) return;
        if (tdxHoverOpenTimer) clearTimeout(tdxHoverOpenTimer);
        const delay = tdxActiveHoverMark ? 0 : 90;
        tdxHoverOpenTimer = setTimeout(() => {
          tdxHoverOpenTimer = null;
          showTdxSpellHoverCardForMark(foundMark, foundRect);
        }, delay);
      } else {
        if (tdxHoverOpenTimer) {
          clearTimeout(tdxHoverOpenTimer);
          tdxHoverOpenTimer = null;
        }
        if (tdxActiveHoverMark && !tdxHoverCloseTimer) scheduleHideTdxSpellHoverCard(220);
      }
    });
    tdxBlocksEl?.addEventListener("mouseleave", () => {
      if (tdxHoverOpenTimer) {
        clearTimeout(tdxHoverOpenTimer);
        tdxHoverOpenTimer = null;
      }
      if (tdxActiveHoverMark && !tdxHoverCloseTimer) scheduleHideTdxSpellHoverCard(240);
    });
    tdxSpellHoverCard?.addEventListener("mouseenter", () => {
      if (tdxHoverCloseTimer) {
        clearTimeout(tdxHoverCloseTimer);
        tdxHoverCloseTimer = null;
      }
    });
    tdxSpellHoverCard?.addEventListener("mouseleave", () => scheduleHideTdxSpellHoverCard(200));
    tdxSpellHoverCard?.addEventListener("mousedown", (e) => e.preventDefault());
    tdxSpellHoverCard?.addEventListener("click", (e) => {
      const repBtn = e.target.closest("[data-tdx-hover-rep]");
      if (repBtn && tdxActiveHoverMark) {
        applyTdxHoverCorrection(tdxActiveHoverMark, repBtn.dataset.tdxHoverRep);
        return;
      }
      const ignBtn = e.target.closest("[data-tdx-hover-ignore]");
      if (ignBtn) {
        const w = String(ignBtn.dataset.tdxHoverIgnore || "").trim().toLowerCase();
        if (w) {
          tdxIgnoredWords.add(w);
          tdxSpellIssues = (tdxSpellIssues || []).filter(
            (iss) => String(iss.word || "").replace(/\u2019/g, "'").toLowerCase() !== w
          );
          hideTdxSpellHoverCard();
          renderTdxSpellUnderlines();
          updateSpellUI(true);
        }
      }
    });
    tdxDeskEl?.addEventListener("scroll", () => {
      if (tdxActiveHoverMark) hideTdxSpellHoverCard();
    });
    if (typeof ResizeObserver !== "undefined" && tdxBlocksEl) {
      const tdxSpellRo = new ResizeObserver(() => {
        if (tdxSpellIssues && tdxSpellIssues.length) scheduleRepositionTdxSpellUnderlines();
      });
      tdxSpellRo.observe(tdxBlocksEl);
    }

    // Keep text selection alive when clicking toolbar buttons
    tdxToolbarEl?.addEventListener("mousedown", (e) => {
      if (e.target.closest("button")) e.preventDefault();
    });

    const syncActiveEditableToModel = () => {
      const blkEl = tdxBlocksEl?.querySelector(`[data-tdx-block-id="${tdxActiveBlockId}"]`);
      const blk = tdxDoc.blocks.find((b) => b.id === tdxActiveBlockId);
      if (!blkEl || !blk) return;
      const ed = blkEl.querySelector("[data-tdx-edit]");
      if (ed) {
        blk.content = ed.innerHTML;
      } else if (blk.type === "ul" || blk.type === "ol") {
        const lis = Array.from(blkEl.querySelectorAll("[data-tdx-li]"));
        if (lis.length) blk.items = lis.map((li) => li.innerHTML);
      } else if (blk.type === "table" && Array.isArray(blk.rows)) {
        const cells = Array.from(blkEl.querySelectorAll("[data-tdx-cell]"));
        cells.forEach((cellEl) => {
          const [r, c] = String(cellEl.dataset.tdxCell || "0:0").split(":").map(Number);
          if (blk.rows[r]) blk.rows[r][c] = sanitizeTdxInlineHtml(cellEl.innerHTML || "");
        });
      }
      saveTdxLocal();
      renderTdxOutline();
      updateSpellUI();
      updateTdxStats();
    };

    const setTdxImageAlign = (blk, targetAlign) => {
      if (!blk || blk.type !== "image") return;
      const nextAlign = ["left", "center", "right"].includes(targetAlign) ? targetAlign : "center";
      blk.align = nextAlign;
      if (nextAlign === "left" || nextAlign === "right") {
        if (Number(blk.widthPct || 65) > 58) blk.widthPct = 42;
        if (blk.content === undefined) blk.content = "";
        if (!blk.textAlign) blk.textAlign = "left";
        saveTdxLocal();
        renderTdxBlocks(blk.id);
      } else {
        saveTdxLocal();
        renderTdxBlocks();
      }
    };

    const applyTdxBlockStyle = (nextType) => {
      const blk = tdxDoc.blocks.find((b) => b.id === tdxActiveBlockId);
      if (!blk || blk.type === "table" || blk.type === "image") return;
      const wasList = blk.type === "ul" || blk.type === "ol";
      const willBeList = nextType === "ul" || nextType === "ol";
      if (blk.type === nextType && willBeList) {
        blk.type = "paragraph";
        blk.content = (blk.items || []).join("<br>");
        delete blk.items;
      } else if (!wasList && willBeList) {
        const safeHtml = sanitizeTdxInlineHtml(blk.content || "");
        const lines = safeHtml.split(/<br\s*\/?>/i).map((s) => s.trim()).filter(Boolean);
        blk.type = nextType;
        blk.items = lines.length ? lines : [""];
        delete blk.content;
      } else if (wasList && !willBeList) {
        blk.type = nextType;
        blk.content = (blk.items || []).join("<br>");
        delete blk.items;
      } else {
        blk.type = nextType;
      }
      saveTdxLocal();
      renderTdxBlocks(tdxActiveBlockId);
    };

    tdxRailEl?.addEventListener("mousedown", (e) => {
      if (e.target.closest("[data-tdx-style]")) e.preventDefault();
    });
    tdxRailEl?.addEventListener("click", (e) => {
      const styleBtn = e.target.closest("[data-tdx-style]");
      if (styleBtn) applyTdxBlockStyle(styleBtn.dataset.tdxStyle);
    });

    tdxToolbarEl?.addEventListener("click", (e) => {
      const cmdBtn = e.target.closest("[data-tdx-cmd]");
      if (cmdBtn) {
        const blkEl = tdxBlocksEl?.querySelector(`[data-tdx-block-id="${tdxActiveBlockId}"]`);
        if (blkEl && !blkEl.contains(document.activeElement)) {
          focusTdxBlock(tdxActiveBlockId);
        }
        document.execCommand(cmdBtn.dataset.tdxCmd, false, null);
        syncActiveEditableToModel();
        return;
      }

      const alignBtn = e.target.closest("[data-tdx-align-active]");
      if (alignBtn) {
        const blk = tdxDoc.blocks.find((b) => b.id === tdxActiveBlockId);
        if (blk) {
          const val = alignBtn.dataset.tdxAlignActive;
          if (blk.type === "image") {
            const editingImgText =
              document.activeElement &&
              document.activeElement.closest &&
              document.activeElement.closest(`[data-tdx-edit="${blk.id}"]`);
            if (editingImgText) {
              blk.textAlign = val;
              saveTdxLocal();
              renderTdxBlocks(blk.id);
            } else if (["left", "center", "right"].includes(val)) {
              setTdxImageAlign(blk, val);
            }
          } else {
            blk.align = val;
            saveTdxLocal();
            renderTdxBlocks(tdxActiveBlockId);
          }
        }
        return;
      }

      const styleBtn = e.target.closest("[data-tdx-style]");
      if (styleBtn) {
        applyTdxBlockStyle(styleBtn.dataset.tdxStyle);
      }
    });

    // Inline Non-Blocking Link Bar (100% WebView2 safe)
    document.getElementById("btnTdxLinkToggle")?.addEventListener("click", () => {
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        tdxSavedRange = sel.getRangeAt(0).cloneRange();
      } else {
        tdxSavedRange = null;
      }
      if (tdxLinkInput) tdxLinkInput.value = "https://";
      tdxLinkBar?.classList.remove("hidden");
      tdxLinkInput?.focus();
      tdxLinkInput?.select();
    });
    const closeTdxLinkBar = () => {
      tdxLinkBar?.classList.add("hidden");
      tdxSavedRange = null;
    };
    const applyTdxLink = () => {
      const url = (tdxLinkInput && tdxLinkInput.value.trim()) || "";
      if (!url || url === "https://") {
        closeTdxLinkBar();
        return;
      }
      const cleanUrl = /^(?:https?:\/\/|mailto:)/i.test(url)
        ? url
        : /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(url)
          ? `mailto:${url}`
          : `https://${url}`;
      const sel = window.getSelection();
      if (tdxSavedRange && sel) {
        sel.removeAllRanges();
        sel.addRange(tdxSavedRange);
        if (tdxSavedRange.collapsed) {
          const a = document.createElement("a");
          a.href = cleanUrl;
          a.textContent = cleanUrl;
          tdxSavedRange.insertNode(a);
        } else {
          document.execCommand("createLink", false, cleanUrl);
        }
      } else {
        focusTdxBlock(tdxActiveBlockId);
        document.execCommand("insertHTML", false, `<a href="${escHtml(cleanUrl)}">${escHtml(cleanUrl)}</a>`);
      }
      syncActiveEditableToModel();
      closeTdxLinkBar();
    };
    document.getElementById("btnTdxLinkApply")?.addEventListener("click", applyTdxLink);
    document.getElementById("btnTdxLinkCancel")?.addEventListener("click", closeTdxLinkBar);
    tdxLinkInput?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        applyTdxLink();
      } else if (e.key === "Escape") {
        closeTdxLinkBar();
      }
    });

    // Native Windows Image Picker (via Python pywebview) with HTML fallback
    let pendingImgBlockId = null;
    const pickImageForBlock = async (blockId) => {
      pendingImgBlockId = blockId;
      try {
        if (window.pywebview && window.pywebview.api && window.pywebview.api.pick_textodocx_image) {
          const res = await window.pywebview.api.pick_textodocx_image("");
          if (res && !res.cancelled && res.src) {
            const blk = tdxDoc.blocks.find((b) => b.id === blockId);
            if (blk) {
              blk.src = res.src;
              blk.alt = res.alt || "Image";
              saveTdxLocal();
              renderTdxBlocks();
            }
          }
          pendingImgBlockId = null;
          return;
        }
      } catch (err) {
        showToast(String(err));
        pendingImgBlockId = null;
        return;
      }
      tdxImagePicker?.click();
    };

    document.querySelectorAll("[data-tdx-add]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const blk = newTdxBlock(btn.dataset.tdxAdd);
        const curIdx = tdxDoc.blocks.findIndex((b) => b.id === tdxActiveBlockId);
        if (curIdx >= 0) tdxDoc.blocks.splice(curIdx + 1, 0, blk);
        else tdxDoc.blocks.push(blk);
        tdxActiveBlockId = blk.id;
        saveTdxLocal();
        renderTdxBlocks(blk.type === "image" ? null : blk.id);
        if (blk.type === "image") {
          await pickImageForBlock(blk.id);
        }
      });
    });

    tdxImagePicker?.addEventListener("change", () => {
      const file = tdxImagePicker.files && tdxImagePicker.files[0];
      if (!file || !pendingImgBlockId) return;
      const reader = new FileReader();
      reader.onload = () => {
        const blk = tdxDoc.blocks.find((b) => b.id === pendingImgBlockId);
        if (blk) {
          blk.src = String(reader.result || "");
          blk.alt = file.name;
          saveTdxLocal();
          renderTdxBlocks();
        }
        tdxImagePicker.value = "";
        pendingImgBlockId = null;
      };
      reader.readAsDataURL(file);
    });

    tdxOutlineEl?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-tdx-jump]");
      if (!btn) return;
      const target = tdxBlocksEl?.querySelector(`[data-tdx-block-id="${btn.dataset.tdxJump}"]`);
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
      tdxActiveBlockId = btn.dataset.tdxJump;
      focusTdxBlock(tdxActiveBlockId);
      updateTdxToolbarState();
    });

    // Clicking empty white paper focuses last text block cleanly
    tdxCanvasEl?.addEventListener("click", (e) => {
      if (e.target === tdxCanvasEl || e.target === tdxBlocksEl) {
        const last = tdxDoc.blocks[tdxDoc.blocks.length - 1];
        if (!last || last.type === "table" || last.type === "image") {
          const p = newTdxBlock("paragraph");
          tdxDoc.blocks.push(p);
          tdxActiveBlockId = p.id;
          saveTdxLocal();
          renderTdxBlocks(p.id);
        } else {
          tdxActiveBlockId = last.id;
          focusTdxBlock(last.id, last.items ? Math.max(0, last.items.length - 1) : 0);
          updateTdxToolbarState();
        }
      }
    });

    tdxBlocksEl?.addEventListener("focusin", (e) => {
      const blkEl = e.target.closest("[data-tdx-block-id]");
      if (!blkEl) return;
      tdxActiveBlockId = blkEl.dataset.tdxBlockId;
      tdxBlocksEl.querySelectorAll(".tdx-block.active").forEach((el) => el.classList.remove("active"));
      blkEl.classList.add("active");
      updateTdxToolbarState();
    });

    tdxBlocksEl?.addEventListener("keydown", (e) => {
      const li = e.target.closest("[data-tdx-li]");
      if (li) {
        const listEl = li.closest("[data-tdx-list]");
        const blk = listEl && tdxDoc.blocks.find((b) => b.id === listEl.dataset.tdxList);
        if (!blk || !Array.isArray(blk.items)) return;
        const liIdx = Number(li.dataset.tdxLi);
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          blk.items[liIdx] = li.innerHTML;
          blk.items.splice(liIdx + 1, 0, "");
          saveTdxLocal();
          renderTdxBlocks(blk.id, liIdx + 1);
        } else if (e.key === "Backspace" && !(li.textContent || "").trim()) {
          e.preventDefault();
          if (blk.items.length > 1) {
            blk.items.splice(liIdx, 1);
            saveTdxLocal();
            renderTdxBlocks(blk.id, Math.max(0, liIdx - 1));
          } else {
            blk.type = "paragraph";
            blk.content = "";
            delete blk.items;
            saveTdxLocal();
            renderTdxBlocks(blk.id);
          }
        }
        return;
      }
      const ed = e.target.closest("[data-tdx-edit]");
      if (ed && e.key === "Enter" && !e.shiftKey && ["h1", "h2", "subtitle"].includes(ed.dataset.btype)) {
        e.preventDefault();
        const curIdx = tdxDoc.blocks.findIndex((b) => b.id === ed.dataset.tdxEdit);
        const p = newTdxBlock("paragraph");
        tdxDoc.blocks.splice(curIdx + 1, 0, p);
        tdxActiveBlockId = p.id;
        saveTdxLocal();
        renderTdxBlocks(p.id);
      }
    });

    window.recordTdxUndoNow = () => recordTdxUndoSnapshot(true);

    tdxBlocksEl?.addEventListener("paste", (e) => {
      const targetEditable = e.target.closest("[contenteditable='true']");
      if (!targetEditable) return;
      const raw = (e.clipboardData && (e.clipboardData.getData("text/plain") || e.clipboardData.getData("text"))) || "";
      if (!raw) return;
      e.preventDefault();
      recordTdxUndoSnapshot(true);
      const clean = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
      if (!document.execCommand("insertText", false, clean)) {
        const sel = window.getSelection();
        if (sel && sel.rangeCount > 0) {
          const range = sel.getRangeAt(0);
          range.deleteContents();
          const node = document.createTextNode(clean);
          range.insertNode(node);
          range.setStartAfter(node);
          range.collapse(true);
          sel.removeAllRanges();
          sel.addRange(range);
        }
      }
      targetEditable.dispatchEvent(new Event("input", { bubbles: true }));
      recordTdxUndoSnapshot(true);
    });

    const syncTdxInputElementToModel = (targetEl, deferHeavyUi = false) => {
      const ed = targetEl?.closest?.("[data-tdx-edit]");
      if (ed) {
        const blk = tdxDoc.blocks.find((b) => b.id === ed.dataset.tdxEdit);
        if (blk) {
          blk.content = ed.innerHTML;
          if (!deferHeavyUi) {
            saveTdxLocal(true);
            renderTdxOutline();
            updateSpellUI();
            updateTdxStats();
            updateTdxToolbarState();
          }
        }
        return true;
      }
      const li = targetEl?.closest?.("[data-tdx-li]");
      if (li) {
        const listEl = li.closest("[data-tdx-list]");
        const blk = listEl && tdxDoc.blocks.find((b) => b.id === listEl.dataset.tdxList);
        if (blk && Array.isArray(blk.items)) {
          blk.items[Number(li.dataset.tdxLi)] = li.innerHTML;
          if (!deferHeavyUi) {
            saveTdxLocal(true);
            updateSpellUI();
            updateTdxStats();
          }
        }
        return true;
      }
      const cell = targetEl?.closest?.("[data-tdx-cell]");
      if (cell) {
        const tbl = cell.closest("[data-tdx-blk]");
        const blk = tbl && tdxDoc.blocks.find((b) => b.id === tbl.dataset.tdxBlk);
        if (blk && blk.rows) {
          const [r, c] = cell.dataset.tdxCell.split(":").map(Number);
          if (blk.rows[r]) blk.rows[r][c] = sanitizeTdxInlineHtml(cell.innerHTML || "");
          if (!deferHeavyUi) {
            saveTdxLocal(true);
            updateSpellUI();
            updateTdxStats();
          }
        }
        return true;
      }
      return false;
    };

    tdxBlocksEl?.addEventListener("compositionstart", () => {
      tdxIsComposing = true;
      if (tdxSpellTimer) {
        clearTimeout(tdxSpellTimer);
        tdxSpellTimer = null;
      }
    });

    tdxBlocksEl?.addEventListener("compositionend", (e) => {
      tdxIsComposing = false;
      syncTdxInputElementToModel(e.target, tdxVoiceSessionActive);
      if (tdxVoiceSessionActive) {
        armTdxVoiceQuietWindow(1400);
      }
    });

    tdxBlocksEl?.addEventListener("input", (e) => {
      hideTdxSpellHoverCard();
      const composingNow = Boolean(tdxIsComposing || e.isComposing);
      if (composingNow) {
        syncTdxInputElementToModel(e.target, true);
        return;
      }
      if (tdxVoiceSessionActive) {
        syncTdxInputElementToModel(e.target, true);
        armTdxVoiceQuietWindow(1400);
        return;
      }
      if (tdxSpellIssues && tdxSpellIssues.length) scheduleRepositionTdxSpellUnderlines();
      syncTdxInputElementToModel(e.target, false);
    });

    // Drag-and-Drop reordering via grip (⋮⋮)
    let tdxDragFromIdx = null;
    tdxBlocksEl?.addEventListener("dragstart", (e) => {
      const grip = e.target.closest("[data-tdx-grip]");
      if (!grip) return;
      const blkEl = grip.closest(".tdx-block");
      if (!blkEl) return;
      tdxDragFromIdx = Number(blkEl.dataset.tdxIdx);
      blkEl.classList.add("is-dragging");
      try {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", String(tdxDragFromIdx));
        if (e.dataTransfer.setDragImage) e.dataTransfer.setDragImage(blkEl, 24, 16);
      } catch (_) {}
    });
    tdxBlocksEl?.addEventListener("dragover", (e) => {
      if (tdxDragFromIdx === null) return;
      const targetBlk = e.target.closest(".tdx-block");
      if (!targetBlk) return;
      e.preventDefault();
      tdxBlocksEl.querySelectorAll(".drop-before, .drop-after").forEach((el) => el.classList.remove("drop-before", "drop-after"));
      const rect = targetBlk.getBoundingClientRect();
      const after = e.clientY > rect.top + rect.height / 2;
      targetBlk.classList.add(after ? "drop-after" : "drop-before");
    });
    tdxBlocksEl?.addEventListener("drop", (e) => {
      if (tdxDragFromIdx === null) return;
      const targetBlk = e.target.closest(".tdx-block");
      if (!targetBlk) return;
      e.preventDefault();
      const targetIdx = Number(targetBlk.dataset.tdxIdx);
      const after = targetBlk.classList.contains("drop-after");
      tdxBlocksEl.querySelectorAll(".drop-before, .drop-after, .is-dragging").forEach((el) => {
        el.classList.remove("drop-before", "drop-after", "is-dragging");
      });
      if (Number.isInteger(tdxDragFromIdx) && Number.isInteger(targetIdx) && tdxDragFromIdx !== targetIdx) {
        const [moved] = tdxDoc.blocks.splice(tdxDragFromIdx, 1);
        let dest = targetIdx;
        if (tdxDragFromIdx < targetIdx) dest -= 1;
        if (after) dest += 1;
        dest = Math.max(0, Math.min(tdxDoc.blocks.length, dest));
        tdxDoc.blocks.splice(dest, 0, moved);
        tdxActiveBlockId = moved.id;
        saveTdxLocal();
        renderTdxBlocks();
      }
      tdxDragFromIdx = null;
    });
    tdxBlocksEl?.addEventListener("dragend", () => {
      tdxDragFromIdx = null;
      tdxBlocksEl.querySelectorAll(".drop-before, .drop-after, .is-dragging").forEach((el) => {
        el.classList.remove("drop-before", "drop-after", "is-dragging");
      });
    });

    // External File Drag & Drop into TextoDocx (.docx -> open to edit; image -> insert block)
    const tdxDropOverlay = document.getElementById("tdxDropOverlay");
    let tdxFileDragDepth = 0;
    const isExternalFileDrag = (e) => {
      const dt = e && e.dataTransfer;
      return Boolean(dt && dt.types && Array.from(dt.types).includes("Files"));
    };
    const readFileAsDataUrl = (file) =>
      new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("File read failed"));
        reader.readAsDataURL(file);
      });
    const resetTdxDropOverlay = () => {
      tdxFileDragDepth = 0;
      tdxDropOverlay?.classList.add("hidden");
    };
    floatingTextoDocxWin?.addEventListener("dragenter", (e) => {
      if (tdxDragFromIdx !== null || !isExternalFileDrag(e)) return;
      e.preventDefault();
      tdxFileDragDepth += 1;
      tdxDropOverlay?.classList.remove("hidden");
    });
    floatingTextoDocxWin?.addEventListener("dragover", (e) => {
      if (tdxDragFromIdx !== null || !isExternalFileDrag(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
    });
    floatingTextoDocxWin?.addEventListener("dragleave", (e) => {
      if (tdxDragFromIdx !== null || !isExternalFileDrag(e)) return;
      tdxFileDragDepth = Math.max(0, tdxFileDragDepth - 1);
      if (tdxFileDragDepth === 0) tdxDropOverlay?.classList.add("hidden");
    });
    floatingTextoDocxWin?.addEventListener("drop", async (e) => {
      if (tdxDragFromIdx !== null || !isExternalFileDrag(e)) return;
      e.preventDefault();
      e.stopPropagation();
      resetTdxDropOverlay();
      const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
      if (!files.length) return;
      let handled = false;
      for (const file of files) {
        const name = String(file.name || "");
        const lower = name.toLowerCase();
        if (lower.endsWith(".docx")) {
          try {
            const dataUrl = await readFileAsDataUrl(file);
            const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
            const res = await window.pywebview?.api?.open_textodocx_dropped_docx?.(name, b64);
            if (res && res.ok && res.doc) {
              closeTdxSavePopover();
              closeTdxRecentsPopover();
              loadTdxDocModel(res.doc, "", true);
              showToast(t("tdxOpenedMsg").replace("{file}", res.filename || name));
              handled = true;
              break;
            } else {
              showToast(t("tdxOpenErrMsg"));
              handled = true;
            }
          } catch (err) {
            showToast(String(err || t("tdxOpenErrMsg")));
            handled = true;
          }
        } else if (/\.(png|jpe?g|webp)$/i.test(lower)) {
          try {
            const dataUrl = await readFileAsDataUrl(file);
            const blk = newTdxBlock("image");
            blk.src = dataUrl;
            blk.alt = name || "Image";
            const curIdx = tdxDoc.blocks.findIndex((b) => b.id === tdxActiveBlockId);
            if (curIdx >= 0) tdxDoc.blocks.splice(curIdx + 1, 0, blk);
            else tdxDoc.blocks.push(blk);
            tdxActiveBlockId = blk.id;
            saveTdxLocal();
            renderTdxBlocks();
            showToast(t("tdxDropImgAddedMsg").replace("{file}", name));
            handled = true;
          } catch (err) {
            showToast(String(err));
            handled = true;
          }
        }
      }
      if (!handled) {
        showToast(t("tdxDropUnsupportedMsg"));
      }
    });

    tdxBlocksEl?.addEventListener("click", async (e) => {
      const blkEl = e.target.closest("[data-tdx-block-id]");
      if (blkEl) {
        tdxActiveBlockId = blkEl.dataset.tdxBlockId;
        tdxBlocksEl.querySelectorAll(".tdx-block.active").forEach((el) => el.classList.remove("active"));
        blkEl.classList.add("active");
        updateTdxToolbarState();
      }

      const imgAlignBtn = e.target.closest("[data-tdx-imgalign]");
      if (imgAlignBtn) {
        const blk = tdxDoc.blocks.find((b) => b.id === imgAlignBtn.dataset.id);
        if (blk) setTdxImageAlign(blk, imgAlignBtn.dataset.tdxImgalign);
        return;
      }

      const imgSizeBtn = e.target.closest("[data-tdx-imgsize]");
      if (imgSizeBtn) {
        const blk = tdxDoc.blocks.find((b) => b.id === imgSizeBtn.dataset.id);
        if (blk) {
          blk.widthPct = Number(imgSizeBtn.dataset.tdxImgsize) || 65;
          saveTdxLocal();
          renderTdxBlocks();
        }
        return;
      }

      const imgFlow = e.target.closest("[data-tdx-imgflow]");
      if (imgFlow && !e.target.closest("[data-tdx-imgfig]") && !e.target.closest("[data-tdx-edit]") && !e.target.closest(".tdx-block-actions")) {
        focusTdxBlock(imgFlow.dataset.tdxImgflow);
        return;
      }

      const imgFig = e.target.closest("[data-tdx-imgfig]");
      if (imgFig && !e.target.closest("[data-tdx-resize]")) {
        if (document.activeElement && document.activeElement.closest && document.activeElement.closest("[data-tdx-edit]")) {
          document.activeElement.blur();
        }
        updateTdxToolbarState();
        return;
      }

      const moveBtn = e.target.closest("[data-tdx-move]");
      if (moveBtn) {
        const idx = Number(moveBtn.dataset.idx);
        const dir = moveBtn.dataset.tdxMove === "up" ? -1 : 1;
        const nIdx = idx + dir;
        if (nIdx >= 0 && nIdx < tdxDoc.blocks.length) {
          const [moved] = tdxDoc.blocks.splice(idx, 1);
          tdxDoc.blocks.splice(nIdx, 0, moved);
          tdxActiveBlockId = moved.id;
          saveTdxLocal();
          renderTdxBlocks();
        }
        return;
      }

      const delBtn = e.target.closest("[data-tdx-del]");
      if (delBtn) {
        if (tdxDoc.blocks.length > 1) {
          tdxDoc.blocks.splice(Number(delBtn.dataset.tdxDel), 1);
          tdxActiveBlockId = tdxDoc.blocks[0].id;
          saveTdxLocal();
          renderTdxBlocks();
        } else {
          tdxDoc.blocks[0] = newTdxBlock("paragraph");
          tdxActiveBlockId = tdxDoc.blocks[0].id;
          saveTdxLocal();
          renderTdxBlocks(tdxActiveBlockId);
        }
        return;
      }

      const tblBtn = e.target.closest("[data-tdx-tbl]");
      if (tblBtn) {
        const blk = tdxDoc.blocks.find((b) => b.id === tblBtn.dataset.id);
        if (blk && blk.rows) {
          const action = tblBtn.dataset.tdxTbl;
          if (action === "addRow") {
            blk.rows.push(new Array((blk.rows[0] || [""]).length).fill(""));
          } else if (action === "delRow") {
            if (blk.rows.length > 1) blk.rows.pop();
          } else if (action === "addCol") {
            blk.rows.forEach((r) => r.push(""));
          } else if (action === "delCol") {
            if ((blk.rows[0] || []).length > 1) blk.rows.forEach((r) => r.pop());
          }
          saveTdxLocal();
          renderTdxBlocks();
        }
        return;
      }

      const pickImgBtn = e.target.closest("[data-tdx-pickimg]");
      if (pickImgBtn) {
        await pickImageForBlock(pickImgBtn.dataset.tdxPickimg);
      }
    });

    // Smooth Pointer Drag-to-Resize on Image Corner Handle
    let tdxImgResizeState = null;
    tdxBlocksEl?.addEventListener("pointerdown", (e) => {
      const handle = e.target.closest("[data-tdx-resize]");
      if (!handle) return;
      e.preventDefault();
      e.stopPropagation();
      const blk = tdxDoc.blocks.find((b) => b.id === handle.dataset.tdxResize);
      const fig = handle.closest(".tdx-img-figure");
      const blkEl = handle.closest(".tdx-block");
      if (!blk || !fig || !blkEl) return;

      tdxActiveBlockId = blk.id;
      tdxBlocksEl.querySelectorAll(".tdx-block.active").forEach((el) => el.classList.remove("active"));
      blkEl.classList.add("active");

      const imgAlign = ["left", "center", "right"].includes(blk.align) ? blk.align : "center";
      const isWrapped = imgAlign === "left" || imgAlign === "right";
      const maxW = isWrapped ? 75 : 100;
      const startPct = Math.max(20, Math.min(maxW, Number(blk.widthPct || (isWrapped ? 42 : 65))));
      const containerW = Math.max(240, blkEl.clientWidth - 12);
      const dir = imgAlign === "right" ? -1 : imgAlign === "center" ? 2 : 1;

      tdxImgResizeState = {
        blk,
        fig,
        badge: fig.querySelector(".tdx-img-size-badge"),
        startX: e.clientX,
        startPct,
        containerW,
        dir,
        maxW,
        changed: false,
      };
      fig.classList.add("is-resizing");
      try { handle.setPointerCapture(e.pointerId); } catch (_) {}
    });
    tdxBlocksEl?.addEventListener("pointermove", (e) => {
      if (!tdxImgResizeState) return;
      const zoom = tdxZoom || 1;
      const dx = ((e.clientX - tdxImgResizeState.startX) / zoom) * tdxImgResizeState.dir;
      const deltaPct = (dx / tdxImgResizeState.containerW) * 100;
      const nextPct = Math.max(20, Math.min(tdxImgResizeState.maxW, Math.round(tdxImgResizeState.startPct + deltaPct)));
      if (nextPct !== tdxImgResizeState.blk.widthPct) {
        tdxImgResizeState.blk.widthPct = nextPct;
        tdxImgResizeState.changed = true;
      }
      tdxImgResizeState.fig.style.width = `${nextPct}%`;
      if (tdxImgResizeState.badge) tdxImgResizeState.badge.textContent = `${nextPct}%`;
    });
    const finishTdxImgResize = () => {
      if (!tdxImgResizeState) return;
      const st = tdxImgResizeState;
      tdxImgResizeState = null;
      st.fig.classList.remove("is-resizing");
      if (st.changed) {
        saveTdxLocal();
        renderTdxBlocks();
      }
    };
    tdxBlocksEl?.addEventListener("pointerup", finishTdxImgResize);
    tdxBlocksEl?.addEventListener("pointercancel", finishTdxImgResize);

    window.refreshAllToolsI18n = (syncDocLang = false) => {
      renderCalcHistory();
      renderAdder();
      updateDatesTool();
      runFormatCheck();
      if (!document.getElementById("plannerModal")?.classList.contains("hidden")) {
        renderW4AndES();
      }
      if (syncDocLang) {
        tdxDoc.lang = state.lang === "en" ? "en" : "es";
        saveTdxLocal(true, false);
      }
      renderTdxBlocks();
      renderTdxRecentsList();
      if (syncDocLang) updateSpellUI(true);
    };

    const exportTdxDocx = async (saveAs = true) => {
      if (!state.activeReturnId) return null;
      try {
        const res = await window.pywebview.api.export_textodocx_docx(
          state.activeReturnId,
          tdxDoc,
          true,
          tdxCurrentPath || "",
          Boolean(saveAs)
        );
        if (res && !res.cancelled) {
          if (res.path) tdxCurrentPath = res.path;
          if (res.title) tdxDoc.title = res.title;
          if (Array.isArray(res.recents)) tdxRecents = res.recents;
          tdxDirty = false;
          updateTdxDocBadge();
          renderTdxRecentsList();
          showToast(t("tdxExportedDocxMsg").replace("{file}", res.filename || ".docx"));
        }
        return res;
      } catch (err) {
        showToast(String(err));
        return null;
      }
    };
    const exportTdxPdf = async () => {
      if (!state.activeReturnId) return null;
      try {
        const res = await window.pywebview.api.export_textodocx_pdf(state.activeReturnId, tdxDoc, true);
        if (res && !res.cancelled) {
          if (res.path) tdxLastPdfPath = res.path;
          showToast(t("tdxExportedPdfMsg").replace("{file}", res.filename || ".pdf"), {
            label: `👁 ${t("tdxViewPdfBtn")}`,
            onClick: () => openTdxPdfViewerByPath(res.path),
            durationMs: 8000,
          });
        }
        return res;
      } catch (err) {
        showToast(String(err));
        return null;
      }
    };
    const saveTdxToVault = async () => {
      if (!state.activeReturnId) return null;
      try {
        const res = await window.pywebview.api.save_textodocx_to_vault(state.activeReturnId, tdxDoc);
        if (res && res.saved) {
          state.documents = res.documents || [];
          syncFloatingPdfDocSelect();
          renderVault();
          renderReadinessChecklist();
          showToast(t("tdxSavedVaultMsg").replace("{profile}", res.profile_name || ""));
        }
        return res;
      } catch (err) {
        showToast(String(err));
        return null;
      }
    };
    const tdxSavePopoverEl = document.getElementById("tdxSavePopover");
    const tdxSaveStep0El = document.getElementById("tdxSaveStep0");
    const tdxSaveStep1El = document.getElementById("tdxSaveStep1");
    const tdxSaveStep2El = document.getElementById("tdxSaveStep2");
    const tdxSaveTitleInput = document.getElementById("tdxSaveTitleInput");
    const showTdxSaveStep = (stepNum) => {
      tdxSaveStep0El?.classList.toggle("hidden", stepNum !== 0);
      tdxSaveStep1El?.classList.toggle("hidden", stepNum !== 1);
      tdxSaveStep2El?.classList.toggle("hidden", stepNum !== 2);
    };
    const closeTdxSavePopover = () => {
      tdxSavePopoverEl?.classList.add("hidden");
      showTdxSaveStep(0);
    };
    const openTdxSavePopover = () => {
      closeTdxRecentsPopover();
      if (!tdxSavePopoverEl) return;
      const directBtn = document.getElementById("btnTdxSaveDirect");
      const directSub = document.getElementById("tdxSaveDirectSub");
      const hasFile = Boolean(tdxCurrentPath);
      if (directBtn) directBtn.classList.toggle("hidden", !hasFile);
      if (directSub && hasFile) directSub.textContent = tdxCurrentPath.split(/[\\/]/).pop() || "";

      showTdxSaveStep(hasFile ? 1 : 0);
      if (tdxSaveTitleInput) {
        tdxSaveTitleInput.value = tdxDoc.title || "";
      }
      tdxSavePopoverEl.classList.remove("hidden");
      if (!hasFile) {
        requestAnimationFrame(() => {
          tdxSaveTitleInput?.focus();
          tdxSaveTitleInput?.select();
        });
      }
    };
    const commitTdxSaveTitleAndContinue = () => {
      const typed = (tdxSaveTitleInput && tdxSaveTitleInput.value.trim()) || "";
      const fallback = state.lang === "es" ? "Documento_TextoDocx" : "TextoDocx_Document";
      tdxDoc.title = typed || fallback;
      saveTdxLocal(true, false);
      updateTdxDocBadge();
      showTdxSaveStep(1);
    };
    document.getElementById("btnTdxSaveMenu")?.addEventListener("click", (e) => {
      e.stopPropagation();
      if (tdxSavePopoverEl && !tdxSavePopoverEl.classList.contains("hidden")) {
        closeTdxSavePopover();
      } else {
        openTdxSavePopover();
      }
    });
    document.getElementById("btnTdxSaveTitleContinue")?.addEventListener("click", commitTdxSaveTitleAndContinue);
    tdxSaveTitleInput?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        commitTdxSaveTitleAndContinue();
      }
    });
    document.getElementById("btnTdxSaveBackToTitle")?.addEventListener("click", () => {
      showTdxSaveStep(0);
      requestAnimationFrame(() => tdxSaveTitleInput?.focus());
    });
    document.getElementById("btnTdxSaveChoosePc")?.addEventListener("click", () => showTdxSaveStep(2));
    document.getElementById("btnTdxSaveBack")?.addEventListener("click", () => showTdxSaveStep(1));
    document.getElementById("btnTdxSaveClose0")?.addEventListener("click", closeTdxSavePopover);
    document.getElementById("btnTdxSaveClose")?.addEventListener("click", closeTdxSavePopover);
    document.getElementById("btnTdxSaveClose2")?.addEventListener("click", closeTdxSavePopover);
    floatingTextoDocxWin?.addEventListener("mousedown", (e) => {
      if (
        tdxSavePopoverEl &&
        !tdxSavePopoverEl.classList.contains("hidden") &&
        !e.target.closest("#tdxSavePopover") &&
        !e.target.closest("#btnTdxSaveMenu")
      ) {
        closeTdxSavePopover();
      }
      if (
        tdxRecentsPopover &&
        !tdxRecentsPopover.classList.contains("hidden") &&
        !e.target.closest("#tdxRecentsPopover") &&
        !e.target.closest("#btnTdxRecentsToggle")
      ) {
        closeTdxRecentsPopover();
      }
      if (tdxSpellHoverCard && !tdxSpellHoverCard.classList.contains("hidden") && !e.target.closest("#tdxSpellHoverCard")) {
        hideTdxSpellHoverCard();
      }
    });

    document.getElementById("btnTdxSaveDirect")?.addEventListener("click", async () => {
      closeTdxSavePopover();
      await exportTdxDocx(false);
    });
    document.getElementById("btnTdxExportDocx")?.addEventListener("click", async () => {
      closeTdxSavePopover();
      await exportTdxDocx(true);
    });
    document.getElementById("btnTdxExportPdf")?.addEventListener("click", async () => {
      closeTdxSavePopover();
      await exportTdxPdf();
    });
    document.getElementById("btnTdxSaveVault")?.addEventListener("click", async () => {
      closeTdxSavePopover();
      await saveTdxToVault();
    });

    window.TextoDocxAPI = {
      getDocument: () => JSON.parse(JSON.stringify(tdxDoc)),
      setDocument: (doc) => {
        if (!doc || typeof doc !== "object") return;
        loadTdxDocModel(doc, "", false);
      },
      setLanguage: (lang) => {
        tdxDoc.lang = lang === "en" ? "en" : "es";
        saveTdxLocal();
        renderTdxBlocks();
      },
      openDocx: openTdxDocxByPath,
      exportDocx: exportTdxDocx,
      exportPdf: exportTdxPdf,
      saveToVault: saveTdxToVault,
      onSave: (cb) => {
        if (typeof cb === "function") tdxOnSaveCallbacks.push(cb);
      },
    };
    document.getElementById("btnDoneSettings").onclick = closeSettings;
    settingsModal.addEventListener("click", (e) => {
      if (e.target.id === "settingsModal") closeSettings();
    });

    document.getElementById("btnSetThemeLight").onclick = async () => {
      state.theme = "light";
      applyTheme();
      await window.pywebview.api.set_theme("light");
    };
    document.getElementById("btnSetThemeDark").onclick = async () => {
      state.theme = "dark";
      applyTheme();
      await window.pywebview.api.set_theme("dark");
    };
    document.getElementById("btnSetLangEn").onclick = async () => {
      state.lang = "en";
      await window.pywebview.api.set_language("en");
      applyI18n();
      if (typeof window.refreshAllToolsI18n === "function") window.refreshAllToolsI18n(true);
    };
    document.getElementById("btnSetLangEs").onclick = async () => {
      state.lang = "es";
      await window.pywebview.api.set_language("es");
      applyI18n();
      if (typeof window.refreshAllToolsI18n === "function") window.refreshAllToolsI18n(true);
    };

    document.getElementById("btnSaveAuth").onclick = async () => {
      const curr = document.getElementById("authCurrentPassInput").value || "";
      const uname = (document.getElementById("authUsernameInput").value || "").trim();
      const npw = document.getElementById("authNewPassInput").value || "";
      const cpw = document.getElementById("authConfirmPassInput").value || "";
      if (!uname) return showAuthFeedback(t("authNoUserMsg"), true);
      if (npw.length < 4) return showAuthFeedback(t("authWeakMsg"), true);
      if (npw !== cpw) return showAuthFeedback(t("authMismatchMsg"), true);
      const res = await window.pywebview.api.configure_auth(uname, npw, curr);
      if (res && res.ok) {
        state.authEnabled = true;
        state.authUsername = res.auth_username;
        document.getElementById("authCurrentPassInput").value = "";
        document.getElementById("authNewPassInput").value = "";
        document.getElementById("authConfirmPassInput").value = "";
        renderSettingsAuthStatus();
        showAuthFeedback(t("authSavedMsg"), false);
      } else {
        showAuthFeedback(res && res.error === "invalid_current_password" ? t("authBadCurrMsg") : t("authWeakMsg"), true);
      }
    };
    document.getElementById("btnDisableAuth").onclick = async () => {
      const curr = document.getElementById("authCurrentPassInput").value || "";
      const res = await window.pywebview.api.disable_auth(curr);
      if (res && res.ok) {
        state.authEnabled = false;
        state.authUsername = "";
        document.getElementById("authCurrentPassInput").value = "";
        document.getElementById("authNewPassInput").value = "";
        document.getElementById("authConfirmPassInput").value = "";
        document.getElementById("authUsernameInput").value = "";
        renderSettingsAuthStatus();
        showAuthFeedback(t("authDisabledMsg"), false);
      } else {
        showAuthFeedback(t("authBadCurrMsg"), true);
      }
    };

    document.getElementById("btnToggleTerms").onclick = async () => {
      const box = document.getElementById("settingsTermsText");
      const btn = document.getElementById("btnToggleTerms");
      const willShow = box.classList.contains("hidden");
      if (willShow && !box.textContent.trim()) {
        const res = await window.pywebview.api.get_terms_and_conditions();
        box.textContent = (res && res.text) || "";
      }
      box.classList.toggle("hidden", !willShow);
      btn.textContent = t(willShow ? "hideTermsBtn" : "viewTermsBtn");
    };

    // Inspector subtabs & Quick Filters (Only with data / All, Hide $0 lines, Reset checkmarks)
    document.getElementById("inspectorSubtabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".subtab");
      if (!btn) return;
      document.querySelectorAll("#inspectorSubtabs .subtab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.activeSubtab = btn.dataset.subtab;
      renderInspector();
    });
    document.querySelectorAll("[data-inspector-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.inspectorTabFilter = btn.dataset.inspectorFilter === "all" ? "all" : "with_data";
        renderInspector();
      });
    });
    document.getElementById("chkInspectorHideZero")?.addEventListener("change", (e) => {
      state.inspectorHideZero = Boolean(e.target.checked);
      renderInspector();
    });
    document.getElementById("btnInspectorResetCopied")?.addEventListener("click", () => {
      state.inspectorCopiedKeys.clear();
      renderInspector();
    });

    // Profile CRUD & Sidebar Filing Status
    document.getElementById("profileSelect").onchange = async (e) => {
      closeFloatingPdfViewer();
      const res = await window.pywebview.api.select_return(e.target.value);
      applyBundle(res);
    };
    document.getElementById("sidebarFilingStatus").onchange = async (e) => {
      if (!state.input) return;
      state.input.filing_status = e.target.value;
      updateSpouseVisibility();
      await saveImmediate();
    };
    const customModalDropdowns = [];
    const bindCustomModalSelect = (wrapId, selectId) => {
      const wrap = document.getElementById(wrapId);
      const sel = document.getElementById(selectId);
      if (!wrap || !sel) return null;
      const trigger = wrap.querySelector(".val-select-trigger");
      const labelEl = wrap.querySelector(".val-select-label");
      const menu = wrap.querySelector(".val-select-menu");
      const close = () => {
        menu?.classList.add("hidden");
        wrap.classList.remove("open");
        trigger?.setAttribute("aria-expanded", "false");
      };
      const sync = () => {
        if (!menu || !labelEl) return;
        const opts = Array.from(sel.options || []);
        const curVal = sel.value || (opts[0] ? opts[0].value : "");
        const activeOpt = opts.find((o) => o.value === curVal) || opts[0];
        if (activeOpt) labelEl.textContent = activeOpt.textContent;
        menu.innerHTML = opts
          .map((o) => {
            const isSel = o.value === curVal;
            return `<button type="button" class="val-select-opt${isSel ? " active" : ""}" role="option" aria-selected="${isSel ? "true" : "false"}" data-val="${escHtml(o.value)}"><span>${escHtml(o.textContent)}</span><span class="val-opt-check" aria-hidden="true">✓</span></button>`;
          })
          .join("");
      };
      trigger?.addEventListener("click", (e) => {
        e.stopPropagation();
        const willOpen = menu?.classList.contains("hidden");
        customModalDropdowns.forEach((d) => d.close());
        if (willOpen) {
          sync();
          menu?.classList.remove("hidden");
          wrap.classList.add("open");
          trigger.setAttribute("aria-expanded", "true");
        }
      });
      menu?.addEventListener("click", (e) => {
        const btn = e.target.closest(".val-select-opt");
        if (!btn) return;
        sel.value = btn.dataset.val || "";
        sync();
        close();
      });
      const ctrl = { wrap, close, sync };
      customModalDropdowns.push(ctrl);
      return ctrl;
    };
    const npYearDropdown = bindCustomModalSelect("newProfileTaxYearWrap", "newProfileTaxYearSelect");
    const npFsDropdown = bindCustomModalSelect("newProfileFsWrap", "newProfileFsSelect");
    document.addEventListener("click", (e) => {
      customModalDropdowns.forEach((d) => {
        if (!d.wrap.contains(e.target)) d.close();
      });
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        customModalDropdowns.forEach((d) => d.close());
        const pm = document.getElementById("plannerModal");
        const pdfEl = document.getElementById("floatingPdfViewer");
        if (pm && !pm.classList.contains("hidden") && (!pdfEl || pdfEl.classList.contains("hidden"))) {
          closePlannerModal();
        }
      }
    });

    const closeNewProfileModal = () => {
      customModalDropdowns.forEach((d) => d.close());
      document.getElementById("newProfileModal").classList.add("hidden");
    };
    document.getElementById("btnNewProfile").onclick = () => {
      const yr = (state.input && state.input.tax_year) || 2026;
      document.getElementById("newProfileNameInput").value = state.lang === "es" ? `Declaración ${yr}` : `${yr} Return`;
      const yrSel = document.getElementById("newProfileTaxYearSelect");
      if (yrSel) yrSel.value = String(yr);
      document.getElementById("newProfileFsSelect").value = (state.input && state.input.filing_status) || "single";
      npYearDropdown?.sync();
      npFsDropdown?.sync();
      customModalDropdowns.forEach((d) => d.close());
      document.getElementById("newProfileModal").classList.remove("hidden");
    };
    document.getElementById("btnCloseNewProfile").onclick = closeNewProfileModal;
    document.getElementById("btnCancelNewProfile").onclick = closeNewProfileModal;
    document.getElementById("btnConfirmNewProfile").onclick = async () => {
      const yrEl = document.getElementById("newProfileTaxYearSelect");
      const taxYear = parseInt((yrEl && yrEl.value) || "2026", 10) || 2026;
      const name = document.getElementById("newProfileNameInput").value.trim() || `${taxYear} Return`;
      const fs = document.getElementById("newProfileFsSelect").value || "single";
      closeNewProfileModal();
      const res = await window.pywebview.api.create_return(name, fs, taxYear);
      applyBundle(res);
    };
    document.getElementById("btnCloseConfirmDelete").onclick = closeConfirmDeleteModal;
    document.getElementById("btnCancelConfirmDelete").onclick = closeConfirmDeleteModal;
    document.getElementById("btnConfirmDeleteAction").onclick = async () => {
      const fn = pendingConfirmDeleteAction;
      closeConfirmDeleteModal();
      if (fn) await fn();
    };
    document.getElementById("confirmDeleteModal").addEventListener("click", (e) => {
      if (e.target && e.target.id === "confirmDeleteModal") closeConfirmDeleteModal();
    });

    document.getElementById("btnDeleteProfile").onclick = () => {
      if (!state.activeReturnId) return;
      const activeRet = (state.returns || []).find((r) => r.id === state.activeReturnId);
      const profileName = (activeRet && activeRet.profile_name) || (state.input && state.input.profile_name) || "";
      openConfirmDeleteModal({
        title: t("confirmDeleteProfileTitle"),
        message: t("confirmDeleteProfileMsg").replace("{name}", profileName),
        confirmLabel: t("confirmDeleteProfileBtn"),
        onConfirm: async () => {
          const deletedId = state.activeReturnId;
          const res = await window.pywebview.api.delete_return(deletedId);
          clearProfileToolsStorage(deletedId);
          applyBundle(res);
        },
      });
    };

    // Simple live input bindings (event delegation)
    document.getElementById("workspace").addEventListener("input", (e) => {
      if (!state.input) return;
      const el = e.target;
      if (el && el.classList) el.classList.remove("field-needs-attention");
      if (el.type === "date" && !isValidDateInputValue(el.value)) {
        // User is mid-typing year digits (e.g. "0002-02-27"); wait until full 19xx/20xx year or clear
        return;
      }
      if (el.dataset.bind) {
        if (el.dataset.ssnField) el.value = formatSsnValue(el.value);
        if (el.dataset.phoneField) el.value = formatPhoneValue(el.value);
        setByPath(state.input, el.dataset.bind, el.value);
        scheduleSave();
      } else if (el.dataset.bindNum) {
        setByPath(state.input, el.dataset.bindNum, parseFloat(el.value || "0") || 0);
        scheduleSave();
      } else if (el.dataset.bindInt) {
        setByPath(state.input, el.dataset.bindInt, parseInt(el.value || "0", 10) || 0);
        scheduleSave();
      } else if (el.dataset.list) {
        if (el.dataset.ssnField) el.value = formatSsnValue(el.value);
        const list = state.input[el.dataset.list];
        const idx = Number(el.dataset.idx);
        const key = el.dataset.field;
        if (list && list[idx]) {
          if (key === "months_lived_in_us_2026") {
            list[idx][key] = Math.max(0, Math.min(12, parseInt(el.value || "0", 10) || 0));
          } else {
            list[idx][key] = el.type === "number" ? (parseFloat(el.value || "0") || 0) : el.value;
          }
          scheduleSave();
        }
      } else if (el.dataset.mktIdx !== undefined) {
        const idx = Number(el.dataset.mktIdx);
        const m = Number(el.dataset.mktM);
        const col = el.dataset.mktCol;
        const item = (state.input.form_1095as || [])[idx];
        if (item && item.monthly_rows && item.monthly_rows[m]) {
          item.monthly_rows[m][col] = parseFloat(el.value || "0") || 0;
          scheduleSave();
        }
      }
    });

    document.getElementById("workspace").addEventListener("focusout", (e) => {
      const listWrap = e.target && e.target.closest ? e.target.closest(".repeater-list") : null;
      if (listWrap && (!e.relatedTarget || !listWrap.contains(e.relatedTarget))) {
        setTimeout(() => renderRepeaters(), 40);
      }
    });

    document.getElementById("workspace").addEventListener("change", (e) => {
      if (!state.input) return;
      const el = e.target;
      if (el && el.classList) el.classList.remove("field-needs-attention");
      if (el.type === "date") {
        if (!isValidDateInputValue(el.value)) return;
        if (el.dataset.bind) {
          setByPath(state.input, el.dataset.bind, el.value);
          saveImmediate();
        } else if (el.dataset.list) {
          const list = state.input[el.dataset.list];
          const idx = Number(el.dataset.idx);
          if (list && list[idx]) {
            list[idx][el.dataset.field] = el.value;
            saveImmediate();
          }
        }
        return;
      }
      if (el.dataset.bindCheck) {
        setByPath(state.input, el.dataset.bindCheck, el.checked);
        if (el.dataset.bindCheck === "third_party_designee") {
          syncThirdPartyDesigneeUi();
        }
        saveImmediate();
      } else if (el.dataset.bindBool) {
        setByPath(state.input, el.dataset.bindBool, el.value === "true");
        saveImmediate();
      } else if (el.dataset.bind && el.tagName === "SELECT") {
        setByPath(state.input, el.dataset.bind, el.value);
        if (el.dataset.bind === "filing_status") {
          updateSpouseVisibility();
        }
        saveImmediate();
      } else if (el.dataset.bindInt && el.tagName === "SELECT") {
        setByPath(state.input, el.dataset.bindInt, parseInt(el.value || "0", 10) || 0);
        saveImmediate();
      } else if (el.dataset.listChk) {
        const list = state.input[el.dataset.listChk];
        const idx = Number(el.dataset.idx);
        if (list && list[idx]) {
          list[idx][el.dataset.field] = el.checked;
          if (el.dataset.listChk === "dependents" && el.dataset.field === "lived_with_taxpayer_more_than_half_2026") {
            if (el.checked && (!list[idx].months_lived_in_us_2026 || Number(list[idx].months_lived_in_us_2026) < 7)) {
              list[idx].months_lived_in_us_2026 = 12;
            }
          }
          saveImmediate();
        }
      } else if (el.dataset.list && el.tagName === "SELECT") {
        const list = state.input[el.dataset.list];
        const idx = Number(el.dataset.idx);
        if (list && list[idx]) {
          list[idx][el.dataset.field] = el.value;
          saveImmediate();
        }
      }
    });

    // Remove item buttons
    document.getElementById("workspace").addEventListener("click", (e) => {
      const rem = e.target.closest("[data-remove]");
      if (rem && state.input) {
        const listName = rem.dataset.remove;
        const idx = Number(rem.dataset.idx);
        const itemTitle = rem.closest(".rep-item")?.querySelector(".rep-head strong")?.textContent?.trim() || `#${idx + 1}`;
        openConfirmDeleteModal({
          title: t("confirmRemoveFormItemTitle"),
          message: t("confirmRemoveFormItemMsg").replace("{name}", itemTitle),
          confirmLabel: t("confirmRemoveFormItemBtn"),
          onConfirm: () => {
            if (!state.input || !Array.isArray(state.input[listName])) return;
            state.input[listName].splice(idx, 1);
            saveImmediate();
          },
        });
        return;
      }
      const prevBtn = e.target.closest(".export-preview-btn");
      if (prevBtn) {
        openFormPdfPreview(prevBtn.dataset.target);
        return;
      }
      const exp = e.target.closest(".export-trigger");
      if (exp) {
        triggerExport(exp.dataset.target);
      }
    });

    // Add item buttons
    document.getElementById("btnAddDependent").onclick = () => {
      state.input.dependents.push({
        first_name: "", last_name: "", second_last_name: "", ssn: "", relationship: "Child", dob: "",
        has_valid_ssn: true, is_us_citizen_national_resident: true,
        lived_with_taxpayer_more_than_half_2026: true, lived_in_us_more_than_half_2026: true,
        months_lived_in_us_2026: 12,
        full_time_student: false, permanently_totally_disabled: false,
        qualifies_ctc: false, qualifies_odc: false, qualifies_eic: false,
      });
      saveImmediate();
    };
    document.getElementById("btnAddW2").onclick = () => {
      state.input.w2s.push({
        id: "", owner: "taxpayer", employer_name: "", employer_ein: "",
        wages_box1: 0, fed_withheld_box2: 0, ss_wages_box3: 0, ss_tax_box4: 0,
        medicare_wages_box5: 0, medicare_tax_box6: 0, dependent_care_box10: 0, nonqualified_plan_box11: 0,
        qualified_tips_tp: 0, qualified_overtime_tt: 0, medicaid_waiver_ii: 0,
        combat_pay_q: 0, adoption_benefits_t: 0, trump_account_ta: 0, elective_deferrals: 0,
        retirement_plan_box13: false, statutory_employee_box13: false, ttoc_box14b: "",
        is_household_employee: false, include_medicaid_in_earned_income: false, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAddNec").onclick = () => {
      state.input.form_1099_necs.push({
        id: "", form_type: "1099-NEC", owner: "taxpayer", payer_name: "", payer_tin: "",
        business_name: "", business_ein: "", nonemployee_comp_or_gross: 0, other_expenses: 0,
        fed_withheld: 0, qualified_tips: 0, ttoc_code: "", qualified_overtime: 0,
        is_personal_item_loss_or_error_1099k: 0, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAddInt").onclick = () => {
      state.input.form_1099_ints.push({
        id: "", payer_name: "", interest_box1: 0, early_withdrawal_penalty_box2: 0,
        us_savings_bond_box3: 0, fed_withheld_box4: 0, foreign_tax_paid_box6: 0,
        tax_exempt_interest_box8: 0, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAddDiv").onclick = () => {
      state.input.form_1099_divs.push({
        id: "", payer_name: "", ordinary_dividends_box1a: 0, qualified_dividends_box1b: 0,
        capital_gain_dist_box2a: 0, unrecap_1250_box2b: 0, sec_1202_box2c: 0, collectibles_28_box2d: 0,
        fed_withheld_box4: 0, foreign_tax_paid_box7: 0, exempt_interest_dividends_box12: 0, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAdd1099R").onclick = () => {
      state.input.form_1099_rs.push({
        id: "", owner: "taxpayer", payer_name: "", is_ira: false, gross_distribution_box1: 0,
        taxable_amount_box2a: 0, taxable_not_determined: false, fed_withheld_box4: 0, dist_code_box7: "",
        is_rollover: false, is_qcd: false, is_hfd: false, is_pso_exclusion: false, pso_premiums_paid: 0,
        early_distribution_subject_to_10pct: false, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAddVehicle").onclick = () => {
      state.input.vehicle_loans.push({
        id: "", vin: "", interest_paid_1098vli: 0, deducted_elsewhere: 0,
        original_use_with_taxpayer: true, final_assembly_in_us: true,
        originated_after_2024: true, personal_use_over_50pct: true, secured_by_first_lien: true,
        source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAdd1098").onclick = () => {
      if (!state.input.form_1098_mortgages) state.input.form_1098_mortgages = [];
      state.input.form_1098_mortgages.push({
        id: "", lender_name: "", lender_tin: "", mortgage_interest_box1: 0,
        outstanding_principal_box2: 0, origination_date_box3: "", refund_of_overpaid_interest_box4: 0,
        mortgage_insurance_premiums_box5: 0, points_paid_box6: 0, property_taxes_box10: 0,
        all_used_to_buy_build_improve: true, source_file: "",
      });
      saveImmediate();
    };
    document.getElementById("btnAdd1095A").onclick = () => {
      if (!state.input.form_1095as) state.input.form_1095as = [];
      state.input.form_1095as.push({
        id: "", marketplace_id: "", policy_number: "", recipient_name: "",
        coverage_start_date: "", coverage_termination_date: "",
        monthly_rows: Array.from({ length: 12 }, () => ({ a: 0, b: 0, c: 0 })),
        source_file: "",
      });
      saveImmediate();
    };
    const btnAddB = document.getElementById("btnAdd1099B");
    if (btnAddB) {
      btnAddB.onclick = () => {
        if (!state.input.form_1099_bs) state.input.form_1099_bs = [];
        state.input.form_1099_bs.push({
          id: "", payer_name: "", description: "", term: "short",
          date_acquired: "", date_sold: "",
          proceeds: 0, cost_basis: 0, adj_code: "", wash_sale_adj: 0, fed_withheld_box4: 0,
          basis_reported_to_irs: true, source_file: "",
        });
        saveImmediate();
      };
    }

    // Portable Backup (.zip) Export & Restore
    const btnExpZip = document.getElementById("btnExportBackup");
    if (btnExpZip) {
      btnExpZip.onclick = async () => {
        await saveImmediate();
        const res = await window.pywebview.api.export_backup_zip(true);
        if (res && !res.cancelled) {
          showToast(`${t("backupSavedMsg")} ${res.path}`);
        }
      };
    }
    const btnImpZip = document.getElementById("btnImportBackup");
    if (btnImpZip) {
      btnImpZip.onclick = async () => {
        const res = await window.pywebview.api.import_backup_zip();
        if (res && !res.cancelled) {
          applyBundle(res);
          showToast(`${t("backupRestoredMsg")} ${res.imported_count || 0}`);
        }
      };
    }

    // Document Attach (Reference PDF -> store in Vault without auto-opening viewer)
    const btnAttachRefPdf = document.getElementById("btnAttachRefPdf");
    const triggerAttachRefPdf = async () => {
      const res = await window.pywebview.api.pick_and_attach_document(state.activeReturnId, "AUTO", "reference");
      if (!res || res.cancelled) return;
      state.documents = res.documents || [];
      renderVault();
      renderReadinessChecklist();
      const total = Array.isArray(res.attached) ? res.attached.length : 1;
      const docxCnt = Number(res.docx_count || 0);
      if (total === 1 && docxCnt === 1) {
        showToast(t("vaultDropDocxSavedMsg"));
      } else if (total > 1) {
        showToast(t("vaultDropMultiSavedMsg").replace("{count}", String(total)));
      } else {
        showToast(t("pdfAttachedVaultMsg"));
      }
    };
    if (btnAttachRefPdf) {
      btnAttachRefPdf.onclick = triggerAttachRefPdf;
    }

    // Global WebView2 shield: prevent browser from navigating away if a file is dropped outside drop zones
    window.addEventListener("dragover", (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) {
        e.preventDefault();
      }
    });
    window.addEventListener("drop", (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) {
        e.preventDefault();
      }
    });

    // Drag & Drop into Documents Vault (.pdf -> encrypted + auto-detect; .docx -> auto-convert to encrypted PDF)
    const tabVaultEl = document.getElementById("tab-vault");
    const vaultDropZone = document.getElementById("vaultDropZone");
    const vaultDropOverlay = document.getElementById("vaultDropOverlay");
    let vaultDragDepth = 0;
    const resetVaultDropUi = () => {
      vaultDragDepth = 0;
      tabVaultEl?.classList.remove("is-file-dragover");
      vaultDropOverlay?.classList.add("hidden");
    };
    vaultDropZone?.addEventListener("click", triggerAttachRefPdf);
    vaultDropZone?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        triggerAttachRefPdf();
      }
    });
    tabVaultEl?.addEventListener("dragenter", (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      e.preventDefault();
      vaultDragDepth += 1;
      tabVaultEl.classList.add("is-file-dragover");
      vaultDropOverlay?.classList.remove("hidden");
    });
    tabVaultEl?.addEventListener("dragover", (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    });
    tabVaultEl?.addEventListener("dragleave", (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      vaultDragDepth = Math.max(0, vaultDragDepth - 1);
      if (vaultDragDepth === 0) resetVaultDropUi();
    });
    tabVaultEl?.addEventListener("drop", async (e) => {
      if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
      e.preventDefault();
      e.stopPropagation();
      resetVaultDropUi();
      if (!state.activeReturnId || state.locked) return;
      const files = Array.from(e.dataTransfer.files || []);
      if (!files.length) return;
      let pdfCount = 0;
      let docxCount = 0;
      let skippedCount = 0;
      for (const file of files) {
        const name = String(file.name || "");
        const lower = name.toLowerCase();
        if (!lower.endsWith(".pdf") && !lower.endsWith(".docx")) {
          skippedCount += 1;
          continue;
        }
        try {
          const dataUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ""));
            reader.onerror = () => reject(new Error("File read failed"));
            reader.readAsDataURL(file);
          });
          const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
          const res = await window.pywebview?.api?.attach_dropped_vault_file?.(state.activeReturnId, name, b64);
          if (res && res.ok) {
            state.documents = res.documents || state.documents;
            if (res.kind === "docx_converted") docxCount += 1;
            else pdfCount += 1;
          } else {
            skippedCount += 1;
          }
        } catch (_err) {
          skippedCount += 1;
        }
      }
      const totalSaved = pdfCount + docxCount;
      if (totalSaved > 0) {
        renderVault();
        renderReadinessChecklist();
        if (totalSaved === 1 && docxCount === 1) {
          showToast(t("vaultDropDocxSavedMsg"));
        } else if (totalSaved === 1 && pdfCount === 1) {
          showToast(t("pdfAttachedVaultMsg"));
        } else {
          showToast(t("vaultDropMultiSavedMsg").replace("{count}", String(totalSaved)));
        }
      } else if (skippedCount > 0) {
        showToast(t("vaultDropUnsupportedMsg"));
      }
    });

    // Income & Forms Card -> Open Attached PDF Picker
    document.querySelectorAll(".btn-card-view-pdf").forEach((btn) => {
      btn.onclick = () => openPdfPickerModal(btn.dataset.pdfFilter || "");
    });
    const chkShowAllPdf = document.getElementById("pdfPickerShowAllToggle");
    if (chkShowAllPdf) {
      chkShowAllPdf.onchange = () => renderPdfPickerList();
    }
    const closePdfPicker = () => document.getElementById("pdfPickerModal")?.classList.add("hidden");
    const btnClosePicker = document.getElementById("btnClosePdfPicker");
    const btnCancelPicker = document.getElementById("btnCancelPdfPicker");
    if (btnClosePicker) btnClosePicker.onclick = closePdfPicker;
    if (btnCancelPicker) btnCancelPicker.onclick = closePdfPicker;
    document.getElementById("pdfPickerModal")?.addEventListener("click", (e) => {
      if (e.target.id === "pdfPickerModal") closePdfPicker();
    });
    const btnPickerAttach = document.getElementById("btnPdfPickerAttachNew");
    if (btnPickerAttach) {
      btnPickerAttach.onclick = async () => {
        const firstType = (state.pdfPickerFilter || "").split(",")[0].trim() || "AUTO";
        const res = await window.pywebview.api.pick_and_attach_document(state.activeReturnId, firstType, "reference");
        if (!res || res.cancelled) return;
        state.documents = res.documents || [];
        renderVault();
        renderReadinessChecklist();
        renderPdfPickerList();
        showToast(t("pdfAttachedVaultMsg"));
      };
    }

    // Floating PDF Viewer Controls & Dragging
    initFloatingPdfViewerEvents();
    initCustomContextMenu();

    // Packet / Form 1040 Pre-Save Legal Warning Modal (works for Complete Packet, Vault card, and Side-by-Side Viewer)
    let pendingPacketWarnAction = null;
    const closePacketWarn = () => {
      pendingPacketWarnAction = null;
      document.getElementById("packetWarningModal")?.classList.add("hidden");
    };
    const openPacketWarningModal = (onConfirm) => {
      pendingPacketWarnAction = typeof onConfirm === "function" ? onConfirm : null;
      document.getElementById("packetWarningModal")?.classList.remove("hidden");
    };
    window._openPacketWarningModal = openPacketWarningModal;

    const btnSavePacketSafe = document.getElementById("btnSavePacketSafe");
    if (btnSavePacketSafe) {
      btnSavePacketSafe.onclick = () => {
        openPacketWarningModal(() => triggerExport("packet", { openAfter: false }));
      };
    }
    document.getElementById("btnClosePacketWarning")?.addEventListener("click", closePacketWarn);
    document.getElementById("btnCancelPacketWarning")?.addEventListener("click", closePacketWarn);
    document.getElementById("packetWarningModal")?.addEventListener("click", (e) => {
      if (e.target.id === "packetWarningModal") closePacketWarn();
    });
    document.getElementById("btnConfirmPacketWarning")?.addEventListener("click", async () => {
      const action = pendingPacketWarnAction;
      closePacketWarn();
      if (action) await action();
    });
    document.getElementById("btnPreviewPacketInApp")?.addEventListener("click", async () => {
      await previewPacketInAppFloating();
    });
    document.getElementById("btnToggleIndividualForms")?.addEventListener("click", () => {
      state.individualFormsExpanded = !state.individualFormsExpanded;
      renderIndividualFormsSection();
    });
    document.querySelectorAll(".export-ind-filter-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.individualFormsFilter = btn.dataset.indFilter === "active" ? "active" : "all";
        renderIndividualFormsSection();
      });
    });
    document.getElementById("btnCheckStoreUpdates")?.addEventListener("click", () => {
      window.pywebview.api.open_external_url(state.storeUrl);
    });
    document.getElementById("btnOpenExports").onclick = () => window.pywebview.api.open_exports_folder();
    const btnVaultOpenExports = document.getElementById("btnVaultOpenExports");
    if (btnVaultOpenExports) {
      btnVaultOpenExports.onclick = () => window.pywebview.api.open_exports_folder();
    }

    const closeWaiverModal = () => document.getElementById("waiverModal").classList.add("hidden");
    const openWaiverModal = () => {
      document.getElementById("waiverModal").classList.remove("hidden");
      setTimeout(() => {
        const inp = document.getElementById("waiverAssistantNameInput");
        if (inp) inp.focus();
      }, 30);
    };
    document.querySelectorAll(".waiver-open-modal-btn").forEach((btn) => {
      btn.onclick = openWaiverModal;
    });
    document.getElementById("btnCloseWaiver").onclick = closeWaiverModal;
    document.getElementById("btnCancelWaiver").onclick = closeWaiverModal;
    document.getElementById("waiverModal").addEventListener("click", (e) => {
      if (e.target.id === "waiverModal") closeWaiverModal();
    });
    document.getElementById("btnConfirmWaiver").onclick = async () => {
      if (!state.activeReturnId) return;
      const assistantName = (document.getElementById("waiverAssistantNameInput").value || "").trim();
      closeWaiverModal();
      await saveImmediate();
      const res = await window.pywebview.api.export_waiver_pdf(
        state.activeReturnId,
        assistantName,
        true,
        false
      );
      if (!res.cancelled) {
        showToast(`${t("waiverSavedMsg")} ${res.path}`);
      }
    };

    const IRS_1040_URL = "https://www.irs.gov/forms-pubs/about-form-1040";
    const IRS_FREE_FILE_URL = "https://www.irs.gov/freefile";
    const IRS_IP_PIN_URL = "https://www.irs.gov/identity-theft-fraud-scams/get-an-identity-protection-pin";

    const copyUrlSafe = async (targetUrl) => {
      try {
        await window.pywebview.api.set_clipboard_text(targetUrl);
      } catch (_e) {
        // Ignore bridge error
      }
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(targetUrl);
        } else {
          const tmp = document.createElement("textarea");
          tmp.value = targetUrl;
          document.body.appendChild(tmp);
          tmp.select();
          document.execCommand("copy");
          tmp.remove();
        }
        showToast(t("linkCopiedMsg"));
      } catch (_err) {
        showToast(targetUrl);
      }
    };

    document.querySelectorAll(".irs-open-btn").forEach((btn) => {
      btn.onclick = () => window.pywebview.api.open_external_url(IRS_1040_URL);
    });
    document.querySelectorAll(".irs-freefile-open-btn").forEach((btn) => {
      btn.onclick = () => window.pywebview.api.open_external_url(IRS_FREE_FILE_URL);
    });
    document.querySelectorAll(".irs-ippin-open-btn").forEach((btn) => {
      btn.onclick = () => window.pywebview.api.open_external_url(IRS_IP_PIN_URL);
    });
    const btnCopyFF = document.getElementById("btnCopyFreeFileLink");
    if (btnCopyFF) btnCopyFF.onclick = () => copyUrlSafe(IRS_FREE_FILE_URL);
    document.querySelectorAll(".irs-copy-btn").forEach((btn) => {
      btn.onclick = () => copyUrlSafe(IRS_1040_URL);
    });
    const btnToggleFF = document.getElementById("btnToggleFreeFileGuide");
    if (btnToggleFF) {
      btnToggleFF.onclick = () => {
        document.getElementById("freeFileMiniGuide")?.classList.toggle("hidden");
      };
    }

    // Signature Pads (Draw + Today + Clear)
    initSignaturePad("tpSignCanvas", "tp_signature_image");
    initSignaturePad("spSignCanvas", "sp_signature_image");
    document.querySelectorAll(".sign-clear-btn").forEach((btn) => {
      btn.onclick = () => {
        if (!state.input) return;
        const isTp = btn.dataset.target === "tp";
        const canvas = document.getElementById(isTp ? "tpSignCanvas" : "spSignCanvas");
        const ctx = canvas.getContext("2d");
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        canvas.dataset.loadedSig = "";
        state.input[isTp ? "tp_signature_image" : "sp_signature_image"] = "";
        saveImmediate();
      };
    });
    document.querySelectorAll(".sign-today-btn").forEach((btn) => {
      btn.onclick = () => {
        if (!state.input) return;
        const today = new Date();
        const yyyy = today.getFullYear();
        const mm = String(today.getMonth() + 1).padStart(2, "0");
        const dd = String(today.getDate()).padStart(2, "0");
        state.input[btn.dataset.dateField] = `${yyyy}-${mm}-${dd}`;
        saveImmediate();
      };
    });

    // Modal Actions
    const closeModal = () => document.getElementById("extractModal").classList.add("hidden");
    document.getElementById("btnCloseModal").onclick = closeModal;
    document.getElementById("btnModalCancel").onclick = closeModal;
    document.getElementById("btnModalClear").onclick = () => {
      document.querySelectorAll(".modal-ef-input").forEach((inp) => {
        inp.value = "";
      });
      const firstInp = document.querySelector(".modal-ef-input");
      if (firstInp) firstInp.focus();
    };
    const hideReviewedBanner = () => document.getElementById("vaultReviewedBanner")?.classList.add("hidden");
    const btnBannerClose = document.getElementById("btnCloseReviewedBanner");
    if (btnBannerClose) btnBannerClose.onclick = hideReviewedBanner;
    const btnBannerChecklist = document.getElementById("btnBannerGoChecklist");
    if (btnBannerChecklist) btnBannerChecklist.onclick = returnToPreExportChecklist;
    const btnReturnChecklist = document.getElementById("btnReturnToChecklist");
    if (btnReturnChecklist) btnReturnChecklist.onclick = returnToPreExportChecklist;
    const btnCloseReturn = document.getElementById("btnCloseReturnBar");
    if (btnCloseReturn) btnCloseReturn.onclick = () => document.getElementById("checklistReturnBar")?.classList.add("hidden");
    const btnBannerIncome = document.getElementById("btnBannerGoIncome");
    if (btnBannerIncome) {
      btnBannerIncome.onclick = () => {
        hideReviewedBanner();
        switchTab("income");
      };
    }
    document.getElementById("btnModalMarkReviewed").onclick = async () => {
      if (!state.modalContext) return;
      const fname = state.modalContext.originalFilename || "document";
      const resp = await window.pywebview.api.mark_document_reviewed(
        state.activeReturnId,
        state.modalContext.docId
      );
      closeModal();
      applyBundle(resp);
      const banner = document.getElementById("vaultReviewedBanner");
      const bannerTxt = document.getElementById("vaultReviewedBannerText");
      if (banner && bannerTxt) {
        bannerTxt.textContent = state.lang === "es"
          ? `✅ "${fname}" marcado como revisado (sin agregar montos automáticos). Vuelve a la Lista Pre-Exportación para generar tu PDF 1040 o ve a Ingresos y Formularios:`
          : `✅ "${fname}" marked as reviewed (no auto-imported numbers added). Return to the Pre-Export Checklist to generate your 1040 PDF or go to Income & Forms:`;
        banner.classList.remove("hidden");
      }
    };
    document.getElementById("btnModalApply").onclick = async () => {
      if (!state.modalContext) return;
      const ftype = document.getElementById("modalDocTypeSelect").value;
      const fields = Object.assign({}, state.modalContext.fields);
      document.querySelectorAll(".modal-ef-input").forEach((inp) => {
        const k = inp.dataset.efKey;
        const v = inp.value.trim();
        if (["owner", "employer_name", "employer_ein", "payer_name", "payer_tin", "dist_code_box7", "vin", "lender_name", "lender_tin", "origination_date_box3", "marketplace_id", "policy_number", "coverage_start_date", "issuer_or_employer", "issuer_tin", "description", "term"].includes(k)) {
          fields[k] = v;
        } else if (k === "is_ira" || k === "basis_reported_to_irs") {
          fields[k] = v.toLowerCase() === "true" || v === "1";
        } else if (v === "") {
          fields[k] = 0.0;
        } else {
          const num = Number(v.replace(/[$,]/g, ""));
          fields[k] = Number.isNaN(num) ? v : num;
        }
      });
      const resp = await window.pywebview.api.apply_document_to_return(
        state.activeReturnId,
        state.modalContext.docId,
        ftype,
        fields
      );
      closeModal();
      applyBundle(resp);
      showToast(t("appliedMsg"));
    };
  }

  function initSignaturePad(canvasId, stateKey) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let drawing = false;
    let lastPt = null;

    function getPt(e) {
      const rect = canvas.getBoundingClientRect();
      return {
        x: ((e.clientX - rect.left) / rect.width) * canvas.width,
        y: ((e.clientY - rect.top) / rect.height) * canvas.height,
      };
    }

    canvas.addEventListener("pointerdown", (e) => {
      canvas.classList.remove("field-needs-attention");
      drawing = true;
      lastPt = getPt(e);
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!drawing || !lastPt) return;
      const pt = getPt(e);
      ctx.strokeStyle = "#0a1c40";
      ctx.lineWidth = 2.4;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      ctx.moveTo(lastPt.x, lastPt.y);
      ctx.lineTo(pt.x, pt.y);
      ctx.stroke();
      lastPt = pt;
    });
    const finishStroke = () => {
      if (!drawing) return;
      drawing = false;
      lastPt = null;
      if (state.input) {
        const dataUrl = canvas.toDataURL("image/png");
        canvas.dataset.loadedSig = dataUrl;
        state.input[stateKey] = dataUrl;
        scheduleSave();
      }
    };
    canvas.addEventListener("pointerup", finishStroke);
    canvas.addEventListener("pointercancel", finishStroke);
  }

  function renderSignaturePads() {
    if (!state.input) return;
    [
      ["tpSignCanvas", "tp_signature_image"],
      ["spSignCanvas", "sp_signature_image"],
    ].forEach(([canvasId, key]) => {
      const canvas = document.getElementById(canvasId);
      if (!canvas) return;
      const sig = state.input[key] || "";
      if (canvas.dataset.loadedSig === sig) return;
      canvas.dataset.loadedSig = sig;
      const ctx = canvas.getContext("2d");
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (sig.startsWith("data:image/")) {
        const img = new Image();
        img.onload = () => ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        img.src = sig;
      }
    });
  }

  async function triggerExport(target, opts = {}) {
    if (!state.activeReturnId) return;
    await saveImmediate();
    const openAfter = opts.openAfter === true;
    const res = await window.pywebview.api.export_pdf(state.activeReturnId, target, true, openAfter);
    if (!res.cancelled) {
      if (res.documents) {
        state.documents = res.documents;
        renderVault();
        renderReadinessChecklist();
      }
      showToast(res.vault_document ? `${t("pdfSavedVaultAlsoMsg")} ${res.path}` : `${t("pdfSavedMsg")} ${res.path}`);
    }
  }

  async function previewPacketInAppFloating() {
    if (!state.activeReturnId) return;
    await saveImmediate();
    const res = await window.pywebview.api.generate_1040_to_vault(state.activeReturnId);
    if (!res || res.cancelled) return;
    state.documents = res.documents || [];
    renderVault();
    renderReadinessChecklist();
    if (res.document && res.document.id) {
      openFloatingPdfViewer(res.document.id, { docked: false });
    }
  }

  async function executeSaveDocumentToPc(docId) {
    if (!docId) return;
    const res = await window.pywebview.api.save_document_to_pc(docId);
    if (!res || res.cancelled) return;
    if (res.ok && res.path) {
      showToast(`${t("pdfSavedPcMsg")} ${res.path}`);
    }
  }

  async function saveDocumentToPc(docId) {
    if (!docId) return;
    const doc = (state.documents || []).find((d) => String(d.id) === String(docId));
    const isForm1040 = !!(doc && (doc.doc_type === "FORM-1040" || doc.parse_status === "generated_1040"));
    if (isForm1040 && typeof window._openPacketWarningModal === "function") {
      window._openPacketWarningModal(() => executeSaveDocumentToPc(docId));
      return;
    }
    await executeSaveDocumentToPc(docId);
  }

  function applyBootPayload(boot) {
    state.lastBootPayload = boot;
    if (boot.supported_tax_years) state.supportedTaxYears = boot.supported_tax_years;
    if (boot.tax_year_meta) state.taxYearMeta = boot.tax_year_meta;
    if (boot.app_version) {
      state.appVersion = boot.app_version;
      const vb = document.getElementById("appVersionBadge");
      if (vb) vb.textContent = `v${boot.app_version}`;
      const sp = document.getElementById("settingsAppVersionPill");
      if (sp) sp.textContent = `v${boot.app_version}`;
    }
    if (boot.app_release_date) {
      state.appReleaseDate = boot.app_release_date;
      const rd = document.getElementById("settingsReleaseDate");
      if (rd) rd.textContent = boot.app_release_date;
    }
    if (boot.app_release_notes_en !== undefined) state.appReleaseNotesEn = boot.app_release_notes_en;
    if (boot.app_release_notes_es !== undefined) state.appReleaseNotesEs = boot.app_release_notes_es;
    if (boot.store_url) state.storeUrl = boot.store_url;
    state.lang = boot.language || "en";
    state.theme = boot.theme || "light";
    state.termsAccepted = boot.terms_accepted !== false;
    state.authEnabled = Boolean(boot.auth_enabled);
    state.authUsername = boot.auth_username || "";
    state.locked = Boolean(boot.locked);
    state.revealedSsns = {};
    applyTheme();
    populateTaxYearSelects();

    const termsScreen = document.getElementById("termsGateScreen");
    const shell = document.getElementById("appShell");
    const login = document.getElementById("loginScreen");

    if (!state.termsAccepted) {
      if (shell) shell.classList.add("hidden");
      if (login) login.classList.add("hidden");
      if (termsScreen) termsScreen.classList.remove("hidden");
      const box = document.getElementById("termsGateText");
      if (box) {
        if (boot.terms_text) {
          box.textContent = boot.terms_text;
        } else {
          window.pywebview.api.get_terms_and_conditions().then((r) => {
            if (r && r.text) box.textContent = r.text;
          });
        }
      }
      const chk = document.getElementById("chkAcceptTermsGate");
      const btnAcc = document.getElementById("btnAcceptTermsGate");
      if (chk) chk.checked = false;
      if (btnAcc) btnAcc.disabled = true;
      applyI18n();
      return;
    }

    if (termsScreen) termsScreen.classList.add("hidden");
    if (state.locked) {
      if (shell) shell.classList.add("hidden");
      if (login) login.classList.remove("hidden");
      const uInp = document.getElementById("loginUsername");
      if (uInp) uInp.value = state.authUsername || "";
      applyI18n();
      setTimeout(() => {
        const focusEl = (uInp && uInp.value) ? document.getElementById("loginPassword") : uInp;
        if (focusEl) focusEl.focus();
      }, 40);
      return;
    }

    if (login) login.classList.add("hidden");
    if (shell) shell.classList.remove("hidden");
    applyBundle(boot);
    applyI18n();
  }

  async function initApp() {
    bindStaticEvents();
    const boot = await window.pywebview.api.bootstrap();
    applyBootPayload(boot);
  }

  function updatePdfDockBtnLabel() {
    const btn = document.getElementById("btnPdfDockToggle");
    if (!btn) return;
    btn.textContent = state.pdfViewer.docked ? t("pdfFloatBtn") : t("pdfDockBtn");
  }

  function isPdfPanEffective() {
    return state.pdfViewer.cursorMode === "pan" || Boolean(state.pdfViewer.spacePanActive);
  }

  function clearPdfBoxSelection() {
    state.pdfViewer.selectedBoxText = "";
    const layer = document.getElementById("floatingPdfTextLayer");
    if (layer) {
      layer.querySelectorAll(".pdf-w.is-box-selected").forEach((el) => el.classList.remove("is-box-selected"));
    }
    const marquee = document.getElementById("floatingPdfMarquee");
    if (marquee) marquee.classList.add("hidden");
    const chip = document.getElementById("floatingPdfCopyChip");
    if (chip) chip.classList.add("hidden");
  }

  function buildPdfSelectedBoxText(indices) {
    const boxes = state.pdfViewer.textBoxes || [];
    const items = indices
      .map((i) => boxes[i])
      .filter(Boolean)
      .map(([xPct, yPct, wPct, hPct, _fs, txt]) => ({
        x: xPct,
        y: yPct,
        yc: yPct + hPct / 2,
        h: hPct,
        txt: String(txt || ""),
      }));
    if (!items.length) return "";
    const avgH = items.reduce((acc, it) => acc + it.h, 0) / items.length;
    const lineTol = Math.max(0.65, avgH * 0.65);
    items.sort((a, b) => a.yc - b.yc || a.x - b.x);
    const lines = [];
    for (const it of items) {
      const last = lines[lines.length - 1];
      if (!last || Math.abs(it.yc - last.yc) > lineTol) {
        lines.push({ yc: it.yc, words: [it] });
      } else {
        last.words.push(it);
        last.yc = last.words.reduce((s, w) => s + w.yc, 0) / last.words.length;
      }
    }
    return lines
      .map((ln) => ln.words.sort((a, b) => a.x - b.x).map((w) => w.txt).join(" "))
      .join("\n")
      .trim();
  }

  function positionPdfCopyChip(minXPct, minYPct, maxXPct, maxYPct) {
    const chip = document.getElementById("floatingPdfCopyChip");
    if (!chip) return;
    chip.textContent = t("pdfBoxCopyBtn");
    chip.classList.remove("hidden");
    const clampedLeft = Math.max(2, Math.min(78, minXPct));
    const placeAbove = minYPct > 6;
    chip.style.left = `${clampedLeft}%`;
    chip.style.top = placeAbove ? `calc(${minYPct}% - 30px)` : `calc(${Math.min(94, maxYPct)}% + 6px)`;
  }

  function applyPdfCursorMode() {
    const bodyEl = document.getElementById("floatingPdfBody");
    const btnPan = document.getElementById("btnPdfModePan");
    const noTxt = document.getElementById("floatingPdfNoTextNotice");
    const isPan = isPdfPanEffective();
    const isSelect = !isPan;
    if (bodyEl) {
      bodyEl.classList.toggle("mode-pan", isPan);
      bodyEl.classList.toggle("mode-select", isSelect);
      if (isSelect) bodyEl.classList.remove("is-panning");
    }
    if (btnPan) {
      btnPan.classList.toggle("active", isPan);
      btnPan.setAttribute("aria-pressed", isPan ? "true" : "false");
    }
    if (noTxt) {
      noTxt.classList.toggle("hidden", !(isSelect && state.pdfViewer.docId && !state.pdfViewer.hasTextLayer));
    }
  }

  function renderPdfTextLayer(textBoxes) {
    const layer = document.getElementById("floatingPdfTextLayer");
    if (!layer) return;
    layer.innerHTML = "";
    clearPdfBoxSelection();
    const boxes = Array.isArray(textBoxes) ? textBoxes : [];
    state.pdfViewer.textBoxes = boxes;
    state.pdfViewer.hasTextLayer = boxes.length > 0;
    if (!boxes.length) {
      applyPdfCursorMode();
      return;
    }
    const frag = document.createDocumentFragment();
    boxes.forEach((box, idx) => {
      const [xPct, yPct, wPct, hPct, fsCqw, txt] = box;
      const sp = document.createElement("span");
      sp.className = "pdf-w";
      sp.dataset.idx = String(idx);
      sp.style.left = `${xPct}%`;
      sp.style.top = `${yPct}%`;
      sp.style.width = `${wPct}%`;
      sp.style.height = `${hPct}%`;
      sp.style.fontSize = `${fsCqw}cqw`;
      sp.textContent = txt;
      frag.appendChild(sp);
    });
    layer.appendChild(frag);
    applyPdfCursorMode();
  }

  function syncFloatingPdfDocSelect() {
    const sel = document.getElementById("floatingPdfDocSelect");
    if (!sel) return;
    sel.innerHTML = "";
    state.documents.forEach((doc) => {
      const opt = document.createElement("option");
      opt.value = doc.id;
      opt.textContent = `[${doc.doc_type}] ${doc.original_filename}`;
      opt.selected = doc.id === state.pdfViewer.docId;
      sel.appendChild(opt);
    });
  }

  function closeFloatingPdfViewer() {
    const el = document.getElementById("floatingPdfViewer");
    if (el) el.classList.remove("fullscreen");
    if (el) el.classList.add("hidden");
    const fsBtn = document.getElementById("btnPdfFullscreen");
    if (fsBtn) fsBtn.textContent = "⛶";
    document.body.classList.remove("pdf-docked-open");
    state.pdfViewer.fullscreen = false;
    state.pdfViewer.docId = null;
    state.pdfViewer.previewTarget = null;
    document.getElementById("floatingPdfDocSelect")?.classList.remove("hidden");
  }

  async function loadFloatingPdfPage() {
    const viewer = document.getElementById("floatingPdfViewer");
    const stageEl = document.getElementById("floatingPdfStage");
    const imgEl = document.getElementById("floatingPdfImg");
    const statusEl = document.getElementById("floatingPdfStatus");
    const pageLbl = document.getElementById("floatingPdfPageLbl");
    const zoomLbl = document.getElementById("floatingPdfZoomLbl");
    const titleEl = document.getElementById("floatingPdfFilename");
    const pillEl = document.getElementById("floatingPdfTypePill");
    const isFormPreview = Boolean(state.pdfViewer.previewTarget);
    if (!viewer || (!state.pdfViewer.docId && !isFormPreview)) return;

    if (statusEl) {
      statusEl.textContent = state.lang === "es" ? "Cargando vista..." : "Loading preview...";
      statusEl.classList.remove("hidden");
    }
    const renderScale = Math.max(1.5, state.pdfViewer.zoom * 1.4);
    const res = isFormPreview
      ? await window.pywebview.api.preview_form_pdf_page(
          state.activeReturnId,
          state.pdfViewer.previewTarget,
          state.pdfViewer.pageIndex,
          renderScale,
          state.pdfViewer.previewTarget === "waiver"
            ? (document.getElementById("waiverAssistantNameInput")?.value || "").trim()
            : ""
        )
      : await window.pywebview.api.get_document_preview(
          state.pdfViewer.docId,
          state.pdfViewer.pageIndex,
          renderScale
        );
    if (!res || !res.ok) {
      if (statusEl) {
        statusEl.textContent = state.lang === "es" ? "No se pudo abrir el archivo." : "Unable to load preview.";
        statusEl.classList.remove("hidden");
      }
      if (imgEl) imgEl.removeAttribute("src");
      renderPdfTextLayer([]);
      return;
    }
    state.pdfViewer.pageIndex = res.page_index;
    state.pdfViewer.pageCount = res.page_count;
    if (statusEl) statusEl.classList.add("hidden");
    if (stageEl) {
      stageEl.style.width = `${Math.round(state.pdfViewer.zoom * 100)}%`;
    }
    if (imgEl) {
      imgEl.src = res.data_url;
    }
    renderPdfTextLayer(res.text_boxes || []);
    if (titleEl) titleEl.textContent = res.filename || t("pdfViewerTitle");
    if (pillEl) pillEl.textContent = res.doc_type || "PDF";
    if (pageLbl) pageLbl.textContent = `${res.page_index + 1} / ${res.page_count}`;
    if (zoomLbl) zoomLbl.textContent = `${Math.round(state.pdfViewer.zoom * 100)}%`;
  }

  async function openFloatingPdfViewer(docId, opts = {}) {
    const viewer = document.getElementById("floatingPdfViewer");
    if (!viewer || !docId) return;
    state.pdfViewer.docId = docId;
    state.pdfViewer.previewTarget = null;
    state.pdfViewer.pageIndex = 0;
    state.pdfViewer.minimized = false;
    state.pdfViewer.fullscreen = false;
    state.pdfViewer.cursorMode = "select";
    if (typeof opts.docked === "boolean") {
      state.pdfViewer.docked = opts.docked;
    }
    document.getElementById("floatingPdfDocSelect")?.classList.remove("hidden");
    viewer.classList.remove("hidden", "minimized", "fullscreen");
    viewer.classList.toggle("docked", Boolean(state.pdfViewer.docked));
    document.body.classList.toggle("pdf-docked-open", Boolean(state.pdfViewer.docked));
    if (!state.pdfViewer.docked) {
      viewer.style.left = "";
      viewer.style.top = "84px";
      viewer.style.right = "18px";
    }
    updatePdfDockBtnLabel();
    applyPdfCursorMode();
    syncFloatingPdfDocSelect();
    await loadFloatingPdfPage();
  }

  async function openFormPdfPreview(target) {
    const viewer = document.getElementById("floatingPdfViewer");
    if (!viewer || !state.activeReturnId || !target) return;
    await saveImmediate();
    state.pdfViewer.docId = null;
    state.pdfViewer.previewTarget = target;
    state.pdfViewer.pageIndex = 0;
    state.pdfViewer.minimized = false;
    state.pdfViewer.fullscreen = false;
    state.pdfViewer.docked = false;
    state.pdfViewer.cursorMode = "select";
    document.getElementById("floatingPdfDocSelect")?.classList.add("hidden");
    viewer.classList.remove("hidden", "minimized", "fullscreen", "docked");
    document.body.classList.remove("pdf-docked-open");
    viewer.style.left = "";
    viewer.style.top = "84px";
    viewer.style.right = "18px";
    updatePdfDockBtnLabel();
    applyPdfCursorMode();
    await loadFloatingPdfPage();
  }

  function renderPdfPickerList() {
    const listEl = document.getElementById("pdfPickerList");
    const showAll = Boolean(document.getElementById("pdfPickerShowAllToggle")?.checked);
    if (!listEl) return;
    const esLang = state.lang === "es";
    const L = (enTxt, esTxt) => (esLang ? esTxt : enTxt);
    const allowed = new Set(
      (state.pdfPickerFilter || "")
        .split(",")
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
    );
    const matched = showAll || !allowed.size
      ? state.documents
      : state.documents.filter((d) => allowed.has(String(d.doc_type || "").toUpperCase()));

    listEl.innerHTML = "";
    if (!state.documents.length) {
      listEl.innerHTML = `<div class="muted-sm" style="padding:12px;text-align:center">${L("No PDFs or documents are attached yet. Click '+ Attach PDF' above to add one.", "Aún no hay PDFs ni documentos adjuntos. Pulsa '+ Adjuntar PDF' arriba para agregar uno.")}</div>`;
      return;
    }
    if (!matched.length) {
      listEl.innerHTML = `<div class="alert-box alert-warn" style="margin:0;font-size:12.5px">${L("No documents matched this form type. Check 'Show all PDFs / Documents' above to pick any attached PDF.", "No se encontró ningún documento clasificado para este formulario. Marca 'Ver todos los PDFs / Documentos' arriba para elegir cualquiera.")}</div>`;
      return;
    }
    matched.forEach((doc) => {
      const row = document.createElement("div");
      row.className = "pdf-picker-item";
      row.innerHTML = `
        <div class="pdf-picker-item-meta">
          <div style="display:flex;gap:6px;align-items:center;margin-bottom:3px;flex-wrap:wrap">
            <span class="pill">${escHtml(doc.doc_type)}</span>
            <span class="muted-sm">${(doc.size_bytes / 1024).toFixed(1)} KB</span>
          </div>
          <div class="pdf-picker-item-name">${escHtml(doc.original_filename)}</div>
        </div>
        <button type="button" class="btn-primary btn-pick-open" style="padding:6px 12px;font-size:12px">${t("viewPdfBtn")}</button>
      `;
      row.querySelector(".btn-pick-open").onclick = () => {
        document.getElementById("pdfPickerModal")?.classList.add("hidden");
        openFloatingPdfViewer(doc.id, { docked: true });
      };
      listEl.appendChild(row);
    });
  }

  function openPdfPickerModal(filterCsv) {
    state.pdfPickerFilter = filterCsv || "";
    const chk = document.getElementById("pdfPickerShowAllToggle");
    if (chk) {
      const allowed = new Set(
        state.pdfPickerFilter.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean)
      );
      const hasMatch = state.documents.some((d) => allowed.has(String(d.doc_type || "").toUpperCase()));
      chk.checked = !hasMatch && state.documents.length > 0;
    }
    const titleEl = document.getElementById("pdfPickerTitle");
    if (titleEl) {
      const base = t("pdfPickerTitle");
      titleEl.textContent = filterCsv ? `${base} (${filterCsv.replace(/,/g, " / ")})` : base;
    }
    renderPdfPickerList();
    document.getElementById("pdfPickerModal")?.classList.remove("hidden");
  }

  function initFloatingPdfViewerEvents() {
    const viewer = document.getElementById("floatingPdfViewer");
    const header = document.getElementById("floatingPdfHeader");
    if (!viewer || !header) return;

    document.getElementById("btnPdfClose").onclick = closeFloatingPdfViewer;
    document.getElementById("btnPdfMinimize").onclick = () => {
      state.pdfViewer.minimized = !state.pdfViewer.minimized;
      if (state.pdfViewer.minimized) {
        state.pdfViewer.fullscreen = false;
        viewer.classList.remove("fullscreen");
      }
      viewer.classList.toggle("minimized", state.pdfViewer.minimized);
      if (state.pdfViewer.minimized) {
        document.body.classList.remove("pdf-docked-open");
      } else if (state.pdfViewer.docked) {
        document.body.classList.add("pdf-docked-open");
      }
    };
    document.getElementById("btnPdfFullscreen")?.addEventListener("click", () => {
      state.pdfViewer.fullscreen = !state.pdfViewer.fullscreen;
      state.pdfViewer.minimized = false;
      viewer.classList.remove("minimized");
      viewer.classList.toggle("fullscreen", state.pdfViewer.fullscreen);
      if (state.pdfViewer.fullscreen) {
        document.body.classList.remove("pdf-docked-open");
      } else if (state.pdfViewer.docked) {
        document.body.classList.add("pdf-docked-open");
      }
      const fsBtn = document.getElementById("btnPdfFullscreen");
      if (fsBtn) fsBtn.textContent = state.pdfViewer.fullscreen ? "🗗" : "⛶";
    });
    document.getElementById("btnPdfDockToggle").onclick = () => {
      state.pdfViewer.docked = !state.pdfViewer.docked;
      state.pdfViewer.minimized = false;
      state.pdfViewer.fullscreen = false;
      viewer.classList.remove("minimized", "fullscreen");
      const fsBtn = document.getElementById("btnPdfFullscreen");
      if (fsBtn) fsBtn.textContent = "⛶";
      viewer.classList.toggle("docked", state.pdfViewer.docked);
      document.body.classList.toggle("pdf-docked-open", state.pdfViewer.docked);
      if (!state.pdfViewer.docked) {
        viewer.style.left = "";
        viewer.style.top = "84px";
        viewer.style.right = "18px";
      }
      updatePdfDockBtnLabel();
    };
    document.getElementById("floatingPdfDocSelect").onchange = async (e) => {
      if (!e.target.value) return;
      state.pdfViewer.docId = e.target.value;
      state.pdfViewer.pageIndex = 0;
      await loadFloatingPdfPage();
    };
    document.getElementById("btnPdfPrevPage").onclick = async () => {
      if (state.pdfViewer.pageIndex <= 0) return;
      state.pdfViewer.pageIndex -= 1;
      await loadFloatingPdfPage();
    };
    document.getElementById("btnPdfNextPage").onclick = async () => {
      if (state.pdfViewer.pageIndex + 1 >= state.pdfViewer.pageCount) return;
      state.pdfViewer.pageIndex += 1;
      await loadFloatingPdfPage();
    };
    document.getElementById("btnPdfZoomOut").onclick = () => {
      state.pdfViewer.zoom = Math.max(0.5, +(state.pdfViewer.zoom - 0.25).toFixed(2));
      const stageEl = document.getElementById("floatingPdfStage");
      const zoomLbl = document.getElementById("floatingPdfZoomLbl");
      if (stageEl) stageEl.style.width = `${Math.round(state.pdfViewer.zoom * 100)}%`;
      if (zoomLbl) zoomLbl.textContent = `${Math.round(state.pdfViewer.zoom * 100)}%`;
    };
    document.getElementById("btnPdfZoomIn").onclick = async () => {
      state.pdfViewer.zoom = Math.min(2.5, +(state.pdfViewer.zoom + 0.25).toFixed(2));
      await loadFloatingPdfPage();
    };
    document.getElementById("btnPdfModePan")?.addEventListener("click", () => {
      state.pdfViewer.cursorMode = state.pdfViewer.cursorMode === "pan" ? "select" : "pan";
      if (state.pdfViewer.cursorMode === "pan") clearPdfBoxSelection();
      applyPdfCursorMode();
    });
    document.getElementById("floatingPdfCopyChip")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      const txt = state.pdfViewer.selectedBoxText || "";
      if (!txt) return;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(txt);
        }
      } catch (_err) {
        // Fallback below
      }
      try {
        await window.pywebview.api.set_clipboard_text(txt);
      } catch (_err2) {
        // Ignore if bridge unavailable
      }
      showToast(t("pdfTextCopiedMsg"));
      const chip = document.getElementById("floatingPdfCopyChip");
      if (chip) {
        chip.textContent = "✓";
        setTimeout(() => {
          if (state.pdfViewer.selectedBoxText) chip.textContent = t("pdfBoxCopyBtn");
        }, 900);
      }
    });
    document.getElementById("btnPdfSaveToPc")?.addEventListener("click", () => {
      if (state.pdfViewer.previewTarget) {
        if (state.pdfViewer.previewTarget === "waiver") {
          document.querySelector(".waiver-open-modal-btn")?.click();
        } else {
          triggerExport(state.pdfViewer.previewTarget);
        }
        return;
      }
      if (state.pdfViewer.docId) {
        saveDocumentToPc(state.pdfViewer.docId);
      }
    });

    // Spacebar pan shortcut (hold Space + drag, or quick tap Space to toggle Move) + Ctrl+C / Escape
    let spaceDownAt = 0;
    let didPanDuringSpace = false;
    let activePanState = null;

    const endActivePan = () => {
      if (!activePanState) return;
      activePanState = null;
      document.getElementById("floatingPdfBody")?.classList.remove("is-panning");
    };

    document.addEventListener("keydown", async (e) => {
      const pdfOpen = !viewer.classList.contains("hidden") && !viewer.classList.contains("minimized");
      if (!pdfOpen) return;
      const ae = document.activeElement;
      const inEditable = Boolean(
        ae &&
        (ae.tagName === "INPUT" ||
          ae.tagName === "TEXTAREA" ||
          ae.tagName === "SELECT" ||
          ae.isContentEditable)
      );
      if (e.code === "Space" && !inEditable && !e.ctrlKey && !e.altKey && !e.metaKey) {
        e.preventDefault();
        if (ae && ae.tagName === "BUTTON" && typeof ae.blur === "function") {
          ae.blur();
        }
        if (!state.pdfViewer.spacePanActive) {
          spaceDownAt = performance.now();
          didPanDuringSpace = false;
          state.pdfViewer.spacePanActive = true;
          applyPdfCursorMode();
        }
        return;
      }
      if (e.key === "Escape" && state.pdfViewer.selectedBoxText) {
        clearPdfBoxSelection();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && state.pdfViewer.selectedBoxText && !inEditable) {
        const domSel = window.getSelection ? window.getSelection().toString().trim() : "";
        if (!domSel) {
          e.preventDefault();
          const txt = state.pdfViewer.selectedBoxText;
          try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
              await navigator.clipboard.writeText(txt);
            }
          } catch (_err) {
            // Fallback below
          }
          try {
            await window.pywebview.api.set_clipboard_text(txt);
          } catch (_err2) {
            // Ignore
          }
          showToast(t("pdfTextCopiedMsg"));
        }
      }
    });
    document.addEventListener("keyup", (e) => {
      if (e.code === "Space" && state.pdfViewer.spacePanActive) {
        e.preventDefault();
        const heldMs = performance.now() - spaceDownAt;
        state.pdfViewer.spacePanActive = false;
        endActivePan();
        // Quick tap without dragging toggles Move mode (works reliably even on touchpads with palm rejection)
        if (!didPanDuringSpace && heldMs < 320) {
          state.pdfViewer.cursorMode = state.pdfViewer.cursorMode === "pan" ? "select" : "pan";
          if (state.pdfViewer.cursorMode === "pan") clearPdfBoxSelection();
        }
        didPanDuringSpace = false;
        applyPdfCursorMode();
      }
    });
    window.addEventListener("blur", () => {
      if (state.pdfViewer.spacePanActive) {
        state.pdfViewer.spacePanActive = false;
        didPanDuringSpace = false;
        endActivePan();
        applyPdfCursorMode();
      }
    });

    // Hand-tool drag-to-pan (left button in Move/Space mode, or middle wheel button anytime) & Geometric Blue Marquee Box Selection
    const bodyEl = document.getElementById("floatingPdfBody");
    const stageEl = document.getElementById("floatingPdfStage");
    const textLayerEl = document.getElementById("floatingPdfTextLayer");
    const marqueeEl = document.getElementById("floatingPdfMarquee");

    if (bodyEl) {
      bodyEl.addEventListener("pointerdown", (e) => {
        const isMiddle = e.button === 1;
        const isLeftPan = e.button === 0 && isPdfPanEffective();
        if (!isLeftPan && !isMiddle) return;
        e.preventDefault();
        activePanState = {
          x: e.clientX,
          y: e.clientY,
          sl: bodyEl.scrollLeft,
          st: bodyEl.scrollTop,
          fromSpace: Boolean(state.pdfViewer.spacePanActive),
        };
        if (state.pdfViewer.spacePanActive) didPanDuringSpace = true;
        bodyEl.classList.add("is-panning");
      });
      window.addEventListener("pointermove", (e) => {
        if (!activePanState) return;
        const dx = e.clientX - activePanState.x;
        const dy = e.clientY - activePanState.y;
        if (Math.abs(dx) > 2 || Math.abs(dy) > 2) {
          if (activePanState.fromSpace || state.pdfViewer.spacePanActive) {
            didPanDuringSpace = true;
          }
        }
        bodyEl.scrollLeft = activePanState.sl - dx;
        bodyEl.scrollTop = activePanState.st - dy;
      });
      window.addEventListener("pointerup", endActivePan);
      window.addEventListener("pointercancel", endActivePan);
    }

    if (stageEl && textLayerEl && marqueeEl) {
      let boxDrag = null;
      const computeHits = (rx0, ry0, rx1, ry1) => {
        const boxes = state.pdfViewer.textBoxes || [];
        const hits = [];
        for (let i = 0; i < boxes.length; i++) {
          const [bx, by, bw, bh] = boxes[i];
          const bx1 = bx + bw;
          const by1 = by + bh;
          const ox = Math.min(rx1, bx1) - Math.max(rx0, bx);
          const oy = Math.min(ry1, by1) - Math.max(ry0, by);
          if (ox <= 0 || oy <= 0) continue;
          const cx = bx + bw / 2;
          const cy = by + bh / 2;
          const centerInside = cx >= rx0 && cx <= rx1 && cy >= ry0 && cy <= ry1;
          const strongOverlap = oy >= bh * 0.28 && ox >= bw * 0.18;
          if (centerInside || strongOverlap) hits.push(i);
        }
        return hits;
      };

      stageEl.addEventListener("pointerdown", (e) => {
        if (isPdfPanEffective() || e.button !== 0) return;
        if (e.target.closest("#floatingPdfCopyChip")) return;
        if (!state.pdfViewer.hasTextLayer) return;
        const rect = stageEl.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        e.preventDefault();
        const sxPct = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
        const syPct = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
        boxDrag = {
          rect,
          startClientX: e.clientX,
          startClientY: e.clientY,
          sxPct,
          syPct,
          moved: false,
          hits: [],
          bounds: null,
        };
        const chip = document.getElementById("floatingPdfCopyChip");
        if (chip) chip.classList.add("hidden");
        stageEl.setPointerCapture(e.pointerId);
      });

      stageEl.addEventListener("pointermove", (e) => {
        if (!boxDrag) return;
        const dx = Math.abs(e.clientX - boxDrag.startClientX);
        const dy = Math.abs(e.clientY - boxDrag.startClientY);
        if (!boxDrag.moved && dx < 4 && dy < 4) return;
        boxDrag.moved = true;
        const { rect, sxPct, syPct } = boxDrag;
        const cxPct = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
        const cyPct = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
        const rx0 = Math.min(sxPct, cxPct);
        const ry0 = Math.min(syPct, cyPct);
        const rx1 = Math.max(sxPct, cxPct);
        const ry1 = Math.max(syPct, cyPct);
        marqueeEl.classList.remove("hidden");
        marqueeEl.style.left = `${rx0}%`;
        marqueeEl.style.top = `${ry0}%`;
        marqueeEl.style.width = `${rx1 - rx0}%`;
        marqueeEl.style.height = `${ry1 - ry0}%`;

        const hits = computeHits(rx0, ry0, rx1, ry1);
        boxDrag.hits = hits;
        boxDrag.bounds = { rx0, ry0, rx1, ry1 };
        const hitSet = new Set(hits);
        textLayerEl.querySelectorAll(".pdf-w").forEach((sp) => {
          const idx = Number(sp.dataset.idx);
          sp.classList.toggle("is-box-selected", hitSet.has(idx));
        });
      });

      const endBoxDrag = () => {
        if (!boxDrag) return;
        const drag = boxDrag;
        boxDrag = null;
        marqueeEl.classList.add("hidden");
        if (!drag.moved) {
          clearPdfBoxSelection();
          return;
        }
        const txt = buildPdfSelectedBoxText(drag.hits);
        if (!txt) {
          clearPdfBoxSelection();
          return;
        }
        state.pdfViewer.selectedBoxText = txt;
        const b = drag.bounds;
        positionPdfCopyChip(b.rx0, b.ry0, b.rx1, b.ry1);
      };
      stageEl.addEventListener("pointerup", endBoxDrag);
      stageEl.addEventListener("pointercancel", endBoxDrag);

      // Double-click any single word/number to select it instantly
      textLayerEl.addEventListener("dblclick", (e) => {
        if (isPdfPanEffective()) return;
        const sp = e.target.closest(".pdf-w");
        if (!sp) return;
        const idx = Number(sp.dataset.idx);
        const box = (state.pdfViewer.textBoxes || [])[idx];
        if (!box) return;
        clearPdfBoxSelection();
        sp.classList.add("is-box-selected");
        state.pdfViewer.selectedBoxText = String(box[5] || "").trim();
        if (state.pdfViewer.selectedBoxText) {
          positionPdfCopyChip(box[0], box[1], box[0] + box[2], box[1] + box[3]);
        }
      });
    }

    // Smart paste cleanup into numeric inputs (allows pasting "$52,544.60" or "52,544.60" cleanly)
    document.getElementById("workspace")?.addEventListener("paste", (e) => {
      const inp = e.target;
      if (!inp || inp.tagName !== "INPUT" || inp.type !== "number") return;
      const raw = (e.clipboardData && e.clipboardData.getData("text")) || "";
      if (!raw || !/[$,\s]/.test(raw)) return;
      const cleaned = raw.replace(/[$,\s]/g, "");
      if (/^-?\d*\.?\d+$/.test(cleaned)) {
        e.preventDefault();
        inp.value = cleaned;
        inp.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });

    // Dragging in floating mode
    let dragState = null;
    header.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button") || state.pdfViewer.docked || state.pdfViewer.fullscreen) return;
      const rect = viewer.getBoundingClientRect();
      dragState = { dx: e.clientX - rect.left, dy: e.clientY - rect.top };
      header.setPointerCapture(e.pointerId);
    });
    header.addEventListener("pointermove", (e) => {
      if (!dragState) return;
      const maxX = Math.max(8, window.innerWidth - viewer.offsetWidth - 8);
      const maxY = Math.max(8, window.innerHeight - 48);
      const nextX = Math.min(maxX, Math.max(8, e.clientX - dragState.dx));
      const nextY = Math.min(maxY, Math.max(8, e.clientY - dragState.dy));
      viewer.style.left = `${nextX}px`;
      viewer.style.top = `${nextY}px`;
      viewer.style.right = "auto";
    });
    const endDrag = () => { dragState = null; };
    header.addEventListener("pointerup", endDrag);
    header.addEventListener("pointercancel", endDrag);
  }

  function initCustomContextMenu() {
    const menu = document.getElementById("appContextMenu");
    if (!menu) return;
    let ctxTarget = null;
    let ctxKind = null; // "pdf" | "input" | "editable"
    let ctxPdfText = "";
    let ctxSavedRange = null;
    let lastCopiedFallback = "";

    const hideMenu = () => {
      menu.classList.add("hidden");
      ctxTarget = null;
      ctxKind = null;
      ctxPdfText = "";
      ctxSavedRange = null;
    };

    const writeClipboard = async (txt) => {
      const val = String(txt || "");
      if (!val) return;
      lastCopiedFallback = val;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(val);
        }
      } catch (_err2) {
        // Ignore DOM fallback
      }
      try {
        await window.pywebview.api.set_clipboard_text(val);
      } catch (_err) {
        // Ignore if bridge unavailable
      }
    };

    const readClipboard = async () => {
      try {
        const res = await window.pywebview.api.get_clipboard_text();
        if (res && res.ok && res.text) return res.text;
      } catch (_err) {
        // Fallback below
      }
      try {
        if (navigator.clipboard && navigator.clipboard.readText) {
          const domTxt = await navigator.clipboard.readText();
          if (domTxt) return domTxt;
        }
      } catch (_err2) {
        // Unavailable
      }
      return lastCopiedFallback || "";
    };

    const showMenuAt = (x, y, showActions) => {
      menu.querySelectorAll(".ctx-menu-item").forEach((btn) => {
        const act = btn.dataset.ctxAction;
        const cfg = showActions[act];
        if (!cfg || !cfg.visible) {
          btn.classList.add("hidden");
        } else {
          btn.classList.remove("hidden");
          btn.disabled = Boolean(cfg.disabled);
        }
      });
      menu.classList.remove("hidden");
      const mw = menu.offsetWidth || 180;
      const mh = menu.offsetHeight || 120;
      const clampedX = Math.max(8, Math.min(window.innerWidth - mw - 8, x));
      const clampedY = Math.max(8, Math.min(window.innerHeight - mh - 8, y));
      menu.style.left = `${clampedX}px`;
      menu.style.top = `${clampedY}px`;
    };

    // Prevent clicking menu buttons from clearing PDF text selection
    menu.addEventListener("mousedown", (e) => {
      e.preventDefault();
    });

    document.addEventListener("contextmenu", (e) => {
      const pdfLayer = e.target.closest("#floatingPdfTextLayer, #floatingPdfBody, #floatingPdfStage");
      if (pdfLayer && !isPdfPanEffective()) {
        e.preventDefault();
        let selStr = (state.pdfViewer.selectedBoxText || "").trim();
        if (!selStr) {
          const sp = e.target.closest(".pdf-w");
          if (sp) {
            const idx = Number(sp.dataset.idx);
            const box = (state.pdfViewer.textBoxes || [])[idx];
            if (box && box[5]) {
              clearPdfBoxSelection();
              sp.classList.add("is-box-selected");
              selStr = String(box[5]).trim();
              state.pdfViewer.selectedBoxText = selStr;
              positionPdfCopyChip(box[0], box[1], box[0] + box[2], box[1] + box[3]);
            }
          }
        }
        if (!selStr) {
          hideMenu();
          return;
        }
        ctxKind = "pdf";
        ctxTarget = pdfLayer;
        ctxPdfText = selStr;
        showMenuAt(e.clientX, e.clientY, {
          copy: { visible: true, disabled: false },
          cut: { visible: false },
          paste: { visible: false },
          select_all: { visible: false },
        });
        return;
      }

      const inp = e.target.closest("input, textarea");
      if (inp && !["checkbox", "radio", "date", "file", "button", "submit"].includes(inp.type)) {
        e.preventDefault();
        ctxKind = "input";
        ctxTarget = inp;
        const isPassword = inp.type === "password";
        const hasVal = Boolean(inp.value);
        let hasSel = false;
        try {
          hasSel = typeof inp.selectionStart === "number" && inp.selectionEnd > inp.selectionStart;
        } catch (_err) {
          hasSel = hasVal;
        }
        showMenuAt(e.clientX, e.clientY, {
          copy: { visible: true, disabled: isPassword || (!hasSel && !hasVal) },
          cut: { visible: true, disabled: isPassword || inp.readOnly || (!hasSel && !hasVal) },
          paste: { visible: true, disabled: inp.readOnly },
          select_all: { visible: true, disabled: !hasVal },
        });
        return;
      }

      let editable = e.target.closest("[contenteditable='true']");
      if (!editable && e.target.closest("#tdxCanvas")) {
        const activeBlk = document.querySelector("#tdxBlocks .tdx-block.active [contenteditable='true']");
        const allEds = document.querySelectorAll("#tdxBlocks [contenteditable='true']");
        editable = activeBlk || (allEds.length ? allEds[allEds.length - 1] : null);
      }
      if (editable) {
        e.preventDefault();
        ctxKind = "editable";
        ctxTarget = editable;
        ctxSavedRange = null;
        const sel = window.getSelection();
        let hasSel = false;
        if (sel && sel.rangeCount > 0) {
          const r = sel.getRangeAt(0);
          if (editable.contains(r.commonAncestorContainer)) {
            ctxSavedRange = r.cloneRange();
            hasSel = !r.collapsed && Boolean(sel.toString());
          }
        }
        const hasVal = Boolean((editable.textContent || "").trim());
        showMenuAt(e.clientX, e.clientY, {
          copy: { visible: true, disabled: !hasSel && !hasVal },
          cut: { visible: true, disabled: !hasSel && !hasVal },
          paste: { visible: true, disabled: false },
          select_all: { visible: true, disabled: !hasVal },
        });
        return;
      }

      hideMenu();
    });

    menu.addEventListener("click", async (e) => {
      const btn = e.target.closest(".ctx-menu-item");
      if (!btn || btn.disabled) return;
      const act = btn.dataset.ctxAction;
      const target = ctxTarget;
      const kind = ctxKind;
      const pdfText = ctxPdfText;
      const savedRange = ctxSavedRange;
      hideMenu();

      if (kind === "pdf" && act === "copy") {
        await writeClipboard(pdfText);
        showToast(t("pdfTextCopiedMsg"));
        return;
      }

      if (kind === "editable" && target) {
        target.focus();
        const sel = window.getSelection();
        if (act === "select_all") {
          const range = document.createRange();
          range.selectNodeContents(target);
          if (sel) {
            sel.removeAllRanges();
            sel.addRange(range);
          }
          return;
        }
        if (savedRange && sel) {
          try {
            sel.removeAllRanges();
            sel.addRange(savedRange);
          } catch (_) {}
        }
        if (act === "copy" || act === "cut") {
          let selected = sel ? sel.toString() : "";
          const hadSelection = Boolean(selected);
          if (!selected) selected = target.textContent || "";
          await writeClipboard(selected);
          if (act === "cut") {
            if (hadSelection) {
              if (!document.execCommand("delete", false, null) && sel && sel.rangeCount > 0) {
                sel.getRangeAt(0).deleteContents();
              }
            } else {
              target.textContent = "";
            }
            target.dispatchEvent(new Event("input", { bubbles: true }));
          } else {
            showToast(t("pdfTextCopiedMsg"));
          }
          return;
        }
        if (act === "paste") {
          const clip = await readClipboard();
          if (!clip) return;
          if (target.closest("#tdxBlocks") && typeof window.recordTdxUndoNow === "function") {
            window.recordTdxUndoNow();
          }
          const clean = clip.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
          if (!savedRange && sel) {
            const range = document.createRange();
            range.selectNodeContents(target);
            range.collapse(false);
            sel.removeAllRanges();
            sel.addRange(range);
          }
          if (!document.execCommand("insertText", false, clean)) {
            if (sel && sel.rangeCount > 0) {
              const range = sel.getRangeAt(0);
              range.deleteContents();
              const node = document.createTextNode(clean);
              range.insertNode(node);
              range.setStartAfter(node);
              range.collapse(true);
              sel.removeAllRanges();
              sel.addRange(range);
            } else {
              target.textContent = (target.textContent || "") + clean;
            }
          }
          target.dispatchEvent(new Event("input", { bubbles: true }));
          if (target.closest("#tdxBlocks") && typeof window.recordTdxUndoNow === "function") {
            window.recordTdxUndoNow();
          }
          return;
        }
      }

      if (kind === "input" && target) {
        target.focus();
        if (act === "select_all") {
          target.select();
          return;
        }
        if (act === "copy" || act === "cut") {
          let selected = "";
          let s = 0;
          let end = target.value.length;
          try {
            if (typeof target.selectionStart === "number") {
              s = target.selectionStart;
              end = target.selectionEnd;
              selected = end > s ? target.value.slice(s, end) : target.value;
            } else {
              selected = target.value;
            }
          } catch (_err) {
            selected = target.value;
          }
          await writeClipboard(selected);
          if (act === "cut" && !target.readOnly) {
            if (typeof target.selectionStart === "number" && end > s) {
              target.value = target.value.slice(0, s) + target.value.slice(end);
              target.setSelectionRange(s, s);
            } else {
              target.value = "";
            }
            target.dispatchEvent(new Event("input", { bubbles: true }));
          } else {
            showToast(t("pdfTextCopiedMsg"));
          }
          return;
        }
        if (act === "paste" && !target.readOnly) {
          const clip = await readClipboard();
          if (!clip) return;
          if (target.type === "number") {
            const cleaned = clip.replace(/[$,\s]/g, "");
            if (/^-?\d*\.?\d+$/.test(cleaned)) {
              target.value = cleaned;
              target.dispatchEvent(new Event("input", { bubbles: true }));
            }
          } else {
            try {
              if (typeof target.selectionStart === "number") {
                const s = target.selectionStart;
                const end = target.selectionEnd;
                target.value = target.value.slice(0, s) + clip + target.value.slice(end);
                const caret = s + clip.length;
                target.setSelectionRange(caret, caret);
              } else {
                target.value = clip;
              }
            } catch (_err) {
              target.value = clip;
            }
            target.dispatchEvent(new Event("input", { bubbles: true }));
          }
        }
      }
    });

    document.addEventListener("mousedown", (e) => {
      if (!e.target.closest("#appContextMenu")) hideMenu();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (!menu.classList.contains("hidden")) {
        hideMenu();
        return;
      }
      if (toolsMenu && !toolsMenu.classList.contains("hidden")) {
        closeToolsMenu();
        return;
      }
      const tdxLinkEl = document.getElementById("tdxLinkBar");
      if (tdxLinkEl && !tdxLinkEl.classList.contains("hidden")) {
        tdxLinkEl.classList.add("hidden");
        return;
      }
      const tdxSpellHoverEl = document.getElementById("tdxSpellHoverCard");
      if (tdxSpellHoverEl && !tdxSpellHoverEl.classList.contains("hidden")) {
        tdxSpellHoverEl.classList.add("hidden");
        return;
      }
      const tdxRecentsEl = document.getElementById("tdxRecentsPopover");
      if (tdxRecentsEl && !tdxRecentsEl.classList.contains("hidden")) {
        tdxRecentsEl.classList.add("hidden");
        document.getElementById("btnTdxRecentsToggle")?.setAttribute("aria-expanded", "false");
        return;
      }
      const openModal = [
        "tdxPdfViewerModal",
        "confirmDeleteModal",
        "packetWarningModal",
        "pdfPickerModal",
        "extractModal",
        "waiverModal",
        "irsPaymentModal",
        "newProfileModal",
        "settingsModal",
        "guideModal",
        "faqModal",
      ].find((id) => {
        const m = document.getElementById(id);
        return m && !m.classList.contains("hidden");
      });
      if (openModal) {
        document.getElementById(openModal)?.classList.add("hidden");
        return;
      }
      const pdfV = document.getElementById("floatingPdfViewer");
      if (pdfV && !pdfV.classList.contains("hidden")) {
        if (state.pdfViewer.fullscreen) {
          state.pdfViewer.fullscreen = false;
          pdfV.classList.remove("fullscreen");
          if (state.pdfViewer.docked) document.body.classList.add("pdf-docked-open");
          const fsBtn = document.getElementById("btnPdfFullscreen");
          if (fsBtn) fsBtn.textContent = "⛶";
        } else {
          closeFloatingPdfViewer();
        }
      }
    });
    window.addEventListener("blur", hideMenu);
  }

  window.addEventListener("pywebviewready", initApp);
})();
