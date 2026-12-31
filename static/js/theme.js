(function () {
    "use strict";

    var STORAGE_KEY = "smiledesk-theme";
    var TOGGLE_SELECTOR = "[data-theme-toggle]";
    var themeBeforePrint = null;

    function getStoredTheme() {
        try {
            var value = window.localStorage.getItem(STORAGE_KEY);
            if (value === "light" || value === "dark") {
                return value;
            }
        } catch (err) {
            return null;
        }
        return null;
    }

    function setStoredTheme(theme) {
        try {
            window.localStorage.setItem(STORAGE_KEY, theme);
        } catch (err) {
            // Ignore storage errors (private mode, disabled storage, quota).
        }
    }

    function getPreferredTheme() {
        var stored = getStoredTheme();
        if (stored) {
            return stored;
        }
        if (
            window.matchMedia &&
            window.matchMedia("(prefers-color-scheme: dark)").matches
        ) {
            return "dark";
        }
        return "light";
    }

    function applyTheme(theme) {
        var resolved = theme === "dark" ? "dark" : "light";
        document.documentElement.setAttribute("data-bs-theme", resolved);
        syncToggleButtons(resolved);
    }

    function syncToggleButtons(theme) {
        var buttons = document.querySelectorAll(TOGGLE_SELECTOR);
        var isDark = theme === "dark";
        var label = isDark ? "Mode clair" : "Mode sombre";
        var ariaLabel = isDark
            ? "Activer le mode clair"
            : "Activer le mode sombre";

        for (var i = 0; i < buttons.length; i += 1) {
            var button = buttons[i];
            button.setAttribute("aria-pressed", isDark ? "true" : "false");
            button.setAttribute("aria-label", ariaLabel);
            button.textContent = label;
        }
    }

    // Apply immediately before CSS paints to avoid flash.
    applyTheme(getPreferredTheme());

    document.addEventListener("DOMContentLoaded", function () {
        syncToggleButtons(document.documentElement.getAttribute("data-bs-theme"));
    });

    document.addEventListener("click", function (event) {
        var trigger = event.target.closest(TOGGLE_SELECTOR);
        if (!trigger) {
            return;
        }
        var current = document.documentElement.getAttribute("data-bs-theme");
        var next = current === "dark" ? "light" : "dark";
        setStoredTheme(next);
        applyTheme(next);
    });

    window.addEventListener("beforeprint", function () {
        if (themeBeforePrint === null) {
            themeBeforePrint =
                document.documentElement.getAttribute("data-bs-theme") || "light";
        }
        document.documentElement.setAttribute("data-bs-theme", "light");
    });

    window.addEventListener("afterprint", function () {
        if (themeBeforePrint !== null) {
            applyTheme(themeBeforePrint);
            themeBeforePrint = null;
        }
    });
})();
