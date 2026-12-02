# Running the approval service · 실행과 운영

## Local rehearsal · 로컬 시연

Use Python 3.12, Tesseract 5 with Korean and English trained data, and a writable local disk. Linux packages include `tesseract-ocr`, `tesseract-ocr-kor` and `tesseract-ocr-eng`. / Python 3.12, 한국어·영어 언어팩이 있는 Tesseract 5, 쓰기 가능한 로컬 디스크를 준비한다. 아래 명령은 저장소 루트에서 실행한다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export DICS_DEMO=1
export DICS_DB="$PWD/data/demo.sqlite3"
python -m approval demo
python -m approval serve
```

Open `http://127.0.0.1:8080`. The demo command prints new random passwords for fictional users on its first run. Keep the terminal private. Sample student IDs are 2601 and 2602. The demo route runs from subject teacher to coordinating teacher to principal. / 브라우저에서 위 주소를 연다. 시연용 인증 정보는 처음 만든 빈 DB에서만 임의 생성해 터미널에 표시한다. 학생용 테스트 학번은 2601·2602다. 예시 결재선은 과목 담당 → 대환 선생님 → 교장 선생님이다.

Put “컴퓨터실 사용 신청서” and “학번: 2601” on the first page of a fictional scan. For administrator batch-desk intake of a single file, also put “성명: 가상학생 가” on its own line. Sign in as the student, choose a file, record the receipt, and sign out. Sign in as each reviewer and act in turn. / 가상 스캔 첫 장에 양식명과 학번을 적는다. 관리자 대리 접수 시 별도 줄에 성명도 적는다. 학생으로 접수한 후 접수번호를 확인하고 로그아웃한다. 담당자별로 접속해 순서대로 처리한다.

## Production connections · 학교 환경 연결

Run one persistent application instance behind an HTTPS reverse proxy, with a local private data directory and a supervised restart. Route the entire origin to the app. The request Origin must match APP_ORIGIN. The built-in worker checks the durable queue every 30 seconds while the app runs. / 상시 가동하는 학교 서버에서 HTTPS 역방향 프록시 뒤에 한 인스턴스를 운영한다. 경로 전체를 앱으로 전달하고 프록시의 요청 크기 제한을 17 MiB 이상으로 설정한다. 앱 종료 중에는 발송이 중지되며 재시작 시 대기열을 이어 처리한다.

| Setting · 설정 | Use · 용도 |
|---|---|
| `APP_ORIGIN` | Exact public HTTPS origin for login and notification links. / 학교 접속 주소와 이메일 링크의 원점. |
| `DICS_DB` | Absolute local SQLite path outside the checkout. Use separate paths for school and demo. / 저장소 밖의 학교 DB 절대 경로. 시연 DB와 분리. |
| `CORE_SUPABASE_URL`, `CORE_PUBLISHABLE_KEY` | Approved CORE project and publishable key. Students use shared Auth and the existing self-only resolver; domain records retain the permanent UUID. Staff use shared Auth with a local role assignment. / CORE 운영 주소·공개 키. 학생 소유권은 영구 UUID로 연결하고 교직원은 학교 계정과 로컬 역할을 모두 확인한다. |
| `CORE_LOOKUP_KEY` | Server-only key for the proposed [single-record lookup](core-lookup.sql). This SQL requires school review in the CORE change process. Without it, desktop staff intake stays in exception review. / 관리자 접수용 단건 조회 권한. 학교 CORE 절차에서 SQL 검토·적용이 필요하며 미연결 시 자동 전달을 보류한다. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, optionally `SMTP_USER`, `SMTP_PASSWORD` | STARTTLS mail relay, default port 587. Each assigned staff member needs a mobile-accessible address. The message only links to the staff login page. / STARTTLS 이메일 릴레이와 담당자별 수신 주소. 이메일에는 로그인 링크만 포함한다. |
| `DICS_OCR_LANG`, optionally `TESSDATA_PREFIX` | Default `kor+eng`. Keep the trained-data directory available to worker processes. / 기본 한·영 인식. 문서 변환 프로세스도 해당 경로를 읽어야 한다. |
| `DICS_DELEGATION` | Disabled by default. Set to `1` only after the school's delegation rule is agreed. / 기본 비활성. 학교 규정과 지정 권한 확정 후 사용한다. |

In school mode, leave DICS_DEMO unset. Bootstrap an administrator with `python -m approval admin school-office@example.invalid` using the actual authorized staff email. Use “운영 설정” to register approvers, their emails and ordered routes. School-mode accounts authenticate through CORE. Local passwords exist only in the isolated demo database. / 운영 모드에서는 DICS_DEMO를 해제하고 예시 대신 승인된 실제 이메일로 최초 관리자를 등록한다. 관리자 화면에서 승인자와 양식명 인식어·결재 순서를 설정한다. 운영 비밀번호·학생 PIN은 로컬 DB에 저장하지 않는다.

Use `python -m approval serve --host 127.0.0.1 --port 8080` behind the proxy. Real credentials and actual pupil scans belong only in the school's protected environment. Configure disk/backup encryption, access controls, retention, kiosk browser profile, and mobile mail notifications with the school. A mobile mailbox or provider notification setting determines whether the phone makes an alert. / 서버·백업 암호화와 접근권한, 보존 기한, 공용 PC 프로필 및 휴대폰 메일 알림 수신은 학교 운영환경에서 설정한다. 이 작업에서는 실제 계정 접속, 운영 마이그레이션, 실제 휴대폰 발송을 수행하지 않았다.

## Database and recovery · DB 관리와 복구

| Records · 레코드 | Invariant · 관리 규칙 |
|---|---|
| users / sessions | Staff role bindings, cached verified student UUID, hashed opaque session tokens. Renumbering preserves ownership. / 교직원 역할·확인된 학생 UUID·해시 세션. 학번 변경 후에도 소유권 유지. |
| routes / route_steps / steps | Templates for new submissions; each case has a frozen ordered copy. / 신규 양식 템플릿과 건별 고정 결재선 분리. |
| docs / versions | Latest normalized PDF and SHA-256 per revision. Historical rows contain no earlier file blobs. / 최신 PDF 1개와 개정별 해시·작성자·시각. 과거 버전의 파일 자체는 재출력할 수 없다. |
| events / admin_log / delegates | Append-only document/administrative actions; grants identify principal and deputy with dates and authorizing reference. / 문서·관리 이벤트 변경 방지. 대리 지정에 원 담당자·기간·근거를 기록. |
| outbox | Unique logical delivery per version, step, recipient, kind; retry backoff and expiring lease. / 개정·단계·수신자·종류별 예약 중복 방지, 재시도와 작업 점유 만료. |

Submit, record a new version or decision, move to the next stage and create the corresponding delivery in the same write transaction. Concurrent clicks present a version conflict or lose access after the first decision. A relay that accepted mail before a worker crash may see a duplicate on retry. A stale message can only lead to a fresh access check. / 승인·상태 변경·알림 예약을 한 번에 커밋한다. 중복 클릭은 한 번만 반영한다. 메일 서버 수락 직후 앱이 종료되면 재시도에서 같은 메일을 받을 수 있다. 늦게 도착한 메일도 현재 권한으로 문서 열람을 다시 확인한다.

Use `python -m approval backup /secure-backups/approved-YYYYMMDD.sqlite3` with a new filename. It takes a consistent SQLite online backup and checks integrity and foreign keys. To restore, stop the app, preserve the existing DB directory including WAL files, verify the backup, and start against a separate restored copy using DICS_DB. Perform an isolated rehearsal with mail disabled before reconnecting delivery. A backup taken before a correction can still contain that older scan. / 새 파일명으로 온라인 백업을 생성한다. 복구 시 서비스를 정지하고 WAL을 포함한 기존 디렉터리를 보존한다. 별도 복사본의 무결성을 확인하고 DICS_DB를 복원 경로로 지정한다. 메일 발송을 차단한 격리 환경에서 먼저 확인한다. 이전 시점 백업에는 당시 파일이 포함될 수 있다.

## Acceptance checks · 검증 명령

```sh
python -m unittest discover -v
python scripts/check_docs.py
git diff --check
python -m pip install -r requirements-browser.txt
python -m playwright install chromium --only-shell
python -m tests.browser_smoke
```

The browser suite creates its own temporary DB, accounts and local HTTP endpoint. Set CHROMIUM_BIN for an existing Chromium executable. For the separate Korean raster OCR check, install the Korean model and Noto CJK font and run the OCR test in [the acceptance suite](../tests/test_ocr.py). / 브라우저 검사는 가상 계정·임시 DB·로컬 HTTP 서버를 생성한다. 설치된 Chromium을 지정하려면 CHROMIUM_BIN을 사용한다. 한글 이미지 OCR 검사는 한글 언어팩과 Noto CJK 글꼴을 설치하면 실행된다.

2026-12-02 · Staff and administrators can change their own password in their portal. School-mode changes update the linked CORE account. / 승인자와 관리자는 로그인 후 내 비밀번호 변경을 사용한다. 학교 모드에서는 연결된 CORE 계정의 비밀번호가 변경된다.
