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

function quotaLine(limit) {
  const windows = [limit.primary, limit.secondary]
    .filter((window) => window && Number.isFinite(window.usedPercent))
    .map((window) => {
      const minutes = window.windowDurationMins;
      const reset = window.resetsAt ? new Date(window.resetsAt * 1000).toLocaleString("ko-KR") : "";
      return [minutes ? minutes + "분" : "", (100 - window.usedPercent) + "% 남음", reset].filter(Boolean).join(" · ");
    });
  const credits = limit.credits;
  if (credits?.unlimited) windows.push("크레딧 무제한");
  else if (credits?.balance != null) windows.push("크레딧 " + credits.balance);
  return windows.join(" / ");
}

const refreshCodex = document.getElementById("refresh-codex");
const selectedCodex = document.getElementById("codex-connection");

async function loadCodexDetails() {
  const button = refreshCodex;
  const info = document.getElementById("codex-info");
  button.disabled = true;
  try {
    const connection = new URLSearchParams({connection: selectedCodex.value});
    const response = await fetch("/codex?" + connection);
    if (!response.ok || response.redirected) throw new Error();
    const data = await response.json();
    const models = document.getElementById("codex-models");
    models.replaceChildren();
    for (const model of data.models) {
      const id = model.model || model.id;
      if (id) models.append(new Option(model.displayName || id, id));
    }
    const account = data.account?.account;
    const summary = account?.email || account?.type || "Codex 계정 연결 필요";
    let windows = "";
    if (data.limits) windows = quotaLine(data.limits);
    info.textContent = windows ? summary + " · " + windows : summary;
    renderDevice(data.device);
  } catch {
    info.textContent = "Codex 정보를 불러오지 못했습니다.";
  } finally {
    button.disabled = false;
  }
}
refreshCodex?.addEventListener("click", loadCodexDetails);
selectedCodex?.addEventListener("change", loadCodexDetails);
