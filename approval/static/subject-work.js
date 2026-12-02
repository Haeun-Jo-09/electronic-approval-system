import {
  S, main, h, btn, opt, field, input, statusTag, subjectList, fmt, portal,
  api, notify, schoolStage, onRefresh, modal, close,
} from "./ui.js";

import { adminDocument } from "./admin-work.js";

const roleNames = { subject: "과목", manager: "담당 선생님", principal: "교장 선생님" };
const eventNames = {
  submit: "기안서 등록", routed: "결재 배정", approve: "승인",
  partial: "일부 승인", reject: "거절", reset: "재결재 요청",
  withdraw: "관리자 회수", force_reject: "관리자 강제 거절", transfer: "담당자 변경",
  scan_correct: "스캔 인식 확인·보정",
};
const card = (title, ...content) => h("section", {class: "panel"},
  h("div", {class: "sectionhead"}, h("h2", {}, title)), ...content);
const actions = (...content) => h("div", {class: "actions"}, ...content);

function history(events) {
  return h("ol", {class: "timeline"}, events.map(e => {
    const scope = e.subject || roleNames[e.kind];
    const name = e.label || eventNames[e.action] || e.action;
    return h("li", {},
      h("b", {}, [scope, name, e.actor].filter(Boolean).join(" · ")),
      h("small", {}, fmt(e.at) + (e.archived ? " · 재결재 전 이력" : "")),
      e.reason ? h("p", {class: "reason"}, e.reason) : null,
    );
  }));
}

// Coordinates are normalized to the displayed scan page. Only horizontal marks
// inside one of the current task's line boxes can be created.
function scanViewer(doc) {
  let page = 0, lines = [], marks = [], editing = false, gesture = null;
  let onMark = () => {};
  const paper = h("div", {class: "paper"}),
    image = h("img", {class: "docimg", alt: "기안서 스캔 미리보기"}),
    overlay = h("canvas", {"aria-label": "스캔 원본에 취소선 긋기", hidden: true}),
    info = h("small", {}),
    error = h("p", {class: "error", role: "alert"}),
    prev = btn("이전 쪽", () => load(page - 1)),
    next = btn("다음 쪽", () => load(page + 1));
  const container = h("section", {class: "panel scan-card"},
    h("div", {class: "sectionhead"}, h("h2", {}, "스캔 원본"),
      doc.pages > 1 ? actions(prev, info, next) : null),
    paper, error);
  paper.append(image, overlay);
  function draw() {
    if (!editing || !image.naturalWidth) return;
    const w = overlay.width = image.naturalWidth;
    const ht = overlay.height = image.naturalHeight;
    const g = overlay.getContext("2d");
    g.lineWidth = Math.max(1, w * 0.0013);
    g.strokeStyle = "#227a67";
    g.fillStyle = "rgba(54, 155, 121, .07)";
    g.setLineDash([5, 5]);
    const visible = lines.filter(line => line.page === page);
    for (const {x0, x1, y0, y1} of visible) {
      g.fillRect(x0*w, y0*ht, (x1-x0)*w, (y1-y0)*ht);
      g.strokeRect(x0*w, y0*ht, (x1-x0)*w, (y1-y0)*ht);
    }
    g.setLineDash([]);
    g.lineWidth = Math.max(2, w * 0.0025);
    g.lineCap = "round";
    g.strokeStyle = "#b32032";
    for (const mark of gesture ? [...marks, gesture.mark] : marks) {
      if (!visible.some(line => line.id === mark.line)) continue;
      g.beginPath();
      g.moveTo(mark.x*w, mark.y*ht);
      g.lineTo(mark.end*w, mark.y*ht);
      g.stroke();
    }
  }
  function load(num) {
    if (num < 0 || num >= doc.pages) return;
    page = num;
    gesture = null;
    error.textContent = "";
    info.textContent = (page + 1) + " / " + doc.pages + "쪽";
    prev.disabled = page === 0;
    next.disabled = page === doc.pages - 1;
    overlay.getContext("2d").clearRect(0, 0, overlay.width, overlay.height);
    image.src = "/api/docs/" + doc.id + "/page.png?page=" + page + "&v=" + doc.stamp;
  }
  image.onload = draw;
  image.onerror = () => {
    error.textContent = "스캔 원본을 불러오지 못했어요. 최신 상태를 다시 확인해 주세요.";
  };
  function coords(event) {
    const rect = overlay.getBoundingClientRect();
    return {x: (event.clientX - rect.left) / rect.width, y: (event.clientY - rect.top) / rect.height};
  }
  overlay.onpointerdown = e => {
    if (!editing || !e.isPrimary || e.button !== 0 || !image.complete || !image.naturalWidth) return;
    const {x,y} = coords(e);
    const line = lines.find(r => r.page === page && r.x0 <= x && x <= r.x1 && r.y0 <= y && y <= r.y1);
    if (!line) return notify("강조된 활동 줄 안에서 취소선을 시작해 주세요.");
    gesture = {line, mark: {line: line.id, x, end: x, y}};
    overlay.setPointerCapture(e.pointerId);
    draw();
  };
  function updateEnd(e) {
    gesture.mark.end = Math.max(gesture.line.x0, Math.min(gesture.line.x1, coords(e).x));
  }
  overlay.onpointermove = e => {
    if (!gesture || !e.isPrimary) return;
    updateEnd(e);
    draw();
  };
  overlay.onpointerup = e => {
    if (!gesture || !e.isPrimary) return;
    updateEnd(e);
    const m = gesture.mark;
    gesture = null;
    if (Math.abs(m.end-m.x) > 0) onMark({...m, x: Math.min(m.x,m.end), end: Math.max(m.x,m.end)});
    else notify("취소할 단어의 처음부터 끝까지 가로로 그어 주세요.");
    draw();
  };
  overlay.onpointercancel = () => { gesture = null; draw(); };
  load(0);
  return {
    container, load,
    edit(allowedLines, draftMarks, add, enabled) {
      lines = allowedLines; marks = draftMarks; onMark = add; editing = enabled;
      gesture = null;
      overlay.hidden = !enabled;
      draw();
    },
  };
}

function reviewPanel(doc, viewer, reopen, epoch) {
  const {tasks, lines} = doc.school;
  // Keep each task's unsaved edits independent when a teacher switches subjects.
  const drafts = new Map(tasks.map(t => [t.id, {
    ...t, marks: t.marks.map(m => ({...m})), reason: t.reason || "", dirty: false,
  }]));
  const picker = h("select", {}, tasks.map(t => opt(t.id, t.subject || roleNames[t.kind])));
  const body = h("div", {class: "stack"});
  const panel = card("내 결재", tasks.length > 1 ? field("결재할 과목", picker) : null, body);
  let busy = false, current = drafts.get(tasks[0]?.id), previewAll = false;
  const mutable = () => S.seq === epoch && panel.isConnected;
  function allowed() {
    return lines.filter(l => !l.cancelled && (current.kind !== "subject" || l.subject === current.subject));
  }
  function redraw() {
    const allowedLines = allowed();
    const displayMarks = previewAll
      ? allowedLines.map(l => ({line:l.id, x:l.x0, end:l.x1, y:(l.y0 + l.y1) / 2}))
      : current.marks;
    viewer.edit(allowedLines, displayMarks, mark => {
      if (busy || previewAll) return;
      if (current.marks.length >= 250) return notify("취소선은 250개까지 그을 수 있어요.");
      current.marks.push(mark);
      current.dirty = true;
      redraw();
    }, true);
    const undo = body.querySelector('[data-undo]');
    if (undo) undo.disabled = busy || !current.marks.length;
    const list = body.querySelector("[data-mark-list]");
    if (list) {
      list.hidden = current.marks.length < 2;
      const entries = current.marks.map((mark, index) => {
        const line = lines.find(l => l.id === mark.line);
        const position = lines.indexOf(line) + 1;
        const remove = btn("삭제", () => {
          current.marks.splice(index, 1);
          current.dirty = true;
          redraw();
        });
        remove.setAttribute("aria-label", (index + 1) + "번 취소선 삭제");
        return h("li", {}, h("span", {}, (index + 1) + "번 · " + line.subject + " " + position + "번째 활동"), remove);
      });
      list.querySelector("ul").replaceChildren(...entries);
    }
  }
  function showConfirmation(task) {
    const subject = task.kind === "subject";
    const scope = subject ? task.subject + " 과목" : "기안서 전체";
    const error = h("p", {class:"error", role:"alert"});
    const back = btn("다시 수정하기", close);
    const confirm = btn(scope + " 거절하기", async () => {
      if (busy) return;
      confirm.disabled = back.disabled = true;
      try {
        await send("reject", true);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        confirm.disabled = back.disabled = false;
      }
    }, "danger");
    previewAll = true;
    redraw();
    modal(scope + " 거절 확인", h("div", {class:"stack"},
      h("p", {}, "이대로 확정하면 " + (subject ? task.subject + " 과목을" : "모든 과목을") + " 사용할 수 없어요."),
      error, actions(back, confirm)),
    () => { previewAll = false; if (mutable()) redraw(); });
    back.focus();
  }
  async function send(action, confirmed = false) {
    if (busy) return;
    busy = true;
    const task = current;
    picker.disabled = true;
    const fields = body.querySelector("fieldset");
    fields.disabled = true;
    try {
      const result = await api("/api/docs/" + doc.id + "/decision", {
        task: task.id, version: task.version, action,
        marks: task.marks, reason: task.reason, confirmed,
      });
      if (!mutable()) return;
      if (result.confirmation) {
        showConfirmation(task);
      } else if (action === "save") {
        task.version = result.version;
        task.dirty = false;
        notify("임시 저장했어요. 결재를 완료하면 로비에 반영돼요.");
      } else {
        if (confirmed) close();
        notify("결재를 완료했어요.");
        // Other subjects can have independent, not-yet-saved edits.
        drafts.delete(task.id);
        await reopen(doc.id, drafts);
      }
    } finally {
      busy = false;
      fields.disabled = false;
      picker.disabled = false;
    }
  }
  function render() {
    const task = current;
    const permitted = allowed();
    const reason = h("textarea", {maxlength: 2000, placeholder: "학생과 다음 결재자가 확인할 수 있어요."});
    reason.value = task.reason;
    reason.oninput = () => { task.reason = reason.value; task.dirty = true; };
    const error = h("p", {class:"error", role:"alert"});
    const post = async action => {
      error.textContent = "";
      try { await send(action); }
      catch (e) { if (mutable()) error.textContent = e.message; }
    };
    const undo = btn("마지막 취소선 지우기", () => {
      if (!task.marks.length) return;
      task.marks.pop(); task.dirty = true; redraw();
    });
    undo.setAttribute("data-undo", "");
    const rowPick = h("select", {}, permitted.map(l =>
      opt(l.id, l.subject + " · " + (l.page+1) + "쪽 " + (lines.indexOf(l)+1) + "번째 활동")));
    const from = input("number", {min:0,max:100,step:1,value:0}),
      to = input("number", {min:0,max:100,step:1,value:100});
    const keyboard = h("details", {}, h("summary", {}, "줄 선택으로 취소선 긋기"),
      h("div", {class:"stack gap"}, field("활동 줄",rowPick),
        h("div",{class:"range-pair"},field("줄의 시작 위치 (%)",from),field("줄의 끝 위치 (%)",to)),
        btn("취소선 추가", () => {
          const l = permitted.find(l => l.id === Number(rowPick.value));
          if (!l || from.value === "" || to.value === "" || !from.checkValidity() || !to.checkValidity() ||
              Number(from.value) >= Number(to.value)) return notify("줄 안에서 시작과 끝 위치를 차례로 지정해 주세요.");
          if (task.marks.length >= 250) return notify("취소선은 250개까지 그을 수 있어요.");
          const span = l.x1 - l.x0;
          task.marks.push({line:l.id,x:l.x0 + span*Number(from.value)/100,
            end: Number(to.value) === 100 ? l.x1 : l.x0 + span*Number(to.value)/100,y:(l.y0+l.y1)/2});
          task.dirty = true; viewer.load(l.page); redraw();
        })));
    const fields = h("fieldset", {class:"review-fields stack"},
      h("legend", {}, task.subject ? task.subject + " 과목 결재" : roleNames[task.kind] + " 결재"),
      h("p", {class:"note"}, "스캔 원본에서 취소할 단어 위를 가로로 그어 주세요. 점선으로 표시된 줄을 수정할 수 있어요."),
      undo,
      h("details", {"data-mark-list":""}, h("summary", {}, "취소선 선택해서 지우기"),
        h("ul", {class:"mark-list"})),
      keyboard, field("사유 (선택)", reason), error,
      actions(btn("임시 저장", () => post("save")), btn("결재 완료", () => post("complete"), "btn")),
      btn(task.kind === "subject" ? "과목 전체 거절" : "기안서 전체 거절", () => showConfirmation(task), "danger"));
    body.replaceChildren(fields);
    redraw();
  }
  picker.onchange = () => {
    current = drafts.get(Number(picker.value));
    render();
  };
  render();
  return {panel, drafts, dirty: () => busy || Array.from(drafts.values()).some(t => t.dirty),
    restore(changes) {
      for (const [id, old] of changes) {
        if (!old.dirty || drafts.get(id)?.version !== old.version) continue;
        const t = drafts.get(id);
        Object.assign(t, {marks:old.marks,reason:old.reason,dirty:true});
      }
      render();
    }};
}

export function displaySchool(doc, epoch, openDocument, newScan, carried) {
  const school = doc.school;
  const viewer = scanViewer(doc);
  const stage = schoolStage(school.stage, doc.status, doc.reapproval);
  const header = h("div", {class:"sectionhead titlebar"},
    h("div", {class:"headinggroup"}, h("small",{class:"code"},doc.code), h("h1",{},doc.title),
      h("div",{class:"row"},statusTag(doc.status),h("span",{class:"muted"},stage))),
    btn("목록으로", portal));
  const changed = h("div", {});
  const next = school.tasks.length ? reviewPanel(doc,viewer,openDocument,epoch) : null;
  if (next && carried) next.restore(carried);
  const progress = card("과목별 상태", subjectList(school.subjects, doc.status),
    h("p", {class:"note gap"}, doc.status === "approved" ? "취소선을 제외한 최종 승인 내용만 사용할 수 있어요."
      : doc.status === "expired" ? "최종 승인 후 7일이 지나 사용 기한이 끝났어요."
      : doc.status === "withdrawn" ? "관리자가 기안서를 회수했어요."
      : doc.reapproval ? "재결재 중이에요. 교장 선생님이 다시 최종 승인할 때까지 효력이 중지돼요."
      : doc.status === "rejected" ? "이 기안서의 모든 과목은 최종 사용 불가예요."
      : "교장 선생님이 최종 승인한 뒤에 활동을 시작할 수 있어요."));
  if (doc.expires_at) progress.append(h("p", {class: "note"}, "사용 기한 · " + fmt(doc.expires_at) + " (한국 시간)"));
  if (["rejected", "withdrawn"].includes(doc.status) && S.user.role === "student") {
    progress.append(h("p",{class:"note gap"},"재신청하려면 새 기안서에 학생리더의 서명을 다시 받아 주세요."),
      btn("새 기안서 등록",newScan));
  }
  if (doc.status === "approved" && S.user.role !== "student") {
    progress.append(h("a",{class:"formlink",href:"/api/docs/"+doc.id+"/print.pdf",
      target:"_blank",rel:"noopener"},"승인본 출력 · 다운로드"));
  }
  const right = h("div",{},progress,next?.panel,S.user.role === "admin" ? adminDocument(doc,openDocument) : null,card("결재 이력", history(doc.events)));
  main.replaceChildren(header, changed, h("div",{class:"detailgrid school-grid"},viewer.container,right));
  let checking = false;
  onRefresh(async () => {
    if (checking) return;
    checking = true;
    try {
      const latest = await api("/api/docs/"+doc.id);
      if (epoch !== S.seq) return;
      const versionsChanged = latest.school.tasks.some(t => {
        const draft = next?.drafts.get(t.id);
        return !draft || t.version !== draft.version;
      });
      if (doc.stamp === latest.stamp && doc.status === latest.status && !versionsChanged) return;
      if (!next?.dirty()) {
        await openDocument(doc.id);
      } else {
        changed.replaceChildren(h("div",{class:"notice gap"},
          "새 결재 내역이 있어요. 최신 상태를 열면 저장하지 않은 수정이 닫혀요. ",
          btn("최신 상태 열기", () => openDocument(doc.id))));
      }
    } catch (e) {
      if (S.seq === epoch && e.status === 404) await portal();
      else if (S.seq === epoch) changed.textContent = e.message;
    } finally { checking = false; }
  });
}
