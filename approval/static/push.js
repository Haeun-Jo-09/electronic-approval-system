import { S, actionForm, api, btn, close, field, fmt, h, input, modal, notify, opt } from "./ui.js";
import { openDocument } from "./work.js";

const supportsPush = () => window.isSecureContext && "serviceWorker" in navigator
  && "PushManager" in window && "Notification" in window;

function publicKeyBytes(key) {
  const raw = key.replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(raw.padEnd(Math.ceil(raw.length / 4) * 4, "=")), c => c.charCodeAt(0));
}

function pushSettings(publicKey) {
  const result = h("small", { role: "status" });
  const on = btn("이 기기 알림 켜기", async () => {
    on.disabled = off.disabled = true;
    try {
      // Safari requires the permission prompt to originate directly from the button.
      const permission = await Notification.requestPermission();
      if (permission !== "granted") throw Error("휴대폰 설정에서 이 사이트의 알림을 허용해 주세요.");
      await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      const reg = await navigator.serviceWorker.ready;
      const current = await reg.pushManager.getSubscription();
      const subscription = current || await reg.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: publicKeyBytes(publicKey),
      });
      await api("/api/notices", { op: "subscribe", subscription: subscription.toJSON() });
      result.textContent = "이 계정의 알림을 이 기기에서 받습니다.";
    } catch (error) {
      result.textContent = error.message;
    } finally {
      on.disabled = !publicKey;
      off.disabled = false;
    }
  });
  const off = btn("이 기기 알림 끄기", async () => {
    on.disabled = off.disabled = true;
    try {
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = await reg?.pushManager.getSubscription();
      if (sub) {
        await api("/api/notices", { op: "unsubscribe", endpoint: sub.endpoint });
        await sub.unsubscribe();
      }
      result.textContent = "이 기기의 휴대폰 알림이 꺼졌습니다.";
    } catch (error) {
      result.textContent = error.message;
    } finally {
      on.disabled = !publicKey;
      off.disabled = false;
    }
  });
  if (!supportsPush()) {
    return h("p", { class: "muted" }, "이 브라우저에서는 휴대폰 알림을 등록할 수 없습니다. 아이폰은 사이트를 홈 화면에 추가한 뒤 열어 주세요.");
  }
  on.disabled = !publicKey;
  if (!publicKey) result.textContent = "휴대폰 알림 연결 설정을 기다리는 중입니다.";
  return h("section", { class: "stack" }, h("h3", {}, "휴대폰 알림"), h("div", { class: "actions" }, on, off), result);
}

export async function openNotice(id) {
  const user = S.user;
  const body = h("div", { class: "stack", "aria-busy": "true" }, "알림을 불러오는 중입니다.");
  modal("받은 알림", body);
  try {
    const note = await api("/api/notices", { op: "open", id });
    if (body.isConnected && S.user === user) {
      body.replaceChildren(h("h3", {}, note.title), h("p", {}, note.body),
        h("small", { class: "muted" }, fmt(note.created)));
    }
  } catch (error) {
    if (body.isConnected && S.user === user) body.textContent = error.message;
  } finally {
    body.removeAttribute("aria-busy");
  }
}

export function noticeButton(user) {
  const inbox = btn("알림함", showInbox);
  const label = count => { inbox.textContent = count ? "알림함 · 읽지 않음 " + count : "알림함"; };
  async function updateBadge() {
    if (!inbox.isConnected || S.user !== user) return;
    try {
      if (!document.hidden) label((await api("/api/notices")).unread);
    } catch {
      // The inbox action still opens if a background refresh failed.
    }
    if (inbox.isConnected && S.user === user) setTimeout(updateBadge, 30000);
  }
  setTimeout(updateBadge, 0);
  async function showInbox() {
    const body = h("div", { class: "stack", "aria-busy": "true" }, "알림을 불러오는 중입니다.");
    modal("알림함", body);
    try {
      const data = await api("/api/notices");
      if (!body.isConnected || S.user !== user) return;
      label(data.unread);
      const items = data.items.map(note => {
        const status = h("small", { class: "muted" });
        const markRead = async () => {
          if (!note.read_at) {
            await api("/api/notices", { op: "read", id: note.id });
            note.read_at = Date.now() / 1000;
            label(Math.max(0, --data.unread));
          }
          status.textContent = fmt(note.created) + " · 읽음";
        };
        const go = btn(note.doc ? "기안서 열기" : "읽음 표시", async () => {
          go.disabled = true;
          try {
            await markRead();
            if (note.doc && body.isConnected && S.user === user) {
              close();
              await openDocument(note.doc);
            }
          } catch (error) {
            notify(error.message);
          } finally {
            go.disabled = !note.doc && !!note.read_at;
          }
        });
        go.disabled = !note.doc && !!note.read_at;
        status.textContent = fmt(note.created) + (note.read_at ? " · 읽음" : " · 읽지 않음");
        return h("article", { class: "listline stack" }, h("b", {}, note.title),
          h("span", {}, note.body), status, go);
      });
      body.replaceChildren(
        items.length ? h("div", { class: "stack" }, items) : h("p", { class: "muted" }, "도착한 알림이 없습니다."),
        pushSettings(data.public_key),
        ...(user.role === "admin" ? [h("details", {}, h("summary", {}, "관리자 발송 이력"),
          data.history?.length ? data.history.map(sent => h("article", { class: "listline stack" },
            h("b", {}, sent.title), h("span", {}, sent.body),
            h("small", {}, [fmt(sent.at), sent.actor, "수신 " + sent.recipients.length + "명",
              sent.in_app ? "시스템 내 알림" : "", sent.push ? "휴대폰 푸시" : ""].filter(Boolean).join(" · "))
          )) : h("p", { class: "muted" }, "발송 이력이 없습니다."))] : []),
      );
    } catch (error) {
      body.textContent = error.message;
    } finally {
      body.removeAttribute("aria-busy");
    }
  }
  return inbox;
}

export function manualNoticeButton(config) {
  return btn("관리자 알림 보내기", () => {
    const target = h("select", {}, opt("person", "선생님 한 명"), opt("all", "전체 선생님"),
      opt("subject", "과목 선생님"), opt("manager", "담당 선생님"), opt("principal", "교장 선생님"));
    const who = h("select", {}, opt("", "선생님 선택"),
      config.staff.filter(s => s.active !== 0).map(s => opt(s.id, s.label + " · " + s.login)));
    const choose = field("수신 선생님", who);
    function showRecipients() {
      choose.hidden = target.value !== "person";
      who.required = target.value === "person";
    }
    showRecipients();
    target.onchange = showRecipients;
    const pending = input("checkbox");
    const inApp = input("checkbox", { checked: true });
    const push = input("checkbox", { checked: true });
    const title = input("text", { required: true, maxlength: 100, value: "기안서 결재 요청" });
    const message = h("textarea", { required: true, maxlength: 1000, rows: 3 }, "결재함에서 대기 중인 기안서를 확인해 주세요.");
    const form = actionForm([
      field("발송 대상", target), choose, field("미결재 기안서가 있는 선생님만", pending),
      field("알림 제목", title), field("알림 내용", message),
      field("시스템 내 알림", inApp), field("휴대폰 푸시", push),
    ], "발송", async () => {
      if (!inApp.checked && !push.checked) throw Error("발송 방식을 선택해 주세요.");
      const data = { target: target.value, uid: +who.value, pending_only: pending.checked,
        title: title.value.trim(), body: message.value.trim(), in_app: inApp.checked, push: push.checked };
      let receipt = await api("/api/admin/notice", data);
      if (receipt.confirmation) {
        if (!form.isConnected || !window.confirm("현재는 알림 발송 시간(오전 8시~오후 10시) 밖입니다. 지금 발송할까요?")) return;
        receipt = await api("/api/admin/notice", { ...data, confirmed: true });
      }
      close();
      notify("발송 대상 " + receipt.count + "명의 알림을 접수했습니다.");
    });
    modal("관리자 알림 발송", form);
  });
}
