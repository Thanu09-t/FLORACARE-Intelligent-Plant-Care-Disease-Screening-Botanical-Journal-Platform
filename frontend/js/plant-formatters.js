/**
 * Shared botanical label formatters and safe URL helpers.
 */

import { APP_CONFIG } from "./config.js";

export const HEALTH_META = {
  healthy: { label: "Healthy", badgeClass: "badge--sage" },
  needs_attention: { label: "Needs Attention", badgeClass: "badge--terracotta" },
  critical: { label: "Critical", badgeClass: "badge--danger" },
};

export const CATEGORY_LABELS = {
  indoor_plant: "Indoor Plant",
  outdoor_plant: "Outdoor Plant",
  foliage: "Foliage",
  flowering: "Flowering Plant",
  succulent: "Succulent",
  cactus: "Cactus",
  herb: "Herb",
  vegetable: "Vegetable",
  fruit: "Fruit Plant",
  fern: "Fern",
  tree: "Tree",
  climbing: "Climbing",
  other: "Other",
};

export const SUNLIGHT_LABELS = {
  full_sun: "Direct Sunlight",
  partial_sun: "Partial Sunlight",
  bright_indirect: "Indirect Sunlight",
  low_light: "Low Light",
  partial_shade: "Partial Shade",
  shade: "Shade",
};

export const TASK_TYPE_LABELS = {
  watering: "Watering",
  fertilizing: "Fertilizing",
  pruning: "Pruning",
  repotting: "Repotting",
  soil_inspection: "Soil Inspection",
  pest_inspection: "Pest Inspection",
  leaf_cleaning: "Leaf Cleaning",
  sunlight_check: "Sunlight Check",
  seasonal_maintenance: "Seasonal Maintenance",
  custom: "Custom Activity",
  misting: "Misting",
  inspection: "Inspection",
};

export const CONDITION_LABELS = {
  soil_still_wet: "Soil still wet (delay watering)",
  wilting_dry: "Wilting / soil dry (water now)",
  pest_spotted: "Pests spotted (schedule treatment)",
  yellowing_leaves: "Yellowing leaves (soil & light audit)",
  dormant_winter: "Winter dormancy (slow cadence)",
  active_growth: "Active growth flush (resume feeding)",
};

export function formatRecurrenceLabel(unit, interval) {
  const n = Number(interval || 1);
  if (!unit || unit === "none") return "One-time";
  if (unit === "daily") return n === 1 ? "Daily" : `Every ${n} days`;
  if (unit === "weekly") return n === 1 ? "Weekly" : `Every ${n} weeks`;
  if (unit === "monthly") return n === 1 ? "Monthly" : `Every ${n} months`;
  if (unit === "custom_days") return n === 1 ? "Daily" : `Every ${n} days`;
  return "Custom";
}

export function detectBrowserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function resolvePlantPhotoSrc(url) {
  if (!url) return "../assets/images/botanical-plate-specimen.svg";
  if (url.startsWith("http")) return url;
  return `${APP_CONFIG.apiBaseUrl}${url}`;
}

export function createHealthBadge(status) {
  const meta = HEALTH_META[status] || { label: status, badgeClass: "badge--neutral" };
  const span = document.createElement("span");
  span.className = `badge ${meta.badgeClass}`;
  span.textContent = meta.label;
  return span;
}

export function formatShortDate(dateValue) {
  if (!dateValue) return "Not recorded";
  const parsed = new Date(dateValue);
  if (Number.isNaN(parsed.getTime())) return String(dateValue);
  return parsed.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDueLabel(isoValue) {
  if (!isoValue) return "";
  const due = new Date(isoValue);
  if (Number.isNaN(due.getTime())) return "";

  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startDue = new Date(due.getFullYear(), due.getMonth(), due.getDate());
  const diffDays = Math.round((startDue - startToday) / 86400000);

  if (diffDays < 0) return `${Math.abs(diffDays)}d overdue`;
  if (diffDays === 0) return "Due today";
  if (diffDays === 1) return "Due tomorrow";
  return `In ${diffDays} days (${formatShortDate(isoValue)})`;
}
