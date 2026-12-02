/* Staff notices are opened through the authenticated approval application. */
self.addEventListener("push", event => {
  let note = {};
  try { note = event.data?.json() || {}; } catch { /* Display a generic notice. */ }
  const doc = Number.isSafeInteger(note.doc) && note.doc > 0 ? note.doc : null;
  const notice = note.kind === "manual" && Number.isSafeInteger(note.notice) && note.notice > 0 ? note.notice : null;
  const body = note.kind === "assigned" ? "새 기안서 결재 요청이 있습니다."
    : note.kind === "reminder" ? "대기 중인 기안서를 확인해 주세요."
    : "전자결재 알림함을 확인해 주세요.";
  event.waitUntil(self.registration.showNotification("DICS 전자결재", {
    body, icon: "/assets/pwa-192.png", data: { doc, notice },
    ...(Number.isSafeInteger(note.notice) ? { tag: "dics-notice-" + note.notice } : {}),
  }));
});

self.addEventListener("notificationclick", event => {
  event.notification.close();
  const doc = event.notification.data?.doc;
  const notice = event.notification.data?.notice;
  const target = new URL("/", self.location.origin);
  target.searchParams.set("view", "staff");
  if (Number.isSafeInteger(doc) && doc > 0) target.searchParams.set("doc", String(doc));
  else if (Number.isSafeInteger(notice) && notice > 0) target.searchParams.set("notice", String(notice));
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const matching = windows.find(client => client.url === target.href);
    if (matching) return matching.focus();
    return self.clients.openWindow(target.href);
  })());
});
