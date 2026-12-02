import { S, api, btn, enter, field, fmt, h, input, main, opt, portal, statusTag } from "./ui.js";
import { openDocument } from "./work.js";

const PERIODS = [["day","일별"], ["week","주별"], ["month","월별"]];
const STATUSES = [["pending","결재 대기"],["reapproval","재결재"],["approved","최종 승인"],
  ["rejected","거절"],["expired","만료"],["withdrawn","회수"],["submitted","제출 완료"],["revision","수정 요청"]];

function select(name, options, all = true) {
  return h("select", {name}, all ? opt("", "전체") : null, options.map(([key, label]) => opt(key, label)));
}

function withSuggestions(name, list) {
  const id = "reports-" + name;
  return h("span", {}, input("text", {name, list:id}), h("datalist", {id}, list.map(x => opt(x,x))));
}

function table(headings, entries) {
  if (!entries.length) return h("p", {class:"muted"}, "검색 조건에 해당하는 기록이 없습니다.");
  return h("div", {class:"tablewrap"}, h("table", {},
    h("thead", {}, h("tr", {}, headings.map(s => h("th", {scope:"col"}, s)))),
    h("tbody", {}, entries.map(entry => h("tr", {}, entry.map(value => h("td", {}, value ?? "—"))))),
  ));
}

async function openReports() {
  const epoch = enter("reports");
  const result = h("section", {class:"panel", "aria-live":"polite"});
  const message = h("p", {role:"alert", class:"error"});
  main.replaceChildren(h("div", {class:"sectionhead titlebar"}, h("h1", {}, "기안서 검색·통계"), btn("문서 목록", portal)),
    message);
  try {
    const config = await api("/api/admin");
    if (S.seq !== epoch) return;
    const form = h("form", {class:"panel stack"},
      h("div", {class:"admincols"},
        field("학생명·학번·접수번호", input("search", {name:"q", maxlength:160})),
        field("학년", input("number", {name:"grade", min:1, max:12})),
        field("학급·반", withSuggestions("classroom", Object.keys(config.school?.classes || {}))),
        field("과목", withSuggestions("subject", config.school?.subjects || [])),
        field("결재 선생님", select("teacher", config.staff.map(t => [t.id,t.label]))),
        field("처리 상태", select("status", STATUSES)),
        field("접수 시작일", input("date", {name:"start"})),
        field("접수 종료일", input("date", {name:"end"})),
        field("통계 단위", select("period", PERIODS, false))),
      h("div", {class:"actions"},
        h("button", {class:"btn", type:"submit"}, "검색"),
        h("button", {class:"quiet", type:"reset"}, "초기화")));
    let request = 0;
    async function update(params, page) {
      const seq = ++request;
      message.textContent = "";
      result.setAttribute("aria-busy", "true");
      try {
        const url = new URLSearchParams(params);
        url.set("page", String(page));
        const data = await api("/api/admin/reports?" + url);
        if (S.seq !== epoch || seq !== request) return;
        const studentStats = table(["학번","학생명","제출 건수"], data.students.map(x => [x.student_no,x.name,x.count]));
        const teacherStats = table(["결재 선생님","결재 건수","평균 소요 시간(분)"],
          data.teachers.map(x => [x.name,x.decisions,x.average_minutes]));
        const periodStats = table([data.period === "week" ? "주 시작일(월요일)" : "기간","접수 건수"],
          data.intake.map(x => [x.period,x.count]));
        const docs = table(["접수번호","학생","학급","과목","처리 상태","접수 시각"],
          data.items.map(d => [btn(d.code, () => openDocument(d.id)), [d.student_no,d.name].filter(Boolean).join(" "),
            d.classroom,d.subjects,statusTag(d.status),fmt(d.created)]));
        const nPages = Math.max(1, Math.ceil(data.total / 100));
        result.replaceChildren(
          h("div", {class:"sectionhead"}, h("h2", {}, "검색 결과 " + data.total + "건"),
            h("a", {class:"formlink", href:"/api/admin/report.xlsx?" + params, download:"approval-report.xlsx"}, "엑셀 다운로드")),
          docs, nPages > 1 ? h("div",{class:"pager"},
            page ? btn("이전", () => update(params,page-1)) : null, (page+1) + " / " + nPages,
            page+1<nPages ? btn("다음", () => update(params,page+1)) : null) : null,
          h("h2", {}, "기간별 접수"), periodStats, h("h2", {}, "학생별 제출 횟수"), studentStats,
          h("h2", {}, "선생님별 결재 소요 시간"), teacherStats);
      } catch (e) {
        if (S.seq === epoch && seq === request) { message.textContent = e.message; result.replaceChildren(); }
      } finally {
        if (seq === request) result.removeAttribute("aria-busy");
      }
    }
    form.onsubmit = event => {
      event.preventDefault();
      const params = new URLSearchParams();
      for (const [k,v] of new FormData(form)) if (v.trim()) params.set(k,v.trim());
      update(params,0);
    };
    form.onreset = () => update(new URLSearchParams(),0);
    main.append(form, result);
    await update(new URLSearchParams(),0);
  } catch (e) {
    if (S.seq === epoch) message.textContent = e.message;
  }
}

export function reportButton() {
  return btn("기안서 검색·통계", openReports);
}
