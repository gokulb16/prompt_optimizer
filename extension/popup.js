"use strict";
const el = (id) => document.getElementById(id);
const API = "http://127.0.0.1:8765";
let sidebarWindowId;
const setStatus = (message, state = "") => {
  el("status").textContent = message;
  el("status").className = state;
};
function showSettings(show) {
  el("settings").hidden = !show;
  el("settings-toggle").setAttribute("aria-expanded", String(show));
}
function count() {
  el("count").textContent = `${el("prompt").value.length} / 8000`;
}
function renderList(field, values) {
  const list = el(field);
  list.replaceChildren();
  for (const value of values) {
    let item = document.createElement("li");
    item.textContent = value;
    list.append(item);
  }
  el(field + "-box").hidden = !values.length;
}
async function readToken() {
  // Never sync a token to another device. Prompts/results are not persisted.
  return (await chrome.storage.local.get("accessToken")).accessToken || "";
}
async function api(path, token, payload) {
  if (!token) throw Error("Save the local server access token in Settings first.");
  const response = await fetch(API + path, {
    method: payload ? "POST" : "GET",
    headers: {"Authorization": "Bearer " + token, ...(payload && {"Content-Type": "application/json"})},
    ...(payload && {body: JSON.stringify(payload)}),
    cache: "no-store",
    signal: AbortSignal.timeout(payload ? 615000 : 12000)
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(typeof data.error === "string" ? data.error : "Request failed (" + response.status + ").");
  return data;
}
function showMetrics(metrics) {
  const parts = [];
  if (metrics && typeof metrics.load_ms === "number" && Number.isFinite(metrics.load_ms) && metrics.load_ms >= 0)
    parts.push("Load " + (metrics.load_ms / 1000).toFixed(1) + " s");
  if (metrics && typeof metrics.output_tokens === "number" && Number.isFinite(metrics.output_tokens) && metrics.output_tokens >= 0)
    parts.push(metrics.output_tokens + " generated tokens");
  if (metrics && typeof metrics.tokens_per_second === "number" && Number.isFinite(metrics.tokens_per_second) && metrics.tokens_per_second >= 0)
    parts.push(metrics.tokens_per_second.toFixed(1) + " tokens/s");
  el("metrics").textContent = parts.join(" · ");
  el("metrics").hidden = !parts.length;
}
function describe(error) {
  if (error instanceof TypeError) return "Cannot reach the local server. Start serve.py and try again.";
  if (error.name === "TimeoutError") return "The model took too long. Try a shorter prompt.";
  return error.message || "Something went wrong.";
}
el("settings-toggle").addEventListener("click", () => showSettings(el("settings").hidden));
el("prompt").addEventListener("input", count);
el("clear").addEventListener("click", () => {
  if (el("optimize").disabled) return;
  if ((el("prompt").value || el("context").value || el("output").value)
      && !confirm("Clear this prompt, context and result?")) return;
  for (const field of ["prompt", "context", "output"]) el(field).value = "";
  for (const list of ["changes", "questions", "warnings"]) renderList(list, []);
  el("result").hidden = true;
  count();
  setStatus("");
  el("prompt").focus();
});
el("sidebar").addEventListener("click", () => {
  if (sidebarWindowId === undefined) return;
  // Invoke directly in the user gesture. No asynchronous work before open().
  if ((el("prompt").value || el("output").value || el("context").value)
      && !confirm("The sidebar opens a fresh workspace. Copy anything you want to keep first. Open it?")) return;
  chrome.sidePanel.open({windowId: sidebarWindowId})
    .catch(() => setStatus("Cannot open the sidebar. Continue using this popup.", "error"));
});
el("save").addEventListener("click", async () => {
  const token = el("token").value.trim();
  if (token.length < 24) return setStatus("Paste the access token shown in your server terminal.", "error");
  try {
    await chrome.storage.local.set({accessToken: token});
    setStatus("Token saved on this browser.", "success");
  } catch (error) { setStatus(describe(error), "error"); }
});
el("check").addEventListener("click", async () => {
  try {
    const data = await api("/health", await readToken());
    const note = typeof data.note === "string" ? data.note : "Inference not yet checked.";
    setStatus("Local API connected · " + data.model + " · " + note, data.model_ready === false ? "error" : "success");
  } catch (error) { setStatus(describe(error), "error"); }
});
el("import").addEventListener("click", async () => {
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    if (!tab?.id) throw Error("No active browser tab.");
    const [{result: selected}] = await chrome.scripting.executeScript({
      target: {tabId: tab.id},
      func: () => {
        const active = document.activeElement;
        // Only explicitly selected content; never collect the full page or password fields.
        if (active instanceof HTMLInputElement && active.type === "password") return "";
        if (active instanceof HTMLTextAreaElement || active instanceof HTMLInputElement) {
          if (typeof active.selectionStart === "number" && typeof active.selectionEnd === "number") {
            return active.value.slice(active.selectionStart, active.selectionEnd);
          }
          return "";
        }
        return window.getSelection()?.toString() || "";
      }
    });
    if (!selected?.trim()) return setStatus("Select text in a page first, or copy and paste it here.", "error");
    if (selected.length > 8000) return setStatus("Selection is over 8000 characters. Select a smaller section.", "error");
    if (el("prompt").value.trim() && !confirm("Replace the current prompt with your selection?")) return;
    el("prompt").value = selected;
    count();
    setStatus("Selection imported. Review before optimizing.", "success");
  } catch {
    setStatus("Cannot import from this page. Copy and paste your prompt instead.", "error");
  }
});
el("optimize").addEventListener("click", async () => {
  const prompt = el("prompt").value.trim();
  if (!prompt) return setStatus("Enter a prompt first.", "error");
  const button = el("optimize");
  button.disabled = true;
  for (const field of ["prompt", "context", "platform", "mode", "import", "clear", "sidebar"]) el(field).disabled = true;
  el("result").hidden = true;
  const mode = el("mode").value;
  setStatus(mode === "fast" ? "Optimizing in Fast mode…" : "Optimizing with your model…");
  const started = Date.now();
  const tick = () => { el("waiting").textContent = Math.floor((Date.now() - started) / 1000) + " s elapsed · first run may need to load the model"; };
  el("waiting").hidden = false;
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const token = await readToken();
    if (!token) showSettings(true);
    const data = await api("/optimize", token, {
      prompt, platform: el("platform").value, mode, context: el("context").value.trim()
    });
    if (typeof data.optimized_prompt !== "string" || !Array.isArray(data.changes) || !Array.isArray(data.questions)) {
      throw Error("The server returned an invalid result.");
    }
    el("output").value = data.optimized_prompt;
    const duration = typeof data.elapsed_ms === "number" && Number.isFinite(data.elapsed_ms) ? " · " + (data.elapsed_ms / 1000).toFixed(1) + " s" : "";
    el("model").textContent = "Model: " + data.model + duration;
    showMetrics(data.metrics);
    renderList("changes", data.changes);
    renderList("questions", data.questions);
    renderList("warnings", Array.isArray(data.warnings) ? data.warnings.filter(v => typeof v === "string") : []);
    el("result").hidden = false;
    setStatus("Ready for your review.", "success");
  } catch (error) { setStatus(describe(error), "error"); }
  finally {
    clearInterval(timer);
    el("waiting").hidden = true;
    button.disabled = false;
    for (const field of ["prompt", "context", "platform", "mode", "import", "clear", "sidebar"]) el(field).disabled = false;
  }
});
el("copy").addEventListener("click", async () => {
  try {
    if (!el("output").value.trim()) throw Error("There is no output to copy.");
    await navigator.clipboard.writeText(el("output").value);
    setStatus("Copied. Paste into your preferred AI.", "success");
  } catch (error) {
    el("output").focus();
    el("output").select();
    setStatus("Copy manually using Ctrl+C or Command+C.", "error");
  }
});
(async () => {
  try {
    const token = await readToken();
    if (!el("token").value) el("token").value = token;
    showSettings(!token);
  } catch (error) { setStatus(describe(error), "error"); }
  // Sidebar is optional; the popup remains usable when the API is absent.
  if (!location.pathname.endsWith("/sidepanel.html") && chrome.sidePanel?.open && chrome.windows?.getCurrent) {
    try {
      const current = await chrome.windows.getCurrent();
      if (typeof current.id === "number" && current.id >= 0) {
        sidebarWindowId = current.id;
        el("sidebar").hidden = false;
      }
    } catch { /* Leave the sidebar button hidden. */ }
  }
})();
