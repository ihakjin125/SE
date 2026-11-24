// ============================================================================
// 최초 작성자 : 이학진 (22212050)
// 최초 작성일 : 2026-11-12
// 최종 변경일 : 2026-11-12
// 목적       : U-02 Edge 확장(C-03): 탭 상태 보고와 탭 내용 내리기
// 개정 이력  :
//   2026-11-12 ver.01 최초 작성
// ============================================================================
// C-03 Edge 확장 (U-02). 탭 상태 보고와 탭 내용 내리기만 담당하고, 판단은 데스크톱 앱이 한다.
// NFR-04: URL·제목·본문은 보내지 않고 호스트 이름만 보낸다.
const HOST = "com.pcrm.host";
const NONE = chrome.windows.WINDOW_ID_NONE;
let port = null;
let focusedWindow = NONE;
let tabsTimer = null;

function hostOf(url) {
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.hostname : "";
  } catch {
    return "";
  }
}

function info(t) {
  return {
    tab_id: t.id, window_id: t.windowId, host: hostOf(t.url || t.pendingUrl || ""),
    active: t.active, audible: !!t.audible, pinned: t.pinned, discarded: t.discarded,
    last_accessed: t.lastAccessed ?? null,
  };
}

function post(msg) {
  if (!port) return;
  try {
    port.postMessage(msg);
  } catch (e) {
    console.warn("postMessage failed", e);
  }
}

async function sendTabs() {
  tabsTimer = null;
  const tabs = await chrome.tabs.query({});
  post({ type: "tabs", focused_window: focusedWindow === NONE ? null : focusedWindow,
         tabs: tabs.map(info), ts: Date.now() });
}

// 탭 이벤트가 몰려도 300ms에 한 번만 전체 목록을 보낸다.
function scheduleTabs() {
  if (!tabsTimer) tabsTimer = setTimeout(sendTabs, 300);
}

// DC-03: 앱의 판단과 실행기 재검사를 통과했더라도 마지막으로 한 번 더 막는다.
async function discard(msg) {
  const reply = { type: "discard_result", req_id: msg.req_id, old_tab_id: msg.tab_id };
  try {
    const t = await chrome.tabs.get(msg.tab_id);
    const guard = t.active ? "active" : t.audible ? "audible" : t.pinned ? "pinned"
                : t.discarded ? "already_discarded" : null;
    if (guard) return post({ ...reply, ok: false, error: "guarded: " + guard });
    const d = await chrome.tabs.discard(msg.tab_id);
    post({ ...reply, ok: !!d, new_tab_id: d ? d.id : null,
           error: d ? null : "discard returned undefined" });
  } catch (e) {
    post({ ...reply, ok: false, error: String((e && e.message) || e) });
  }
}

function onMessage(msg) {
  if (msg.type === "get_tabs") sendTabs();
  else if (msg.type === "discard") discard(msg);
  else if (msg.type === "ping") post({ type: "pong", req_id: msg.req_id });
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener(onMessage);
  port.onDisconnect.addListener(() => {
    console.warn("native host disconnected:", chrome.runtime.lastError?.message);
    port = null;
    setTimeout(connect, 5000);  // FR-18: 끊기면 재연결만 시도
  });
  scheduleTabs();
}

chrome.windows.onFocusChanged.addListener((id) => { focusedWindow = id; scheduleTabs(); });
chrome.tabs.onActivated.addListener(({ tabId }) => {
  post({ type: "event", event: "activated", tab_id: tabId, ts: Date.now() });
  scheduleTabs();
});
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if ("discarded" in change || "audible" in change || "pinned" in change ||
      change.status === "complete" || "url" in change) {
    const c = {};  // url·title이 섞이지 않도록 필요한 필드만 복사
    for (const k of ["discarded", "status", "audible", "pinned"]) if (k in change) c[k] = change[k];
    post({ type: "event", event: "updated", tab_id: tabId, change: c, ts: Date.now() });
    scheduleTabs();
  }
});
chrome.tabs.onRemoved.addListener(scheduleTabs);
chrome.tabs.onCreated.addListener(scheduleTabs);
chrome.tabs.onReplaced.addListener((added, removed) => {
  post({ type: "event", event: "replaced", tab_id: added, old_tab_id: removed, ts: Date.now() });
  scheduleTabs();
});

chrome.windows.getLastFocused().then((w) => { if (w && w.focused) focusedWindow = w.id; })
  .finally(connect);
