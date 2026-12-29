(function ($) {
    "use strict";

    // Spinner
    var spinner = function () {
        setTimeout(function () {
            if ($('#spinner').length > 0) {
                $('#spinner').removeClass('show');
            }
        }, 1);
    };
    spinner(0);

    // Fixed Navbar (rAF-throttled passive scroll listener for silky mobile performance)
    var _navScrollTicking = false;
    var _fixedTopEl = document.querySelector('.fixed-top');
    function _updateNavbarOnScroll() {
        _navScrollTicking = false;
        if (!_fixedTopEl) return;
        var scY = window.scrollY || window.pageYOffset || 0;
        if (window.innerWidth < 992) {
            _fixedTopEl.classList.toggle('shadow', scY > 40);
            _fixedTopEl.style.top = '';
        } else {
            if (scY > 55) {
                _fixedTopEl.classList.add('shadow');
                _fixedTopEl.style.top = '-48px';
            } else {
                _fixedTopEl.classList.remove('shadow');
                _fixedTopEl.style.top = '0px';
            }
        }
    }
    window.addEventListener('scroll', function () {
        if (!_navScrollTicking) {
            _navScrollTicking = true;
            window.requestAnimationFrame(_updateNavbarOnScroll);
        }
    }, { passive: true });
    window.addEventListener('resize', _updateNavbarOnScroll, { passive: true });

    // Site-wide Day / Night Theme Switcher (persists cleanly in localStorage)
    function applySiteTheme(theme) {
        var resolved = theme === "dark" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", resolved);
        var btn = document.getElementById("site-theme-toggle");
        if (btn) {
            var icon = btn.querySelector("i");
            var label = btn.querySelector(".theme-label");
            if (icon) {
                icon.className = resolved === "dark" ? "fas fa-sun text-warning" : "fas fa-moon text-primary";
            }
            if (label) {
                label.textContent = resolved === "dark" ? "Day" : "Night";
            }
            btn.setAttribute("aria-pressed", resolved === "dark" ? "true" : "false");
            btn.setAttribute("title", resolved === "dark" ? "Switch to Day (Light) Mode" : "Switch to Night (Dark) Mode");
        }
    }

    $(function () {
        var stored = "light";
        try {
            stored = localStorage.getItem("fruitables_site_theme") || "light";
        } catch (e) { stored = "light"; }
        applySiteTheme(stored);

        $(document).on("click", "#site-theme-toggle", function () {
            var current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
            var next = current === "dark" ? "light" : "dark";
            try { localStorage.setItem("fruitables_site_theme", next); } catch (e) {}
            applySiteTheme(next);
        });
    });

    // Testimonial carousel (clean arrow navigation without multi-row dot clutter across 30+ highlights)
    $(".testimonial-carousel").owlCarousel({
        autoplay: true,
        autoplayHoverPause: false,
        smartSpeed: 1800,
        center: false,
        dots: false,
        loop: true,
        margin: 25,
        nav: true,
        navText: [
            '<i class="bi bi-arrow-left"></i>',
            '<i class="bi bi-arrow-right"></i>'
        ],
        responsiveClass: true,
        responsive: {
            0: { items: 1 },
            576: { items: 1 },
            768: { items: 1 },
            992: { items: 2 },
            1200: { items: 2 }
        }
    });

    // All 450 Testimonials interactive AJAX pagination, search & rating filter
    (function initTestimonialDirectory() {
        var dir = document.getElementById("testimonial-directory");
        if (!dir) return;
        var apiUrl = dir.getAttribute("data-api-url") || "/api/testimonials/";
        var grid = document.getElementById("testimonial-grid");
        var statusEl = document.getElementById("testimonial-directory-status");
        var pagEl = document.getElementById("testimonial-pagination");
        var searchInp = document.getElementById("testimonial-search-input");
        var currentRating = "";
        var currentQuery = "";
        var searchTimer = null;

        function escHtml(s) {
            return String(s || "")
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/"/g, "&quot;");
        }

        function renderStars(rating) {
            var html = "";
            for (var i = 1; i <= 5; i++) {
                html += '<i class="fas fa-star ' + (i <= rating ? "text-secondary" : "text-muted") + '"></i>';
            }
            return html;
        }

        function renderPagination(data) {
            if (!pagEl) return;
            if (!data.num_pages || data.num_pages <= 1) {
                pagEl.innerHTML = "";
                return;
            }
            var cur = data.page;
            var totalP = data.num_pages;
            var pagesToShow = [];
            for (var p = 1; p <= totalP; p++) {
                if (p <= 2 || p >= totalP - 1 || (p >= cur - 1 && p <= cur + 1)) {
                    pagesToShow.push(p);
                }
            }
            var parts = [];
            parts.push(
                '<button type="button" class="btn btn-sm rounded-pill testimonial-page-btn" data-page="' +
                Math.max(1, cur - 1) + '"' + (data.has_prev ? "" : " disabled") + '>&laquo; Prev</button>'
            );
            var prevP = 0;
            for (var idx = 0; idx < pagesToShow.length; idx++) {
                var pNum = pagesToShow[idx];
                if (prevP && pNum - prevP > 1) {
                    parts.push('<span class="px-1 text-muted">…</span>');
                }
                parts.push(
                    '<button type="button" class="btn btn-sm rounded-pill testimonial-page-btn' +
                    (pNum === cur ? " active" : "") + '" data-page="' + pNum + '">' + pNum + '</button>'
                );
                prevP = pNum;
            }
            parts.push(
                '<button type="button" class="btn btn-sm rounded-pill testimonial-page-btn" data-page="' +
                Math.min(totalP, cur + 1) + '"' + (data.has_next ? "" : " disabled") + '>Next &raquo;</button>'
            );
            pagEl.innerHTML = parts.join("");
        }

        function loadTestimonials(pageNum) {
            var url = apiUrl + "?page=" + encodeURIComponent(pageNum || 1) +
                "&per_page=12&rating=" + encodeURIComponent(currentRating) +
                "&q=" + encodeURIComponent(currentQuery);
            fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" } })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (!grid) return;
                    if (!data.items || !data.items.length) {
                        grid.innerHTML = '<div class="col-12 text-center py-4 text-muted">No matching testimonials found. Try clearing your filter.</div>';
                    } else {
                        grid.innerHTML = data.items.map(function (t) {
                            var avatarHtml = t.avatar_url
                                ? '<img src="' + escHtml(t.avatar_url) + '" class="rounded-circle flex-shrink-0" style="width:44px;height:44px;object-fit:cover;" alt="' + escHtml(t.customer_name) + '">'
                                : '<div class="testimonial-avatar-monogram-sm d-flex align-items-center justify-content-center fw-bold flex-shrink-0" style="' + escHtml(t.avatar_style) + '">' + escHtml(t.initials) + '</div>';
                            return (
                                '<div class="col-md-6 col-lg-4 d-flex">' +
                                '<div class="testimonial-grid-card p-3 rounded-4 w-100 d-flex flex-column justify-content-between">' +
                                '<div>' +
                                '<div class="d-flex justify-content-between align-items-center mb-2 gap-2">' +
                                '<span class="badge testimonial-product-pill rounded-pill px-2 py-1 small">' + escHtml(t.product_tag) + '</span>' +
                                '<span class="small text-nowrap">' + renderStars(t.rating) + '</span>' +
                                '</div>' +
                                '<p class="testimonial-grid-quote small mb-3">"' + escHtml(t.quote) + '"</p>' +
                                '</div>' +
                                '<div class="d-flex align-items-center gap-3 pt-2 border-top testimonial-grid-footer">' +
                                avatarHtml +
                                '<div class="min-w-0">' +
                                '<h6 class="mb-0 fw-bold text-truncate">' + escHtml(t.customer_name) + '</h6>' +
                                '<div class="testimonial-role-text small text-truncate">' + escHtml(t.role_location) + '</div>' +
                                '</div>' +
                                '</div>' +
                                '</div>' +
                                '</div>'
                            );
                        }).join("");
                    }
                    if (statusEl) {
                        if (data.filtered_total > 0) {
                            statusEl.textContent = "Showing " + data.start_index + "–" + data.end_index + " of " + data.filtered_total + " verified testimonials (Page " + data.page + " of " + data.num_pages + ")";
                        } else {
                            statusEl.textContent = "0 matching testimonials found";
                        }
                    }
                    renderPagination(data);
                })
                .catch(function () {});
        }

        $(dir).on("click", ".testimonial-filter-btn", function () {
            $(dir).find(".testimonial-filter-btn").removeClass("active btn-primary").addClass("btn-outline-primary");
            $(this).removeClass("btn-outline-primary").addClass("active btn-primary");
            currentRating = $(this).attr("data-rating") || "";
            loadTestimonials(1);
        });

        $(dir).on("click", ".testimonial-page-btn", function () {
            if ($(this).prop("disabled")) return;
            var targetPage = parseInt($(this).attr("data-page") || "1", 10);
            if (!isNaN(targetPage) && targetPage >= 1) {
                loadTestimonials(targetPage);
            }
        });

        if (searchInp) {
            searchInp.addEventListener("input", function () {
                currentQuery = (searchInp.value || "").trim();
                clearTimeout(searchTimer);
                searchTimer = setTimeout(function () { loadTestimonials(1); }, 250);
            });
        }
    })();

    // Equalize heights of all cards inside Owl Carousels (prevents shorter boxes like Carrot)
    function equalizeCarouselCards($carousel) {
        var $items = $carousel.find('.vesitable-item, .testimonial-item');
        if (!$items.length) return;
        $items.css({ minHeight: '' });
        var maxHeight = 0;
        $items.each(function () {
            var h = $(this).outerHeight();
            if (h > maxHeight) maxHeight = h;
        });
        if (maxHeight > 0) {
            $items.css('min-height', maxHeight + 'px');
        }
    }

    // Vegetable / Related Products carousel: keep rotating at all times,
    // pause ONLY while the customer is actively adding or removing items.
    var $vegCarousel = $(".vegetable-carousel");
    var vegInFlightCount = 0;
    var vegCooldownTimer = null;
    var vegPausedForCart = false;
    var motionIdleTimer = null;
    var MOTION_IDLE_MS = 7000;

    function forcePlayVegCarousel(advanceNow) {
        if (!$vegCarousel.length) return;
        vegPausedForCart = false;
        var owl = $vegCarousel.data('owl.carousel');
        if (owl && owl._plugins && owl._plugins.autoplay) {
            owl._plugins.autoplay._paused = false;
        }
        $vegCarousel.trigger('play.owl.autoplay', [3200]);
        if (advanceNow) {
            $vegCarousel.trigger('next.owl.carousel', [600]);
        }
    }

    window.pauseVegCarousel = function (cooldownMs) {
        if (!$vegCarousel.length) return;
        if (!vegPausedForCart) {
            vegPausedForCart = true;
            $vegCarousel.trigger('stop.owl.autoplay');
        }
        clearTimeout(vegCooldownTimer);
        if (cooldownMs) {
            vegCooldownTimer = setTimeout(function () {
                if (vegInFlightCount <= 0 && !document.querySelector('.vegetable-carousel [data-in-flight="1"]')) {
                    forcePlayVegCarousel(true);
                }
            }, cooldownMs);
        }
    };

    window.triggerCartMotionPause = function (durationMs) {
        var waitMs = typeof durationMs === "number" ? durationMs : MOTION_IDLE_MS;
        if (!document.body.classList.contains("fruitables-motion-paused")) {
            document.body.classList.add("fruitables-motion-paused");
            if (_isFinePointer) {
                document.querySelectorAll(".product-card-box").forEach(function (card) {
                    card.style.removeProperty("--rx");
                    card.style.removeProperty("--ry");
                });
            }
        }
        clearTimeout(motionIdleTimer);
        motionIdleTimer = setTimeout(function () {
            if (!document.querySelector('[data-in-flight="1"]')) {
                document.body.classList.remove("fruitables-motion-paused");
            }
        }, waitMs);
    };

    window.setVegCarouselBusy = function (isBusy) {
        if (isBusy) {
            vegInFlightCount += 1;
            window.pauseVegCarousel(MOTION_IDLE_MS);
        } else {
            vegInFlightCount = Math.max(0, vegInFlightCount - 1);
            window.pauseVegCarousel(MOTION_IDLE_MS);
        }
    };

    $vegCarousel.on('initialized.owl.carousel resized.owl.carousel refreshed.owl.carousel', function () {
        equalizeCarouselCards($(this));
        if (typeof window.syncCartSteppers === "function") {
            window.syncCartSteppers();
        }
        if (vegPausedForCart) {
            $vegCarousel.trigger('stop.owl.autoplay');
        }
    });
    $vegCarousel.owlCarousel({
        loop: true,
        margin: 18,
        nav: true,
        dots: false,
        autoplay: true,
        autoplayTimeout: 3200,
        autoplayHoverPause: false,
        responsive: {
            0: { items: 1 },
            576: { items: 2 },
            768: { items: 3 },
            1200: { items: 4 }
        }
    });
    equalizeCarouselCards($vegCarousel);
    setTimeout(function () {
        equalizeCarouselCards($vegCarousel);
    }, 200);
    $(window).on('load resize', function () {
        equalizeCarouselCards($vegCarousel);
    });

    // Modal Video
    $(document).ready(function () {
        var $videoSrc;
        $('.btn-play').click(function () {
            $videoSrc = $(this).data("src");
        });

        $('#videoModal').on('shown.bs.modal', function () {
            if ($videoSrc) {
                $("#video").attr('src', $videoSrc + "?autoplay=1&modestbranding=1&showinfo=0");
            }
        });

        $('#videoModal').on('hide.bs.modal', function () {
            $("#video").attr('src', $videoSrc || "");
        });
    });

    // Product Quantity (minimum 1, maximum 25 per order)
    $('.quantity button').on('click', function () {
        var button = $(this);
        var input = button.parent().parent().find('input');
        var oldValue = parseInt(input.val(), 10);
        if (isNaN(oldValue) || oldValue < 1) {
            oldValue = 1;
        }
        var newVal = button.hasClass('btn-plus') ? oldValue + 1 : oldValue - 1;
        input.val(Math.min(25, Math.max(1, newVal)));
    });

    // =========================================================================
    // 3D Card Pointer Parallax Tilt (desktop fine-pointer devices only)
    // =========================================================================
    var _isFinePointer = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    if (_isFinePointer) {
        document.addEventListener("mousemove", function (e) {
            if (document.body.classList.contains("fruitables-motion-paused")) return;
            var card = e.target.closest(".product-card-box");
            if (!card) return;
            var rect = card.getBoundingClientRect();
            if (!rect.width || !rect.height) return;
            var nx = ((e.clientX - rect.left) / rect.width) - 0.5;
            var ny = ((e.clientY - rect.top) / rect.height) - 0.5;
            card.style.setProperty("--rx", (-ny * 9).toFixed(2) + "deg");
            card.style.setProperty("--ry", (nx * 10).toFixed(2) + "deg");
        }, { passive: true });

        document.addEventListener("mouseout", function (e) {
            var card = e.target.closest(".product-card-box");
            if (!card) return;
            if (!e.relatedTarget || !card.contains(e.relatedTarget)) {
                card.style.removeProperty("--rx");
                card.style.removeProperty("--ry");
            }
        }, { passive: true });
    }

    // =========================================================================
    // 3D Spin & Drop-into-Basket Animation when adding items to cart
    // =========================================================================
    function spawnBasketSparkles(cx, cy) {
        var colors = ["#81c408", "#ffb524", "#22c55e", "#f59e0b", "#16a34a"];
        for (var i = 0; i < 6; i++) {
            (function (idx) {
                var dot = document.createElement("span");
                dot.className = "fruit-sparkle-dot";
                dot.style.backgroundColor = colors[idx % colors.length];
                dot.style.left = cx + "px";
                dot.style.top = cy + "px";
                document.body.appendChild(dot);

                var angle = (Math.PI * 2 * idx) / 6;
                var dist = 22 + Math.random() * 18;
                var dx = Math.cos(angle) * dist;
                var dy = Math.sin(angle) * dist;

                dot.animate([
                    { transform: "translate(-50%, -50%) scale(1)", opacity: 1 },
                    { transform: "translate(calc(-50% + " + dx + "px), calc(-50% + " + dy + "px)) scale(0)", opacity: 0 }
                ], {
                    duration: 520,
                    easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                    fill: "forwards"
                }).onfinish = function () {
                    dot.remove();
                };
            })(i);
        }
    }

    var _basketPopTimer = null;
    window.launchFruitToBasket = function (triggerEl) {
        var cartLink = document.getElementById("nav-cart-link");
        if (!cartLink || !triggerEl) return;

        // Instant zero-reflow catch bounce on mobile/touch (never blocks rapid taps!)
        if (!_isFinePointer || window.innerWidth < 768) {
            if (!cartLink.classList.contains("basket-catch-pop")) {
                cartLink.classList.add("basket-catch-pop");
            }
            clearTimeout(_basketPopTimer);
            _basketPopTimer = setTimeout(function () {
                cartLink.classList.remove("basket-catch-pop");
            }, 260);
            return;
        }

        var sourceBox = triggerEl.closest(".product-card-box, .bestseller-card, tr, .detail-product-hero") || triggerEl.parentElement;
        var sourceImg = sourceBox ? sourceBox.querySelector("img") : null;
        if (!sourceImg && document.querySelector(".detail-image-stage img")) {
            sourceImg = document.querySelector(".detail-image-stage img");
        }

        var startRect = (sourceImg || triggerEl).getBoundingClientRect();
        var endRect = cartLink.getBoundingClientRect();
        if (!startRect.width || !endRect.width) return;

        var startX = startRect.left + startRect.width / 2;
        var startY = startRect.top + startRect.height / 2;
        var endX = endRect.left + endRect.width / 2;
        var endY = endRect.top + endRect.height / 2;
        var size = 64;

        var flyEl;
        if (sourceImg && sourceImg.src) {
            flyEl = document.createElement("img");
            flyEl.src = sourceImg.src;
            flyEl.alt = "";
        } else {
            flyEl = document.createElement("div");
            flyEl.style.background = "linear-gradient(135deg, #81c408, #ffb524)";
        }
        flyEl.className = "fruit-fly-clone";
        flyEl.style.width = size + "px";
        flyEl.style.height = size + "px";
        flyEl.style.left = "0px";
        flyEl.style.top = "0px";
        flyEl.style.willChange = "transform, opacity";
        document.body.appendChild(flyEl);

        // GPU-composited translate3d Bezier arc (zero layout reflow!)
        var ctrlX = (startX + endX) / 2;
        var ctrlY = Math.min(startY, endY) - 100;
        var duration = 460;
        var startTs = null;

        function step(ts) {
            if (!startTs) startTs = ts;
            var t = Math.min(1, (ts - startTs) / duration);
            var e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
            var inv = 1 - e;
            var x = inv * inv * startX + 2 * inv * e * ctrlX + e * e * endX;
            var y = inv * inv * startY + 2 * inv * e * ctrlY + e * e * endY;
            var scale = 1.08 - 0.80 * e;
            var rotZ = e * 360;
            var rotY = e * 360;

            flyEl.style.transform =
                "translate3d(" + (x - size / 2).toFixed(1) + "px," + (y - size / 2).toFixed(1) + "px,0) " +
                "perspective(600px) rotateY(" + rotY.toFixed(1) + "deg) rotate(" + rotZ.toFixed(1) + "deg) scale(" + scale.toFixed(3) + ")";
            flyEl.style.opacity = t > 0.85 ? String(1 - (t - 0.85) / 0.15) : "1";

            if (t < 1) {
                window.requestAnimationFrame(step);
            } else {
                flyEl.remove();
                cartLink.classList.remove("basket-catch-pop");
                void cartLink.offsetWidth;
                cartLink.classList.add("basket-catch-pop");
                spawnBasketSparkles(endX, endY);
            }
        }

        window.requestAnimationFrame(step);
    };

    document.addEventListener("fruitables:cart-added", function (e) {
        if (e.detail && e.detail.button) {
            window.launchFruitToBasket(e.detail.button);
        }
    });

})(jQuery);
