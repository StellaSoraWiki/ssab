package main

import (
	"database/sql"
	"encoding/json"
	"net/url"
	"os"
	"testing"
)

func TestPipelineRecords(t *testing.T) {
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
		INSERT INTO records VALUES
			('cn_posts_bilibili.json', '{"CN":[{"id":"1","images":["https://example.invalid/a.gif?q=1"]}]}'),
			('cn_match.json', '{"rows":[{"status":"old"}]}'),
			('cn_match_prep_partial.json', '{"rows":[]}');
		CREATE TRIGGER reject_match BEFORE UPDATE ON records
		WHEN NEW.name = 'cn_match.json'
		BEGIN SELECT raise(ABORT, 'match write rejected'); END;
	`)
	if err != nil {
		t.Fatal(err)
	}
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
	old := `{"rows":[{"status":"old"}]}`
	newMatch := `{"rows":[{"status":"new"}]}`
	if err := saveCNMatch(json.RawMessage(newMatch)); err == nil {
		t.Fatal("expected match update to fail")
	}
	assertRecord("cn_match.json", old)
	assertRecord("cn_match_prep_partial.json", `{"rows":[]}`)
	if _, err := db.Exec("DROP TRIGGER reject_match"); err != nil {
		t.Fatal(err)
	}
	for range 2 {
		if err := saveCNMatch(json.RawMessage(newMatch)); err != nil {
			t.Fatal(err)
		}
		assertRecord("cn_match.json", newMatch)
		assertRecord("cn_match_prep_partial.json", old)
	}
}
