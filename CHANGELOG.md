# Project changelog · 프로젝트 변경 이력

Append milestones in chronological order. Include the date, outcome and verification or pending decision. Git records the exact changes. The [handoff](docs/handoff.md) records where work resumes. / 작업을 시간순으로 추가한다. 날짜·결과·검증 또는 미결 결정을 적는다. 정확한 변경 내용은 Git에서, 현재 재개 지점은 인수인계에서 확인한다.

## 2026-11-26

- **Repository initialized · 저장소 초기화** — Established the computer-lab approval project scope on `main`. / `main`에 컴퓨터실 기안서 전산화 프로젝트의 범위를 기록했다.
- **School workflow documented · 학교 운영 흐름 정리** — Recorded five student-facing states, scan intake, review, revisions, rejection, reminders and archiving. Captured six school decisions, starting with private detail access at the lobby. / 학생용 다섯 상태와 스캔 접수·결재·수정·반려·지연 알림·보관 흐름을 정리했다. 로비 상세 열람을 첫 번째로 학교가 정할 여섯 질문을 기록했다.
- **Cross-device handoff established · 기기 간 인수인계 구성** — Added a start page, agent instructions, the current checkpoint and a repeatable document check. D01 is the next decision. / 시작 안내·에이전트 작업 규칙·현재 재개 지점·반복 가능한 문서 검사를 추가했다. 다음 결정은 D01이다.
- **Initial plan recorded · 초기 기획안 반영** — Linked the original proposal to D01–D03 and documented reviewer edits alongside student resubmission. / 초기안을 D01~D03에 연결하고 결재자 직접 수정과 학생 재제출을 각각 기록했다.

## 2026-11-30 · Core implementation / 결재 처리 구현

- Built a transactional document store with immutable decisions and revision hashes, a durable notification queue, scan normalization and CORE-backed identity. / 스캔 변환·CORE 본인 인증·문서 처리·개정 해시·변경 불가 결재 기록·알림 대기열을 구현했다.

## 2026-11-30 · Role screens / 역할별 화면

- Added the public lobby, student kiosk session, scan markup, mobile approval inbox, archive PDF and administrator configuration. / 로비 현황판, 학생 인증·스캔 수정, 모바일 결재함, 보관 PDF와 관리자 설정 화면을 연결했다.

## 2026-11-30 · Verification and operations / 검증과 운영

- Verified CORE UUID ownership, conservative staff-scan matching, revision replacement, access checks, reminder timing, simultaneous decisions, Korean OCR, backup and browser journeys with fictional data. / 가상 데이터로 CORE 소유권, 관리자 스캔 대조, 최신본 교체, 접근권한, 재알림 시각, 동시 승인, 한글 OCR, 백업 및 브라우저 경로를 확인했다.
- Added the reproducible test suite, CI definition, operating instructions and D01–D06 implementation defaults. School pilot connections remain to be verified. / 재현용 테스트·CI 정의·운영 설명서·결정별 구현 기본값을 추가했다. 실제 학교 연동 검증은 남아 있다.

## 2026-12-01 · Reliable intake and classification / 접수 재시도와 미분류 처리

- Kept the receipt tied to the first scan and title across retries and revisions. Verified a lost response and a changed file through the student upload screen. / 접수 재시도를 첫 스캔과 제목에 연결했다. 학생 접수 화면에서 응답 유실 후 같은 파일 재시도와 다른 파일 선택을 검증했다.
- Allowed administrators to route verified student submissions during a roster outage. Office intake still requires a roster match. Added HTTP coverage for wrong student numbers, duplicate routing and private office receipts. / 명부 조회가 중단되어도 관리자가 본인 인증 학생의 미분류 건을 결재자에게 배정할 수 있게 했다. 교직원 대리 접수에는 명부 확인을 유지하고 학번 불일치, 중복 배정, 미확인 문서의 비공개 처리를 HTTP로 검증했다.

2026-12-02 · Staff and administrators can change their own password in their portal. School-mode changes update the linked CORE account. / 승인자와 관리자는 로그인 후 내 비밀번호 변경을 사용한다. 학교 모드에서는 연결된 CORE 계정의 비밀번호가 변경된다.
