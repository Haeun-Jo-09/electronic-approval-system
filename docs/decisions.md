# Decision register · 결정 기록

> **Current rules · 현행 기준** — For newly submitted computer-lab forms, apply the December 2 [school approval rules](current-approval.md) and the [workflow](workflow.md). / 신규 컴퓨터실 기안에는 12월 2일 [현행 기안서 규칙](current-approval.md)과 [결재 흐름](workflow.md)을 적용한다.

## 2026-11-26 proposed direction · 초기 운영 방향

The lobby desktop is the student's real-time progress channel. A printed bulletin can become stale between print runs. Display the five agreed statuses and keep revision details off the shared list. Approvers may review remotely. Delay reminders go to the approver responsible for the waiting step. / 학생의 실시간 진행 확인 창구는 로비 데스크톱이다. 인쇄 게시물은 다음 출력 전에 상태가 바뀔 수 있다. 합의한 다섯 상태를 표시하되 수정 상세는 공개 목록에서 숨긴다. 결재자는 원격으로 처리할 수 있고 지연 알림은 대기 중인 단계의 결재자에게 보낸다.

## Original questions · 최초 논의 항목

| ID | Decision needed · 결정할 내용 | Options or example · 후보 또는 예시 |
|---|---|---|
| D01 | What lets a student recognize their row privately? How do they open the reason and file, then end the session? / 학생이 공개 목록에서 자기 건을 어떻게 찾고, 사유와 파일을 열람한 뒤 화면을 닫을까? | Proposed public label: a receipt code and status. Team ideas for details: staff-assisted unlock or a DICS Core student-number lookup. A number identifies a record. Decide how to verify the person before displaying details. Return to the public list after use. / 공개 표시는 접수번호와 상태를 제안한다. 상세 확인은 직원이 잠금을 풀어 주는 방식과 DICS Core 학번 조회 방식이 논의됐다. 학번으로 건을 찾은 뒤 실제 열람자를 확인할 방법을 정해야 한다. 사용 후 공개 목록으로 복귀한다. |
| D02 | Who receives each kind of computer-lab request, in which order, and who gives final approval? / 컴퓨터실 기안 유형별로 누가 어떤 순서로 결재하고 최종 승인하는가? | Walk through an ordinary form with the school, including any required principal step. / 일반 기안 한 건을 예로 들어 교장선생님 결재가 필요한 단계까지 확인한다. |
| D03 | Who may edit a pending form, who receives a revision notice, and who acts after resubmission? / 진행 중인 기안의 수정 권한, 수정 알림 수신자, 재제출 후 처리자는 누구인가? | The notes mention student resubmission, an approver forwarding a corrected version or rejecting it, and notifying the next approver. Decide whether the original reviewer must recheck, whether the next reviewer gets notice only, and which earlier approvals still apply. / 학생의 재제출, 결재자가 수정된 문서를 다음 단계로 넘기거나 반려하는 경우, 다음 결재자에게 사유를 전달하는 경우가 논의됐다. 기존 담당자의 재확인 여부, 다음 담당자가 알림만 받을지, 앞선 승인의 유효 범위를 정한다. |
| D04 | How is a scan matched before it reaches a reviewer? / 결재 전 스캔본을 어떻게 매칭하는가? | Confirm the form's student-number field, available DICS Core lookup, and who resolves duplicate names, illegible text or a name/number mismatch. Proposed fallback: staff confirm the match before routing. / 양식의 학번 칸, DICS Core 조회 방법, 동명이인·판독 실패·이름과 학번 불일치 처리자를 정한다. 불확실하면 담당자 확인 후 전달하는 안이 있다. |
| D05 | When and how is the current approver reminded? / 현재 결재자에게 언제 어떤 채널로 알릴까? | Define the threshold, school hours, repeat interval and channel. Use a waiting principal step as the first example. / 교장선생님 결재 대기 건을 예로 기준 시간·학교 운영 시간·재알림 간격·채널을 정한다. |
| D06 | When may the school authorize exceptional delegation? / 어떤 예외 상황에서 대리 결재를 허용할까? | Discuss prolonged medical leave, designation authority and duration. If enabled, retain both the assigned and acting approvers. / 장기 치료 시 지정 권한과 적용 기간을 논의한다. 적용 시 원래 결재자와 실제 대리 처리자를 함께 기록한다. |

The [initial plan](initial-plan.md) gives D02 its example reviewers and D03 its direct-edit path. / [초기안](initial-plan.md)에서 D02의 결재자 예시와 D03의 결재자 직접 수정 경로를 확인할 수 있다.

## Recording an outcome · 결정 반영 방법

Keep the ID. Add the date, agreed rule and its reason under that ID, then update the workflow and handoff. If an agreement changes, retain the earlier dated outcome and link the replacement. / ID를 유지하고 결정일·합의한 규칙·이유를 해당 항목에 남긴 뒤 운영 문서와 인수인계를 갱신한다. 합의가 바뀌면 이전 결정 기록을 보존하고 새 결정으로 연결한다.

## 2026-11-30 implementation baseline · 구현 기준

These are the requested rules and reversible prototype defaults. School sign-off is still needed for the listed operating choices. / 사용자 요구와 변경 가능한 구현 기본값을 구분했다. 운영 항목은 학교 확정이 필요하다.

| ID | Implemented · 구현 | School decision · 학교 결정 |
|---|---|---|
| D01 | Public receipt code + state, 5-second polling. Private details require CORE 4-digit number and 6-digit PIN. Private view clears on logout or two idle minutes. / 로비는 접수번호·상태를 5초마다 갱신한다. 학번·PIN 인증 후 상세를 열고 로그아웃 또는 2분 미사용 시 닫는다. | Public terminal rows expire seven days after completion/rejection as a configurable-in-code default. / 완료·반려 건의 7일 표시 기간 확정. |
| D02 | Each form has an administrator-managed ordered route. Its steps are copied at intake. / 유형별 결재선을 관리자 설정으로 저장하고 건별로 복사한다. | Confirm real staff and routes. / 학교의 실제 담당자와 필수 순서 확정. |
| D03 | Student edits after a reasoned change request/rejection. Same receipt, latest file, prior hashes and decisions retained; current default restarts at step one. / 사유 확인 후 학생이 취소선·글씨 삽입 또는 파일 교체로 재제출한다. 접수번호·개정 이력을 이어 가고 첫 단계부터 재승인한다. | Confirm restart policy. Reviewer direct editing remains an earlier proposal. / 재승인 범위와 초기안의 결재자 직접 수정 허용 여부 확정. |
| D04 | Match first-page heading/filename and labeled student number; administrator scans also need the CORE name to match for automatic delivery. Ambiguous cases are held for a human. / 양식명·학번을 확인하며 관리자 접수 자동 전달에는 CORE 성명까지 대조한다. 모호한 건은 담당자가 확인한다. | Approve staff-only lookup and test actual forms. / 관리자 단건 조회 승인 및 실물 양식 판독 검증. |
| D05 | One reminder after two elapsed hours per step. Queue state, retry and failures are visible. SMTP is implemented. / 단계별 실제 경과 2시간 후 1회 알린다. 전송 대기·재시도·실패를 확인할 수 있으며 이메일로 연결할 수 있다. | Confirm phone delivery channel and school-hour exceptions. / 휴대폰 수신 채널과 수업 외 시간 처리 확정. |
| D06 | Delegation is off by default. Enabling it permits an administrator to specify the term, reason and school authority; both actors are recorded. / 기본 꺼짐. 활성 시 관리자가 기간·사유·근거를 지정하며 원 담당자와 대리자를 기록한다. | Approve exceptional long-absence policy and authorizing role. / 장기 부재 예외 규정·지정 권한 확정. |
| D07 | Student starts a one-page scan, previews it and chooses rescan or submit. / 학생이 한 장을 직접 스캔한 뒤 미리보기에서 재스캔 또는 제출을 선택한다. | Verify the lobby OS, WIA driver and device. / 실제 로비 PC 운영체제·WIA 드라이버·스캐너 호환성을 확인한다. |

## 2026-12-01 subject decisions · 과목별 결재 합의

| ID | Current decision · 현행 결정 |
|---|---|
| D01 | Show per-subject progress. Publish a teacher’s edits only after they complete that decision. Show confirmed marks on the student's scan. A whole-request rejection marks every subject finally unavailable and preserves earlier approvals in history. / 로비에서 과목별 상태를 확인한다. 선생님이 결재를 완료해야 학생의 원본에 해당 취소선이 표시된다. 전체 거절되면 앞선 승인은 이력에 남고 모든 과목에 최종 사용 불가가 표시된다. |
| D02 | Student leader signs on paper. Class-specific subject teachers act in parallel, then one fixed coordinator and the principal act in order. All subject decisions must finish. If every subject is rejected the process stops there. Only principal approval authorizes use. / 학생리더 종이 서명 → 학년·반별 과목 선생님 동시 결재 → 고정 담당 선생님 → 교장 선생님 순이다. 모든 과목 결재가 끝나야 다음 단계로 진행한다. 전 과목 거절이면 종료하고 컴퓨터실 사용은 교장 최종 승인 이후에 가능하다. |
| D03 | Teachers edit the original scan themselves. Each subject has its own decision even if one person teaches both. Each teacher can change their own draft until completion. Confirmed marks stay. The coordinator and principal may strike additional content or reject the whole request. Reasons are optional and visible to the student and subsequent reviewers. Reapplication starts with a new signed form. / 선생님이 스캔 원본을 직접 수정한다. 한 사람이 여러 과목을 맡아도 과목별로 결정한다. 결재 완료 전까지 자신의 초안을 고칠 수 있다. 확정된 취소선은 유지한다. 담당 선생님과 교장 선생님도 일부 취소나 전체 거절이 가능하다. 선택 사유는 학생 및 이후 결재자가 확인하며, 재신청은 서명받은 새 기안서로 시작한다. |
| D04 | Match the form’s name and number against the roster. Use one filled subject bubble per written activity line and a legible student-leader signature. If the identity does not match or the markings/signature cannot be read, correct the paper and rescan before registration. / 학교 명단으로 이름·학번을 대조한다. 내용 한 줄당 과목 하나를 OMR로 표시하고 학생리더 서명란을 둔다. 이름·학번이 불일치하거나 표시·서명이 불분명하면 종이를 보완해 다시 스캔해야 등록할 수 있다. |

School-specific staff accounts, class assignments and matching against the actual printed form still require operating data. D05 reminder preferences and D06 delegation policy remain as recorded above. / 실제 교직원 계정·학년반별 수업 배정과 인쇄 양식의 판독 확인에는 학교 운영자료가 필요하다. D05 알림 운영값과 D06 대리 결재 정책은 기존 결정 기록을 따른다.

## 2026-12-02 school approval rules · 학교 운영 규칙 확정

These decisions supersede earlier entries for the subject-based school form. / 아래 사항을 과목별 학교 기안서에 우선 적용한다.

| ID | Decision · 결정 |
|---|---|
| D01–D03 | Student history spans one rolling month. The public list exposes receipt-level progress. A principal’s final approval lasts seven days. Completed decisions are locked and only an administrator can restart review. / 학생은 본인 최근 한 달 이력을, 공용 로비는 접수번호별 진행 현황을 표시한다. 교장 최종 승인부터 7일간 유효하다. 결재 완료 후에는 관리자만 재결재를 요청할 수 있다. |
| D04 | An administrator can resolve an ambiguous mark against the retained original. Blank signatures and identity mismatches require a rescan. CORE outages leave filings waiting for verification. / 모호한 표시는 관리자가 보존된 원본과 대조해 보정한다. 서명 누락·신원 불일치는 재스캔하고 CORE 장애 시 검증 대기로 둔다. |
| D05 | In-app notices and opt-in Web Push deliver assignments and repeated reminders with role-specific weekday/weekend intervals. Administrators can send manual notices. / 시스템 알림과 선택한 휴대폰 푸시로 배정과 미결재를 안내한다. 평일·주말과 결재자에 따라 재알림 주기를 달리하고 관리자가 추가 발송할 수 있다. |
| D06 | On a staff change the administrator reassigns the class/subject and its pending tasks. Completed decisions retain their reviewer. / 교사 변경 시 관리자가 학급·과목과 미결재 건을 새 교사에게 배정한다. 기존 확정 건의 결재자는 보존한다. |

See the [current rules · 현행 규칙](current-approval.md) for timing, role access, administrative actions and reporting. / 기한·권한·관리자 처리·통계의 세부 동작은 현행 규칙을 따른다.
## D04 paper form fields · 학교 종이 기안서 항목

On the school’s HWP form, enter the student number and name in the row below the existing supervisor signature field. Mark one subject or activity for each written entry. If two subjects share an activity, write it twice and mark one subject each time. / 학교 한글 양식에서는 기존 감독자(학생리더) 서명란 아래에 학번과 이름을 적는다. 내용 한 줄마다 해당 과목·활동 하나를 표시한다. 한 활동이 두 과목에 해당하면 두 줄로 나누어 각각 표시한다.

| Group · 구분 | Printed choices · 양식 표시 순서 |
|---|---|
| Regular · 기본교과목 | 수학, 과학, 역사, 한국사, 중국어 |
| EC · 비교과 활동 | Capstone Project, 대회준비 |
| Test · 시험 준비 | 토플, SAT, AP |
| Other · 신앙·기타 | 신앙, 기타 |

The lobby scanner reads the layout printed by the application. Supporting the school’s HWP layout requires mapping its fields and checking a printed scan. / 현재 로비 스캐너는 앱에서 출력하는 PDF 배치를 판독한다. 학교 한글 양식으로 자동 접수하려면 입력란 위치를 연결하고 실제 인쇄본을 스캔해 확인해야 한다. [Scanner rehearsal · 스캔 시연](operations.md)
