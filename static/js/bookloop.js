/* Small helpers for the BookLoop pages. Each part runs only where it is needed. */
(() => {
    const all = (selector, root = document) => [...root.querySelectorAll(selector)];
    const one = (selector, root = document) => root.querySelector(selector);

    // Messages: close button, and success messages leave by themselves.
    all(".bl-toast").forEach(toast => {
        one("[data-close]", toast).addEventListener("click", () => toast.remove());
        if (!toast.classList.contains("bl-toast-error")) setTimeout(() => toast.remove(), 7000);
    });

    // Account menu: close on a click outside or on Escape.
    const menu = one(".bl-menu");
    if (menu) {
        document.addEventListener("click", e => { if (!menu.contains(e.target)) menu.open = false; });
        document.addEventListener("keydown", e => { if (e.key === "Escape") menu.open = false; });
    }

    // Ask before actions that cannot be undone.
    all("form[data-confirm]").forEach(form => {
        form.addEventListener("submit", e => { if (!confirm(form.dataset.confirm)) e.preventDefault(); });
    });

    // Home: pick a book from the shelf.
    const card = one("[data-shelf-card]");
    all("[data-spine]").forEach((spine, index, spines) => {
        spine.addEventListener("click", () => {
            spines.forEach(other => other.setAttribute("aria-pressed", other === spine));
            for (const key of ["title", "author", "price", "condition"]) one(`[data-${key}]`, card).textContent = spine.dataset[key];
            one("a", card).href = spine.dataset.url;
        });
    });

    // Book page: change the big picture.
    const big = one("[data-big]");
    all("[data-photo]").forEach((button, index, buttons) => {
        button.addEventListener("click", () => {
            buttons.forEach(other => other.setAttribute("aria-pressed", other === button));
            big.replaceChildren(button.firstElementChild.cloneNode(true));
        });
    });

    // Sell a book: existing or new book, and a cover that changes while typing.
    const sell = one("[data-sell]");
    if (sell) {
        const parts = { existing: one("[data-existing]"), new: one("[data-new]") };
        const title = one("[data-preview-title]"), author = one("[data-preview-author]");
        const field = name => sell.querySelector(`[name="${name}"]`);
        const update = () => {
            const choice = sell.elements.book_choice.value;
            for (const key in parts) {
                parts[key].hidden = key !== choice;
                all("input, select, textarea", parts[key]).forEach(el => { el.disabled = key !== choice; });
            }
            const picked = field("book");
            const name = choice === "new" ? field("title").value.trim() : picked.value ? picked.selectedOptions[0].text : "";
            title.textContent = name || "Your book";
            const longest = Math.max(...title.textContent.split(/\s+/).map(w => w.length));
            title.style.fontSize = Math.min(title.textContent.length > 60 ? 10 : title.textContent.length > 26 ? 14 : 18, 200 / longest) + "cqw";
            author.textContent = choice === "new" ? field("authors").value : "";
            const price = parseFloat(field("price").value);
            one("[data-preview-price]").textContent = Number.isFinite(price) ? `${Number.isInteger(price) ? price : price.toFixed(2)} €` : "0 €";
            const condition = field("book_condition");
            one("[data-preview-condition]").textContent = condition.value ? condition.selectedOptions[0].text : "";
        };
        sell.addEventListener("input", update);
        sell.addEventListener("change", update);
        update();
    }

    // Orders: show all, buying or selling.
    const tabs = all("[data-show]");
    tabs.forEach(tab => tab.addEventListener("click", () => {
        tabs.forEach(other => other.setAttribute("aria-pressed", other === tab));
        let shown = 0;
        all("[data-kind]").forEach(row => {
            row.hidden = tab.dataset.show !== "all" && row.dataset.kind !== tab.dataset.show;
            if (!row.hidden) shown++;
        });
        const none = one("[data-none]");
        if (none) none.hidden = shown > 0;
    }));

    // Order: time left to confirm.
    const timer = one("[data-deadline]");
    if (timer) {
        const end = new Date(timer.dataset.deadline).getTime();
        const pad = n => String(n).padStart(2, "0");
        const tick = () => {
            const s = Math.max(0, Math.floor((end - Date.now()) / 1000));
            timer.textContent = `${Math.floor(s / 3600)}:${pad(Math.floor(s / 60) % 60)}:${pad(s % 60)}`;
        };
        tick();
        setInterval(tick, 1000);
    }

    // Chat: start at the newest message. Enter sends, Shift+Enter makes a new line.
    const log = one("[data-log]");
    if (log) log.scrollTop = log.scrollHeight;
    const text = one("[data-chat] textarea");
    if (text) {
        text.rows = 1;
        text.addEventListener("input", () => { text.style.height = "auto"; text.style.height = text.scrollHeight + 4 + "px"; });
        text.addEventListener("keydown", e => {
            if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (text.value.trim()) text.form.requestSubmit(); }
        });
    }

    // Registration: fill in the library card while typing.
    const join = one("[data-join]");
    if (join) {
        const value = name => (join.elements[name]?.value || "").trim();
        const fill = () => {
            const uni = join.elements.university;
            one("[data-card-name]").textContent = `${value("first_name")} ${value("last_name")}`.trim() || "Your name";
            one("[data-card-uni]").textContent = uni && uni.value ? uni.selectedOptions[0].text : "";
            one("[data-card-index]").textContent = value("student_index");
            const p = join.elements.password1.value;
            const score = p ? Math.max(1, (p.length >= 8) + (p.length >= 12) + /\d/.test(p) + /[^a-zA-Z0-9]/.test(p)) : 0;
            all(".bl-strength i").forEach((bar, i) => { bar.style.background = i < score ? (score < 2 ? "#d6331f" : score < 4 ? "#ffc22e" : "#0c6b69") : ""; });
        };
        join.addEventListener("input", fill);
        fill();
    }

    // Home: show the subjects of one area.
    const areas = all("[data-area]");
    areas.forEach(button => button.addEventListener("click", () => {
        areas.forEach(other => other.setAttribute("aria-pressed", other === button));
        const area = button.dataset.area;
        all("[data-in]").forEach(tile => { tile.hidden = area ? tile.dataset.in !== area : !("popular" in tile.dataset); });
    }));

    // Sell a book: a subject list with search, made from the normal select.
    const subjects = one("[data-subjects]");
    if (subjects) {
        const select = one("select", subjects), label = one("label", subjects), suggest = one("[data-suggest]");
        const options = all("option", select).filter(option => option.value);
        const other = options.find(option => option.text.startsWith("It doesn't fit"));
        const make = (tag, className, text = "") => Object.assign(document.createElement(tag), { className, textContent: text });

        const search = make("input", "bl-input");
        Object.assign(search, { type: "search", id: "find-subject", placeholder: "Find a subject", autocomplete: "off" });
        label.htmlFor = search.id;
        const list = make("div", "bl-pick");
        const none = make("p", "bl-help", "No subject with that name. Pick “It doesn't fit any of these”.");
        const buttons = new Map();
        const addButton = (option, parent) => {
            const button = make("button", "bl-chip", option.text);
            button.type = "button";
            button.addEventListener("click", () => { select.value = option.value; select.dispatchEvent(new Event("change", { bubbles: true })); });
            buttons.set(option, button);
            parent.append(button);
        };
        all("optgroup", select).forEach(group => {
            const inside = all("option", group).filter(option => option !== other);
            if (!inside.length) return;
            const box = make("div", "bl-pick-area");
            box.append(make("strong", "", group.label));
            inside.forEach(option => addButton(option, box));
            list.append(box);
        });
        const last = make("div", "");
        if (other) { addButton(other, last); buttons.get(other).classList.add("bl-chip-dashed"); }
        select.classList.add("bl-pick-select");
        select.tabIndex = -1;
        select.after(search, list, none, last);

        const filter = () => {
            const query = search.value.trim().toLowerCase();
            const found = [];
            all(".bl-pick-area", list).forEach(box => {
                const wholeArea = box.firstChild.textContent.toLowerCase().includes(query);
                let shown = 0;
                all("button", box).forEach(button => {
                    button.hidden = !wholeArea && !button.textContent.toLowerCase().includes(query);
                    if (!button.hidden) { shown++; found.push(button); }
                });
                box.hidden = !shown;
            });
            list.hidden = !found.length;
            none.hidden = found.length > 0;
            return found;
        };
        search.addEventListener("input", filter);
        search.addEventListener("keydown", e => {
            if (e.key !== "Enter") return;
            e.preventDefault();
            const found = filter();
            if (search.value.trim() && found.length) found[0].click();
        });

        // The preview gets the drawing and the name of the subject.
        const data = JSON.parse(one("#preview-data").textContent);
        const tag = one("[data-preview-subject]");
        const show = () => {
            const isNew = sell.elements.book_choice.value === "new";
            const id = isNew ? select.value : String(data.books[sell.elements.book.value] ?? "");
            const option = options.find(item => item.value === id);
            buttons.forEach((button, item) => button.setAttribute("aria-pressed", item.value === select.value));
            suggest.hidden = !other || select.value !== other.value;
            all("[data-motif]").forEach(drawing => { drawing.toggleAttribute("hidden", drawing.dataset.motif !== (data.motifs[id] || "dots")); });
            tag.hidden = !option;
            tag.textContent = !option ? "" : option === other ? "Other subjects" : option.text;
        };
        sell.addEventListener("change", show);
        filter();
        show();
    }
})();