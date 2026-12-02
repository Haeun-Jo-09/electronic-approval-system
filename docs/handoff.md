# Current handoff · 현재 인수인계

## Current school approval release · 현행 학교 기안서 변경

| Field · 항목 | Checkpoint · 재개 지점 |
|---|---|
| Work · 작업 | School approval operations on `feature/school-approval-rules`, based on `lobby-scan` at `8539b58`. / `lobby-scan`의 `8539b58`을 기준으로 기안서 전산화 운영 기능을 구현했다. |
| Policy · 운영 기준 | See the [school approval rules · 현행 기안서 규칙](current-approval.md) for intake, locked decisions, reapproval, expiry, history and notifications. / 검증 대기·결재 확정·재결재·만료·조회·알림 기준을 정리했다. |
| Verification · 검증 | All 68 automated tests passed, including Korean OCR, old and new printed forms, concurrent decisions, reapproval, reports, push scheduling and backup restoration. Chromium passed at 390 px and 1280 px with a simulated lobby scanner. / 한글 OCR, 신·구 출력 양식, 동시 결재, 재결재, 통계, 알림 일정, 백업 복원을 포함한 자동 테스트 68개가 통과했다. 모의 로비 스캐너로 모바일·데스크톱 너비에서 Chromium 화면 검증을 마쳤다. |
| Windows demo · Windows 데모 | The local service started on Windows. The daily backup sync failure was reproduced with a write-access regression test and fixed. Verify a daily snapshot on Windows with the updated build during the next rehearsal. / Windows에서 로컬 서비스가 시작됐다. 일별 백업 동기화 오류는 쓰기 권한 회귀 테스트로 재현하고 수정했다. 다음 시연에서 수정본으로 Windows 백업 저장을 확인한다. |
| CORE connection · CORE 연결 | Use the [connection check](operations.md#verify-core-access--core-접속-점검) after the school provides its server configuration and provisions the lookup. Live school account sign-in and class verification remain pending. / 학교가 서버에 CORE 설정 및 단건 조회를 구성하면 [접속 점검](operations.md#verify-core-access--core-접속-점검)을 실행한다. 실제 학교 계정 로그인과 학급 대조는 아직 확인하지 않았다. |
| School setup · 학교 설정 | Configure CORE, authorized Gmail accounts, HTTPS, Web Push, private backup storage and class assignments. Rehearse a printed form on the school scanner and mobile delivery before rollout. / 운영 전 CORE·승인된 Gmail·HTTPS·푸시·비공개 백업 경로·학급별 담당자를 설정한다. 학교 스캐너로 인쇄 양식 판독과 실제 휴대폰 수신을 점검한다. [Operations · 운영 안내](operations.md) |

## Previous milestone · 이전 인수인계

| Field · 항목 | Checkpoint · 재개 지점 |
|---|---|
| Work · 작업 | `feature/subject-decisions`, based on the `lobby-scan` Windows scanner branch at `e4d1266`. / Windows 스캐너를 포함하는 `lobby-scan`의 `e4d1266`을 기준으로 과목별 결재를 구현했다. |
| Paper form · 종이 기안서 | `docs/school-paper-form` records the [student fields and 12 subject choices](decisions.md#d04-paper-form-fields--학교-종이-기안서-항목). To support this layout, map its signature, student fields and activity marks before testing a printed scan. / 이번 브랜치에 [학생 정보란과 과목·활동 12개](decisions.md#d04-paper-form-fields--학교-종이-기안서-항목)를 기록했다. 한글 양식을 자동 접수하려면 서명란·학생 정보란·활동별 표식 위치를 연결한 뒤 인쇄본을 스캔해 검증한다. |
| New forms · 신규 양식 | Signed paper intake with class-specific subject routing, decisions on individual subjects, locked scan marks and final use after the principal’s approval. / 학생리더 서명 양식 등록, 학년·반별 과목 선생님 자동 배정, 과목별 결재와 확정 취소선, 교장 최종 승인 후 사용. |
| Operating setup · 운영 준비 | Follow the [rehearsal and school configuration](operations.md). Set the real student/class and teacher assignments, fixed coordinator and principal. Check a printed sample using the school’s scanner and CORE roster before processing pupil documents. / [시연·설정 안내](operations.md)에 따라 실제 학년·반별 명부, 과목 선생님과 지정 담당·교장 계정을 설정한다. 학교 스캐너와 CORE에서 가상 학생용 인쇄 양식으로 확인한 뒤 실제 기안을 접수한다. |
| Verified locally · 로컬 검증 | On a fresh demo database, the documented JSON configured the roster and both form CLI commands generated PDFs. Submitting the fictional 2601 example routed math and English to the same teacher as separate decisions and science to another. The bilingual document check passed for eight files. / 새 시연 DB에서 문서 예제 JSON으로 배정표 설정 후 양식과 예시 스캔을 생성했다. 가상 학번 2601의 예시를 접수해 수학·영어는 동일 선생님에게 각각 배정되고 과학은 다른 선생님에게 배정됨을 확인했다. 이중 언어 문서 8개 검사를 통과했다. |
| Acceptance · 검증 결과 | Application commit `370c2cb` passed 41 automated tests including Korean OCR, roster mismatches, draft visibility, simultaneous decisions and final refusal. Chromium passed at 390 px and 1280 px through the lobby, review screens, scanner adapter and approved PDF, using fictional records and a simulated scanner. / 구현 커밋 `370c2cb`에서 한글 OCR·명단 불일치·임시 취소선 비공개·동시 결재·최종 거절 등 자동 테스트 41건을 통과했다. 가상 데이터와 모의 스캐너를 사용해 Chromium의 모바일·데스크톱 화면에서 로비, 단계별 결재, 스캔 접수, 최종 PDF를 검증했다. |
| Delivery · 전달 | [PR #2](https://github.com/Haeun-Jo-09/electronic-approval-system/pull/2) targets `lobby-scan`. GitHub Actions passed for code commit `814c80b`. School server deployment is pending. The source ZIP includes setup instructions. / [PR #2](https://github.com/Haeun-Jo-09/electronic-approval-system/pull/2)의 대상 브랜치는 `lobby-scan`이다. 구현 커밋 `814c80b`는 GitHub Actions 검증을 통과했다. 학교 서버 배포는 대기 중이며 소스 ZIP에 실행 안내가 있다. |
| Agreements · 합의 | The [workflow](workflow.md) and December 1 entries for D01–D04 in the [decision register](decisions.md) govern new submissions. Outstanding operational choices are lobby retention, notification delivery and exceptional delegation. / 신규 접수는 [결재 흐름](workflow.md)과 [결정 기록](decisions.md)의 12월 1일 D01~D04를 따른다. 로비 게시 기간, 알림 운영과 예외 대리 결재는 학교 운영 결정 사항이다. |

Earlier work includes [PR #1](https://github.com/Haeun-Jo-09/electronic-approval-system/pull/1) for the original sequential flow. The [changelog](../CHANGELOG.md) preserves those milestones and the Windows lobby scanner addition. / 기존 순차 결재는 [PR #1](https://github.com/Haeun-Jo-09/electronic-approval-system/pull/1)에서 확인할 수 있다. [변경 이력](../CHANGELOG.md)에 이전 단계와 Windows 로비 스캐너 도입 기록을 보존했다.
