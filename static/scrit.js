
document.addEventListener("DOMContentLoaded", () => {
    const facilitySelect = document.getElementById("facility_id");
    const participantsInput = document.getElementById("participants");
    const capacityHint = document.getElementById("capacity-hint");
    const specialPermission = document.getElementById("special_permission");
    const approvalHint = document.getElementById("approval-hint");
    const bookingForm = document.getElementById("booking-form");

    function updateFacilityHints() {
        if (!facilitySelect) return;

        const option = facilitySelect.options[facilitySelect.selectedIndex];
        const capacity = option ? Number(option.dataset.capacity || 0) : 0;
        const needsApproval = option && option.dataset.approval === "1";

        if (capacityHint) {
            capacityHint.textContent = capacity
                ? `Maximum capacity: ${capacity} participant(s).`
                : "";
        }

        if (participantsInput && capacity > 0) {
            participantsInput.max = String(capacity);
        } else if (participantsInput) {
            participantsInput.removeAttribute("max");
        }

        if (approvalHint && specialPermission) {
            if (needsApproval) {
                approvalHint.textContent =
                    "This facility requires special permission. Your request will remain pending until an administrator reviews it.";
                specialPermission.checked = true;
                specialPermission.disabled = true;
            } else {
                approvalHint.textContent =
                    "If special permission is needed, select the checkbox. The request will require administrator approval.";
                specialPermission.disabled = false;
            }
        }
    }

    if (facilitySelect) {
        facilitySelect.addEventListener("change", updateFacilityHints);
        updateFacilityHints();
    }

    if (bookingForm) {
        bookingForm.addEventListener("submit", (event) => {
            const start = document.getElementById("start_time").value;
            const end = document.getElementById("end_time").value;
            const participants = Number(participantsInput.value);
            const capacity = Number(participantsInput.max || 0);

            if (start && end && start >= end) {
                event.preventDefault();
                alert("End time must be later than start time.");
                return;
            }

            if (participants < 1 || (capacity && participants > capacity)) {
                event.preventDefault();
                alert("Please enter a participant count within the facility capacity.");
                return;
            }

            const confirmed = window.confirm("Submit this booking request?");
            if (!confirmed) {
                event.preventDefault();
            }
        });
    }

    document.querySelectorAll(".reason-form").forEach((form) => {
        form.addEventListener("submit", (event) => {
            const reason = form.querySelector('input[name="reason"]');
            if (reason && !reason.value.trim()) {
                event.preventDefault();
                alert("Please enter a reason.");
            }
        });
    });
});
