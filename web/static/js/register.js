document.addEventListener("DOMContentLoaded", function () {
    const timezoneSelect = document.querySelector(
        "[data-timezone-select]"
    );

    if (!timezoneSelect) {
        return;
    }

    // Preserve an existing selection, such as after
    // a failed registration form submission.
    if (timezoneSelect.value) {
        return;
    }

    try {
        const browserTimezone =
            Intl.DateTimeFormat().resolvedOptions().timeZone;

        if (!browserTimezone) {
            return;
        }

        // Only select a timezone that the server has
        // included in its supported IANA timezone list.
        const matchingOption = Array.from(
            timezoneSelect.options
        ).find(function (option) {
            return option.value === browserTimezone;
        });

        if (matchingOption) {
            timezoneSelect.value = browserTimezone;

            // Notify any other listeners that the value changed.
            timezoneSelect.dispatchEvent(
                new Event("change", {bubbles: true})
            );
        }
    } catch (error) {
        // Leave manual timezone selection available
        // if browser detection is unavailable.
    }
});
