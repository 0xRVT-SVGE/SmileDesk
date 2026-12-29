(function () {
    "use strict";

    var SUBMIT_SELECTOR = 'button[type="submit"], button:not([type]), input[type="submit"]';

    function isPostForm(element) {
        return (
            element &&
            element.tagName === "FORM" &&
            (element.getAttribute("method") || "get").trim().toLowerCase() === "post"
        );
    }

    document.addEventListener("submit", function (event) {
        var form = event.target;
        if (event.defaultPrevented || !isPostForm(form)) {
            return;
        }

        if (form.dataset.submitting === "true") {
            event.preventDefault();
            return;
        }

        form.dataset.submitting = "true";

        var buttons = form.querySelectorAll(SUBMIT_SELECTOR);
        for (var i = 0; i < buttons.length; i += 1) {
            var button = buttons[i];
            if (!button.disabled) {
                button.disabled = true;
                button.dataset.disabledOnSubmit = "true";
            }
        }
    });

    window.addEventListener("pageshow", function () {
        var submittingForms = document.querySelectorAll('form[data-submitting="true"]');
        for (var i = 0; i < submittingForms.length; i += 1) {
            delete submittingForms[i].dataset.submitting;
        }

        var disabledButtons = document.querySelectorAll('[data-disabled-on-submit="true"]');
        for (var j = 0; j < disabledButtons.length; j += 1) {
            disabledButtons[j].disabled = false;
            delete disabledButtons[j].dataset.disabledOnSubmit;
        }
    });
})();
