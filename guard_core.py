#!/usr/bin/env python3
"""Local state, API, and generated browser guard for Word and Site Guard."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import urllib.request
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


FIRST_WAIT_DAYS = 7
WAIT_INCREMENT_DAYS = 7
MAX_WORDS = 900
MAX_WORD_LENGTH = 100
API_PORT = 38493
APP_DIR = Path.home() / ".local" / "share" / "word-site-guard-kali"
STATE_FILE = APP_DIR / "state.json"
EXTENSION_DIR = APP_DIR / "browser-extension"


def normalize_words(values: list[Any]) -> list[str]:
    words: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        word = value.strip()
        if not word:
            continue
        if len(word) > MAX_WORD_LENGTH:
            raise ValueError(f"Each word or phrase must be {MAX_WORD_LENGTH} characters or fewer.")
        key = word.casefold()
        if key not in seen:
            words.append(word)
            seen.add(key)
    if len(words) > MAX_WORDS:
        raise ValueError(f"Use no more than {MAX_WORDS} blocked words.")
    return words


def advance_missed_removals(state: dict[str, Any], today: date | None = None) -> bool:
    today = today or date.today()
    pending = state.setdefault("pending_removals", {})
    changed = False
    for word, entry in list(pending.items()):
        if not isinstance(entry, dict):
            del pending[word]
            changed = True
            continue
        if word not in state["words"]:
            del pending[word]
            changed = True
            continue
        try:
            due_date = date.fromisoformat(entry["due_date"])
            wait_days = int(entry["wait_days"])
        except (KeyError, TypeError, ValueError):
            del pending[word]
            changed = True
            continue
        if today > due_date:
            wait_days = max(FIRST_WAIT_DAYS, wait_days) + WAIT_INCREMENT_DAYS
            due_date += timedelta(days=wait_days)
            while today > due_date:
                wait_days += WAIT_INCREMENT_DAYS
                due_date += timedelta(days=wait_days)
            pending[word] = {
                "wait_days": wait_days,
                "due_date": due_date.isoformat(),
            }
            changed = True
    return changed


class GuardState:
    def __init__(self, path: Path = STATE_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict) or not isinstance(loaded.get("words", []), list):
                raise ValueError("state must contain a word list")
            words = normalize_words(loaded.get("words", []))
            pending = loaded.get("pending_removals", {})
            if not isinstance(pending, dict):
                pending = {}
            self.data: dict[str, Any] = {"words": words, "pending_removals": pending}
        except FileNotFoundError:
            self.data = {"words": [], "pending_removals": {}}
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as error:
            raise RuntimeError(f"Could not load {self.path}: {error}") from error
        if advance_missed_removals(self.data):
            self.save()

    def save(self) -> None:
        with self.lock:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(self.path.parent, 0o700)
            fd, temp_path = tempfile.mkstemp(prefix=".state-", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    json.dump(self.data, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                os.replace(temp_path, self.path)
            except BaseException:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass
                raise

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            self._reload()
            if advance_missed_removals(self.data):
                self.save()
            return {
                "words": list(self.data["words"]),
                "pending_removals": json.loads(json.dumps(self.data["pending_removals"])),
            }

    def _reload(self) -> None:
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (json.JSONDecodeError, OSError) as error:
            raise RuntimeError(f"Could not reload {self.path}: {error}") from error
        if not isinstance(loaded, dict) or not isinstance(loaded.get("words", []), list):
            raise RuntimeError(f"Invalid state file: {self.path}")
        self.data = {
            "words": normalize_words(loaded.get("words", [])),
            "pending_removals": loaded.get("pending_removals", {})
            if isinstance(loaded.get("pending_removals", {}), dict) else {},
        }

    def add_word(self, word: str) -> str:
        words = normalize_words([word])
        if not words:
            raise ValueError("Enter a word or phrase.")
        word = words[0]
        with self.lock:
            self._reload()
            if any(existing.casefold() == word.casefold() for existing in self.data["words"]):
                raise ValueError("That word or phrase is already blocked.")
            if len(self.data["words"]) >= MAX_WORDS:
                raise ValueError(f"Use no more than {MAX_WORDS} blocked words.")
            self.data["words"].append(word)
            self.save()
        return word

    def schedule_removal(self, word: str, today: date | None = None) -> date:
        today = today or date.today()
        with self.lock:
            self._reload()
            if word not in self.data["words"]:
                raise ValueError("That word is not on the block list.")
            if word in self.data["pending_removals"]:
                raise ValueError("A removal is already pending for that word.")
            due = today + timedelta(days=FIRST_WAIT_DAYS)
            self.data["pending_removals"][word] = {
                "wait_days": FIRST_WAIT_DAYS,
                "due_date": due.isoformat(),
            }
            self.save()
            return due

    def cancel_removal(self, word: str) -> None:
        with self.lock:
            self._reload()
            if word not in self.data["pending_removals"]:
                raise ValueError("There is no pending removal for that word.")
            del self.data["pending_removals"][word]
            self.save()

    def confirm_removal(self, word: str, today: date | None = None) -> None:
        today = today or date.today()
        with self.lock:
            self._reload()
            entry = self.data["pending_removals"].get(word)
            if not entry:
                raise ValueError("There is no pending removal for that word.")
            due = date.fromisoformat(entry["due_date"])
            if today != due:
                raise ValueError(f"Removal can only be confirmed on {due.isoformat()}.")
            self.data["words"].remove(word)
            del self.data["pending_removals"][word]
            self.save()


class LocalApiServer:
    def __init__(self, state: GuardState):
        self.state = state
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path != "/terms":
                    self.send_error(404)
                    return
                body = json.dumps(owner.state.snapshot(), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format: str, *_args: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", API_PORT), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def api_is_ready(timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{API_PORT}/terms", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def wait_for_api(timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if api_is_ready(timeout=0.5):
            return True
        time.sleep(0.25)
    return False


def _extension_manifest() -> dict[str, Any]:
    return {
        "manifest_version": 3,
        "name": "Word and Site Guard (local)",
        "version": "1.6.0",
        "description": "Blocks configured URL and page-text matches using the local guard app.",
        "permissions": [
            "storage",
            "alarms",
            "tabs",
            "declarativeNetRequest",
            "declarativeNetRequestWithHostAccess",
        ],
        "host_permissions": [
            "http://127.0.0.1/*",
            "http://*/*",
            "https://*/*",
        ],
        "background": {"service_worker": "background.js"},
        "content_scripts": [
            {
                "matches": ["http://*/*", "https://*/*"],
                "css": ["page-gate.css"],
                "js": ["content.js"],
                "run_at": "document_start",
                "all_frames": True,
            }
        ],
        "web_accessible_resources": [
            {"resources": ["blocked.html"], "matches": ["http://*/*", "https://*/*"]}
        ],
    }


def _background_script(port: int) -> str:
    return f'''\
"use strict";
const API_URL = "http://127.0.0.1:{port}/terms";
const FIRST_RULE_ID = 1;
const MAX_WORDS = {MAX_WORDS};
let syncInFlight = null;

function escapeRegex(value) {{
  return value.replace(/[.*+?^${{}}()|[\\]\\\\]/g, "\\\\$&");
}}

function buildRules(words) {{
  const blockedPage = chrome.runtime.getURL("blocked.html");
  return words.map((word, index) => {{
    const encoded = escapeRegex(encodeURIComponent(word))
      .replace(/%20/gi, "(?:%20|\\\\+)");
    return {{
      id: FIRST_RULE_ID + index,
      priority: 1,
      action: {{ type: "redirect", redirect: {{ url: blockedPage }} }},
      condition: {{
        regexFilter: "^https?://.*" + encoded + ".*",
        isUrlFilterCaseSensitive: false,
        resourceTypes: ["main_frame"]
      }}
    }};
  }});
}}

async function syncRules() {{
  const response = await fetch(API_URL, {{ cache: "no-store" }});
  if (!response.ok) throw new Error("Local guard returned HTTP " + response.status);
  const payload = await response.json();
  const words = Array.isArray(payload.words) ? payload.words : [];
  if (words.length > MAX_WORDS) throw new Error("Too many blocked words");
  const existing = await chrome.declarativeNetRequest.getDynamicRules();
  const managed = existing.filter(rule =>
    rule.id >= FIRST_RULE_ID && rule.id < FIRST_RULE_ID + MAX_WORDS
  );
  await chrome.declarativeNetRequest.updateDynamicRules({{
    removeRuleIds: managed.map(rule => rule.id),
    addRules: buildRules(words)
  }});
  await chrome.storage.local.set({{ blockedWords: words, lastSync: Date.now() }});
}}

function startSync() {{
  syncOnce().catch(error => console.error("Word and Site Guard sync failed:", error));
}}

function syncOnce() {{
  if (!syncInFlight) {{
    syncInFlight = syncRules().finally(() => {{ syncInFlight = null; }});
  }}
  return syncInFlight;
}}

async function getBlockedWords() {{
  const cached = await chrome.storage.local.get("blockedWords");
  try {{
    await syncOnce();
  }} catch (error) {{
    if (!Array.isArray(cached.blockedWords)) throw error;
    console.error("Using the last saved block list because the local app is unavailable:", error);
  }}
  const result = await chrome.storage.local.get("blockedWords");
  if (!Array.isArray(result.blockedWords)) throw new Error("The blocked-word list is unavailable.");
  return result.blockedWords;
}}

chrome.runtime.onInstalled.addListener(() => {{
  chrome.alarms.create("sync-list", {{ periodInMinutes: 1 }});
  startSync();
}});
chrome.runtime.onStartup.addListener(() => {{
  chrome.alarms.create("sync-list", {{ periodInMinutes: 1 }});
  startSync();
}});
chrome.alarms.onAlarm.addListener(alarm => {{
  if (alarm.name === "sync-list") startSync();
}});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {{
  if (message && message.type === "get-blocked-words") {{
    getBlockedWords().then(
      words => sendResponse({{ words }}),
      error => sendResponse({{ error: String(error) }})
    );
    return true;
  }}
  if (message && message.type === "block-tab") {{
    const tabId = sender.tab && sender.tab.id;
    if (tabId === undefined) {{
      sendResponse({{ ok: false, error: "No browser tab is available." }});
      return false;
    }}
    chrome.tabs.update(tabId, {{
      url: chrome.runtime.getURL("blocked.html") + "?reason=" + encodeURIComponent(message.reason || "blocked")
    }}).then(
      () => sendResponse({{ ok: true }}),
      error => sendResponse({{ ok: false, error: String(error) }})
    );
    return true;
  }}
  return false;
}});
'''


def _content_script() -> str:
    return r'''
"use strict";
let blockedWords = [];
let wordListReady = false;
let pageBlocked = false;

function matchesWord(text) {
  const value = String(text || "").toLocaleLowerCase();
  return blockedWords.some(word => value.includes(String(word).toLocaleLowerCase()));
}

function getPageText() {
  const body = document.body && document.body.cloneNode(true);
  if (!body) return document.title || "";
  body.querySelectorAll("script,style,noscript,template,[hidden],[aria-hidden='true']")
    .forEach(element => element.remove());
  return (document.title || "") + "\n" + (body.innerText || body.textContent || "");
}

function hideAndBlock(reason) {
  if (pageBlocked) return;
  pageBlocked = true;
  document.documentElement.classList.remove("wsg-ready");
  observer.disconnect();
  chrome.runtime.sendMessage({type: "block-tab", reason}).catch(error => {
    console.error("Could not block matching page:", error);
  });
}

function stopEvent(event) {
  event.preventDefault();
  event.stopImmediatePropagation();
}

function editableRoot(target) {
  if (!(target instanceof Element)) return null;
  const root = target.closest("input,textarea,[contenteditable='true'],[contenteditable='']");
  if (!root || root.disabled || root.readOnly) return null;
  if (root instanceof HTMLInputElement &&
      /^(button|checkbox|color|file|hidden|image|password|radio|reset|submit)$/i.test(root.type)) return null;
  return root;
}

const lastAllowedValues = new WeakMap();

function isTextField(root) {
  return root instanceof HTMLTextAreaElement ||
    (root instanceof HTMLInputElement &&
      /^(email|search|tel|text|url)$/i.test(root.type));
}

function rememberAllowedValue(root) {
  if (isTextField(root)) {
    lastAllowedValues.set(root, {
      value: root.value,
      start: root.selectionStart,
      end: root.selectionEnd
    });
  }
}

function restoreAllowedValue(root, previous) {
  const prototype = root instanceof HTMLTextAreaElement
    ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, "value").set.call(root, previous.value);
  if (previous.start !== null && previous.end !== null) {
    root.setSelectionRange(previous.start, previous.end);
  }
}

function textAndSelection(root) {
  if (root instanceof HTMLInputElement || root instanceof HTMLTextAreaElement) {
    if (root.selectionStart === null || root.selectionEnd === null) return null;
    return {text: root.value, start: root.selectionStart, end: root.selectionEnd};
  }
  const selection = document.getSelection();
  if (!selection || !selection.rangeCount || !root.contains(selection.anchorNode)) return null;
  const range = selection.getRangeAt(0);
  if (!root.contains(range.focusNode)) return null;
  const prefix = document.createRange();
  prefix.selectNodeContents(root);
  prefix.setEnd(range.startContainer, range.startOffset);
  return {text: root.textContent || "", start: prefix.toString().length,
    end: prefix.toString().length + range.toString().length};
}

function insertionWouldMatch(root, inserted) {
  if (typeof inserted !== "string") return false;
  const current = textAndSelection(root);
  if (!current) return matchesWord(inserted);
  const next = current.text.slice(0, current.start) + inserted + current.text.slice(current.end);
  return matchesWord(next);
}

const observer = new MutationObserver(() => {
  if (pageBlocked || scanScheduled) return;
  scanScheduled = true;
  setTimeout(() => {
    scanScheduled = false;
    if (matchesWord(location.href) || matchesWord(getPageText())) {
      hideAndBlock("updated-page");
    }
  }, 150);
});
let scanScheduled = false;

document.addEventListener("beforeinput", event => {
  if (!wordListReady) {
    stopEvent(event);
    return;
  }
  const root = editableRoot(event.target);
  if (!root || !event.inputType.startsWith("insert")) return;
  const inserted = typeof event.data === "string" ? event.data :
    event.dataTransfer && event.dataTransfer.getData("text/plain");
  if (typeof inserted === "string" && insertionWouldMatch(root, inserted)) {
    stopEvent(event);
  }
}, true);

document.addEventListener("paste", event => {
  if (!wordListReady) {
    stopEvent(event);
    return;
  }
  const root = editableRoot(event.target);
  const text = event.clipboardData && event.clipboardData.getData("text/plain");
  if (root && text && insertionWouldMatch(root, text)) {
    stopEvent(event);
  }
}, true);

document.addEventListener("focusin", event => {
  const root = editableRoot(event.target);
  if (root) rememberAllowedValue(root);
}, true);

document.addEventListener("input", event => {
  const root = editableRoot(event.target);
  if (!root || !isTextField(root)) return;
  if (!wordListReady) {
    const previous = lastAllowedValues.get(root);
    if (previous) restoreAllowedValue(root, previous);
    stopEvent(event);
    return;
  }
  if (matchesWord(root.value)) {
    const previous = lastAllowedValues.get(root);
    if (previous) restoreAllowedValue(root, previous);
    stopEvent(event);
    return;
  }
  rememberAllowedValue(root);
}, true);

document.addEventListener("submit", event => {
  if (!wordListReady) {
    stopEvent(event);
    return;
  }
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  const values = [...form.querySelectorAll("input,textarea,[contenteditable='true'],[contenteditable='']")]
    .filter(field => !(field instanceof HTMLInputElement && /^(password|hidden|button|submit|reset)$/i.test(field.type)))
    .map(field => field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement
      ? field.value : field.textContent || "");
  if (matchesWord(values.join("\n"))) {
    stopEvent(event);
    hideAndBlock("blocked-search");
  }
}, true);

function fetchBlockedWords() {
  return chrome.runtime.sendMessage({type: "get-blocked-words"}).then(result => {
    if (!result || !Array.isArray(result.words)) {
      throw new Error(result && result.error ? result.error : "Block list is unavailable.");
    }
    blockedWords = result.words;
    wordListReady = true;
  });
}

async function scanBeforeReveal() {
  try {
    const wordsPromise = fetchBlockedWords();
    const loadPromise = document.readyState === "complete" ? Promise.resolve() :
      new Promise(resolve => window.addEventListener("load", resolve, {once: true}));
    await Promise.all([wordsPromise, loadPromise]);
    if (matchesWord(location.href) || matchesWord(getPageText())) {
      hideAndBlock("page-text");
      return;
    }
    observer.observe(document.documentElement, {subtree: true, childList: true, characterData: true});
    document.documentElement.classList.add("wsg-ready");
  } catch (error) {
    console.error("Page scan failed; keeping page hidden:", error);
    hideAndBlock("scan-error");
  }
}

scanBeforeReveal();

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.blockedWords) {
    blockedWords = Array.isArray(changes.blockedWords.newValue)
      ? changes.blockedWords.newValue : [];
    wordListReady = true;
    if (matchesWord(location.href) || matchesWord(getPageText())) hideAndBlock("updated-list");
  }
});
'''


def _blocked_page() -> str:
    return """<!doctype html>
<html lang="hi"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>एक पल अपने लिए</title>
<style>
:root{color-scheme:light dark}
*{box-sizing:border-box}
body{font:16px/1.8 system-ui,"Noto Sans Devanagari",sans-serif;display:grid;min-height:100vh;place-items:center;margin:0;padding:24px;background:#f4f6f2;color:#233329}
main{width:min(100%,720px);padding:clamp(24px,5vw,44px);border-radius:20px;background:#fff;box-shadow:0 12px 40px #20362618}
h1{margin:0 0 8px;font-size:clamp(1.7rem,4vw,2rem)}
.intro{margin:0 0 24px;color:#516257;font-weight:600}
blockquote{margin:14px 0;padding:14px 18px;border-left:3px solid #6b9778;background:#f5f8f4;border-radius:0 10px 10px 0}
.closing{margin:24px 0 0;font-weight:700}
h2{margin:28px 0 8px;font-size:1.15rem}
.remember{margin:0;font-weight:700}
@media(prefers-color-scheme:dark){body{background:#171d19;color:#e5eee7}main{background:#232c26;box-shadow:none}.intro{color:#bdcbbf}blockquote{background:#2c3830;border-color:#8fbd9c}}
</style>
<main>
<h1>एक पल अपने लिए 🤍</h1>
<p class="intro">ठहरो, सोचो और स्वयं को याद करो।</p>
<blockquote>हर इच्छा पूरी करना ज़रूरी नहीं, स्वयं पर नियंत्रण रखना ही असली शक्ति है।</blockquote>
<blockquote>क्षणिक आनंद के लिए अपना समय, शांति और आत्मसम्मान मत खोओ।</blockquote>
<blockquote>दूसरों की दुनिया में उलझने के बजाय अपनी दुनिया संवारो।</blockquote>
<blockquote>तुम अपने विचारों से नहीं, अपने चुनावों और कर्मों से पहचाने जाते हो।</blockquote>
<blockquote>जो तुम्हें तुम्हारे लक्ष्य से दूर करे, उससे दूरी बनाना सीखो।</blockquote>
<h2>याद रखो:</h2>
<p class="closing">तुम्हारे सपने बड़े हैं, समय अनमोल है और भविष्य तुम्हारे आज के निर्णयों से बनेगा।</p>
<p class="remember">मन पर नियंत्रण रखो। लक्ष्य पर ध्यान दो। स्वयं को बेहतर बनाओ। 🤍</p>
</main>
</body>
</html>"""


def install_extension(port: int, directory: Path = EXTENSION_DIR) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    files = {
        "manifest.json": json.dumps(_extension_manifest(), indent=2) + "\n",
        "background.js": _background_script(port),
        "content.js": _content_script(),
        "page-gate.css": "html:not(.wsg-ready) { visibility: hidden !important; }\n",
        "blocked.html": _blocked_page(),
    }
    for name, contents in files.items():
        (directory / name).write_text(contents, encoding="utf-8")
    os.chmod(directory, 0o700)
