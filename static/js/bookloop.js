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

    // Browse: the books change as soon as a filter changes, without a new page.
    const browse = one("[data-browse]");
    if (browse) {
        const box = one("[data-filter-box]"), form = one("#filters");
        if (matchMedia("(max-width: 700px)").matches) box.open = false;
        let request, timer;

        const load = async (url, { parts = ["count", "done", "results", "bars"], push = true } = {}) => {
            clearTimeout(timer);
            request?.abort();
            request = new AbortController();
            const { signal } = request;
            browse.classList.add("bl-loading");
            try {
                const response = await fetch(url, { signal });
                if (!response.ok) throw new Error(response.status);
                const page = new DOMParser().parseFromString(await response.text(), "text/html");
                if (signal.aborted) return;
                for (const part of parts) one(`[data-live=${part}]`).replaceChildren(...one(`[data-live=${part}]`, page).childNodes);
                if (parts.includes("filters")) for (const name of ["q", "sort"]) form.elements[name].value = page.querySelector(`[name=${name}]`).value;
                if (push) history.pushState(null, "", url);
                browse.classList.remove("bl-loading");
            } catch (error) {
                if (error.name !== "AbortError") location.href = url;
            }
        };
        const loadForm = () => {
            const values = [...new FormData(form)].filter(([name, value]) => value.trim() && !(name === "sort" && value === "new"));
            load(`${location.pathname}?${new URLSearchParams(values)}`);
        };
        const loadSoon = () => { clearTimeout(timer); timer = setTimeout(loadForm, 400); };
        const everything = ["count", "done", "results", "filters"];

        form.addEventListener("submit", e => { e.preventDefault(); loadForm(); });
        browse.addEventListener("input", e => {
            const field = e.target;
            if (field.matches("[data-find]")) {
                const query = field.value.trim().toLowerCase();
                let found = 0;
                all("[data-group]", form).forEach(group => {
                    const rows = all(".bl-check", group);
                    const fits = row => one("span", row).textContent.toLowerCase().includes(query);
                    const whole = fits(rows[0]);
                    rows.forEach((row, i) => { row.hidden = i > 0 && !whole && !fits(row); });
                    group.hidden = !whole && !rows.slice(1).some(fits);
                    if (!group.hidden) found++;
                });
                one("[data-find-none]").hidden = found > 0;
            } else if (field.matches("[data-range]")) {
                form.elements.max.value = field.value === field.max ? "" : field.value;
                loadSoon();
            } else if (["q", "min", "max"].includes(field.name)) {
                if (field.name === "max") one("[data-range]").value = field.value || one("[data-range]").max;
                loadSoon();
            }
        });
        browse.addEventListener("change", e => {
            const field = e.target;
            if (field.name === "category" && field.checked) {
                // A whole area, or some of its subjects.
                const whole = field.matches("[data-whole]");
                all("input", field.closest("[data-group]")).forEach(other => { if (other !== field && (whole || other.matches("[data-whole]"))) other.checked = false; });
            }
            if (field.matches("[type=checkbox], select")) loadForm();
        });
        one("[data-done]").addEventListener("click", () => {
            box.open = false;
            one(".bl-results").scrollIntoView({ block: "start" });
        });
        browse.addEventListener("click", e => {
            const link = e.target.closest("[data-load]");
            if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;
            e.preventDefault();
            load(link.href, { parts: everything });
            if (link.dataset.load === "top") one(".bl-results").scrollIntoView({ block: "start" });
        });
        addEventListener("popstate", () => load(location.href, { parts: everything, push: false }));
    }

    // Book page: similar books by author, subject and so on.
    const kinds = all("[data-similar]");
    kinds.forEach(button => button.addEventListener("click", () => {
        kinds.forEach(other => other.setAttribute("aria-pressed", other === button));
        all("[data-similar-books]").forEach(row => { row.hidden = row.dataset.similarBooks !== button.dataset.similar; });
    }));

    // Hearts and the saved shelf. Without JavaScript the same forms open a new page.
    const showCount = count => {
        const badge = one("[data-saved-count]");
        badge.textContent = count;
        badge.hidden = !count;
        badge.classList.remove("pop");
        void badge.offsetWidth; // starts the animation again
        badge.classList.add("pop");
    };
    const sendSaved = async (form, saved) => {
        const data = new FormData(form);
        data.set("saved", saved);
        const response = await fetch(form.action, { method: "POST", body: data, headers: { Accept: "application/json" } });
        if (!response.ok || response.redirected) throw new Error(response.status);
        showCount((await response.json()).count);
    };
    const hearts = (id, saved) => all(`[data-save="${id}"]`).forEach(form => {
        one("button", form).setAttribute("aria-pressed", saved);
        form.elements.saved.value = saved ? "0" : "1";
    });
    const removeBook = async form => {
        const book = form.closest("article"), next = book.nextElementSibling, shelf = book.parentElement;
        const refresh = () => {
            const books = all("[data-kind]", shelf);
            tabs.forEach(tab => { one("[data-tab-count]", tab).textContent = books.filter(b => tab.dataset.show === "all" || b.dataset.kind === tab.dataset.show).length; });
            tabs.find(tab => tab.getAttribute("aria-pressed") === "true").click();
        };
        await sendSaved(form, "0");
        book.remove();
        refresh();

        all("[data-undo]").forEach(old => old.remove());
        const toast = document.createElement("div"), text = document.createElement("span"), undo = document.createElement("button");
        toast.className = "bl-toast";
        toast.dataset.undo = "";
        text.textContent = `${book.dataset.title} was removed`;
        undo.className = "bl-undo";
        undo.type = "button";
        undo.textContent = "Put it back";
        // A book that is no longer on sale cannot be saved again.
        toast.append(text, ...(book.dataset.kind === "GONE" ? [] : [undo]));
        undo.addEventListener("click", async () => {
            undo.disabled = true;
            try { await sendSaved(form, "1"); } catch { location.reload(); return; }
            shelf.insertBefore(book, next?.isConnected ? next : null);
            toast.remove();
            refresh();
        });
        one(".bl-toasts").append(toast);
        setTimeout(() => toast.remove(), 9000);
    };
    document.addEventListener("submit", async e => {
        const form = e.target;
        if (!form.matches("[data-save], [data-unsave]")) return;
        e.preventDefault();
        if (form.dataset.busy) return;
        form.dataset.busy = "1";
        const saved = form.elements.saved.value === "1";
        try {
            if (form.matches("[data-unsave]")) await removeBook(form);
            else {
                hearts(form.dataset.save, saved);
                await sendSaved(form, saved ? "1" : "0");
            }
        } catch {
            form.elements.saved.value = saved ? "1" : "0";
            form.submit();
        }
        delete form.dataset.busy;
    });

    // Notifications: the bell, and "Mark as read" without a new page.
    const bell = one(".bl-bell");
    if (bell) {
        document.addEventListener("click", e => { if (!bell.contains(e.target)) bell.open = false; });
        document.addEventListener("keydown", e => {
            if (e.key !== "Escape" || !bell.open) return;
            bell.open = false;
            one("summary", bell).focus();
        });
        document.addEventListener("submit", async e => {
            const form = e.target, id = form.dataset.read;
            if (id === undefined) return;
            e.preventDefault();
            try {
                const response = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { Accept: "application/json" } });
                if (!response.ok || response.redirected) throw new Error(response.status);
                const { unread } = await response.json();
                all(id ? `[data-notification="${id}"]` : "[data-notification]").forEach(item => item.classList.remove("bl-unread"));
                all(id ? `[data-read="${id}"]` : "[data-read]").forEach(button => { button.hidden = true; });
                if (!unread) all("[data-read]").forEach(button => { button.hidden = true; });
                one("[data-unread]").textContent = unread;
                one("[data-unread]").hidden = !unread;
                const text = one("[data-unread-text]");
                if (text) text.textContent = unread ? `${unread} new` : "You are all caught up";
            } catch { form.submit(); }
        });
    }

    // Choose what you get: every switch is saved at once.
    const choices = one("[data-choices]");
    if (choices) {
        let queue = Promise.resolve();
        choices.addEventListener("change", () => {
            const data = new FormData(choices);
            // One after the other, so the last change always wins.
            queue = queue.then(async () => {
                const response = await fetch(location.href, { method: "POST", body: data, headers: { Accept: "application/json" } });
                if (!response.ok || response.redirected) throw new Error(response.status);
                one("[data-choices-saved]").textContent = "Saved";
            }).catch(() => choices.submit());
        });
    }

    // Sell and edit: the wishes are only for books that can be exchanged.
    const deal = one("[data-deal]");
    if (deal) {
        const showWishes = () => { one("[data-wishes]").hidden = one("input:checked", deal)?.value === "MONEY"; };
        deal.addEventListener("change", showWishes);
        showWishes();
    }

    // Propose an exchange: the two covers and a fair price.
    const swap = one("[data-swap]");
    if (swap) {
        const input = swap.elements.cash, name = swap.dataset.name, theirs = Number(swap.dataset.price);
        const cents = value => Math.round(value * 100) / 100;
        const euro = value => `${Number.isInteger(value) ? value : value.toFixed(2)} €`;
        const picked = () => one("[name=offered]:checked", swap);
        const mine = () => Number(picked()?.dataset.price ?? 0);
        const text = document.createElement("strong");

        const setCash = value => {
            value = cents(Math.min(theirs, Math.max(-mine(), value)));
            input.value = value;
            text.textContent = !value ? "No extra money" : value > 0 ? `You add ${euro(value)}` : `${name} adds ${euro(-value)}`;
            one("[data-cash-short]").textContent = !value ? "Even" : value > 0 ? `+ ${euro(value)}` : `− ${euro(-value)}`;
            one("[data-fair]").textContent = !picked() ? `${name}'s book is listed at ${euro(theirs)}.`
                : mine() === theirs ? `Both books are listed at ${euro(theirs)}.`
                : `Your book is listed at ${euro(mine())}, ${name}'s at ${euro(theirs)}.${value === cents(theirs - mine()) ? " This offer is fair." : ""}`;
        };
        const showBook = () => {
            if (!picked()) return;
            const cover = one(".bl-swap-cover", picked().parentElement).cloneNode(true);
            cover.className = "bl-lift";
            one("[data-give]").replaceChildren(cover);
        };

        // The number field becomes a minus button, a sentence and a plus button.
        const stepper = document.createElement("div");
        const stepButton = (sign, label, step) => {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = sign;
            button.setAttribute("aria-label", label);
            button.addEventListener("click", () => setCash(Number(input.value) + step));
            return button;
        };
        stepper.className = "bl-stepper";
        text.setAttribute("aria-live", "polite");
        stepper.append(stepButton("−", "1 euro less", -1), text, stepButton("+", "1 euro more", 1));
        one("[data-cash]").after(stepper);
        one("[data-cash]").hidden = true;

        swap.addEventListener("change", e => {
            if (e.target.name !== "offered") return;
            showBook();
            setCash(theirs - mine());
        });
        showBook();
        setCash(Number(input.value));
    }
})();