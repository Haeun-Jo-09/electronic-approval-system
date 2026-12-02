ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1;
ALTER TABLE approval_tasks ADD COLUMN notified INTEGER;
CREATE TABLE school_status (
 doc INTEGER PRIMARY KEY REFERENCES docs,
 approved_at INTEGER, withdrawn_at INTEGER, classroom TEXT, grade INTEGER, section TEXT,
 forced INTEGER NOT NULL DEFAULT 0, reapproval INTEGER NOT NULL DEFAULT 0
);
INSERT INTO school_status(doc,approved_at)
 SELECT t.doc,t.finished FROM approval_tasks t JOIN docs d ON d.id=t.doc
 WHERE t.kind='principal' AND t.state='approved' AND d.status='approved';
CREATE TABLE decision_archive (
 event_id INTEGER PRIMARY KEY REFERENCES events, task INTEGER NOT NULL REFERENCES approval_tasks,
 marks TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL, started INTEGER
);
CREATE TABLE administrative_marks (
 event_id INTEGER PRIMARY KEY REFERENCES events, doc INTEGER NOT NULL REFERENCES docs, marks TEXT NOT NULL
);
CREATE TABLE school_scan_queue (
 id INTEGER PRIMARY KEY, submitter INTEGER NOT NULL REFERENCES users, nonce TEXT NOT NULL,
 title TEXT NOT NULL, digest TEXT NOT NULL, raw BLOB NOT NULL, reason TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'waiting', manual_review INTEGER NOT NULL DEFAULT 0, doc INTEGER REFERENCES docs,
 created INTEGER NOT NULL, next_attempt INTEGER NOT NULL, UNIQUE(submitter,nonce)
);
CREATE TABLE scan_originals (doc INTEGER PRIMARY KEY REFERENCES docs, body BLOB NOT NULL);
CREATE TABLE notices (
 id INTEGER PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users, doc INTEGER REFERENCES docs,
 title TEXT NOT NULL, body TEXT NOT NULL, kind TEXT NOT NULL, created INTEGER NOT NULL,
 push INTEGER NOT NULL DEFAULT 1, read_at INTEGER
);
CREATE INDEX notices_inbox ON notices(uid,id DESC);
CREATE TABLE push_subscriptions (
 id INTEGER PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users, endpoint TEXT UNIQUE NOT NULL,
 p256dh TEXT NOT NULL, auth TEXT NOT NULL
);
CREATE TABLE push_delivery (
 notice INTEGER NOT NULL REFERENCES notices, subscription INTEGER NOT NULL REFERENCES push_subscriptions ON DELETE CASCADE,
 due INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'queued',
 PRIMARY KEY(notice,subscription)
);
CREATE TABLE oauth_states (nonce TEXT PRIMARY KEY, verifier TEXT NOT NULL, role TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX school_scan_wait ON school_scan_queue(status,next_attempt);
ALTER TABLE notices ADD COLUMN visible INTEGER NOT NULL DEFAULT 1;
ALTER TABLE notices ADD COLUMN quiet_override INTEGER NOT NULL DEFAULT 0;
CREATE TABLE notice_tasks (
 notice INTEGER NOT NULL REFERENCES notices, task INTEGER NOT NULL REFERENCES approval_tasks,
 assignment INTEGER NOT NULL REFERENCES outbox, PRIMARY KEY(notice,task)
);
CREATE INDEX push_due ON push_delivery(state,due);
CREATE TABLE lobby_devices (token TEXT PRIMARY KEY, creator INTEGER NOT NULL REFERENCES users, created INTEGER NOT NULL);
