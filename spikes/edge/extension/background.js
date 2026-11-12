// WBS 2.2 검증용 확장: 탭 메타데이터 보고 + 탭 내용 내리기 명령 수행.
// NFR-04: URL·제목·본문은 보내지 않고 호스트 이름만 보낸다.
const HOST = "com.pcrm.spike";
let port = null;

function hostOf(url) {
  try {
    const u = new URL(url);
    return u.protocol.startsWith("http") ? u.hostname : "";
  } catch {
    return "";
  }
}

function info(t) {
  return {
    tab_id: t.id, window_id: t.windowId, host: hostOf(t.url || t.pendingUrl || ""),
    active: t.active, audible: !!t.audible, pinned: t.pinned, discarded: t.discarded,
    last_accessed: t.lastAccessed ?? null, status: t.status,
  };
}

function post(msg) {
  if (port) port.postMessage(msg);
}

async function onMessage(msg) {
  if (msg.type === "ping") {
    post({ type: "pong", seq: msg.seq });
  } else if (msg.type === "get_tabs") {
    const tabs = await chrome.tabs.query({});
    post({ type: "tabs", tabs: tabs.map(info) });
  } else if (msg.type === "discard") {
    try {
      const t = await chrome.tabs.discard(msg.tab_id);
      post({ type: "discard_result", req_id: msg.req_id, ok: !!t,
             old_tab_id: msg.tab_id, new_tab_id: t ? t.id : null,
             error: t ? null : "discard returned undefined" });
    } catch (e) {
      post({ type: "discard_result", req_id: msg.req_id, ok: false,
             old_tab_id: msg.tab_id, error: String(e && e.message || e) });
    }
  }
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener((m) => { onMessage(m); });
  port.onDisconnect.addListener(() => {
    console.warn("native host disconnected:", chrome.runtime.lastError?.message);
    port = null;
    setTimeout(connect, 5000);  // FR-18: 끊기면 탭 제어는 멈추고 재연결만 시도
  });
  post({ type: "hello", version: chrome.runtime.getManifest().version, ua: navigator.userAgent });
}

chrome.tabs.onActivated.addListener(({ tabId, windowId }) =>
  post({ type: "event", event: "activated", tab_id: tabId, window_id: windowId, ts: Date.now() }));
chrome.tabs.onUpdated.addListener((tabId, change, tab) => {
  if ("discarded" in change || change.status === "complete" || "audible" in change) {
    const c = {};  // url·title이 섞이지 않도록 필요한 필드만 복사
    for (const k of ["discarded", "status", "audible"]) if (k in change) c[k] = change[k];
    post({ type: "event", event: "updated", tab_id: tabId, change: c, tab: info(tab), ts: Date.now() });
  }
});
chrome.tabs.onRemoved.addListener((tabId) =>
  post({ type: "event", event: "removed", tab_id: tabId, ts: Date.now() }));

connect();
