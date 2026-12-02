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

For a first rehearsal in Windows PowerShell, run the following in the extracted project folder. The sample PDF exercises the full route for the fictional student. The demo command prints initial credentials once. On later runs, set the same environment variables and start the server. / Windows PowerShell에서는 압축을 푼 프로젝트 폴더에서 아래 명령으로 첫 시연을 시작한다. 처음 표시되는 가상 계정 비밀번호로 로그인하고 생성된 예시 PDF를 제출한다. 다음 실행부터는 동일한 환경 변수를 설정하고 서버만 시작한다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DICS_DEMO = "1"
$env:DICS_DB = "$PWD\data\demo.sqlite3"
.\.venv\Scripts\python.exe -m approval demo
.\.venv\Scripts\python.exe -m approval sample-scan sample-2601.pdf --student 2601
.\.venv\Scripts\python.exe -m approval serve
```

Open `http://127.0.0.1:8080`. On the first run with a fresh database, the demo prints random passwords for fictional accounts. The student logins are `2601` and `2602`. For student `2601` in class 2-1, `subject` handles mathematics and English, `science` handles science, `daehwan` is the coordinator, and `principal` makes the final decision. / 위 주소에서 시연한다. 빈 시연 DB를 만들 때 가상 계정의 임의 비밀번호를 터미널에 출력한다. 학생 학번은 `2601`·`2602`다. 2학년 1반 `2601`의 수학·영어 담당은 `subject`, 과학 담당은 `science`, 담당 선생님은 `daehwan`, 교장 선생님은 `principal`이다.

1. Sign in as a student, download the form, fill one subject bubble per handwritten line, and obtain the student leader’s signature. For an isolated rehearsal, the two commands below generate a blank activity form for a fictional student and a completed sample scan. / 학생으로 로그인해 양식을 내려받는다. 손글씨 한 줄마다 해당 과목 칸 하나를 채우고 학생리더의 서명을 받는다. 격리 시연에서는 아래 명령으로 가상 학생용 양식과 작성된 예시 스캔을 만들 수 있다.
2. Select the completed scan through file intake or use the lobby scanner described below. Keep the receipt. Subject teachers receive the form together. / 작성한 양식을 파일로 접수하거나 아래의 로비 스캐너로 제출하고 접수번호를 확인한다. 과목 선생님들께 동시에 전달된다.
3. Save a word-level strikethrough as a teacher. Before completion, the student’s scan should show the original word. Complete that subject, then reopen the student’s scan to see the confirmed mark. / 과목 선생님으로 단어에 취소선을 긋고 저장한다. 결재 완료 전 학생 화면에는 원문이 그대로 보여야 한다. 해당 과목의 결재를 완료한 뒤 학생 화면에서 확정된 취소선을 확인한다.
4. Complete all other subjects and have the coordinator pass the surviving activities to the principal. After the principal approves, check final use eligibility. On a separate application, reject all subjects and check that routing stops before the coordinator. / 나머지 과목의 결재를 모두 마치고 담당 선생님이 승인된 내용을 교장 선생님께 보낸다. 최종 승인 후 사용 가능 여부를 확인한다. 다른 신청으로 전 과목 거절 시 담당 선생님께 넘어가지 않는지도 확인한다.

```sh
python -m approval print-form form-2601.pdf --student 2601
python -m approval sample-scan sample-2601.pdf --student 2601
```

The application generates A4 sheets with eight activity lines and up to eight subject choices per sheet. Print the current form and scan upright with all four corner marks visible. Use one student identity throughout a multi-page submission and collect the student leader’s signature on the first submitted page. Upload one PDF (up to 12 pages), JPEG or PNG of up to 12 MiB. The signature check looks for visible handwritten marks in the designated area. The school verifies the signer in person. / 앱 양식은 A4 한 장에 활동 8줄과 최대 8개 과목 칸을 배치한다. 현재 양식으로 출력하고, 네 모서리 표시가 잘리지 않도록 정방향으로 스캔한다. 여러 쪽을 제출할 때는 모두 같은 학생으로 작성하고 제출 첫 장에 학생리더의 서명을 받는다. 파일은 12 MiB 이하 PDF(최대 12쪽)·JPEG·PNG를 지원한다. 시스템은 지정된 서명란의 필기 흔적을 확인하고, 서명자 본인 확인은 대면 서명 절차에서 이뤄진다.

## Production connections · 학교 환경 연결

Run one persistent application instance behind an HTTPS reverse proxy, with a local private data directory and a supervised restart. Route the entire origin to the app. The request Origin must match APP_ORIGIN. The built-in worker checks the durable queue every 30 seconds while the app runs. / 상시 가동하는 학교 서버에서 HTTPS 역방향 프록시 뒤에 한 인스턴스를 운영한다. 경로 전체를 앱으로 전달하고 프록시의 요청 크기 제한을 17 MiB 이상으로 설정한다. 앱 종료 중에는 발송이 중지되며 재시작 시 대기열을 이어 처리한다.

| Setting · 설정 | Use · 용도 |
|---|---|
| `APP_ORIGIN` | Public HTTPS origin used by Google sign-in and the web app. Register `APP_ORIGIN/api/google/callback` as an authorized Google redirect URI. / 학교 HTTPS 원점을 지정하고 해당 원점의 `/api/google/callback`을 Google 승인 리디렉션 URI로 등록한다. |
| `DICS_DB` | Absolute SQLite path on private local storage. Use a different path for the demo. / 운영 DB를 비공개 로컬 경로에 보관하고 시연 DB 경로를 분리한다. |
| `DICS_BACKUP_DIR` | Private backup directory. Use a separate protected disk for recovery after a disk failure. Defaults to `backups` beside the database. / 백업 전용 디렉터리를 지정한다. 디스크 고장에도 복구하려면 별도 보호 저장장치를 연결한다. 기본값은 DB 디렉터리 아래의 `backups`다. |
| `CORE_SUPABASE_URL`, `CORE_PUBLISHABLE_KEY`, `CORE_LOOKUP_KEY` | Students sign in through CORE. The server-only lookup key verifies the active student's identity and current-term class during form issue and intake. The school must provision the [single-student lookup · 학생 단건 조회](core-lookup.sql) on the corresponding CORE schema. / 학생 인증은 CORE에서 처리한다. 운영 학교의 CORE 스키마에서 단건 조회 함수를 준비하고 서버 전용 키로 양식 출력·접수 시 재학 정보와 현 학기 학급을 확인한다. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth web client. Authorized staff and administrators sign in with their preregistered, verified personal Gmail accounts. / Google 웹 애플리케이션 클라이언트 설정. 교직원·관리자는 미리 등록한 본인의 인증된 Gmail을 사용한다. |
| `DICS_VAPID_PUBLIC_KEY`, `DICS_VAPID_PRIVATE_KEY`, `DICS_VAPID_SUBJECT` | Web Push VAPID key pair and operator contact (e.g. a `mailto:` URI). Keep the private key on the server. Staff must grant notifications on their own device. In-app notices work independently. / 웹 푸시용 VAPID 키 쌍과 운영자 연락처를 설정하고 비밀 키는 서버에만 보관한다. 휴대폰에서 알림 수신을 허용한다. 사이트 알림함은 별도로 이용 가능하다. |
| `DICS_OCR_LANG`, optionally `TESSDATA_PREFIX` | Default `kor+eng`. Keep both trained-data files available to worker processes. / 기본 언어는 한·영이며 변환 프로세스에서도 언어팩을 읽을 수 있어야 한다. |

In school mode leave DICS_DEMO unset. Run `python -m approval admin YOUR_ACCOUNT@gmail.com` with the authorized administrator’s personal Gmail address, then register active staff accounts under 운영 설정. The production flow uses Google for staff, CORE for students, and local roles for authorization. Previous SMTP and delegation settings apply only to older sequential filings. For a staff change on a school form the administrator updates the class/subject assignment. / 운영 모드에서는 DICS_DEMO를 해제한다. 위 명령의 예시 주소를 학교에서 승인한 관리자의 개인 Gmail로 바꾸어 등록한 뒤 운영 설정에서 교직원 계정을 등록한다. 교직원은 Google, 학생은 CORE로 인증하고 앱이 역할별 권한을 확인한다. 이전 SMTP·대리 결재 설정은 종전 순차 결재용이다. 학교 양식 담당자가 바뀌면 관리자가 학급·과목 배정을 변경한다.

### Verify CORE access · CORE 접속 점검

Once the school has provisioned the app's CORE lookup function in its owning repository and configured the three CORE values in the approval server's environment, run the read-only check below. It checks the Auth health endpoint with the publishable key and calls the lookup with a null student number using the server key. It reports each failure without printing keys, student information or PINs. The check does not create a local database. / 학교 CORE 담당자가 관리 저장소를 통해 기안서용 단건 조회 함수를 준비하고 기안서 서버 환경에 CORE 설정 세 개를 지정한 뒤 아래 명령을 실행한다. 공개 키로 인증 서버의 상태를 확인하고 서버 키로 학번을 비워 단건 조회를 확인한다. 키·학생 정보·PIN을 출력하거나 로컬 DB를 만들지 않는다.

```sh
python -m approval check-core
```

After both checks pass, use a school-authorized test account on the approval site to verify student login and the current class shown on the student's form. Configure teacher assignments against that class label before submitting a signed test form. Use a separate approval database for the live connection. / 두 점검을 통과하면 학교가 승인한 테스트 계정으로 기안서 사이트에 로그인해 출력 양식에 표시되는 현 학기 학급을 확인한다. 해당 학급명으로 과목 담당자를 설정한 뒤 서명한 시험 양식을 접수한다. 실제 CORE 연결에는 데모와 별도의 기안서 DB를 사용한다.

Configure class labels matching CORE and the corresponding subject teachers before printing. The example below uses demo logins and student mappings. For school operation replace staff logins with registered Gmail addresses. Production reads each student’s class from CORE. / 양식 출력 전 CORE와 일치하는 학급명과 과목별 교사를 설정한다. 아래는 시연용 교직원 ID와 학생별 학급 예시다. 학교 운영 시에는 등록한 교사의 Gmail 주소를 넣고 학생의 현 학기 학급은 CORE에서 확인한다.

```json
{
  "manager": "daehwan",
  "principal": "principal",
  "students": {"2601": "2-1", "2602": "2-1"},
  "classes": {"2-1": {"수학": "subject", "과학": "science"}}
}
```

```sh
python -m approval configure-school /private/path/school.json
```

Use `python -m approval serve --host 127.0.0.1 --port 8080` behind the proxy. Keep credentials and scans in the school's private environment. Agree the retention period for scans and backups with the school. Check the actual CORE lookup, Google sign-in, the printed paper and notification receipt on staff phones during rollout. / 프록시 뒤에서 위 명령으로 가동하고 자격 증명과 스캔은 학교 비공개 환경에 둔다. 스캔·백업의 보관 기간을 정하고 운영 전 실제 CORE 조회·Google 로그인·인쇄 양식 판독·교직원 휴대폰 수신을 확인한다.

## Database and recovery · DB 관리와 복구

| Records · 레코드 | Contents · 보존 내용 |
|---|---|
| users / sessions | Staff roles, Google bindings, student UUIDs and hashed session tokens. / 교직원 역할·Google 계정 연결·학생 영구 UUID·해시 세션. |
| docs / versions / scan_originals / school_scan_queue | Current reviewable PDF, revision hashes, original upload for new school forms, and unverified scans awaiting CORE or an administrator. / 현재 결재 PDF, 개정별 해시, 신규 학교 양식의 업로드 원본, CORE·관리자 확인 대기 중인 스캔. |
| approval_tasks / approval_lines / school_status | Decisions, marks, class at filing, withdrawal and principal approval time. / 과목·단계별 결재와 활동 줄, 제출 당시 학급, 회수 여부와 교장 승인 시각. |
| events / admin_log / decision_archive / administrative_marks | Decision and operator histories, earlier rounds and forced-rejection marks. / 결재·관리자 이력, 재결재 전 결정, 강제 거절 취소선. |
| notices / notice_tasks / push_subscriptions / push_delivery / outbox | Inbox, notification assignments, browser subscribers and pending deliveries. / 시스템 알림함, 배정 연결, 브라우저 구독과 발송 대기열. |

While the application runs, its worker takes one SQLite online backup per Korean calendar day on the first successful check. It includes committed changes in the WAL and checks both database integrity and foreign keys before publishing the file. A failed copy can be retried on the next worker cycle. The filename uses the database stem and date, for example `school-2026-12-02.sqlite3`. To take an extra snapshot, run `python -m approval backup /private/backup/extra.sqlite3` with an existing parent directory and a new filename. / 서비스 가동 중 한국 날짜 기준으로 그날 처음 성공한 점검에서 자동 백업을 한 번 생성한다. WAL에 커밋된 변경도 포함하며 무결성과 외래 키 검사 후 완성본을 공개한다. 실패하면 다음 주기에 다시 시도한다. 파일명은 DB 이름과 날짜로 구성된다. 추가 백업은 기존 비공개 폴더에서 새 파일명을 지정해 실행한다.

To restore, stop the service, preserve the live database directory including its WAL, and copy the verified snapshot into a new private directory. Set `DICS_DB` to this restored copy. In isolated recovery rehearsals disable external network delivery to prevent real notifications. Start the app and check a receipt, its scan and decision history before routing school traffic back. / 복원할 때는 서비스를 중지하고 WAL을 포함한 기존 DB 디렉터리를 보존한다. 검증된 백업을 새 비공개 디렉터리에 복사하고 그 파일을 `DICS_DB`로 지정한다. 복구 시연 환경에서는 실제 알림 전송을 차단한다. 앱을 가동해 접수번호·원본·결재 이력을 확인한 뒤 학교 트래픽을 연결한다.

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

## Lobby scanner · 로비 스캐너

On the lobby Windows PC, install the manufacturer's WIA driver and connect one scanner. With Python 3 installed, run the following from the project directory while the student station is in service. Replace the example with the exact school site origin. / Windows 로비 PC에 제조사 WIA 드라이버를 설치하고 스캐너 한 대를 연결한다. Python 3을 설치한 뒤 운영 중에는 프로젝트 폴더에서 아래 명령을 실행한다. 예시 주소를 실제 학교 사이트 주소로 바꾼다.

```powershell
py -3 scripts/lobby_scanner.py --origin https://approval.school.example
```

Open the school site in the lobby's persistent browser profile. In administrator settings register that browser as a lobby scanner and sign out. A student can submit a scan on the paired device without using the administrator account. Permit local-network access when prompted, select **스캔 시작**, inspect the preview and submit. For a personal filing or private history the student can use their own sign-in. / 로비의 고정 브라우저 프로필에서 학교 사이트를 연다. 관리자가 해당 브라우저를 로비 스캐너로 등록한 뒤 로그아웃한다. 학생은 이 기기에서 관리자 계정 입력 없이 종이를 접수한다. 필요하면 로컬 네트워크 접근을 허용하고 **스캔 시작** 후 미리보기를 확인해 제출한다. 본인 계정으로도 접수할 수 있고 개인 이력은 학생이 직접 로그인해 확인한다.

The adapter listens on 127.0.0.1:17653 and returns the scanned page to the browser in memory. After setup, verify preview orientation, legibility and successful submission using a fictional form on the actual device. / 연결 프로그램은 로비 PC 내부 주소에서만 수신하며, 스캔 이미지를 메모리에서 브라우저로 전달한다. 설치 후 실제 기기에서 가상 기안서로 미리보기 방향·판독성·접수를 확인한다.
