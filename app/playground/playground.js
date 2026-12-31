const examples = {
  refund: [
    { role: "system", content: "Summarize the refund issue for the support team." },
    { role: "user", content: "My refund for ORD-7314 is overdue. Email refund.queue@example.com or call 98765-42109. My PAN is KLMNP5827Q." },
  ],
  repeated: [
    { role: "user", content: "I sent the receipt from mira.orders@example.com." },
    { role: "assistant", content: "Did mira.orders@example.com get a confirmation?" },
    { role: "user", content: "No. Please resend to mira.orders@example.com and copy desk.orders@example.org." },
  ],
  hinglish: [
    { role: "system", content: "Summarize this support conversation." },
    { role: "user", content: "Refund abhi tak nahi aaya. Order ORD-5082 ka status bata do. Mera mobile number 86754-23109 hai aur email parcel.desk@example.net hai." },
  ],
  financial: [
    { role: "user", content: "The payout for FIN-208 is pending. Aadhaar no. (6438 2615 0972)." },
    { role: "user", content: "Please check VPA: (tide_47@gliderdesk). Bank account: 0037 4562 9118." },
  ],
  clean: [
    { role: "user", content: "Track order ORD-6492. The courier marked it delivered this morning." },
  ],
};

const gatewayStatuses = new Map([
  ["unsupported_media_type", "Unsupported media type"],
  ["invalid_request", "Invalid request"],
  ["invalid_consent_context", "Invalid consent context"],
  ["consent_denied", "Consent denied"],
  ["consent_unavailable", "Consent check unavailable"],
  ["request_blocked", "Request blocked before forwarding"],
  ["request_processing_failed", "Request processing failed"],
  ["provider_failure", "Provider failure"],
  ["reply_blocked", "Provider reply blocked"],
  ["reply_processing_failed", "Reply processing failed"],
]);

const form = document.getElementById("preview-form");
const example = document.getElementById("example");
const subject = document.getElementById("subject");
const purpose = document.getElementById("purpose");
const requestJson = document.getElementById("request-json");
const formatError = document.getElementById("format-error");
const run = document.getElementById("run");
const status = document.getElementById("status");
const httpStatus = document.getElementById("http-status");
const providerCalled = document.getElementById("provider-called");
const providerPayload = document.getElementById("provider-payload");
const elapsed = document.getElementById("elapsed");
const requestCategories = document.getElementById("request-categories");
const replyCategories = document.getElementById("reply-categories");
const responseText = document.getElementById("response-text");
const errorCode = document.getElementById("error-code");
const consentHelp = document.getElementById("consent-help");

let running = false;
let inputVersion = 0;

function setStatus(text, tone = "neutral") {
  status.textContent = text;
  status.dataset.tone = tone;
}

function clearResult() {
  formatError.hidden = true;
  requestJson.removeAttribute("aria-invalid");
  httpStatus.textContent = "—";
  providerCalled.textContent = "—";
  elapsed.textContent = "—";
  requestCategories.textContent = "—";
  replyCategories.textContent = "—";
  providerPayload.textContent = "Run a preview to inspect what reaches the mock.";
  providerPayload.classList.add("empty");
  responseText.textContent = "The protected reply or gateway error will appear here.";
  responseText.classList.add("empty");
  errorCode.textContent = "";
  errorCode.hidden = true;
  consentHelp.hidden = true;
}

function invalidateResult() {
  inputVersion += 1;
  clearResult();
  if (running) {
    setStatus("Input changed. Waiting for the previous preview.", "working");
  } else {
    setStatus("Ready");
  }
}

function loadExample() {
  requestJson.value = JSON.stringify({ model: "mock", messages: examples[example.value] }, null, 2);
  requestJson.scrollTop = 0;
  invalidateResult();
}

function reset() {
  form.reset();
  loadExample();
}

function formatJson() {
  invalidateResult();
  try {
    requestJson.value = JSON.stringify(JSON.parse(requestJson.value), null, 2);
  } catch {
    formatError.hidden = false;
    requestJson.setAttribute("aria-invalid", "true");
    setStatus("Invalid JSON in the editor", "error");
  }
}

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isCountMap(value) {
  return isRecord(value) && Object.values(value).every((count) => Number.isSafeInteger(count) && count >= 0);
}

function readOutcome(preview, ok) {
  if (!isRecord(preview) || typeof preview.provider_called !== "boolean"
      || !isCountMap(preview.request_categories) || !isCountMap(preview.reply_categories)
      || !Number.isFinite(preview.elapsed_ms) || preview.elapsed_ms < 0
      || !isRecord(preview.response)) {
    return null;
  }

  const payload = preview.provider_payload;
  if (preview.provider_called) {
    if (!isRecord(payload) || typeof payload.model !== "string" || !Array.isArray(payload.messages)) {
      return null;
    }
  } else if (payload !== null) {
    return null;
  }

  if (ok) {
    const message = preview.response.choices?.[0]?.message;
    if (!preview.provider_called || message?.role !== "assistant" || typeof message.content !== "string") {
      return null;
    }
    return { label: "Mock call succeeded", tone: "success", text: message.content };
  }

  const error = preview.response.error;
  if (typeof error?.code !== "string" || typeof error.message !== "string") {
    return null;
  }
  return {
    label: gatewayStatuses.get(error.code) ?? "Gateway error",
    tone: "error",
    text: error.message,
    code: error.code,
  };
}

function formatCounts(counts) {
  return Object.entries(counts).map(([category, count]) => `${category} × ${count}`).join(" · ") || "None observed";
}

function renderPreview(preview, httpCode, outcome) {
  httpStatus.textContent = httpCode;
  providerCalled.textContent = preview.provider_called ? "Yes" : "No";
  elapsed.textContent = `${preview.elapsed_ms.toFixed(2)} ms`;
  requestCategories.textContent = formatCounts(preview.request_categories);
  replyCategories.textContent = formatCounts(preview.reply_categories);
  providerPayload.textContent = preview.provider_called
    ? JSON.stringify(preview.provider_payload, null, 2)
    : "Nothing was forwarded to the mock.";
  providerPayload.classList.toggle("empty", !preview.provider_called);
  providerPayload.scrollTop = 0;
  responseText.textContent = outcome.text;
  responseText.classList.remove("empty");
  responseText.scrollTop = 0;
  errorCode.textContent = outcome.code ?? "";
  errorCode.hidden = outcome.code === undefined;
  consentHelp.hidden = outcome.code !== "consent_denied";
  setStatus(outcome.label, outcome.tone);
}

function renderUnavailable(httpCode) {
  const reachedServer = httpCode !== null;
  httpStatus.textContent = httpCode ?? "—";
  providerCalled.textContent = "Unknown";
  providerPayload.textContent = "No verified mock payload is available.";
  responseText.textContent = reachedServer
    ? "The server did not return a usable preview."
    : "Check that the local gateway is running and try again.";
  setStatus(reachedServer ? "Unusable server response" : "Network request failed", "error");
}

async function submitPreview(event) {
  event.preventDefault();
  if (running) return;

  clearResult();
  let headers;
  try {
    headers = new Headers({
      "Content-Type": "application/json",
      "X-DPDP-Subject-ID": subject.value,
      "X-DPDP-Purpose": purpose.value,
    });
  } catch {
    providerCalled.textContent = "No";
    providerPayload.textContent = "Nothing was forwarded to the mock.";
    responseText.textContent = "Use a synthetic subject ID such as demo_001.";
    setStatus("The browser could not send the consent headers", "error");
    return;
  }

  const submittedVersion = inputVersion;
  running = true;
  run.disabled = true;
  providerCalled.textContent = "Pending";
  providerPayload.textContent = "Waiting for the current preview.";
  setStatus("Processing", "working");

  let httpCode = null;
  try {
    const result = await fetch("/playground/preview", {
      method: "POST",
      mode: "same-origin",
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      headers,
      body: requestJson.value,
    });
    httpCode = result.status;
    const preview = await result.json();
    if (submittedVersion !== inputVersion) return;

    const outcome = readOutcome(preview, result.ok);
    if (outcome === null) {
      renderUnavailable(httpCode);
    } else {
      renderPreview(preview, httpCode, outcome);
    }
  } catch {
    if (submittedVersion === inputVersion) renderUnavailable(httpCode);
  } finally {
    running = false;
    run.disabled = false;
    if (submittedVersion !== inputVersion && status.dataset.tone === "working") setStatus("Ready");
  }
}

form.addEventListener("submit", submitPreview);
example.addEventListener("change", loadExample);
requestJson.addEventListener("input", invalidateResult);
subject.addEventListener("input", invalidateResult);
purpose.addEventListener("change", invalidateResult);
document.getElementById("format").addEventListener("click", formatJson);
document.getElementById("reset-preview").addEventListener("click", reset);
window.addEventListener("pageshow", (event) => {
  if (event.persisted) reset();
});
reset();
