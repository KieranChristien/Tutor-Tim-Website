(function () {
    var sidebar = document.getElementById("admin-sidebar");
    var openButton = document.querySelector(".admin-mobile-header .admin-menu-toggle");
    var closeButton = document.querySelector(".admin-menu-close");
    var backdrop = document.querySelector(".admin-sidebar-backdrop");
    var mobileQuery = window.matchMedia("(max-width: 900px)");

    var confirmationDialog = document.getElementById(
        "admin-confirm-dialog"
    );

    if (confirmationDialog) {

        var confirmationTitle = document.getElementById(
            "admin-confirm-title"
        );

        var confirmationMessage = document.getElementById(
            "admin-confirm-message"
        );

        var cancelButton = confirmationDialog.querySelector(
            "[data-confirm-cancel]"
        );

        var acceptButton = confirmationDialog.querySelector(
            "[data-confirm-accept]"
        );

        var pendingForm = null;

        if (
            confirmationTitle &&
            confirmationMessage &&
            cancelButton &&
            acceptButton
        ) {

            // Intercept submissions from forms requiring confirmation.
            document.addEventListener("submit", function (event) {

                var form = event.target;

                if (
                    !(form instanceof HTMLFormElement) ||
                    !form.matches("form[data-confirm-message]")
                ) {
                    return;
                }

                // Allow the submission after explicit confirmation.
                if (form.dataset.confirmed === "true") {
                    delete form.dataset.confirmed;
                    return;
                }

                // Older browser fallback.
                if (typeof confirmationDialog.showModal !== "function") {

                    if (!window.confirm(form.dataset.confirmMessage)) {
                        event.preventDefault();
                    }

                    return;
                }

                event.preventDefault();

                pendingForm = form;

                confirmationTitle.textContent =
                    form.dataset.confirmTitle || "Confirm deletion";

                confirmationMessage.textContent =
                    form.dataset.confirmMessage;

                acceptButton.textContent =
                    form.dataset.confirmLabel || "Delete";

                confirmationDialog.showModal();

            });


            // Confirm the pending action.
            acceptButton.addEventListener("click", function () {

                if (!pendingForm) {
                    return;
                }

                var form = pendingForm;

                pendingForm = null;

                // Mark the next submission as explicitly confirmed.
                form.dataset.confirmed = "true";

                confirmationDialog.close();

                // Submit the original form, preserving its CSRF token.
                form.requestSubmit();

            });


            // Cancel the action.
            cancelButton.addEventListener("click", function () {

                pendingForm = null;

                confirmationDialog.close();

            });


            // Clicking the backdrop also dismisses the dialog.
            confirmationDialog.addEventListener("click", function (event) {

                if (event.target === confirmationDialog) {
                    confirmationDialog.close();
                }

            });


            // Also clear the pending form when Escape closes the dialog.
            confirmationDialog.addEventListener("close", function () {

                pendingForm = null;

            });

        }

    }

    if (!sidebar || !openButton || !closeButton || !backdrop || !mobileQuery) {
        return;
    }

    sidebar.inert = mobileQuery.matches;

    function openMenu() {
        sidebar.classList.add("is-open");
        sidebar.inert = false;
        backdrop.hidden = false;
        openButton.setAttribute("aria-expanded", "true");
        closeButton.setAttribute("aria-label", "Close administration menu");
        document.body.classList.add("admin-menu-open");

        if (mobileQuery.matches) {
            closeButton.focus();
        }
    }

    function closeMenu(restoreFocus) {
        sidebar.classList.remove("is-open");
        sidebar.inert = mobileQuery.matches;
        backdrop.hidden = true;
        openButton.setAttribute("aria-expanded", "false");
        openButton.setAttribute("aria-label", "Open administration menu");
        document.body.classList.remove("admin-menu-open");

        if (restoreFocus !== false && mobileQuery.matches) {
            openButton.focus();
        }
    }

    openButton.addEventListener("click", function () {
        if (sidebar.classList.contains("is-open")) {
            closeMenu();
        } else {
            openMenu();
        }
    });

    closeButton.addEventListener("click", closeMenu);
    backdrop.addEventListener("click", closeMenu);

    sidebar.querySelectorAll("a[href]").forEach(function (link) {
        link.addEventListener("click", closeMenu);
    });

    mobileQuery.addEventListener("change", function () {
        closeMenu(false);
    });

    document.addEventListener("keydown", function (event) {
        if (!sidebar.classList.contains("is-open")) {
            return;
        }

        if (event.key === "Escape") {
            closeMenu();
            return;
        }

        if (event.key === "Tab") {
            var focusable = sidebar.querySelectorAll(
                "a[href], button:not([disabled])"
            );

            if (!focusable.length) {
                return;
            }

            var first = focusable[0];
            var last = focusable[focusable.length - 1];

            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        }
    });
})();