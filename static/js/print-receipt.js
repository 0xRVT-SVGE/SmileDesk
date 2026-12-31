(function () {
    "use strict";

    document.addEventListener("click", function (event) {
        var trigger = event.target.closest("[data-print-receipt]");
        if (!trigger) {
            return;
        }
        window.print();
    });
})();
