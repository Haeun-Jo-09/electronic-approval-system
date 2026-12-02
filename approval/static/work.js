import {
  S,
  states,
  main,
  h,
  btn,
  field,
  input,
  opt,
  statusTag,
  fmt,
  notify,
  modal,
  close,
  actionForm,
  api,
  portal,
  leave,
  enter,
  onRefresh,
} from "./ui.js";

const eventNames = {
  submit: "제출 완료",
  routed: "결재선 확정",
  revise: "수정 요청",
  reject: "반려",
  approve: "승인",
  resubmit: "수정본 재제출",
};
const fileInput = () =>
  input("file", { required: true, accept: ".pdf,.png,.jpg,.jpeg" });
const section = (title, ...children) =>
  h(
    "section",
    { class: "panel" },
    h("div", { class: "sectionhead" }, h("h2", {}, title)),
    ...children,
  );
const actions = (...els) => h("div", { class: "actions" }, ...els);
async function filePayload(el) {
  const f = el.files[0];
  if (!f || f.size > 12 * 1024 * 1024)
    throw Error("12MB 이하의 스캔 파일을 선택해 주세요.");
  const data = await new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(Error("파일을 읽지 못했습니다."));
    r.readAsDataURL(f);
  });
  return { file: data.split(",")[1], filename: f.name };
}
export function newScan() {
  const file = fileInput(),
    session = S.user;
  let nonce;
  file.addEventListener("change", () => {
    nonce = crypto.randomUUID();
  });
  const form = actionForm(
    [
      h(
        "p",
        { class: "muted" },
        "첫 페이지에 기안서 양식명과 학번을 넣어 주세요. 인식 결과에 따라 담당자에게 전달됩니다.",
      ),
      field("스캔 파일 (PDF·JPG·PNG, 최대 12MB)", file),
    ],
    "접수하기",
    async () => {
      file.disabled = true;
      try {
        const data = await filePayload(file);
        if (S.user !== session) return;
        const d = await api("/api/docs", { ...data, nonce });
        close();
        await openDocument(d.id);
        notify("접수번호 " + d.code);
      } finally {
        file.disabled = false;
      }
    },
  );
  modal("기안서 접수", form);
}
function decision(d, act) {
  const labels = { approve: "승인", revise: "수정 요청", reject: "반려" },
    reason = h("textarea", { required: act !== "approve", maxlength: 2000 });
  const form = actionForm(
    [
      h(
        "p",
        { class: "muted" },
        d.title + " · 개정 " + d.rev + " · " + d.step + "단계",
      ),
      act === "approve"
        ? h("p", {}, "검토한 문서를 승인하시겠습니까?")
        : field("학생에게 전달할 사유", reason),
    ],
    labels[act] + " 확정",
    async () => {
      await api("/api/docs/" + d.id + "/decision", {
        stamp: d.stamp,
        action: act,
        reason: reason.value,
      });
      close();
      await portal();
      notify(labels[act] + " 처리했습니다.");
    },
  );
  modal("기안서 " + labels[act], form);
}
async function routeForm(d) {
  try {
    const config = await api("/api/admin"),
      sel = h(
        "select",
        { required: true },
        opt("", "결재선 선택"),
        config.routes.filter((r) => r.active).map((r) => opt(r.id, r.name)),
      );
    const no = input("text", {
      required: true,
      pattern: "[0-9]{4}",
      value: d.student || "",
      placeholder: "4자리 학번",
      inputmode: "numeric",
    });
    modal(
      "접수 정보 확인",
      actionForm(
        [
          h(
            "p",
            { class: "notice" },
            d.review + " · 인식 학번 " + (d.hinted_login || "없음"),
          ),
          field("원본과 대조한 학번", no),
          field("적용할 결재선", sel),
        ],
        "결재 시작",
        async () => {
          await api("/api/docs/" + d.id + "/route", {
            stamp: d.stamp,
            student: no.value,
            route: Number(sel.value),
          });
          close();
          await openDocument(d.id);
        },
      ),
    );
  } catch (e) {
    notify(e.message);
  }
}
function replacement(d) {
  const file = fileInput();
  modal(
    "수정 파일로 재제출",
    actionForm(
      [
        h(
          "p",
          { class: "muted" },
          "최신 파일을 교체하고 첫 승인자에게 다시 전달합니다.",
        ),
        field("수정본 (PDF·JPG·PNG)", file),
      ],
      "재제출",
      async () => {
        await api("/api/docs/" + d.id + "/revision", {
          stamp: d.stamp,
          ...(await filePayload(file)),
        });
        close();
        await openDocument(d.id);
        notify("수정본을 제출했습니다.");
      },
    ),
  );
}
function reader(d, edit) {
  let page = 0,
    marks = [],
    start = null;
  const shell = h("div", {}),
    image = h("img", { class: "docimg", alt: "기안서 스캔 미리보기" }),
    paper = h("div", { class: "paper" }, image);
  const canvas = h("canvas", { "aria-label": "페이지 위 수정 표시" }),
    info = h("small", {}),
    msg = h("p", { class: "error", role: "alert" });
  const mode = h(
      "select",
      {},
      opt("strike", "취소선"),
      opt("text", "글씨 삽입"),
    ),
    value = input("text", { maxlength: 80, placeholder: "삽입할 문구" });
  const source = () =>
    "/api/docs/" + d.id + "/page.png?page=" + page + "&v=" + d.stamp;
  function display() {
    image.src = source();
    info.textContent = page + 1 + " / " + d.pages + "쪽";
    start = null;
    prev.disabled = page === 0;
    next.disabled = page + 1 >= d.pages;
    paint();
  }
  function paint() {
    if (!edit || !image.naturalWidth) return;
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const g = canvas.getContext("2d"),
      w = canvas.width,
      hh = canvas.height;
    g.strokeStyle = "#b31920";
    g.fillStyle = "#950f16";
    g.lineWidth = w * 0.0025;
    g.font = w * 0.021 + "px sans-serif";
    for (const m of marks.filter((m) => m.page === page)) {
      if (m.kind === "strike") {
        g.beginPath();
        g.moveTo(m.x * w, m.y * hh);
        g.lineTo(m.end * w, m.y * hh);
        g.stroke();
      } else g.fillText(m.text, m.x * w, m.y * hh);
    }
  }
  image.onload = paint;
  image.onerror = () =>
    (msg.textContent =
      "미리보기를 불러오지 못했습니다. 문서를 다시 열어 주세요.");
  const prev = btn("이전 쪽", () => {
      page--;
      display();
    }),
    next = btn("다음 쪽", () => {
      page++;
      display();
    });
  const nav = h(
    "div",
    { class: "sectionhead" },
    h("h2", {}, edit ? "스캔 위에 수정" : "문서 미리보기"),
    actions(prev, info, next),
  );
  shell.append(nav);
  if (edit) {
    const help = h(
      "p",
      { class: "note" },
      "취소선은 가로로 드래그하세요. 글씨는 문구를 입력한 후 삽입할 위치를 누르세요.",
    );
    const add = (x, y, end) => {
      if (marks.length >= 100)
        return notify("수정 표시는 100개까지 가능합니다.");
      if (mode.value === "text" && !value.value.trim())
        return notify("삽입할 문구를 입력해 주세요.");
      if (mode.value === "strike" && Math.abs(end - x) < 0.003)
        return notify("취소선 길이를 지정해 주세요.");
      marks.push({
        page,
        kind: mode.value,
        x,
        y,
        ...(mode.value === "strike" ? { end } : { text: value.value.trim() }),
      });
      paint();
    };
    const coords = (e) => {
      const r = canvas.getBoundingClientRect();
      return [
        Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
        Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
      ];
    };
    canvas.onpointerdown = (e) => {
      start = coords(e);
      canvas.setPointerCapture(e.pointerId);
    };
    canvas.onpointerup = (e) => {
      if (start) {
        add(...start, coords(e)[0]);
        start = null;
      }
    };
    canvas.onpointercancel = () => {
      start = null;
    };
    const x = input("number", { min: 0, max: 100, value: 15 }),
      y = input("number", { min: 0, max: 100, value: 20 }),
      end = input("number", { min: 0, max: 100, value: 55 });
    const numeric = h(
      "details",
      {},
      h("summary", {}, "좌표로 수정 위치 입력"),
      h(
        "div",
        { class: "stack" },
        field("가로 위치 (%)", x),
        field("세로 위치 (%)", y),
        field("취소선 끝 위치 (%)", end),
        btn("표시 추가", () => {
          if ([x, y, end].every((i) => i.value !== "" && i.checkValidity()))
            add(+x.value / 100, +y.value / 100, +end.value / 100);
          else notify("0~100 범위로 입력하세요.");
        }),
      ),
    );
    shell.append(
      h(
        "div",
        { class: "stack" },
        help,
        field("수정 도구", mode),
        field("글씨 삽입 문구", value),
        numeric,
      ),
    );
    paper.append(canvas);
  }
  shell.append(paper, msg);
  if (edit) {
    const save = btn(
      "수정본 재제출",
      async () => {
        save.disabled = true;
        msg.textContent = "";
        try {
          await api("/api/docs/" + d.id + "/revision", {
            stamp: d.stamp,
            marks,
          });
          await openDocument(d.id);
          notify("수정본을 제출했습니다.");
        } catch (e) {
          msg.textContent = e.message;
        } finally {
          save.disabled = false;
        }
      },
      "btn",
    );
    shell.append(
      h(
        "div",
        { class: "actions gap" },
        btn("마지막 표시 취소", () => {
          marks.pop();
          paint();
        }),
        save,
      ),
    );
  }
  display();
  return shell;
}
export async function openDocument(id) {
  const epoch = enter("detail");
  try {
    const d = await api("/api/docs/" + id);
    if (S.seq !== epoch) return;
    const back = btn("목록으로", portal);
    const heading = h(
      "div",
      { class: "sectionhead titlebar" },
      h(
        "div",
        { class: "headinggroup" },
        h("small", { class: "code" }, d.code),
        h("h1", { class: "wrap" }, d.title),
        h(
          "div",
          { class: "row" },
          statusTag(d.status),
          h(
            "span",
            { class: "muted" },
            "개정 " + d.rev + " · " + fmt(d.updated),
          ),
        ),
      ),
      back,
    );
    const commands = actions();
    if (d.can_decide)
      commands.append(
        btn("승인", () => decision(d, "approve"), "btn"),
        btn("수정 요청", () => decision(d, "revise")),
        btn("반려", () => decision(d, "reject"), "danger"),
      );
    let editing = false;
    const viewer = h("section", { class: "panel" }, reader(d, false));
    if (d.can_revise)
      commands.append(
        btn(
          "스캔 위에 수정",
          () => {
            editing = true;
            viewer.replaceChildren(reader(d, true));
            viewer.scrollIntoView({ block: "start" });
          },
          "btn",
        ),
        btn("수정 파일 업로드", () => replacement(d)),
      );
    if (d.status === "submitted" && S.user.role === "admin")
      commands.append(btn("학번·결재선 확인", () => routeForm(d), "btn"));
    if (d.status === "approved" && S.user.role !== "student")
      commands.append(
        h(
          "a",
          {
            class: "btn",
            href: "/api/docs/" + id + "/print.pdf",
            target: "_blank",
            rel: "noopener",
          },
          "승인본 출력 · 다운로드",
        ),
      );
    const track = h(
      "div",
      { class: "pills" },
      d.steps.map((step) =>
        h(
          "span",
          {
            class:
              "pill" +
              (step.seq === d.step && d.status === "pending" ? " current" : ""),
          },
          step.seq + ". " + step.label,
        ),
      ),
    );
    const events = h(
      "ol",
      { class: "timeline" },
      d.events.map((e) =>
        h(
          "li",
          {},
          h("b", {}, eventNames[e.action] + " · " + e.actor),
          h("small", {}, "개정 " + e.rev + " · " + fmt(e.at)),
          e.delegation
            ? h("small", {}, "대리 처리 · 원 담당자 " + e.principal)
            : null,
          e.reason ? h("p", { class: "reason" }, e.reason) : null,
        ),
      ),
    );
    const versions = h(
      "details",
      {},
      h("summary", {}, "개정 이력 (" + d.versions.length + ")"),
      d.versions.map((v) =>
        h(
          "div",
          { class: "listline wrap" },
          h(
            "b",
            {},
            "개정 " +
              v.rev +
              " · " +
              {
                scan: "최초 접수",
                markup: "취소선·글씨 삽입",
                replacement: "파일 교체",
              }[v.method],
          ),
          h("p", { class: "note" }, fmt(v.at)),
          h("small", {}, "SHA-256 " + v.sha256),
        ),
      ),
    );
    const right = h(
      "div",
      {},
      section(
        "결재 진행",
        d.route_name
          ? h("p", {}, d.route_name)
          : h(
              "p",
              { class: "muted" },
              "관리자가 접수 정보를 확인하고 있습니다.",
            ),
        track,
        commands,
      ),
      section("처리 이력", events, versions),
    );
    const changed = h("div", {});
    main.replaceChildren(
      heading,
      changed,
      h("div", { class: "detailgrid" }, viewer, right),
    );
    onRefresh(async () => {
      try {
        const latest = await api("/api/docs/" + id);
        if (epoch === S.seq && latest.stamp !== d.stamp && !editing) {
          await openDocument(id);
          return;
        }
        if (epoch === S.seq && latest.stamp !== d.stamp)
          changed.replaceChildren(
            h(
              "div",
              { class: "notice" },
              "새 처리 내역이 있습니다. ",
              btn("변경 확인", () => openDocument(id)),
            ),
          );
      } catch (e) {
        if (epoch === S.seq) {
          if (S.user) await portal();
        }
      }
    });
  } catch (e) {
    if (S.seq === epoch) {
      await portal();
      notify(e.message);
    }
  }
}
export function passwordForm() {
  const current = input("password", { required: true, autocomplete: "current-password" });
  const options = { required: true, minlength: 12, maxlength: 256, autocomplete: "new-password" };
  const next = input("password", options);
  const confirm = input("password", options);
  modal("내 비밀번호 변경", actionForm([
    field("현재 비밀번호", current),
    field("새 비밀번호 (12자 이상)", next),
    field("새 비밀번호 확인", confirm),
    h("p", {}, "학교 CORE 계정으로 로그인했다면 CORE 비밀번호도 함께 변경됩니다."),
    h("p", {}, "변경하면 모든 기기에서 이 계정의 기안서 시스템 로그인이 종료됩니다."),
  ], "비밀번호 변경", async () => {
    await api("/api/account/password", { current: current.value, new: next.value, confirm: confirm.value });
    await leave();
    notify("비밀번호를 변경했습니다. 새 비밀번호로 로그인해 주세요.");
  }));
}
function staffForm(config) {
  const name = input("text", { required: true }),
    email = input("email", { required: true }),
    login = input("text"),
    password = input("password", { minlength: 12, required: config.demo });
  modal(
    "승인자 등록",
    actionForm(
      [
        field("표시 이름", name),
        field("학교 이메일 · 알림 수신", email),
        ...(config.demo
          ? [field("테스트 ID", login), field("테스트 비밀번호", password)]
          : []),
      ],
      "등록",
      async () => {
        await api("/api/admin/staff", {
          login: login.value,
          label: name.value,
          email: email.value,
          password: password.value,
        });
        close();
        await settings();
      },
    ),
  );
}
function routeEditor(config, r) {
  const name = input("text", { required: true, value: r?.name || "" }),
    keys = input("text", {
      required: true,
      value: r?.keywords.join(", ") || "",
    });
  const active = input("checkbox", { checked: r ? r.active : true }),
    steps = h("div", { class: "stack" });
  function add(uid) {
    const sel = h(
      "select",
      { required: true },
      opt("", "담당자 선택"),
      config.staff.map((s) => opt(s.id, s.label + " · " + s.login)),
    );
    if (uid) sel.value = uid;
    const row = h(
      "div",
      { class: "row" },
      sel,
      btn("단계 삭제", () => row.remove()),
    );
    steps.append(row);
  }
  for (const id of r?.steps || [null]) add(id);
  modal(
    r ? "결재선 편집" : "결재선 추가",
    actionForm(
      [
        field("결재선 이름", name),
        field("양식명 인식어 (쉼표로 구분)", keys),
        h(
          "div",
          {},
          h("h3", {}, "승인 순서"),
          steps,
          btn("승인 단계 추가", () => add(null)),
        ),
        h("label", { class: "inlinefield" }, active, "신규 접수에 사용"),
      ],
      "저장",
      async () => {
        await api("/api/admin/routes", {
          id: r?.id,
          name: name.value,
          keywords: keys.value.split(",").map((s) => s.trim()),
          active: active.checked,
          steps: [...steps.querySelectorAll("select")].map((el) =>
            Number(el.value),
          ),
        });
        close();
        await settings();
      },
    ),
  );
}
function grantForm(c) {
  const pick = () =>
    h(
      "select",
      { required: true },
      opt("", "담당자 선택"),
      c.staff.map((s) => opt(s.id, s.label)),
    );
  const p = pick(),
    d = pick(),
    start = input("datetime-local", { required: true }),
    end = input("datetime-local", { required: true }),
    why = input("text", { required: true }),
    ref = input("text", { required: true });
  modal(
    "기간 한정 대리 지정",
    actionForm(
      [
        field("원 담당자", p),
        field("대리 승인자", d),
        field("시작 (현재 기기 시간)", start),
        field("종료 (현재 기기 시간)", end),
        field("장기 업무 수행 곤란 사유", why),
        field("학교 승인 근거", ref),
      ],
      "지정",
      async () => {
        await api("/api/admin/delegates", {
          principal: +p.value,
          deputy: +d.value,
          starts: Math.floor(new Date(start.value) / 1000),
          ends: Math.floor(new Date(end.value) / 1000),
          reason: why.value,
          authority: ref.value,
        });
        close();
        await settings();
      },
    ),
  );
}
export async function settings() {
  const epoch = enter("admin");
  try {
    const c = await api("/api/admin");
    if (epoch !== S.seq) return;
    const retry = async (id) => {
      try {
        await api("/api/admin/retry", { id });
        await settings();
      } catch (e) {
        notify(e.message);
      }
    };
    const staff = c.staff.map((s) =>
      h(
        "p",
        { class: "listline" },
        h("b", {}, s.label),
        h("small", {}, " · " + s.login),
      ),
    );
    const routes = c.routes.map((r) =>
      h(
        "div",
        { class: "listline" },
        h("b", {}, r.name),
        h("small", {}, " · " + (r.active ? "사용 중" : "중지")),
        btn("편집", () => routeEditor(c, r)),
        h(
          "p",
          { class: "note" },
          r.steps
            .map((id) => c.staff.find((s) => s.id === id)?.label)
            .join(" → "),
        ),
      ),
    );
    const messages = {
      queued: "전송 대기",
      sending: "전송 중",
      sent: "발송 완료",
      failed: "실패",
      cancelled: "취소",
    };
    const deliveries = h(
      "div",
      { class: "tablewrap" },
      h(
        "table",
        {},
        h(
          "thead",
          {},
          h(
            "tr",
            {},
            ["접수번호", "수신자", "알림", "결과"].map((t) => h("th", {}, t)),
          ),
        ),
        h(
          "tbody",
          {},
          c.deliveries.map((a) =>
            h(
              "tr",
              {},
              h("td", { class: "code" }, a.code),
              h("td", {}, a.label),
              h("td", {}, a.kind === "reminder" ? "2시간 경과" : "결재 배정"),
              h(
                "td",
                {},
                messages[a.state],
                a.error ? h("p", { class: "note" }, a.error) : null,
                a.state === "failed" ? btn("재시도", () => retry(a.id)) : null,
              ),
            ),
          ),
        ),
      ),
    );
    const grants = c.grants.map((g) =>
      h(
        "div",
        { class: "listline" },
        g.principal_name + " → " + g.deputy_name,
        h(
          "p",
          { class: "note" },
          fmt(g.starts) +
            " ~ " +
            fmt(g.ends) +
            " · " +
            g.reason +
            " · " +
            g.authority,
        ),
        g.revoked
          ? "해제됨"
          : btn("지정 해제", async () => {
              try {
                await api("/api/admin/delegates", { revoke: g.id });
                await settings();
              } catch (e) {
                notify(e.message);
              }
            }),
      ),
    );
    main.replaceChildren(
      h(
        "div",
        { class: "sectionhead titlebar" },
        h("h1", {}, "운영 설정"),
        btn("내 비밀번호 변경", passwordForm),
        btn("문서 목록", portal),
      ),
      h(
        "div",
        { class: "admincols" },
        section(
          "승인자",
          ...staff,
          btn("승인자 등록", () => staffForm(c)),
        ),
        section(
          "결재선",
          ...routes,
          btn("결재선 추가", () => routeEditor(c, null)),
        ),
      ),
      section(
        "알림 전송 현황",
        h(
          "p",
          { class: "muted" },
          "2시간 이상 대기 중인 기안서 " + c.overdue + "건 · 최근 알림 100건",
        ),
        deliveries,
        btn("새로고침", settings),
      ),
      section(
        "대리 승인",
        c.delegation
          ? h(
              "div",
              {},
              ...grants,
              btn("대리 지정", () => grantForm(c)),
            )
          : h(
              "p",
              { class: "muted" },
              "학교 정책에 따라 현재 사용하지 않습니다.",
            ),
      ),
    );
  } catch (e) {
    notify(e.message);
    if (S.user) await portal();
  }
}
