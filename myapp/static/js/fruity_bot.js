/* Fruity — Fruitables Interactive Virtual Assistant Client */
(function () {
    "use strict";

    var STORAGE_KEY = "fruitables_fruity_history_v1";
    var LANG_KEY = "fruitables_fruity_lang_v1";

    var LANG_PRESETS = {
        auto: {
            placeholder: "Ask in Gujarati, Hindi or English...",
            reply: "Namaste! Hu Fruity 🍎 Tamne fresh fruits/veggies na live bhav, delivery pincode, payment, tracking ke storage tips ma madad kari saku!\nBiju kai madad kari saku? 🌱",
            chips: [
                "Aaje kayu fruit fresh 6e?",
                "Delivery charge ketlo 6e?",
                "COD chale?",
                "Fruit kharab nikle to?",
                "Order cancel karvo 6e"
            ]
        },
        gu: {
            placeholder: "ગુજરાતીમાં ભાવ, પિનકોડ કે ઓર્ડર પૂછો...",
            reply: "નમસ્તે! હું Fruity છું 🍎 તાજા ફળ/શાકભાજીના લાઈવ ભાવ, ડિલિવરી પિનકોડ, પેમેન્ટ કે ઓર્ડર ટ્રેકિંગ વિશે પૂછો!\nબીજી કોઈ મદદ કરી શકું? 🌱",
            chips: [
                "આજે કયું ફળ તાજું છે?",
                "ડિલિવરી ચાર્જ કેટલો છે?",
                "કેશ ઓન ડિલિવરી (COD) ચાલે?",
                "ફળ ખરાબ નીકળે તો?",
                "ઓર્ડર કેન્સલ કરવો છે"
            ]
        },
        hi: {
            placeholder: "हिंदी में दाम, पिनकोड या ऑर्डर पूछें...",
            reply: "नमस्ते! मैं Fruity हूँ 🍎 ताज़े फल/सब्ज़ी के लाइव दाम, डिलीवरी पिनकोड, पेमेंट या ऑर्डर ट्रैकिंग के लिए पूछें!\nऔर कोई मदद कर सकता हूँ? 🌱",
            chips: [
                "आज कौन सा फल ताज़ा है?",
                "डिलीवरी चार्ज कितना है?",
                "क्या COD उपलब्ध है?",
                "फल खराब आए तो क्या करें?",
                "ऑर्डर कैंसिल करना है"
            ]
        },
        en: {
            placeholder: "Ask about prices, delivery, orders...",
            reply: "Hello! I'm Fruity 🍎 Ask me for live fruit/veggie prices, delivery pincodes, payment options, order tracking, or storage tips!\nAnything else I can help you with? 🌱",
            chips: [
                "Which fruits are fresh today?",
                "What is the delivery charge?",
                "Is COD available?",
                "What if fruit arrives damaged?",
                "How do I cancel an order?"
            ]
        }
    };

    function getSavedLang() {
        try {
            var v = localStorage.getItem(LANG_KEY);
            return LANG_PRESETS[v] ? v : "auto";
        } catch (e) {
            return "auto";
        }
    }

    function buildWelcomeEntry(langCode) {
        var preset = LANG_PRESETS[langCode] || LANG_PRESETS.auto;
        return {
            sender: "bot",
            isWelcome: true,
            reply: preset.reply,
            quick_replies: preset.chips.slice(),
            product_cards: [],
            action_links: [],
            log_id: null
        };
    }

    function csrfToken() {
        if (typeof getCookie === "function") {
            var c = getCookie("csrftoken");
            if (c) return c;
        }
        var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return inp ? inp.value : "";
    }

    function loadHistory(langCode) {
        try {
            var raw = sessionStorage.getItem(STORAGE_KEY);
            if (!raw) return [buildWelcomeEntry(langCode)];
            var parsed = JSON.parse(raw);
            return Array.isArray(parsed) && parsed.length ? parsed.slice(-24) : [buildWelcomeEntry(langCode)];
        } catch (e) {
            return [buildWelcomeEntry(langCode)];
        }
    }

    function saveHistory(items) {
        try {
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(-24)));
        } catch (e) { /* storage disabled */ }
    }

    function appendMultilineText(container, text) {
        var lines = String(text || "").split("\n");
        lines.forEach(function (line, idx) {
            container.appendChild(document.createTextNode(line));
            if (idx < lines.length - 1) {
                container.appendChild(document.createElement("br"));
            }
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        var root = document.getElementById("fruity-bot-root");
        if (!root) return;

        var launcher = document.getElementById("fruity-launcher-btn");
        var panel = document.getElementById("fruity-chat-panel");
        var closeBtn = document.getElementById("fruity-close-btn");
        var resetBtn = document.getElementById("fruity-reset-btn");
        var langBar = document.getElementById("fruity-lang-bar");
        var msgBox = document.getElementById("fruity-messages");
        var form = document.getElementById("fruity-chat-form");
        var input = document.getElementById("fruity-input");
        var sendBtn = document.getElementById("fruity-send-btn");
        var photoInput = document.getElementById("fruity-photo-input");
        var photoPreview = document.getElementById("fruity-photo-preview");
        var photoNameEl = document.getElementById("fruity-photo-name");
        var photoClearBtn = document.getElementById("fruity-photo-clear");

        var selectedLang = getSavedLang();
        var history = loadHistory(selectedLang);

        function syncLangUI() {
            var preset = LANG_PRESETS[selectedLang] || LANG_PRESETS.auto;
            if (input) input.placeholder = preset.placeholder;
            if (langBar) {
                langBar.querySelectorAll(".fruity-lang-btn").forEach(function (btn) {
                    var active = btn.dataset.lang === selectedLang;
                    btn.classList.toggle("active", active);
                    btn.setAttribute("aria-pressed", active ? "true" : "false");
                });
            }
        }

        function setLanguage(langCode) {
            selectedLang = LANG_PRESETS[langCode] ? langCode : "auto";
            try {
                localStorage.setItem(LANG_KEY, selectedLang);
            } catch (e) { /* storage disabled */ }
            syncLangUI();
            if (history.length === 1 && history[0].isWelcome) {
                history = [buildWelcomeEntry(selectedLang)];
                saveHistory(history);
            } else {
                var preset = LANG_PRESETS[selectedLang];
                history.push({
                    sender: "bot",
                    reply: preset.reply,
                    quick_replies: preset.chips.slice(0, 3),
                    product_cards: [],
                    action_links: [],
                    log_id: null
                });
                saveHistory(history);
            }
            renderAll();
        }

        function renderAll() {
            msgBox.textContent = "";
            history.forEach(function (entry) {
                renderMessage(entry);
            });
            msgBox.scrollTop = msgBox.scrollHeight;
        }

        function renderMessage(entry) {
            var row = document.createElement("div");
            row.className = "fruity-msg-row " + (entry.sender === "user" ? "fruity-msg-user" : "fruity-msg-bot");

            var bubble = document.createElement("div");
            bubble.className = "fruity-bubble";
            appendMultilineText(bubble, entry.reply || entry.text || "");
            row.appendChild(bubble);

            // Live Product Mini-Cards (built safely via DOM)
            if (entry.product_cards && entry.product_cards.length) {
                var cardsWrap = document.createElement("div");
                cardsWrap.className = "fruity-cards-wrap";
                entry.product_cards.forEach(function (card) {
                    var link = document.createElement("a");
                    link.href = card.detail_url || "/shop";
                    link.className = "fruity-mini-card text-decoration-none";

                    if (card.image_url) {
                        var img = document.createElement("img");
                        img.src = card.image_url;
                        img.alt = card.name || "Fruit";
                        img.className = "fruity-mini-thumb";
                        link.appendChild(img);
                    }

                    var meta = document.createElement("div");
                    meta.className = "min-w-0 flex-grow-1";

                    var title = document.createElement("div");
                    title.className = "fw-bold small text-truncate fruity-card-title";
                    title.textContent = card.name;
                    meta.appendChild(title);

                    var priceLine = document.createElement("div");
                    priceLine.className = "small text-success fw-semibold";
                    priceLine.textContent = "₹" + card.price + "/kg " + (card.in_stock ? "• In Stock" : "• Sold Out");
                    meta.appendChild(priceLine);

                    link.appendChild(meta);
                    cardsWrap.appendChild(link);
                });
                row.appendChild(cardsWrap);
            }

            // Action navigation pills
            if (entry.action_links && entry.action_links.length) {
                var actWrap = document.createElement("div");
                actWrap.className = "fruity-actions-wrap";
                entry.action_links.forEach(function (act) {
                    var a = document.createElement("a");
                    a.href = act.url || "/shop";
                    a.className = "fruity-action-link";
                    a.textContent = act.label;
                    actWrap.appendChild(a);
                });
                row.appendChild(actWrap);
            }

            // Quick Reply suggestions
            if (entry.quick_replies && entry.quick_replies.length) {
                var chips = document.createElement("div");
                chips.className = "fruity-chips-wrap";
                entry.quick_replies.forEach(function (qText) {
                    var chip = document.createElement("button");
                    chip.type = "button";
                    chip.className = "fruity-chip-btn";
                    chip.textContent = qText;
                    chip.addEventListener("click", function () {
                        sendQuery(qText);
                    });
                    chips.appendChild(chip);
                });
                row.appendChild(chips);
            }

            // Helpful Feedback Bar for bot replies
            if (entry.sender === "bot" && entry.log_id) {
                var fb = document.createElement("div");
                fb.className = "fruity-feedback-bar";

                var up = document.createElement("button");
                up.type = "button";
                up.className = "fruity-fb-btn" + (entry.helpful === true ? " active" : "");
                up.setAttribute("aria-label", "Helpful");
                up.textContent = "👍";
                up.addEventListener("click", function () { sendFeedback(entry, true, up, down); });

                var down = document.createElement("button");
                down.type = "button";
                down.className = "fruity-fb-btn" + (entry.helpful === false ? " active" : "");
                down.setAttribute("aria-label", "Needs improvement");
                down.textContent = "👎";
                down.addEventListener("click", function () { sendFeedback(entry, false, up, down); });

                fb.appendChild(up);
                fb.appendChild(down);
                row.appendChild(fb);
            }

            msgBox.appendChild(row);
        }

        function sendFeedback(entry, isHelpful, upBtn, downBtn) {
            fetch("/api/bot/feedback/", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken()
                },
                body: JSON.stringify({ log_id: entry.log_id, helpful: isHelpful })
            })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (d) {
                if (!d || d.status !== "ok") return;
                entry.helpful = isHelpful;
                upBtn.classList.toggle("active", isHelpful);
                downBtn.classList.toggle("active", !isHelpful);
                saveHistory(history);
            })
            .catch(function () {});
        }

        function clearPhoto() {
            if (photoInput) photoInput.value = "";
            if (photoPreview) photoPreview.classList.add("d-none");
        }

        function showTyping() {
            var t = document.createElement("div");
            t.id = "fruity-typing-indicator";
            t.className = "fruity-msg-row fruity-msg-bot";
            var b = document.createElement("div");
            b.className = "fruity-bubble fruity-typing";
            b.textContent = "Fruity typing...";
            t.appendChild(b);
            msgBox.appendChild(t);
            msgBox.scrollTop = msgBox.scrollHeight;
        }

        function hideTyping() {
            var t = document.getElementById("fruity-typing-indicator");
            if (t) t.remove();
        }

        function openPanel(prefill) {
            panel.classList.remove("d-none");
            launcher.setAttribute("aria-expanded", "true");
            renderAll();
            if (prefill) {
                input.value = prefill;
            }
            input.focus();
        }

        function closePanel() {
            panel.classList.add("d-none");
            launcher.setAttribute("aria-expanded", "false");
        }

        window.openFruityBot = openPanel;

        if (langBar) {
            langBar.querySelectorAll(".fruity-lang-btn").forEach(function (btn) {
                btn.addEventListener("click", function () {
                    setLanguage(btn.dataset.lang);
                });
            });
        }

        launcher.addEventListener("click", function () {
            if (panel.classList.contains("d-none")) {
                openPanel();
            } else {
                closePanel();
            }
        });

        closeBtn.addEventListener("click", closePanel);

        resetBtn.addEventListener("click", function () {
            fetch("/api/bot/reset/", {
                method: "POST",
                headers: { "X-CSRFToken": csrfToken() }
            }).catch(function () {});
            history = [buildWelcomeEntry(selectedLang)];
            saveHistory(history);
            clearPhoto();
            renderAll();
        });

        if (photoInput) {
            photoInput.addEventListener("change", function () {
                if (photoInput.files && photoInput.files[0]) {
                    photoNameEl.textContent = "📎 " + photoInput.files[0].name;
                    photoPreview.classList.remove("d-none");
                } else {
                    clearPhoto();
                }
            });
        }
        if (photoClearBtn) {
            photoClearBtn.addEventListener("click", clearPhoto);
        }

        function sendQuery(text) {
            var msg = (text !== undefined ? text : input.value).trim();
            var hasFile = photoInput && photoInput.files && photoInput.files[0];
            if (!msg && !hasFile) return;

            history.push({ sender: "user", text: msg + (hasFile ? " [📎 " + hasFile.name + "]" : "") });
            saveHistory(history);
            if (text === undefined) input.value = "";
            sendBtn.disabled = true;
            renderAll();
            showTyping();

            var reqOpts;
            if (hasFile) {
                var fd = new FormData();
                fd.append("message", msg);
                fd.append("preferred_lang", selectedLang);
                fd.append("photo", hasFile);
                reqOpts = {
                    method: "POST",
                    headers: { "X-CSRFToken": csrfToken() },
                    body: fd
                };
            } else {
                reqOpts = {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": csrfToken()
                    },
                    body: JSON.stringify({ message: msg, preferred_lang: selectedLang })
                };
            }

            fetch("/api/bot/chat/", reqOpts)
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    hideTyping();
                    clearPhoto();
                    if (data.status === "ok") {
                        history.push({
                            sender: "bot",
                            reply: data.reply,
                            quick_replies: data.quick_replies || [],
                            product_cards: data.product_cards || [],
                            action_links: data.action_links || [],
                            log_id: data.log_id || null
                        });
                    } else {
                        history.push({
                            sender: "bot",
                            reply: data.error || "Sorry, unable to process that right now."
                        });
                    }
                    saveHistory(history);
                    renderAll();
                })
                .catch(function () {
                    hideTyping();
                    history.push({
                        sender: "bot",
                        reply: "Network issue! Please retry or contact +91 6355971775."
                    });
                    saveHistory(history);
                    renderAll();
                })
                .finally(function () {
                    sendBtn.disabled = false;
                });
        }

        form.addEventListener("submit", function (e) {
            e.preventDefault();
            sendQuery();
        });

        syncLangUI();
        renderAll();
    });
})();
