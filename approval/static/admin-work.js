import {
  S, actionForm, api, btn, close, field, fmt, h, input, modal, notify, opt,
} from "./ui.js";

const queueReasons = {
  core: "학생 정보 확인 대기",
  review: "스캔 인식 확인 대기",
  rescan: "재스캔 필요",
};
const roleNames = { subject: "과목 선생님", manager: "담당 선생님", principal: "교장 선생님" };
const levels = { subject: 1, manager: 2, principal: 3 };
const operations = { reset: "재결재 요청", force_reject: "강제 거절", withdraw: "기안서 회수" };

export function accountEditor(staff, demo, reload) {
  const label = input("text", {required: true, maxlength: 80, value: staff.label});
  const email = input("email", {required: true, maxlength: 254, value: staff.email});
  const active = input("checkbox", {checked: !!staff.active});
  modal("교직원 계정 수정", actionForm([
    field("표시 이름", label), field(demo ? "이메일" : "개인 Gmail 주소", email),
    h("label", {class: "inlinefield"}, active, "활성 계정"),
  ], "계정 저장", async () => {
    await api("/api/admin/account", {uid: staff.id, label: label.value, email: email.value, active: active.checked});
    close();
    await reload();
    notify("교직원 계정을 저장했어요.");
  }));
}

function assignments(config, reload) {
  if (!config.school) return h("p", {class: "muted"}, "학급별 과목 배정표가 아직 등록되지 않았어요.");
  const classes = config.school.classes;
  const classroom = h("select", {required: true}, Object.keys(classes).map(k => opt(k, k)));
  const subject = h("select", {required: true});
  const teacher = h("select", {required: true}, config.staff.filter(s => s.active).map(s => opt(s.id, s.label + " · " + s.email)));
  function showTeacher() {
    teacher.value = classes[classroom.value]?.[subject.value] ?? "";
  }
  function showSubjects() {
    subject.replaceChildren(...Object.keys(classes[classroom.value] || {}).map(k => opt(k, k)));
    showTeacher();
  }
  classroom.onchange = showSubjects;
  subject.onchange = showTeacher;
  showSubjects();
  return actionForm([
    h("p", {class: "note"}, "담당자를 변경하면 해당 학급·과목의 미결재 건도 새 담당자에게 전달돼요."),
    field("학급", classroom), field("과목", subject), field("과목 선생님", teacher),
  ], "과목 담당 변경", async () => {
    await api("/api/admin/assignment", {classroom: classroom.value, subject: subject.value, uid: Number(teacher.value)});
    await reload();
    notify("과목 담당자를 저장했어요.");
  });
}

function rescan(entry, reload) {
  modal("재스캔 처리 확인", actionForm([
    h("p", {}, entry.title + "의 보관 중인 스캔을 삭제하고 검토를 종료합니다. 학생에게 새 스캔 제출을 안내해 주세요."),
  ], "검토 종료", async () => {
    await api("/api/admin/queue/" + entry.id, {op: "rescan"});
    close();
    await reload();
    notify("검토를 종료했어요.");
  }));
}

async function reviewScan(entry, reload) {
  const path = "/api/admin/queue/" + entry.id;
  const session = S.user;
  try {
    const data = await api(path);
    if (S.user !== session) return;
    const reader = h("img", {class: "docimg", alt: "인식 보정용 스캔 원본"});
    const page = h("select", {}, Array.from({length: data.pages}, (_, n) => opt(n, (n + 1) + "쪽")));
    const load = () => { reader.src = path + "/page.png?page=" + page.value; };
    page.onchange = load;
    load();
    const corrections = new Map();
    const rows = data.lines.map(line => {
      const key = line.page + ":" + line.row;
      const select = h("select", {required: true}, opt("", "과목 선택"), line.allowed.map(s => opt(s, s)));
      select.value = line.subject;
      corrections.set(key, select);
      select.onfocus = () => {
        if (Number(page.value) !== line.page) { page.value = line.page; load(); }
      };
      return field((line.page + 1) + "쪽 · " + (line.row + 1) + "번째 줄" +
        (data.review.includes(key) ? " · 확인 필요" : ""), select);
    });
    const signature = input("checkbox", {required: true});
    const needsSignature = data.review.includes("signature");
    const form = actionForm([
      field("원본 페이지", page), reader, ...rows,
      needsSignature ? h("label", {class: "inlinefield"}, signature, "원본에서 학생리더 서명을 확인했습니다.") : null,
    ], "확인 후 결재 시작", async () => {
      const subjects = Object.fromEntries([...corrections].map(([key, select]) => [key, select.value]));
      const receipt = await api(path, {subjects, signature: needsSignature && signature.checked});
      close();
      await reload();
      notify(receipt.code ? "접수번호 " + receipt.code : "스캔 검토를 완료했어요.");
    });
    modal(data.title + " · 인식 확인", form);
  } catch (e) { notify(e.message); }
}

export function schoolSettings(config, section, reload) {
  const queue = config.scan_queue.map(entry =>
    h("div", {class: "listline"}, h("b", {}, entry.title), h("small", {class: "stage-name"},
      "#" + entry.id + " · " + queueReasons[entry.reason] + " · " + fmt(entry.created)),
      entry.reason === "review" ? btn("인식 확인·보정", () => reviewScan(entry, reload)) : null,
      entry.reason !== "core" ? btn("재스캔 처리", () => rescan(entry, reload)) : null));
  const paired = S.config.kiosk === true;
  const kiosk = btn(paired ? "로비 스캐너 등록 해제" : "이 브라우저를 로비 스캐너로 등록", () => {
    modal("로비 스캐너 " + (paired ? "등록 해제" : "등록"), actionForm([
      h("p", {}, paired
        ? "이 브라우저에서 로그아웃 후 스캔하려면 학생 본인 확인이 필요해요."
        : "이 브라우저에서는 로그인 없이 종이 기안서를 스캔해 접수할 수 있어요. 학교 로비의 공용 스캐너에서 등록해 주세요."),
    ], paired ? "등록 해제" : "로비 스캐너 등록", async () => {
      await api("/api/admin/kiosk", {enabled: !paired});
      S.config = await api("/api/config");
      close();
      await reload();
    }));
  });
  return [
    section("스캔 확인 대기", ...(queue.length ? queue : [h("p", {class: "muted"}, "확인할 스캔이 없습니다.")]),
      btn("대기 목록 갱신", reload)),
    h("div", {class: "admincols"},
      section("학급별 과목 담당", assignments(config, reload)),
      section("로비 스캐너", h("p", {}, paired ? "이 브라우저는 로비 스캐너로 등록되어 있어요." : "이 브라우저는 개인 기기예요."), kiosk)),
  ];
}

function manageDialog(doc, operation, reopen) {
  const finished = doc.admin_tasks.filter(t => t.finished != null);
  const available = doc.school.lines.filter(line => !line.cancelled);
  const scope = h("select", {required: true}, opt("all", "기안서 전체"));
  const target = h("select", {required: true});
  const targetField = field("처리 대상", target);
  const notes = h("textarea", {maxlength: 2000});
  const reset = operation === "reset";
  if (reset) scope.append(opt("stage", "선택한 단계부터"), opt("task", "특정 결재 항목부터"));
  if (operation === "force_reject") scope.append(opt("subject", "특정 과목"), opt("line", "특정 활동 줄"));
  const targets = () => {
    let options = [];
    if (scope.value === "stage") {
      options = Object.keys(levels).filter(k => finished.some(t => t.kind === k)).map(k => opt(levels[k], roleNames[k]));
    } else if (scope.value === "task") {
      options = finished.map(t => opt(t.id, (t.subject || roleNames[t.kind]) + " · " + t.label));
    } else if (scope.value === "subject") {
      options = [...new Set(available.map(line => line.subject))].map(s => opt(s, s));
    } else if (scope.value === "line") {
      options = available.map(line => opt(line.id, line.subject + " · " + (line.page + 1) + "쪽 · " +
        (doc.school.lines.filter(l => l.page === line.page).findIndex(l => l.id === line.id) + 1) + "번째 활동"));
    }
    target.replaceChildren(...options);
    targetField.hidden = target.disabled = scope.value === "all";
  };
  scope.onchange = targets;
  targets();
  const effect = {
    reset: "선택한 결재와 이후 단계의 결재를 다시 요청합니다. 교장 선생님이 다시 최종 승인할 때까지 효력이 중지돼요.",
    force_reject: "선택한 활동을 강제 거절합니다. 거절한 활동에는 취소선이 표시돼요.",
    withdraw: "기안서를 회수하고 결재와 사용 허가를 종료합니다. 다시 신청하려면 새 기안서를 제출해야 해요.",
  };
  modal(operations[operation], actionForm([
    h("p", {}, doc.code + " · " + doc.title), h("p", {class: "notice"}, effect[operation]),
    operation !== "withdraw" ? field("처리 범위", scope) : null, targetField, field("사유 (선택)", notes),
  ], "대상 확인", async () => {
    const scopeName = scope.selectedOptions[0].textContent;
    const chosen = target.disabled ? null : scope.value === "subject" ? target.value : Number(target.value);
    const data = {op: operation, scope: scope.value, target: chosen, reason: notes.value, confirmed: true, stamp: doc.stamp};
    modal(operations[operation] + " 확인", actionForm([
      h("p", {}, doc.code + " · " + scopeName + (target.disabled ? "" : " · " + target.selectedOptions[0].textContent)),
      h("p", {class: "notice"}, effect[operation]), notes.value ? h("p", {}, notes.value) : null,
    ], operations[operation] + " 확정", async () => {
      await api("/api/docs/" + doc.id + "/manage", data);
      close();
      await reopen(doc.id);
      notify(operations[operation] + "을 처리했어요.");
    }));
  }));
}

export function adminDocument(doc, reopen) {
  const ongoing = !["expired", "withdrawn"].includes(doc.status);
  return h("section", {class: "panel"},
    h("h2", {}, "관리자 처리"),
    h("a", {class: "formlink", href: "/api/docs/" + doc.id + "/archive.pdf", target: "_blank", rel: "noopener"}, "보관본 PDF 다운로드"),
    ongoing ? h("div", {class: "actions gap"},
      doc.admin_tasks.some(t => t.finished != null) ? btn(operations.reset, () => manageDialog(doc, "reset", reopen)) : null,
      doc.school.lines.some(line => !line.cancelled) ? btn(operations.force_reject, () => manageDialog(doc, "force_reject", reopen), "danger") : null,
      btn(operations.withdraw, () => manageDialog(doc, "withdraw", reopen), "danger")) : null);
}
