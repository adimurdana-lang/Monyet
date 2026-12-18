/*
 * SiPawang Bali - Dropdown kustom untuk semua <select class="form-select">.
 * Atribut data-selalu-kirim: opsi kosong disembunyikan dan event "change" tetap
 * dikirim walau pilihan yang sama ditekan lagi (dipakai pemilih lokasi & tambah barang).
 */
const customSelectMap = new WeakMap();
let customSelectGlobalBound = false;

function closeAllCustomSelects(exceptWrap) {
    document.querySelectorAll(".cselect.is-open").forEach((wrap) => {
        if (wrap === exceptWrap) return;
        wrap.classList.remove("is-open", "open-up");
        const trig = wrap.querySelector(".cselect-trigger");
        const menu = wrap.querySelector(".cselect-menu");
        if (trig) trig.setAttribute("aria-expanded", "false");
        if (menu) menu.setAttribute("aria-hidden", "true");
    });
}

function refreshCustomSelect(select) {
    const ref = customSelectMap.get(select);
    if (!ref) return;
    const { wrap, triggerMain, valueEl, menu } = ref;
    const selectedOpt = select.options[select.selectedIndex];
    const hasVal = Boolean(select.value);

    wrap.classList.toggle("is-placeholder", !hasVal);
    if (hasVal) {
        wrap.classList.remove("has-error");
    }

    const existingDot = triggerMain.querySelector(".color-dot");
    if (existingDot) existingDot.remove();

    if (hasVal && selectedOpt && selectedOpt.dataset.slug) {
        const dot = document.createElement("i");
        dot.className = `color-dot dot-${selectedOpt.dataset.slug}`;
        dot.setAttribute("aria-hidden", "true");
        triggerMain.insertBefore(dot, valueEl);
    }

    valueEl.textContent = selectedOpt ? selectedOpt.textContent : "";

    menu.querySelectorAll(".cselect-option").forEach((btn) => {
        const isSel = btn.dataset.value === select.value;
        btn.classList.toggle("is-selected", isSel);
        btn.setAttribute("aria-selected", String(isSel));
    });
}

function buildCustomSelectMenu(select, menu, wrap, trigger) {
    menu.innerHTML = "";
    const skipEmptyOption = select.required || "selaluKirim" in select.dataset;

    const appendOptionBtn = (opt) => {
        if (skipEmptyOption && !opt.value) return;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "cselect-option";
        btn.setAttribute("role", "option");
        btn.dataset.value = opt.value;
        btn.setAttribute("aria-selected", String(opt.value === select.value));
        if (opt.value === select.value) btn.classList.add("is-selected");

        const lblWrap = document.createElement("span");
        lblWrap.className = "cselect-option-label";

        if (opt.dataset.slug) {
            const dot = document.createElement("i");
            dot.className = `color-dot dot-${opt.dataset.slug}`;
            dot.setAttribute("aria-hidden", "true");
            lblWrap.appendChild(dot);
        }

        const txt = document.createElement("span");
        txt.textContent = opt.textContent;
        lblWrap.appendChild(txt);

        const check = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        check.setAttribute("viewBox", "0 0 24 24");
        check.setAttribute("fill", "none");
        check.setAttribute("stroke", "currentColor");
        check.setAttribute("stroke-width", "2.4");
        check.setAttribute("stroke-linecap", "round");
        check.setAttribute("stroke-linejoin", "round");
        check.setAttribute("aria-hidden", "true");
        check.classList.add("cselect-check");
        const poly = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
        poly.setAttribute("points", "20 6 9 17 4 12");
        check.appendChild(poly);

        btn.appendChild(lblWrap);
        btn.appendChild(check);

        btn.addEventListener("click", () => {
            const prev = select.value;
            select.value = opt.value;
            refreshCustomSelect(select);
            closeAllCustomSelects(null);
            trigger.focus();
            if (prev !== select.value || "selaluKirim" in select.dataset) {
                select.dispatchEvent(new Event("change", { bubbles: true }));
            }
        });

        menu.appendChild(btn);
    };

    Array.from(select.children).forEach((child) => {
        if (child.tagName === "OPTGROUP") {
            const grp = document.createElement("div");
            grp.className = "cselect-group-label";
            grp.textContent = child.label;
            menu.appendChild(grp);
            Array.from(child.children).forEach((opt) => {
                if (opt.tagName === "OPTION") appendOptionBtn(opt);
            });
        } else if (child.tagName === "OPTION") {
            appendOptionBtn(child);
        }
    });
}

function initCustomSelects() {
    document.querySelectorAll("select.form-select").forEach((select) => {
        if (customSelectMap.has(select)) return;

        const wrap = document.createElement("div");
        wrap.className = "cselect";
        if (select.classList.contains("is-secondary")) {
            wrap.classList.add("is-secondary");
        }

        select.parentNode.insertBefore(wrap, select);
        wrap.appendChild(select);
        select.classList.add("cselect-native");
        select.setAttribute("tabindex", "-1");
        select.setAttribute("aria-hidden", "true");

        const trigger = document.createElement("button");
        trigger.type = "button";
        trigger.className = "cselect-trigger";
        trigger.setAttribute("aria-haspopup", "listbox");
        trigger.setAttribute("aria-expanded", "false");
        if (select.getAttribute("aria-label")) {
            trigger.setAttribute("aria-label", select.getAttribute("aria-label"));
        } else if (select.id) {
            const lbl = document.querySelector(`label[for="${CSS.escape(select.id)}"]`);
            if (lbl) {
                if (!lbl.id) lbl.id = `lbl-${select.id}`;
                trigger.setAttribute("aria-labelledby", lbl.id);
                lbl.addEventListener("click", (e) => {
                    e.preventDefault();
                    trigger.focus();
                    if (!wrap.classList.contains("is-open")) {
                        openMenu();
                    }
                });
            }
        }

        const triggerMain = document.createElement("span");
        triggerMain.className = "cselect-trigger-main";

        const valueEl = document.createElement("span");
        valueEl.className = "cselect-value";
        triggerMain.appendChild(valueEl);

        const chev = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        chev.setAttribute("viewBox", "0 0 24 24");
        chev.setAttribute("fill", "none");
        chev.setAttribute("stroke", "currentColor");
        chev.setAttribute("stroke-width", "2");
        chev.setAttribute("stroke-linecap", "round");
        chev.setAttribute("stroke-linejoin", "round");
        chev.setAttribute("aria-hidden", "true");
        chev.classList.add("cselect-chevron");
        const chevPoly = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
        chevPoly.setAttribute("points", "6 9 12 15 18 9");
        chev.appendChild(chevPoly);

        trigger.appendChild(triggerMain);
        trigger.appendChild(chev);

        const menu = document.createElement("div");
        menu.className = "cselect-menu";
        menu.setAttribute("role", "listbox");
        menu.setAttribute("aria-hidden", "true");

        wrap.appendChild(trigger);
        wrap.appendChild(menu);

        customSelectMap.set(select, { wrap, trigger, triggerMain, valueEl, menu });
        buildCustomSelectMenu(select, menu, wrap, trigger);
        refreshCustomSelect(select);

        const openMenu = () => {
            closeAllCustomSelects(wrap);
            const rect = trigger.getBoundingClientRect();
            const spaceBelow = window.innerHeight - rect.bottom;
            const spaceAbove = rect.top;
            wrap.classList.toggle("open-up", spaceBelow < 240 && spaceAbove > spaceBelow);
            wrap.classList.add("is-open");
            trigger.setAttribute("aria-expanded", "true");
            menu.setAttribute("aria-hidden", "false");
            const activeOpt = menu.querySelector(".cselect-option.is-selected") || menu.querySelector(".cselect-option");
            menu.querySelectorAll(".cselect-option.is-focused").forEach((el) => el.classList.remove("is-focused"));
            if (activeOpt) {
                activeOpt.classList.add("is-focused");
                activeOpt.scrollIntoView({ block: "nearest" });
            }
        };

        trigger.addEventListener("click", () => {
            if (wrap.classList.contains("is-open")) {
                closeAllCustomSelects(null);
            } else {
                openMenu();
            }
        });

        trigger.addEventListener("keydown", (e) => {
            const opts = Array.from(menu.querySelectorAll(".cselect-option"));
            if (!opts.length) return;

            if (e.key === "Escape") {
                if (wrap.classList.contains("is-open")) {
                    e.preventDefault();
                    closeAllCustomSelects(null);
                }
                return;
            }

            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                if (!wrap.classList.contains("is-open")) {
                    openMenu();
                    return;
                }
                const currIdx = opts.findIndex((o) => o.classList.contains("is-focused"));
                const delta = e.key === "ArrowDown" ? 1 : -1;
                const nextIdx = currIdx === -1 ? 0 : (currIdx + delta + opts.length) % opts.length;
                opts.forEach((o) => o.classList.remove("is-focused"));
                opts[nextIdx].classList.add("is-focused");
                opts[nextIdx].scrollIntoView({ block: "nearest" });
                return;
            }

            if ((e.key === "Enter" || e.key === " ") && wrap.classList.contains("is-open")) {
                e.preventDefault();
                const focused = menu.querySelector(".cselect-option.is-focused");
                if (focused) focused.click();
            }
        });

        select.addEventListener("change", () => refreshCustomSelect(select));
    });

    if (!customSelectGlobalBound) {
        customSelectGlobalBound = true;
        document.addEventListener("click", (e) => {
            if (!e.target.closest(".cselect")) {
                closeAllCustomSelects(null);
            }
        });

        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape") {
                closeAllCustomSelects(null);
            }
        });
    }
}
