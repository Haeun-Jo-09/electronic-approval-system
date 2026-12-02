import { openDocument, newScan, settings } from "./work.js";

import { noticeButton, openNotice } from "./push.js";
import { reportButton } from "./reports.js";

const publicStatuses = ["submitted", "pending", "revision", "approved", "rejected"];
export const states = {
  submitted: "제출 완료",
  pending: "승인 대기",
  revision: "수정 요청",
  approved: "승인 완료",
  rejected: "반려",
  expired: "기한 만료",
  withdrawn: "회수",
  reapproval: "재결재 대기",
};
export const S = {
  user: null,
  config: {},
  screen: "board",
  page: 0,
  q: "",
  status: "",
  seq: 0,
  activity: Date.now(),
  touch: 0,
};
const root = document.querySelector("#main"),
  nav = document.querySelector("#nav"),
  dlg = document.querySelector("#overlay");
export const main = root;
let toastTimer;

export function h(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const kid of kids.flat(Infinity))
    if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
  return node;
}
export const btn = (text, cb, cls = "quiet") =>
  h("button", { type: "button", class: cls, onclick: cb }, text);
export const field = (name, el) => h("label", {}, name, el);
export const input = (type, attrs = {}) => h("input", { type, ...attrs });
export const statusTag = (k) =>
  h("span", { class: "status " + k }, states[k] || k);
const reviewStages = {
  subjects: "과목별 결재 중",
  manager: "담당 선생님 결재 대기",
  principal: "교장 선생님 최종 결재 대기",
};
export const schoolStage = (stage, status, reapproval = false) => {
  if (reapproval && status === "pending") return "재결재 · " + (reviewStages[stage] || "대기");
  return reviewStages[stage] || (status === "approved" ? "교장 최종 승인" : states[status]);
};
export function subjectList(subjects, documentStatus) {
  const stateLabel = { pending: "대기", approved: "승인", partial: "일부 승인", rejected: "거절" };
  const useLabel = { allowed: "사용 가능", partial: "일부 사용 가능", denied: "최종 사용 불가" };
  const terminal = ["approved", "rejected", "expired", "withdrawn"].includes(documentStatus);
  return h(
    "ul", { class: "subject-list", "aria-label": "과목별 상태" },
    subjects.map(({name, state, use}) => {
      let label = stateLabel[state];
      if (terminal) label = useLabel[use];
      else if (use === "denied" && state !== "rejected") label = "취소";
      const color = use === "denied" ? "rejected"
        : use === "allowed" || use === "partial" ? "approved" : "pending";
      const subjectName = use === "denied" ? h("del", {}, name) : name;
      return h("li", { class: "subject-chip " + color }, subjectName, " " + label);
    }),
  );
}
export const fmt = (t) =>
  new Intl.DateTimeFormat("ko-KR", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "Asia/Seoul",
  }).format(new Date(t * 1000));
export const opt = (val, label) => h("option", { value: val }, label);
export function notify(text) {
  const el = document.querySelector("#toast");
  el.textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.replaceChildren(), 4300);
}
let disposeModal;
function dispose() {
  disposeModal?.();
  disposeModal = undefined;
}
export function modal(title, body, cleanup) {
  dispose();
  disposeModal = cleanup;
  document.querySelector("#dialog-title").textContent = title;
  document.querySelector("#dialog-body").replaceChildren(body);
  if (!dlg.open) dlg.showModal();
}
export function close() {
  dispose();
  if (dlg.open) dlg.close();
  document.querySelector("#dialog-body").replaceChildren();
}
document.querySelector("#close").onclick = close;
dlg.addEventListener("close", () => {
  if (!dlg.open) close();
});
export function actionForm(content, label, callback) {
  const error = h("p", { class: "error", role: "alert" }),
    submit = h("button", { type: "submit", class: "btn" }, label);
  const form = h(
    "form",
    { class: "stack", autocomplete: "off" },
    ...content,
    error,
    submit,
  );
  form.onsubmit = async (e) => {
    e.preventDefault();
    submit.disabled = true;
    error.textContent = "";
    try {
      await callback(form);
    } catch (ex) {
      error.textContent = ex.message;
    } finally {
      submit.disabled = false;
    }
  };
  return form;
}
export async function api(url, data) {
  const epoch = S.seq,
    old = S.user;
  const response = await fetch(url, {
    cache: "no-store",
    credentials: "same-origin",
    ...(data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }),
  });
  const value = await response.json();
  if (old && (old !== S.user || (epoch !== S.seq && S.screen === "board")))
    throw Error("세션이 종료되었습니다.");
  if (!response.ok) {
    if (response.status === 401 && S.user && url !== "/api/login") {
      clearPrivate();
      board();
    }
    throw Object.assign(Error(value.error || "요청을 처리할 수 없습니다."), { status: response.status });
  }
  return value;
}
function clearPrivate() {
  sessionStorage.removeItem("approvalTarget");
  sessionStorage.removeItem("noticeTarget");
  close();
  S.user = null;
  S.seq++;
  S.page = 0;
  S.q = "";
  S.status = "";
  S.screen = "board";
  root.replaceChildren();
  nav.replaceChildren();
  document.querySelector("#toast").replaceChildren();
}
export async function leave() {
  clearPrivate();
  const done = fetch("/api/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: "{}",
    keepalive: true,
  });
  try {
    await done;
  } catch {
    notify("연결이 끊겼습니다. 공용 PC 창을 닫아 주세요.");
  }
  await board();
}
function login(role, submitScan = false) {
  const student = role === "student",
    roleSelect = h(
      "select",
      {},
      opt("staff", "승인자"),
      opt("admin", "관리자"),
    );
  roleSelect.value = role;
  if (!student && !S.config.demo) {
    const enabled = S.config.google;
    const start = btn("Google 계정으로 로그인", () => {
      location.assign("/api/google/start?role=" + roleSelect.value);
    }, "btn");
    start.disabled = !enabled;
    modal("교직원 로그인", h("div", {class: "stack"},
      field("접속 권한", roleSelect),
      h("p", {class: "muted"}, enabled
        ? "관리자가 등록한 개인 Gmail 계정을 선택해 주세요."
        : "Google 로그인을 사용할 수 없습니다. 관리자에게 설정을 확인해 주세요."),
      start));
    return;
  }
  const id = input("text", {
    required: true,
    autocomplete: "off",
    ...(student
      ? {
          inputmode: "numeric",
          pattern: "[0-9]{4}",
          maxlength: 4,
          placeholder: "4자리 학번",
        }
      : { placeholder: "교직원 계정" }),
  });
  const pw = input("password", {
    required: true,
    autocomplete: "off",
    ...(student
      ? {
          inputmode: "numeric",
          pattern: "[0-9]{6}",
          maxlength: 6,
          placeholder: "6자리 PIN",
        }
      : {}),
  });
  const form = actionForm(
    [
      student
        ? h(
            "p",
            { class: "muted" },
            "DICS-Core 학번과 PIN으로 본인 기안서를 확인하세요.",
          )
        : field("접속 권한", roleSelect),
      field(student ? "학번" : "교직원 ID 또는 이메일", id),
      field(student ? "PIN" : "비밀번호", pw),
    ],
    "로그인",
    async () => {
      await api("/api/login", {
        role: student ? "student" : roleSelect.value,
        login: id.value,
        password: pw.value,
      });
      pw.value = "";
      const u = await api("/api/me");
      S.user = u;
      S.activity = Date.now();
      S.touch = 0;
      close();
      S.q = "";
      S.page = 0;
      S.status = "";
      await openLanding();
      if (submitScan) newScan();
    },
  );
  modal(student ? "학생 본인 확인" : "교직원 로그인", form);
  id.focus();
}
function header() {
  nav.replaceChildren(
    S.user
      ? h(
          "div",
          { class: "actions" },
          h("span", { class: "usernav" }, S.user.label),
          btn("로그아웃", leave),
        )
      : btn("교직원 로그인", () => login("staff")),
  );
}
function empty(title, desc) {
  return h(
    "div",
    { class: "empty" },
    h("span", { class: "emptyMark", "aria-hidden": true }, "▤"),
    h("b", {}, title),
    h("p", {}, desc),
  );
}
function filters(privateView, reload) {
  const q = input("search", {
    value: S.q,
    placeholder: privateView ? (S.user?.role === "admin" ? "접수번호, 문서명, 학번 또는 성명" : "접수번호 또는 문서명") : "예시  A2C74-8D9F1",
    maxlength: 160,
  });
  const sel = h(
    "select",
    {},
    opt("", "모든 상태"),
    (privateView ? Object.keys(states) : publicStatuses).map(k => opt(k, states[k])),
    privateView && S.user?.role !== "student"
      ? opt("overdue", "2시간 이상 승인 대기")
      : null,
  );
  sel.value = S.status;
  const run = () => {
    S.q = q.value.trim();
    S.status = sel.value;
    S.page = 0;
    reload();
  };
  const f = h(
    "form",
    {
      class: "filters",
      onsubmit: (e) => {
        e.preventDefault();
        run();
      },
    },
    h(
      "label",
      { class: "search" },
      privateView ? "문서 검색" : "접수번호 검색",
      q,
    ),
    field("진행 상태", sel),
    h("button", { type: "submit", class: "quiet" }, "조회"),
  );
  sel.onchange = run;
  return f;
}
function pager(total, size, reload) {
  if (total <= size && !S.page) return null;
  const prev = btn("이전", () => {
      S.page--;
      reload();
    }),
    next = btn("다음", () => {
      S.page++;
      reload();
    });
  prev.disabled = S.page === 0;
  next.disabled = (S.page + 1) * size >= total;
  return h(
    "div",
    { class: "pager" },
    prev,
    h("span", {}, S.page + 1 + " / " + Math.max(1, Math.ceil(total / size))),
    next,
  );
}
function params() {
  return new URLSearchParams({ q: S.q, status: S.status, page: S.page });
}
let refresh = null;
export function enter(screen) {
  S.seq++;
  S.screen = screen;
  refresh = null;
  header();
  return S.seq;
}
export async function board() {
  const epoch = enter("board");
  const stats = h("div", { class: "stats" }),
    meta = h("small", {}),
    content = h("div", {});
  const hero = h(
    "section",
    { class: "hero" },
    h(
      "div",
      {},
      h("h1", {}, "기안서 진행 현황"),
      h("p", {}, "제출할 때 받은 접수번호로 현재 상태를 확인하세요."),
    ),
    h(
      "div",
      { class: "actions" },
      btn("수정내용 확인하기", () => login("student"), "btn"),
      btn("기안서 제출", () => S.config.kiosk ? newScan() : login("student", true)),
    ),
  );
  root.replaceChildren(
    hero,
    stats,
    h(
      "section",
      { class: "panel" },
      h(
        "div",
        { class: "sectionhead" },
        h(
          "div",
          {},
          h("h2", {}, "로비 현황판"),
          h("p", { class: "note" }, "완료·반려 문서는 최근 7일간 표시됩니다."),
        ),
        meta,
      ),
      filters(false, board),
      content,
    ),
  );
  async function update() {
    try {
      const data = await api("/api/board?" + params());
      if (epoch !== S.seq) return;
      meta.textContent =
        "5초마다 갱신 · " +
        new Date(data.asof * 1000).toLocaleTimeString("ko-KR", {
          timeZone: "Asia/Seoul",
        });
      stats.replaceChildren(
        ...publicStatuses.map((k) => {
          const b = btn(
            "",
            () => {
              S.status = S.status === k ? "" : k;
              S.page = 0;
              board();
            },
            "stat" + (S.status === k ? " selected" : ""),
          );
          b.setAttribute("aria-pressed", S.status === k);
          b.append(statusTag(k), h("strong", {}, data.counts[k] || "0"));
          return b;
        }),
      );
      const bySubject = data.items.some((d) => d.subjects?.length);
      const table = h(
        "table",
        {},
        h(
          "thead",
          {},
          h("tr", {}, h("th", {}, "접수번호"), h("th", {}, "진행 상태"), bySubject ? h("th", {}, "과목별 상태") : null),
        ),
        h(
          "tbody",
          {},
          data.items.map((d) =>
            h(
              "tr",
              {},
              h("td", { class: "code" }, d.code),
              h("td", {}, statusTag(d.status), d.stage ? h("small", {class:"stage-name"}, schoolStage(d.stage,d.status,d.reapproval)) : null),
              bySubject ? h("td", {}, d.subjects?.length ? subjectList(d.subjects, d.status) : "—") : null,
            ),
          ),
        ),
      );
      content.replaceChildren(
        data.items.length
          ? h("div", { class: "tablewrap" }, table)
          : empty(
              "표시할 기안서가 없습니다.",
              S.q || S.status
                ? "검색 조건을 변경해 보세요."
                : "기안서가 접수되면 이곳에 표시됩니다.",
            ),
      );
      const pageNav = pager(data.total, 12, board);
      if (pageNav) content.append(pageNav);
    } catch (e) {
      if (epoch === S.seq) meta.textContent = "갱신 실패 · 연결 확인 중";
    }
  }
  refresh = update;
  await update();
}
export async function portal() {
  if (!S.user) return board();
  const epoch = enter("list"),
    role = S.user.role;
  const list = h("div", {}),
    count = h("small", {});
  const controls = h("div", { class: "actions" });
  if (role !== "staff") controls.append(btn("기안서 접수", newScan, "btn"));
  if (role !== "student") controls.append(noticeButton(S.user));
  if (role === "admin") controls.append(reportButton(), btn("운영 설정", settings));
  const title = {
    student: "내 기안서",
    staff: "교직원 결재함",
    admin: "기안서 관리",
  }[role];
  root.replaceChildren(
    h(
      "section",
      { class: "sectionhead titlebar" },
      h(
        "div",
        {},
        h("h1", {}, title),
        h(
          "p",
          { class: "muted bannerline" },
          role === "student"
            ? "최근 한 달 이력을 볼 수 있어요. 30초 동안 사용하지 않으면 로비로 돌아갑니다."
            : role === "staff"
              ? "현재 검토할 문서와 결재에 참여한 완료 문서를 확인하세요."
              : "접수 문서를 확인하고 결재선과 알림을 관리하세요.",
        ),
      ),
      controls,
    ),
    h(
      "section",
      { class: "panel" },
      h("div", { class: "sectionhead" }, h("h2", {}, "문서 목록"), count),
      filters(true, portal),
      list,
    ),
  );
  async function update() {
    try {
      const data = await api("/api/docs?" + params());
      if (epoch !== S.seq) return;
      count.textContent = data.total + "건";
      const items = data.items.map((d) =>
        h(
          "button",
          {
            type: "button",
            class: "docrow",
            onclick: () => openDocument(d.id),
          },
          h(
            "div",
            { class: "wrap" },
            h("b", {}, d.title),
            h(
              "small",
              {},
              d.code + (d.subjects?.length ? " · " : " · 개정 " + d.rev + " · ") + fmt(d.updated),
            ),
          ),
          h("div", { class: "docrow-status" }, d.stage ? h("b", {}, schoolStage(d.stage,d.status,d.reapproval)) : statusTag(d.status), d.subjects?.length ? subjectList(d.subjects, d.status) : null),
        ),
      );
      list.replaceChildren(
        ...(items.length
          ? items
          : [
              empty(
                "해당 기안서가 없습니다.",
                "접수하거나 검색 조건을 변경해 주세요.",
              ),
            ]),
      );
      const p = pager(data.total, 30, portal);
      if (p) list.append(p);
    } catch (e) {
      if (epoch === S.seq) count.textContent = e.message;
    }
  }
  refresh = update;
  await update();
}
export function onRefresh(fn) {
  refresh = fn;
}
setInterval(() => {
  if (!document.hidden && !dlg.open && refresh) refresh();
}, 5000);
for (const ev of ["pointerdown", "keydown", "input", "scroll"]) {
  document.addEventListener(
    ev,
    () => {
      if (S.user?.role !== "student") return;
      const t = Date.now();
      if (t - S.activity >= 30000) {
        leave();
        return;
      }
      S.activity = t;
      if (t - S.touch > 15000) {
        S.touch = t;
        api("/api/activity", {}).catch(() => {});
      }
    },
    { capture: true, passive: true },
  );
}
setInterval(() => {
  if (S.user?.role === "student" && Date.now() - S.activity >= 30000) leave();
}, 1000);
window.addEventListener("pagehide", () => {
  if (S.user?.role === "student") {
    clearPrivate();
    fetch("/api/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
      keepalive: true,
    }).catch(() => {});
  }
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted) {
    clearPrivate();
    board();
  }
});
document.querySelector(".brand").onclick = (e) => {
  e.preventDefault();
  if (S.user) leave();
  else board();
};
async function openLanding() {
  const target = sessionStorage.getItem("approvalTarget");
  const noticeId = sessionStorage.getItem("noticeTarget");
  sessionStorage.removeItem("approvalTarget");
  sessionStorage.removeItem("noticeTarget");
  if (S.user.role !== "student" && target && /^[1-9][0-9]*$/.test(target))
    await openDocument(Number(target));
  else {
    await portal();
    if (S.user && S.user.role !== "student" && /^[1-9][0-9]*$/.test(noticeId || "")) await openNotice(Number(noticeId));
  }
}

const query = new URLSearchParams(location.search);
const staffLink = query.get("view") === "staff";
if (!staffLink || query.has("doc") || query.has("notice")) {
  sessionStorage.removeItem("approvalTarget");
  sessionStorage.removeItem("noticeTarget");
}
for (const [param, key] of [["doc", "approvalTarget"], ["notice", "noticeTarget"]]) {
  const value = query.get(param) || "";
  if (staffLink && /^[1-9][0-9]*$/.test(value)) sessionStorage.setItem(key, value);
}
try {
  S.config = await api("/api/config");
} catch (e) {
  notify(e.message);
}
if (staffLink) {
  history.replaceState(null, "", location.pathname);
  try {
    const user = await api("/api/me");
    if (user.role === "student") await leave();
    else S.user = user;
  } catch { /* Anonymous arrivals sign in below. */ }
  if (S.user) await openLanding();
  else {
    await board();
    login("staff");
  }
} else await board();
