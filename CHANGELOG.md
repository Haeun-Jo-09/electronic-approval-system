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

- 2026-12-01 · Add student lobby scanner capture, private preview, rescan and explicit submission, with a Windows WIA adapter. / Windows WIA 연결 프로그램과 학생의 로비 직접 스캔·비공개 미리보기·재스캔·제출 확정 기능을 추가했다.

## 2026-12-01 · Subject decisions and final use / 과목별 결재와 최종 사용

- Added registration from a signed, subject-marked paper form and routed it to the student's class teachers, fixed coordinator and principal. / 학생리더 서명과 줄별 과목 표시가 있는 양식을 접수하고, 해당 학년·반 과목 선생님들과 지정 담당 선생님, 교장 선생님에게 순서에 맞게 전달하도록 했다.
- Added per-subject draft and completion, direct strikethroughs on the scan, explicit rejection and per-subject lobby results. Whole-request rejection preserves previous approvals in history and closes reapplication under that receipt. / 과목별 초안·결재 완료, 원본 취소선, 거절 확인과 로비 과목별 표시를 추가했다. 전체 거절 시 이전 승인을 이력에 보존하며 재신청은 새 서명 양식으로 접수한다.

## 2026-12-02 · School filing operations / 학교 기안서 운영

- Applied verified scan intake, protected originals, administrator correction, reapproval and teacher reassignment. Principal approval starts the seven-day permission period. / 원본 보존·검증 대기·관리자 보정·재결재·교사 변경을 반영하고 교장 최종 승인부터 7일의 유효기간을 적용했다.
- Added Google staff login, school notifications and phone push, role-specific history, administrator reports and daily verified backups. / 교직원 Google 로그인, 시스템·휴대폰 알림, 역할별 이력, 관리자 통계와 일별 자동 백업을 추가했다. [Current school rules · 현행 규칙](docs/current-approval.md)

## 2026-12-02 · Windows backup compatibility / Windows 백업 호환성

- Flush each SQLite snapshot through a writable file handle so Windows can publish verified daily backups. / 저장 권한이 있는 파일 핸들로 SQLite 백업본을 동기화해 Windows에서도 일별 백업을 저장한다.

## 2026-12-02 · CORE connection check / CORE 접속 점검

- Added a server-side readiness check for CORE Auth and the approval lookup that makes no student lookup. / 학생 정보 조회 없이 CORE 인증과 기안서용 단건 조회 연결을 점검하는 명령을 추가했다.
## 2026-12-01 · School paper form / 학교 종이 기안서

- Recorded the existing supervisor signature field, the student number and name fields, and the 12 printed choices for each activity. / 기존 감독자 서명란, 학번·이름 입력란과 활동별로 표시할 선택 항목 12개를 기록했다.
