(function () {
    function attachLoadingHandlers() {
        const liveRegion = document.getElementById("a11y-live-status");

        document.querySelectorAll("form[data-loading-text]").forEach((form) => {
            form.addEventListener("submit", function (event) {
                const submitter = event.submitter || form.querySelector('button[type="submit"]');
                if (!submitter || submitter.disabled) return;

                const loadingText =
                    submitter.getAttribute("data-loading-text") ||
                    form.getAttribute("data-loading-text") ||
                    "Memproses...";

                // Simpan nilai tombol submit jika tombol memiliki name/value (mis. decision=approve/reject)
                if (submitter.name && submitter.value) {
                    const hidden = document.createElement("input");
                    hidden.type = "hidden";
                    hidden.name = submitter.name;
                    hidden.value = submitter.value;
                    form.appendChild(hidden);
                }

                submitter.disabled = true;
                submitter.setAttribute("aria-busy", "true");
                submitter.classList.add("opacity-75", "cursor-wait");
                submitter.innerHTML = '<span class="btn-spinner" aria-hidden="true"></span>' + loadingText;

                if (liveRegion) {
                    liveRegion.textContent = loadingText;
                }
            });
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", attachLoadingHandlers);
    } else {
        attachLoadingHandlers();
    }
})();
