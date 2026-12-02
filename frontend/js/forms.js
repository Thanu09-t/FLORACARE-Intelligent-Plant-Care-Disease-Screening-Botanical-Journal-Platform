/**
 * FLORACARE Reusable Form Validation Utilities
 * Provides consistent accessible field feedback across all future forms.
 */

/**
 * Update a `.form-group` element with error, success, or neutral feedback.
 * @param {HTMLElement} fieldGroup
 * @param {{ state: "neutral" | "error" | "success", message?: string }} options
 */
export function setFieldState(fieldGroup, { state, message = "" }) {
  if (!fieldGroup) return;

  fieldGroup.classList.remove("form-group--error", "form-group--success");
  const control = fieldGroup.querySelector("input, select, textarea");
  const feedback = fieldGroup.querySelector(".form-feedback");

  if (state === "error") {
    fieldGroup.classList.add("form-group--error");
    control?.setAttribute("aria-invalid", "true");
  } else if (state === "success") {
    fieldGroup.classList.add("form-group--success");
    control?.removeAttribute("aria-invalid");
  } else {
    control?.removeAttribute("aria-invalid");
  }

  if (feedback) {
    feedback.textContent = message;
  }
}

/**
 * Validate a non-empty text value.
 * @param {string} value
 * @param {number} [minLength]
 * @returns {string | null} Error message or null when valid
 */
export function validateText(value, minLength = 2) {
  const trimmed = value.trim();
  if (!trimmed) {
    return "This field is required.";
  }
  if (trimmed.length < minLength) {
    return `Please enter at least ${minLength} characters.`;
  }
  return null;
}

/**
 * Validate a positive integer within an inclusive range.
 * @param {string} value
 * @param {number} min
 * @param {number} max
 * @returns {string | null}
 */
export function validateNumberRange(value, min, max) {
  if (value === "" || value === null || value === undefined) {
    return "Please enter a numeric interval.";
  }
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    return `Enter a value between ${min} and ${max}.`;
  }
  return null;
}
