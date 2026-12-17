// SPDX-License-Identifier: CC0-1.0

package main

import (
	"database/sql"
	"encoding/json"
	"net/url"
	"os"
	"testing"
)

func TestPipelineRecords(t *testing.T) {
	commonConfig.DataEnv = "SSAB_DATA"
	commonConfig.DatabaseName = "ssab.db"
	t.Setenv("SSAB_DATA", t.TempDir()+"/data ?#")
	dir := dataPath("")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	uri := url.URL{Scheme: "file", Path: dataPath("ssab.db"), RawQuery: "mode=rwc"}
	db, err := sql.Open("sqlite3", uri.String())
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()

	_, err = db.Exec(`
		CREATE TABLE records (
			name TEXT PRIMARY KEY NOT NULL,
			payload TEXT NOT NULL CHECK (json_valid(payload))
		) WITHOUT ROWID;
		CREATE TABLE pool_posts (post_pk INTEGER PRIMARY KEY, source TEXT, account TEXT, post_id TEXT, timestamp_ms INTEGER, payload TEXT);
		CREATE TABLE pool_memberships (source TEXT, pool_name TEXT, ordinal INTEGER, post_pk INTEGER, group_key TEXT, PRIMARY KEY(pool_name, group_key, ordinal));
		CREATE TABLE post_media (post_pk INTEGER, media_type TEXT, ordinal INTEGER, url TEXT, PRIMARY KEY(post_pk, media_type, ordinal));
		INSERT INTO pool_posts VALUES (1,'cn_posts_bilibili.json','a','1',1000,'{"id":"1","account":"a","timestamp_ms":1000,"images":[],"videos":[]}');
		INSERT INTO pool_memberships VALUES ('cn_posts_bilibili.json','cn_posts_bilibili.json',0,1,'CN');
		INSERT INTO post_media VALUES (1,'images',0,'https://example.invalid/a.gif?q=1');
		INSERT INTO records VALUES
			('cn_match.json', '{"rows":[{"status":"old"}]}'),
			('cn_match_prep_partial.json', '{"rows":[]}');
		CREATE TABLE match_rows(corpus TEXT NOT NULL,row_id TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(corpus,row_id)) WITHOUT ROWID;
		CREATE TABLE match_verdicts(corpus TEXT NOT NULL,row_id TEXT NOT NULL,language TEXT NOT NULL,verdict TEXT,PRIMARY KEY(corpus,row_id,language),FOREIGN KEY(corpus,row_id) REFERENCES match_rows(corpus,row_id) ON DELETE CASCADE) WITHOUT ROWID;
		CREATE TABLE match_exceptions(corpus TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(corpus,ordinal)) WITHOUT ROWID;
		CREATE TABLE match_metadata(corpus TEXT PRIMARY KEY NOT NULL,payload TEXT NOT NULL,has_exceptions INTEGER NOT NULL) WITHOUT ROWID;
		INSERT INTO match_rows VALUES('baseline/cn','seed',0,'{"status":"frozen"}');
		CREATE TRIGGER reject_match BEFORE INSERT ON match_rows
		WHEN NEW.corpus = 'cn'
		BEGIN SELECT raise(ABORT, 'match write rejected'); END;
	`)
	if err != nil {
		t.Fatal(err)
	}
	conn, err := openRecords("rw")
	if err != nil {
		t.Fatal(err)
	}
	var foreignKeys int
	if err := conn.QueryRow("PRAGMA foreign_keys").Scan(&foreignKeys); err != nil || foreignKeys != 1 {
		t.Fatalf("foreign key enforcement = %d, err %v", foreignKeys, err)
	}
	if _, err := conn.Exec(`INSERT INTO match_verdicts VALUES('cn','orphan','en','null')`); err == nil {
		t.Fatal("orphan verdict write unexpectedly succeeded")
	}
	conn.Close()
	posts, err := loadPostPool("cn_posts_bilibili.json")
	if err != nil || len(posts) != 1 || len(posts[0].Images) != 1 ||
		posts[0].Images[0] != "https://example.invalid/a.gif?q=1" {
		t.Fatalf("unexpected pool %+v, error %v", posts, err)
	}

	assertRecord := func(name, want string) {
		t.Helper()
		got, err := readRecord(name)
		if err != nil || string(got) != want {
			t.Fatalf("%s = %q, error %v, want %q", name, got, err, want)
		}
	}
	newMatch := `{"rows":[{"row_id":"new","status":"new"}]}`
	if err := saveCNMatch(json.RawMessage(newMatch)); err == nil {
		t.Fatal("expected match update to fail")
	}
	assertRecord("cn_match.json", `{"rows":[{"status":"old"}]}`)
	assertRecord("cn_match_prep_partial.json", `{"rows":[]}`)
	if _, err := db.Exec("DROP TRIGGER reject_match"); err != nil {
		t.Fatal(err)
	}
	for range 2 {
		if err := saveCNMatch(json.RawMessage(newMatch)); err != nil {
			t.Fatal(err)
		}
		got, err := readRecord("cn_match.json")
		if err != nil || string(got) != `{"rows":[{"row_id":"new","status":"new"}]}` {
			t.Fatalf("match read = %s, err %v", got, err)
		}
		assertRecord("cn_match_prep_partial.json", `{"rows":[{"status":"old"}]}`)
	}
	var frozen string
	if err := db.QueryRow(`SELECT payload FROM match_rows WHERE corpus='baseline/cn' AND row_id='seed'`).Scan(&frozen); err != nil || frozen != `{"status":"frozen"}` {
		t.Fatalf("baseline changed: %q, %v", frozen, err)
	}
}
