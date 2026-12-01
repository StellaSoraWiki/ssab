package main

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"net/url"
	"path/filepath"
)

func openRecords(mode string) (*sql.DB, error) {
	path, err := filepath.Abs(dataPath("ssab.db"))
	if err != nil {
		return nil, err
	}
	dsn := url.URL{Scheme: "file", Path: path}
	query := dsn.Query()
	query.Set("mode", mode)
	query.Set("_busy_timeout", fmt.Sprint(matcherConfig.BusyTimeoutMS))
	if mode == "rw" {
		query.Set("_txlock", "immediate")
	}
	dsn.RawQuery = query.Encode()
	return sql.Open("sqlite3", dsn.String())
}

func readRecord(name string) ([]byte, error) {
	db, err := openRecords("ro")
	if err != nil {
		return nil, err
	}
	defer db.Close()
	var payload string
	if err := db.QueryRow("SELECT payload FROM records WHERE name = ?", name).Scan(&payload); err != nil {
		return nil, fmt.Errorf("ssab.db record %s: %w", name, err)
	}
	return []byte(payload), nil
}

func loadRecord(name string, dst any) error {
	payload, err := readRecord(name)
	if err != nil {
		return err
	}
	return json.Unmarshal(payload, dst)
}

func saveCNMatch(value any) error {
	payload, err := json.Marshal(value)
	if err != nil {
		return err
	}
	db, err := openRecords("rw")
	if err != nil {
		return err
	}
	defer db.Close()
	tx, err := db.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	// Save the previous match in the same transaction as its replacement.
	if _, err := tx.Exec(`
		INSERT INTO records (name, payload)
		SELECT 'cn_match_prep_partial.json', payload FROM records
		WHERE name = 'cn_match.json' AND json(payload) <> ?
		ON CONFLICT(name) DO UPDATE SET payload = excluded.payload
	`, string(payload)); err != nil {
		return err
	}
	if _, err := tx.Exec(`
		INSERT INTO records (name, payload) VALUES ('cn_match.json', ?)
		ON CONFLICT(name) DO UPDATE SET payload = excluded.payload
	`, string(payload)); err != nil {
		return err
	}
	return tx.Commit()
}
