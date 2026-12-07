/**
 * FLORACARE API Client
 * Uses HttpOnly cookie sessions + double-submit CSRF tokens (zero localStorage tokens).
 */

import { APP_CONFIG } from "./config.js";

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
let cachedCsrfToken = null;

export class ApiError extends Error {
  constructor(message, { status = 0, details = null, isNetworkError = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
    this.isNetworkError = isNetworkError;
  }
}

function readCookie(name) {
  const prefix = `${encodeURIComponent(name)}=`;
  const parts = document.cookie ? document.cookie.split(";") : [];
  for (const rawPart of parts) {
    const part = rawPart.trim();
    if (part.startsWith(prefix)) {
      return decodeURIComponent(part.slice(prefix.length));
    }
  }
  return "";
}

function formatErrorDetail(payload, status) {
  if (status >= 500) {
    return "Something went wrong on our side. Please try again in a moment.";
  }

  if (!payload || typeof payload !== "object") {
    return status === 401
      ? "Please sign in to continue."
      : "We could not complete that request. Please check your input and try again.";
  }

  if (typeof payload.detail === "string") {
    return payload.detail;
  }

  if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const first = payload.detail[0];
    if (typeof first?.msg === "string") {
      return first.msg.replace(/^Value error,\s*/i, "");
    }
  }

  return "We could not complete that request. Please try again.";
}

/**
 * Retrieve or fetch a fresh security token from the backend.
 * Kept only in memory/cookie, never persisted to localStorage.
 * @param {boolean} [forceRefresh]
 * @returns {Promise<string>}
 */
export async function ensureCsrfToken(forceRefresh = false) {
  if (!forceRefresh) {
    const cookieVal = readCookie("floracare_csrf");
    if (cookieVal) {
      cachedCsrfToken = cookieVal;
      return cookieVal;
    }

    if (cachedCsrfToken) {
      return cachedCsrfToken;
    }
  }

  const url = `${APP_CONFIG.apiBaseUrl}${APP_CONFIG.apiV1Prefix}/auth/csrf`;
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), APP_CONFIG.requestTimeoutMs);

  try {
    const response = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });

    if (!response.ok) {
      throw new ApiError("Unable to prepare secure session. Please refresh and try again.", {
        status: response.status,
      });
    }

    const data = await response.json();
    const headerToken = response.headers.get("X-CSRF-Token");
    cachedCsrfToken = headerToken || data.csrf_token || readCookie("floracare_csrf") || "";
    return cachedCsrfToken;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (error?.name === "AbortError") {
      throw new ApiError("Request timed out. Unable to connect. Please try again later.", {
        isNetworkError: true,
      });
    }
    throw new ApiError("Unable to connect. Please try again later.", {
      isNetworkError: true,
      details: error?.message,
    });
  } finally {
    window.clearTimeout(timeoutId);
  }
}

/**
 * Execute an HTTP request against the backend with credentials & security headers.
 * @param {string} path
 * @param {RequestInit & { timeoutMs?: number, _csrfRetried?: boolean }} [options]
 * @returns {Promise<any>}
 */
export async function apiRequest(path, options = {}) {
  const {
    timeoutMs = APP_CONFIG.requestTimeoutMs,
    headers = {},
    _csrfRetried = false,
    ...fetchOptions
  } = options;
  const method = (fetchOptions.method || "GET").toUpperCase();
  const isFormData = fetchOptions.body instanceof FormData;

  const requestHeaders = {
    Accept: "application/json",
    ...(fetchOptions.body && !isFormData ? { "Content-Type": "application/json" } : {}),
    ...headers,
  };

  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${APP_CONFIG.apiBaseUrl}${APP_CONFIG.apiV1Prefix}${normalizedPath}`;

  try {
    if (MUTATING_METHODS.has(method)) {
      const csrfToken = await ensureCsrfToken(false);
      if (csrfToken) {
        requestHeaders["X-CSRF-Token"] = csrfToken;
      }
    }

    const response = await fetch(url, {
      ...fetchOptions,
      method,
      credentials: "include",
      headers: requestHeaders,
      signal: controller.signal,
    });

    // Keep in-memory token synced across same-origin cookies and CORS headers
    const headerCsrf = response.headers.get("X-CSRF-Token");
    const refreshedCookie = readCookie("floracare_csrf");
    if (headerCsrf) {
      cachedCsrfToken = headerCsrf;
    } else if (refreshedCookie) {
      cachedCsrfToken = refreshedCookie;
    }

    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await response.json().catch(() => null)
      : await response.text().catch(() => "");

    if (!response.ok) {
      if (
        response.status === 403 &&
        MUTATING_METHODS.has(method) &&
        !_csrfRetried &&
        typeof payload?.detail === "string" &&
        payload.detail.toLowerCase().includes("csrf")
      ) {
        await ensureCsrfToken(true);
        return apiRequest(path, { ...options, _csrfRetried: true });
      }

      throw new ApiError(formatErrorDetail(payload, response.status), {
        status: response.status,
        details: payload,
      });
    }

    return payload;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }

    if (error?.name === "AbortError") {
      throw new ApiError("That request took too long. Please try again later.", {
        isNetworkError: true,
      });
    }

    throw new ApiError("Unable to connect. Please try again later.", {
      isNetworkError: true,
      details: error?.message,
    });
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export function checkBackendHealth() {
  return apiRequest("/health", { method: "GET" });
}

export function registerAccount(payload) {
  return apiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginAccount(payload) {
  return apiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function logoutAccount() {
  return apiRequest("/auth/logout", {
    method: "POST",
  });
}

export function fetchCurrentUser() {
  return apiRequest("/auth/me", { method: "GET" });
}

export function requestPasswordReset(email) {
  return apiRequest("/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function submitPasswordReset(payload) {
  return apiRequest("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateProfile(payload) {
  return apiRequest("/users/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function uploadAvatar(formData) {
  return apiRequest("/users/me/avatar", {
    method: "POST",
    body: formData,
  });
}

export function deleteAvatar() {
  return apiRequest("/users/me/avatar", {
    method: "DELETE",
  });
}

export function fetchDashboardOverview() {
  return apiRequest("/dashboard/overview", { method: "GET" });
}

export function listPlants({ q = "", category = "all", environment = "all", sort = "name_asc" } = {}) {
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  if (category && category !== "all") params.set("category", category);
  if (environment && environment !== "all") params.set("environment", environment);
  if (sort) params.set("sort", sort);
  const qs = params.toString();
  return apiRequest(`/plants${qs ? `?${qs}` : ""}`, { method: "GET" });
}

export function getPlantDetail(plantId) {
  return apiRequest(`/plants/${plantId}`, { method: "GET" });
}

export function createPlant(payload) {
  return apiRequest("/plants", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function estimatePlantSchedule(params = {}) {
  const qs = new URLSearchParams();
  if (params.name) qs.set("name", params.name);
  if (params.species) qs.set("species", params.species);
  if (params.category) qs.set("category", params.category);
  if (params.environment) qs.set("environment", params.environment);
  if (params.sunlight) qs.set("sunlight", params.sunlight);
  if (params.soil_type) qs.set("soil_type", params.soil_type);
  if (params.pot_size) qs.set("pot_size", params.pot_size);
  if (params.watering_style) qs.set("watering_style", params.watering_style);
  if (params.last_watered_at) qs.set("last_watered_at", params.last_watered_at);
  return apiRequest(`/plants/estimate-schedule?${qs.toString()}`, { method: "GET" });
}

export function updatePlant(plantId, payload) {
  return apiRequest(`/plants/${plantId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deletePlant(plantId) {
  return apiRequest(`/plants/${plantId}`, { method: "DELETE" });
}

export function uploadPlantImage(plantId, formData) {
  return apiRequest(`/plants/${plantId}/images`, {
    method: "POST",
    body: formData,
  });
}

export function deletePlantImage(plantId, imageId) {
  return apiRequest(`/plants/${plantId}/images/${imageId}`, { method: "DELETE" });
}

export function listCareTasks(statusFilter = "all", plantId = null) {
  const params = new URLSearchParams();
  params.set("status", statusFilter);
  if (plantId) params.set("plant_id", String(plantId));
  return apiRequest(`/care-tasks?${params.toString()}`, { method: "GET" });
}

export function addPlantCareTask(plantId, payload) {
  return apiRequest(`/plants/${plantId}/care-tasks`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateCareTask(taskId, payload) {
  return apiRequest(`/care-tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function snoozeCareTask(taskId, payload) {
  return apiRequest(`/care-tasks/${taskId}/snooze`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function rescheduleCareTask(taskId, payload) {
  return apiRequest(`/care-tasks/${taskId}/reschedule`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function completeCareTask(taskId) {
  return apiRequest(`/care-tasks/${taskId}/complete`, { method: "POST" });
}

export function deleteCareTask(taskId) {
  return apiRequest(`/care-tasks/${taskId}`, { method: "DELETE" });
}

export function getPlantSuggestedSchedules(plantId) {
  return apiRequest(`/plants/${plantId}/suggested-schedules`, { method: "GET" });
}

export function applyPlantSuggestedSchedules(plantId, payload = {}) {
  return apiRequest(`/plants/${plantId}/apply-suggested-schedules`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function adaptPlantSchedules(plantId, payload) {
  return apiRequest(`/plants/${plantId}/adapt-schedules`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function addPlantHealthReport(plantId, payload) {
  return apiRequest(`/plants/${plantId}/health-reports`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchNotifications(unreadOnly = false) {
  return apiRequest(`/notifications?unread_only=${unreadOnly ? "true" : "false"}`, {
    method: "GET",
  });
}

export function checkRemindersNow() {
  return apiRequest("/notifications/check-now", { method: "POST" });
}

export function markNotificationRead(notificationId) {
  return apiRequest(`/notifications/${notificationId}/read`, { method: "POST" });
}

export function markAllNotificationsRead() {
  return apiRequest("/notifications/read-all", { method: "POST" });
}

export function updateNotificationPreferences(payload) {
  return apiRequest("/notifications/preferences", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getPushSubscriptionStatus() {
  return apiRequest("/notifications/push-subscriptions", { method: "GET" });
}

export function savePushSubscription(payload) {
  return apiRequest("/notifications/push-subscriptions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function removePushSubscription(endpoint = null) {
  const qs = endpoint ? `?endpoint=${encodeURIComponent(endpoint)}` : "";
  return apiRequest(`/notifications/push-subscriptions${qs}`, { method: "DELETE" });
}

export function fetchPlantDoctorStatus() {
  return apiRequest("/plant-doctor/status", { method: "GET" });
}

export function diagnosePlantPhoto(formData) {
  return apiRequest("/plant-doctor/diagnose", {
    method: "POST",
    body: formData,
    timeoutMs: 30000,
  });
}

export function listDiagnosisScans() {
  return apiRequest("/plant-doctor/scans", { method: "GET" });
}

export function deleteDiagnosisScan(scanId) {
  return apiRequest(`/plant-doctor/scans/${scanId}`, { method: "DELETE" });
}

export function listFilteredDiagnosisScans(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.plant_id) qs.set("plant_id", String(filters.plant_id));
  if (filters.date_from) qs.set("date_from", filters.date_from);
  if (filters.date_to) qs.set("date_to", filters.date_to);
  if (filters.tz) qs.set("tz", filters.tz);
  const query = qs.toString();
  return apiRequest(`/plant-doctor/scans${query ? `?${query}` : ""}`, { method: "GET" });
}

export function updateDiagnosisObservation(scanId, observationNotes) {
  return apiRequest(`/plant-doctor/scans/${scanId}/observation`, {
    method: "PATCH",
    body: JSON.stringify({ observation_notes: observationNotes }),
  });
}

export function addDiagnosisFollowUp(scanId, formData) {
  return apiRequest(`/plant-doctor/scans/${scanId}/follow-ups`, {
    method: "POST",
    body: formData,
    timeoutMs: 30000,
  });
}

// Module 1: Plant Rescue Mode
export function listRescuePlaybooks() {
  return apiRequest("/rescue/playbooks", { method: "GET" });
}

export function listRescuePlans(plantId = null) {
  const qs = plantId ? `?plant_id=${encodeURIComponent(plantId)}` : "";
  return apiRequest(`/rescue/plans${qs}`, { method: "GET" });
}

export function createRescuePlan(payload) {
  return apiRequest("/rescue/plans", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateRescuePlan(planId, payload) {
  return apiRequest(`/rescue/plans/${planId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function convertRescuePlanToReminders(planId) {
  return apiRequest(`/rescue/plans/${planId}/convert-reminders`, { method: "POST" });
}

// Module 2: Personalized Care Intelligence & Plant Library
export function getPlantCareRecommendations(plantId) {
  return apiRequest(`/plants/${plantId}/care-recommendations`, { method: "GET" });
}

export function getPlantReportPdfUrl(plantId) {
  return `${APP_CONFIG.apiBaseUrl}${APP_CONFIG.apiV1Prefix}/plants/${plantId}/report.pdf`;
}

export function searchPlantLibrary(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.q) qs.set("q", filters.q);
  if (filters.category && filters.category !== "all") qs.set("category", filters.category);
  if (filters.sunlight && filters.sunlight !== "all") qs.set("sunlight", filters.sunlight);
  if (filters.pet_safe === true || filters.pet_safe === false) {
    qs.set("pet_safe", String(filters.pet_safe));
  }
  const query = qs.toString();
  return apiRequest(`/plant-library${query ? `?${query}` : ""}`, { method: "GET" });
}

export function fetchKnowledgeGuides(q = "") {
  const qs = q ? `?q=${encodeURIComponent(q)}` : "";
  return apiRequest(`/plant-library/guides${qs}`, { method: "GET" });
}

// Module 3: Plant Growth Tracker & Digital Journal
export function getGrowthOverview(plantId) {
  return apiRequest(`/growth-journal/plants/${plantId}/overview`, { method: "GET" });
}

export function addGrowthMeasurement(plantId, payload) {
  return apiRequest(`/growth-journal/plants/${plantId}/measurements`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteGrowthMeasurement(measurementId) {
  return apiRequest(`/growth-journal/measurements/${measurementId}`, { method: "DELETE" });
}

export function listJournalEntries(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.plant_id) qs.set("plant_id", String(filters.plant_id));
  if (filters.entry_type && filters.entry_type !== "all") qs.set("entry_type", filters.entry_type);
  if (filters.month) qs.set("month", filters.month);
  if (filters.entry_date) qs.set("entry_date", filters.entry_date);
  const query = qs.toString();
  return apiRequest(`/growth-journal/journal${query ? `?${query}` : ""}`, { method: "GET" });
}

export function createJournalEntry(payload) {
  return apiRequest("/growth-journal/journal", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteJournalEntry(entryId) {
  return apiRequest(`/growth-journal/journal/${entryId}`, { method: "DELETE" });
}

// Module 4: Gardening Community
export function listCommunityPosts(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.topic && filters.topic !== "all") qs.set("topic", filters.topic);
  if (filters.q) qs.set("q", filters.q);
  const query = qs.toString();
  return apiRequest(`/community/posts${query ? `?${query}` : ""}`, { method: "GET" });
}

export function createCommunityPost(formData) {
  return apiRequest("/community/posts", {
    method: "POST",
    body: formData,
    timeoutMs: 30000,
  });
}

export function updateCommunityPost(postId, payload) {
  return apiRequest(`/community/posts/${postId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteCommunityPost(postId) {
  return apiRequest(`/community/posts/${postId}`, { method: "DELETE" });
}

export function toggleCommunityVote(postId) {
  return apiRequest(`/community/posts/${postId}/vote`, { method: "POST" });
}

export function addCommunityComment(postId, bodyText) {
  return apiRequest(`/community/posts/${postId}/comments`, {
    method: "POST",
    body: JSON.stringify({ body: bodyText }),
  });
}

export function deleteCommunityComment(postId, commentId) {
  return apiRequest(`/community/posts/${postId}/comments/${commentId}`, { method: "DELETE" });
}

export function submitContactMessage(payload) {
  return apiRequest("/contact", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
