"use strict";

document.addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.openDialog) document.getElementById(button.dataset.openDialog)?.showModal();
  if ("closeDialog" in button.dataset) button.closest("dialog")?.close();
  if (button.dataset.confirm && !window.confirm(button.dataset.confirm)) event.preventDefault();
  if (button.dataset.copy) {
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      button.textContent = "복사됨";
    } catch {
      button.textContent = "복사 실패";
    }
  }
});

const knownChat = document.getElementById("known-chat");
knownChat?.addEventListener("change", () => {
  const choice = knownChat.selectedOptions[0];
  if (!choice.value) return;
  const mode = choice.dataset.kind === "private" ? "private" : "group";
  document.getElementById("telegram-mode").value = mode;
  document.getElementById(mode + "-chat").value = choice.value;
});

const codexState = document.getElementById("device-state");

function renderDevice(device) {
  codexState.textContent = device.status;
  document.getElementById("device-code").textContent = device.code;
  document.getElementById("device-url").hidden = !device.code;
}

async function checkDevice() {
  try {
    const response = await fetch("/codex/device");
    if (!response.ok || response.redirected) throw new Error();
    const device = await response.json();
    renderDevice(device);
    if (device.active) setTimeout(checkDevice, 2000);
    else window.location.reload();
  } catch {
    codexState.textContent = "연결 상태를 불러오지 못했습니다.";
  }
}

if (codexState?.dataset.active === "yes") checkDevice();

const refreshCodex = document.getElementById("refresh-codex");
const selectedCodex = document.getElementById("codex-connection");
const quotaStatus = document.getElementById("quota-status");
const quotaAccount = document.getElementById("quota-account");
const quotaWindows = document.getElementById("quota-windows");
const quotaCredits = document.getElementById("quota-credits");
const quotaPanel = document.getElementById("usage");
const quotaWarning = quotaPanel?.querySelector(".u299-wn");
const quotaTemplate = document.getElementById("quota-window");
const percentFormat = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 1 });
const resetFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", month: "short", day: "numeric",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

function quotaPeriod(minutes, index) {
  if (minutes === 10080) return "주간 한도";
  if (!(minutes > 0)) return index === 0 ? "기본 한도" : "추가 한도";
  if (minutes % 1440 === 0) return (minutes / 1440) + "일 한도";
  if (minutes % 60 === 0) return (minutes / 60) + "시간 한도";
  return minutes + "분 한도";
}

function renderQuota(message, limit = null) {
  quotaWindows.replaceChildren();
  quotaStatus.textContent = message;
  quotaPanel.classList.remove("is-warn");
  quotaWarning.hidden = true;
  quotaCredits.hidden = true;
  quotaAccount.hidden = !selectedCodex.value;
  quotaAccount.textContent = selectedCodex.selectedOptions[0].textContent.trim();
  if (!limit) return;

  [limit.primary, limit.secondary].forEach((window, index) => {
    if (!window || !Number.isFinite(window.usedPercent)) return;
    const remaining = Math.max(0, Math.min(100, 100 - window.usedPercent));
    const period = quotaPeriod(window.windowDurationMins, index);
    const row = quotaTemplate.content.cloneNode(true);
    const track = row.querySelector(".u299-tr");
    const fill = track.querySelector(".u299-fl");
    const tooltip = track.querySelector(".u299-tt");
    const used = 100 - remaining;
    row.querySelector(".quota-period").textContent = period;
    row.querySelector(".quota-value").textContent = (remaining > 0 && remaining < 0.1 ? "<0.1" : percentFormat.format(remaining)) + "% 남음";
    track.setAttribute("aria-valuenow", String(remaining));
    track.setAttribute("aria-valuetext", row.querySelector(".quota-value").textContent);
    track.setAttribute("aria-label", period + " 잔여율");
    fill.style.width = remaining + "%";
    fill.classList.toggle("is-hi", used >= 80 && used < 100);
    fill.classList.toggle("is-max", used === 100);
    tooltip.textContent = percentFormat.format(used) + "% 사용";
    tooltip.style.left = Math.min(84, Math.max(16, remaining)) + "%";
    if (used >= 80) {
      quotaPanel.classList.add("is-warn");
      quotaWarning.hidden = false;
    }
    const reset = new Date(window.resetsAt * 1000);
    row.querySelector(".quota-reset").textContent = window.resetsAt > 0 && Number.isFinite(reset.getTime())
      ? resetFormat.format(reset) + " (KST) 초기화" : "초기화 시각 확인 불가";
    quotaWindows.append(row);
  });

  const credits = limit.credits;
  if (credits?.unlimited || credits?.balance != null) {
    quotaCredits.textContent = credits.unlimited ? "크레딧 무제한" : "추가 크레딧 " + credits.balance;
    quotaCredits.hidden = false;
  }
  if (quotaWindows.childElementCount || !quotaCredits.hidden) quotaStatus.textContent = "";
}

const modelFields = [...document.querySelectorAll(".model-field")].map((field) => ({
  select: field.querySelector("select"),
  input: field.querySelector("input"),
  label: field.querySelector(".model-custom-label"),
  allowDefault: field.dataset.default === "yes",
  values: {codex: field.dataset.codex, api: field.dataset.api},
}));
const customModel = "_custom";
let modelType = selectedCodex?.value === selectedCodex?.dataset.api ? "api" : "codex";
let modelRequest;

function renderModels(models) {
  for (const { select, input, label, allowDefault, values } of modelFields) {
    const value = values[modelType];
    const previousCustom = select.value === customModel && !input.hidden;
    select.replaceChildren();
    if (allowDefault && modelType === "codex") select.append(new Option("Codex 기본 모델", ""));
    const ids = new Set();
    for (const model of models) {
      const id = model.model || model.id;
      if (!id || ids.has(id)) continue;
      select.append(new Option(model.displayName && model.displayName !== id ? model.displayName + " · " + id : id, id));
      ids.add(id);
    }
    if (value && !ids.has(value) && !previousCustom) select.append(new Option(value, value));
    select.append(new Option("모델 ID 직접 입력", customModel));
    select.value = previousCustom || (!value && (!allowDefault || modelType === "api")) ? customModel : value;
    select.hidden = false;
    input.hidden = select.value !== customModel;
    input.required = !input.hidden;
    input.value = value;
    label.hidden = input.hidden;
  }
}

for (const field of modelFields) {
  field.select.addEventListener("change", () => {
    if (field.select.value !== customModel) field.values[modelType] = field.select.value;
    field.input.hidden = field.select.value !== customModel;
    field.input.required = !field.input.hidden;
    field.label.hidden = field.input.hidden;
    field.input.value = field.values[modelType];
    if (!field.input.hidden) field.input.focus();
  });
  field.input.addEventListener("input", () => { field.values[modelType] = field.input.value; });
}

async function loadCodexDetails() {
  modelRequest?.abort();
  if (!selectedCodex.value) {
    document.getElementById("codex-info").textContent = "";
    renderQuota("번역 서비스에서 사용할 계정이나 API를 선택하세요.");
    refreshCodex.disabled = true;
    return;
  }
  const pending = new AbortController();
  modelRequest = pending;
  const info = document.getElementById("codex-info");
  refreshCodex.disabled = true;
  info.textContent = "모델 목록을 불러오는 중입니다.";
  const externalAPI = modelType === "api";
  const apiMessage = "외부 API의 사용 한도는 공급자 대시보드에서 확인하세요.";
  renderQuota(externalAPI ? apiMessage : "Codex 사용 한도를 불러오는 중입니다.");
  try {
    const connection = new URLSearchParams({connection: selectedCodex.value});
    const response = await fetch("/codex?" + connection, {signal: pending.signal});
    if (response.redirected || !response.headers.get("content-type")?.includes("application/json")) throw new Error();
    const data = await response.json();
    if (pending.signal.aborted) return;
    if (!response.ok && !data.message) throw new Error();
    renderModels(data.models || []);
    info.textContent = data.message || (data.models?.length
      ? data.models.length + "개 모델을 불러왔습니다."
      : "모델 목록이 비어 있습니다. 모델 ID를 직접 입력할 수 있습니다.");
    if (!externalAPI) renderQuota("Codex 사용 한도를 확인할 수 없습니다.", data.limits);
    if (data.device) renderDevice(data.device);
  } catch {
    if (!pending.signal.aborted) {
      info.textContent = "모델 목록을 가져오지 못했습니다. 모델 ID를 직접 입력할 수 있습니다.";
      renderQuota(externalAPI ? apiMessage : "사용 한도를 가져오지 못했습니다. 새로고침해 주세요.");
    }
  } finally {
    if (modelRequest === pending) refreshCodex.disabled = false;
  }
}

if (selectedCodex) {
  renderModels([]);
  loadCodexDetails();
  refreshCodex.addEventListener("click", loadCodexDetails);
  selectedCodex.addEventListener("change", () => {
    const nextType = selectedCodex.value === selectedCodex.dataset.api ? "api" : "codex";
    if (nextType !== modelType) for (const field of modelFields) field.input.hidden = true;
    modelType = nextType;
    renderModels([]);
    loadCodexDetails();
  });
}

const telegramMode = document.getElementById("telegram-mode");
function showTelegramTarget() {
  if (!telegramMode) return;
  document.getElementById("private-chat").closest("label").hidden = telegramMode.value !== "private";
  document.getElementById("group-chat").closest("label").hidden = telegramMode.value !== "group";
}
telegramMode?.addEventListener("change", showTelegramTarget);
knownChat?.addEventListener("change", showTelegramTarget);
showTelegramTarget();

for (const form of document.querySelectorAll("[data-test-action]")) {
  form.addEventListener("submit", async (event) => {
    const button = event.submitter;
    if (!button || !("inlineAction" in button.dataset)) return;
    event.preventDefault();
    const result = form.querySelector(".inline-result");
    const data = new FormData(form);
    if (button.name) data.set(button.name, button.value);
    button.disabled = true;
    result.dataset.error = "false";
    result.textContent = "확인 중입니다.";
    try {
      const response = await fetch(button.getAttribute("formaction") || form.getAttribute("action"), {
        method: "POST",
        headers: {Accept: "application/json"},
        body: new URLSearchParams(data),
      });
      if (response.redirected || !response.headers.get("content-type")?.includes("application/json")) throw new Error();
      const payload = await response.json();
      result.dataset.error = String(!response.ok);
      result.textContent = payload.message || "";
      if (response.ok && payload.chats) {
        knownChat.replaceChildren(new Option("채팅 선택", ""));
        for (const chat of payload.chats) {
          const option = new Option(chat.name + " · " + chat.id, chat.id);
          option.dataset.kind = chat.kind;
          knownChat.append(option);
        }
        document.getElementById("known-chat-field").hidden = payload.chats.length === 0;
        result.textContent = payload.chats.length ? "목록에서 채팅을 선택하세요." : "채팅을 찾지 못했습니다. 봇에게 /myid를 보낸 뒤 다시 조회하세요.";
      }
    } catch {
      result.dataset.error = "true";
      result.textContent = "연결을 확인하지 못했습니다. 입력값을 확인한 뒤 다시 시도하세요.";
    } finally {
      button.disabled = false;
    }
  });
}

const overview = document.getElementById("overview");
if (overview) {
  const menu = [...document.querySelectorAll("[data-console-nav] a")];
  function updateMenu() {
    const hash = window.location.hash.slice(1);
    if (hash === "main") return;
    const view = document.getElementById(hash)?.closest("[data-console-view]");
    const active = menu.find((link) => link.dataset.viewName === view?.id) || menu[0];
    for (const link of menu) {
      if (link === active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
  }
  window.addEventListener("hashchange", updateMenu);
  updateMenu();
}

async function refreshStatus() {
  try {
    const response = await fetch(overview.dataset.statusUrl);
    if (!response.ok || response.redirected) return;
    const status = await response.json();
    const state = document.getElementById("worker-state");
    state.textContent = status.state;
    state.dataset.running = String(status.running);
    document.getElementById("last-mail-check").textContent = status.last_success;
    const error = document.getElementById("last-mail-error");
    error.querySelector("span").textContent = status.last_error;
    error.hidden = !status.last_error;
    const connected = status.accounts.filter((state) => state === "수신 연결 확인").length;
    document.getElementById("mailbox-count").textContent = `${connected} / ${status.accounts.length}개`;
    const form = document.getElementById("worker-action");
    form.action = status.running ? form.dataset.pause : form.dataset.resume;
    form.querySelector("button").textContent = status.running ? "일시 정지" : "봇 시작";
    document.querySelectorAll("[data-mailbox-state]").forEach((item, index) => {
      item.textContent = status.accounts[index] || item.dataset.default;
      item.dataset.state = item.textContent === "수신 연결 확인" ? "ready" : "";
    });
  } catch {
    // Keep the most recent visible status if a refresh fails.
  }
}
if (overview) setInterval(refreshStatus, 8000);

const retranslation = document.getElementById("retranslation-status");
async function refreshRetranslation() {
  try {
    const response = await fetch(retranslation.dataset.url);
    if (!response.ok || response.redirected) throw new Error();
    const job = await response.json();
    retranslation.textContent = "메일 번호 " + job.uid + " · " + job.state;
    if (job.pending) setTimeout(refreshRetranslation, 3000);
  } catch {
    retranslation.textContent = "번역 요청 상태를 확인하지 못했습니다.";
    setTimeout(refreshRetranslation, 8000);
  }
}
if (retranslation) refreshRetranslation();
