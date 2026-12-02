# Current handoff · 현재 인수인계

| Field · 항목 | Checkpoint · 재개 지점 |
|---|---|
| Date and branch · 날짜·브랜치 | 2026-12-01 · [PR #1](https://github.com/Haeun-Jo-09/electronic-approval-system/pull/1) · `feature/approval-workflow` → `main`. / 원본 저장소에서 검토 중인 기능 브랜치. |
| Completed · 구현 범위 | SQLite workflow, scan matching, CORE identity adapter, all three role screens and the public board, editable scans, archive and delivery worker. / DB 결재 로직·스캔 매칭·CORE 어댑터·역할별 화면·공개 현황판·문서 수정·보관·알림 작업자. |
| Verification · 검증 | 22 domain/HTTP/OCR tests passed locally, including Korean raster OCR, two-hour reminders, concurrent decisions, identity isolation and backup. Chromium covered private revision, idle logout, final PDF, lost upload responses, changed files and classification through to the reviewer. / 도메인·HTTP·OCR 22건 통과. 한글 스캔, 2시간 알림, 동시 결재, 본인 확인, 백업을 검증했다. 브라우저에서 비공개 수정·자동 로그아웃·승인 PDF와 응답 유실 후 재접수·파일 변경·관리자 분류 후 결재자 도착을 확인했다. |
| Parallel branch · 별도 구현 | Compared `feat/approval-workflow` at `a22e029`. It uses office intake with a local roster and allows the current reviewer to edit a pending form. PR #1 supports authenticated student intake and routes reviewer changes back to the student. Direct reviewer edits remain school decision D03. / 별도 브랜치는 관리자 접수·로컬 명부·결재자 직접 수정을 구현했다. PR #1은 인증 학생의 직접 접수와 수정 요청 후 학생 재제출을 지원한다. 결재자가 진행 중 원본을 직접 수정할 권한은 학교의 D03 결정 사항이다. |
| First operating action · 운영 확인 | Run the [isolated demo](operations.md) with school staff; agree D02 routes and D03 restart policy, then test live CORE, roster RPC and mobile mail in an authorized school environment. / 격리된 시연에서 담당자와 결재선·재승인 정책을 확정하고 학교 환경에서 CORE·단건 조회·휴대폰 메일 수신을 확인한다. |
| Open decisions · 미결 | D01 display period, D02–D06 school-specific choices and notification channel. / 로비 게시 기간과 D02~D06의 학교 운영값, 알림 채널은 [결정 기록](decisions.md)에 정리했다. |

## New session prompt · 새 세션에서 쓸 문장

> Read AGENTS.md and docs/handoff.md on the latest shared branch. Summarize the latest completed milestone and continue with the first open action. / 최신 공유 브랜치의 AGENTS.md와 docs/handoff.md를 읽고, 마지막 완료 지점을 요약한 뒤 첫 미결 작업부터 이어가 줘.

2026-12-02 · Staff and administrators can change their own password in their portal. School-mode changes update the linked CORE account. / 승인자와 관리자는 로그인 후 내 비밀번호 변경을 사용한다. 학교 모드에서는 연결된 CORE 계정의 비밀번호가 변경된다.
