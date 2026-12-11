// SPDX-License-Identifier: CC0-1.0

package main

import (
	"database/sql"
	"path/filepath"
	"strings"
	"testing"
)

func TestWhashStoreTemporaryDatabase(t *testing.T) {
	path := filepath.Join(t.TempDir(), "signatures.db")
	db, err := openDB(path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	row := &imageRow{Corpus: "test", PostID: "one", Kind: "image", Width: 10, Height: 8, HashSize: 8, Hash: make(Whash, 8)}
	added, err := insertImage(db, row)
	if err != nil || !added {
		t.Fatalf("insertImage() = %v, %v", added, err)
	}
	stored := byPostImage(db, "test", "one", 0, "image")
	if stored == nil || stored.HashSize != 8 || len(stored.Hash) != 8 {
		t.Fatalf("stored row = %#v", stored)
	}
	counts, err := corpusCounts(db)
	if err != nil || counts["test"] != 1 {
		t.Fatalf("corpusCounts() = %v, %v", counts, err)
	}
	db.Close()
	db, err = openDB(path)
	if err != nil {
		t.Fatalf("reopen store: %v", err)
	}
	defer db.Close()
	var deviations int
	if err := db.QueryRow(`SELECT COUNT(*) FROM store_metadata WHERE key IN ('small_image_deviation','coefficient_deviation')`).Scan(&deviations); err != nil || deviations != 2 {
		t.Fatalf("deviation metadata count = %d, %v", deviations, err)
	}
}

func TestOpenDBRejectsLegacyStoreWithoutChangingIt(t *testing.T) {
	path := filepath.Join(t.TempDir(), "legacy.db")
	db, err := sql.Open("sqlite3", path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = db.Exec(`CREATE TABLE images (id INTEGER PRIMARY KEY); INSERT INTO images DEFAULT VALUES`); err != nil {
		t.Fatal(err)
	}
	db.Close()
	if _, err := openDB(path); err == nil || !strings.Contains(err.Error(), "SSAB_SIGNATURE_DB") {
		t.Fatalf("openDB() error = %v", err)
	}
	db, err = sql.Open("sqlite3", path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	var count int
	if err := db.QueryRow(`SELECT COUNT(*) FROM images`).Scan(&count); err != nil || count != 1 {
		t.Fatalf("legacy row count = %d, %v", count, err)
	}
}
