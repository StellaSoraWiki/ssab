// SPDX-License-Identifier: CC0-1.0

package main

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"net/url"
	"path/filepath"
	"strings"
)

func openRecords(mode string) (*sql.DB, error) {
	path, err := filepath.Abs(dataPath(commonConfig.DatabaseName))
	if err != nil {
		return nil, err
	}
	dsn := url.URL{Scheme: "file", Path: path}
	query := dsn.Query()
	query.Set("mode", mode)
	query.Set("_busy_timeout", fmt.Sprint(matcherConfig.BusyTimeoutMS))
	query.Set("_foreign_keys", "on")
	if mode == "rw" {
		query.Set("_txlock", "immediate")
	}
	dsn.RawQuery = query.Encode()
	return sql.Open("sqlite3", dsn.String())
}

func readRecord(name string) ([]byte, error) {
	if strings.HasSuffix(name, "_match.json") || strings.HasPrefix(name, "baseline/") && strings.HasSuffix(name, "_match.json") {
		corpus := strings.TrimSuffix(strings.TrimPrefix(name, "baseline/"), "_match.json")
		if strings.HasPrefix(name, "baseline/") {
			corpus = "baseline/" + corpus
		}
		corpus = strings.ToLower(corpus)
		if payload, err := readMatchRecord(corpus); err == nil {
			return payload, nil
		}
	}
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

func readMatchRecord(corpus string) ([]byte, error) {
	db, err := openRecords("ro")
	if err != nil {
		return nil, err
	}
	defer db.Close()
	tx, err := db.Begin()
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	var exists int
	if err := tx.QueryRow(`SELECT 1 FROM match_metadata WHERE corpus=? UNION ALL SELECT 1 FROM match_rows WHERE corpus=? LIMIT 1`, corpus, corpus).Scan(&exists); err != nil {
		return nil, fmt.Errorf("match corpus %s not found", corpus)
	}
	payload, err := matchDocumentTx(tx, corpus)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(); err != nil {
		return nil, err
	}
	return payload, nil
}

func boolInt(v bool) int {
	if v {
		return 1
	}
	return 0
}

func topHasExceptions(payload []byte) bool {
	var top map[string]json.RawMessage
	if json.Unmarshal(payload, &top) != nil {
		return false
	}
	_, ok := top["exceptions"]
	return ok
}

func matchDocumentTx(tx *sql.Tx, corpus string) ([]byte, error) {
	rows, err := tx.Query(`SELECT row_id,payload FROM match_rows WHERE corpus=? ORDER BY ordinal`, corpus)
	if err != nil {
		return nil, err
	}
	var out []map[string]json.RawMessage
	for rows.Next() {
		var id, payload string
		if err := rows.Scan(&id, &payload); err != nil {
			rows.Close()
			return nil, err
		}
		var row map[string]json.RawMessage
		if err := json.Unmarshal([]byte(payload), &row); err != nil {
			rows.Close()
			return nil, err
		}
		vs, e := tx.Query(`SELECT language,verdict FROM match_verdicts WHERE corpus=? AND row_id=?`, corpus, id)
		if e != nil {
			rows.Close()
			return nil, e
		}
		for vs.Next() {
			var l, v string
			if e := vs.Scan(&l, &v); e != nil {
				vs.Close()
				rows.Close()
				return nil, e
			}
			row[l] = json.RawMessage(v)
		}
		vs.Close()
		out = append(out, row)
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	result := map[string]any{"rows": out}
	var meta string
	var has int
	_ = tx.QueryRow(`SELECT payload,has_exceptions FROM match_metadata WHERE corpus=?`, corpus).Scan(&meta, &has)
	if meta != "" {
		_ = json.Unmarshal([]byte(meta), &result)
	}
	var exceptions []json.RawMessage
	es, err := tx.Query(`SELECT payload FROM match_exceptions WHERE corpus=? ORDER BY ordinal`, corpus)
	if err != nil {
		return nil, err
	}
	for es.Next() {
		var p string
		if err := es.Scan(&p); err != nil {
			es.Close()
			return nil, err
		}
		exceptions = append(exceptions, json.RawMessage(p))
	}
	es.Close()
	if has != 0 {
		result["exceptions"] = exceptions
	}
	return json.Marshal(result)
}

func loadRecord(name string, dst any) error {
	payload, err := readRecord(name)
	if err != nil {
		return err
	}
	return json.Unmarshal(payload, dst)
}

// loadPostPool reads one pool from its ordered relational memberships. A
// membership, rather than a post identity, is the result row so repeated
// appearances and search provenance survive the read
func loadPostPool(name string) ([]post, error) {
	db, err := openRecords("ro")
	if err != nil {
		return nil, err
	}
	defer db.Close()
	tx, err := db.Begin()
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	rows, err := tx.Query(`SELECT m.group_key, p.post_pk, p.payload
		FROM pool_memberships m JOIN pool_posts p USING(post_pk)
		WHERE m.pool_name=? ORDER BY m.group_key, m.ordinal`, name)
	if err != nil {
		return nil, err
	}
	type membership struct {
		group, payload string
		pk             int64
	}
	var memberships []membership
	for rows.Next() {
		var item membership
		if err := rows.Scan(&item.group, &item.pk, &item.payload); err != nil {
			rows.Close()
			return nil, err
		}
		memberships = append(memberships, item)
	}
	if err := rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	var out []post
	for _, item := range memberships {
		var p post
		if err := json.Unmarshal([]byte(item.payload), &p); err != nil {
			return nil, err
		}
		mediaRows, err := tx.Query(`SELECT media_type, url FROM post_media
			WHERE post_pk=? ORDER BY media_type, ordinal`, item.pk)
		if err != nil {
			return nil, err
		}
		p.Images, p.Videos = nil, nil
		for mediaRows.Next() {
			var kind, url string
			if err := mediaRows.Scan(&kind, &url); err != nil {
				mediaRows.Close()
				return nil, err
			}
			if kind == "images" {
				p.Images = append(p.Images, url)
			}
			if kind == "videos" {
				p.Videos = append(p.Videos, url)
			}
		}
		if err := mediaRows.Err(); err != nil {
			mediaRows.Close()
			return nil, err
		}
		mediaRows.Close()
		if name == "smp_posts_search.json" {
			var provenance []string
			if json.Unmarshal([]byte(item.group), &provenance) == nil && len(provenance) == 2 {
				p.corpus = "X-" + provenance[1]
			} else if i := strings.LastIndex(item.group, ":"); i >= 0 {
				p.corpus = "X-" + item.group[i+1:]
			}
		} else if name == "odyssey_posts.json" {
			p.corpus = "ODY-" + item.group
		}
		out = append(out, p)
	}
	if err := tx.Commit(); err != nil {
		return nil, err
	}
	return out, nil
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
	if _, err := tx.Exec(`CREATE TABLE IF NOT EXISTS match_rows(corpus TEXT NOT NULL,row_id TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL CHECK(json_valid(payload)),PRIMARY KEY(corpus,row_id)) WITHOUT ROWID; CREATE TABLE IF NOT EXISTS match_verdicts(corpus TEXT NOT NULL,row_id TEXT NOT NULL,language TEXT NOT NULL,verdict TEXT CHECK(verdict IS NULL OR json_valid(verdict)),PRIMARY KEY(corpus,row_id,language),FOREIGN KEY(corpus,row_id) REFERENCES match_rows(corpus,row_id) ON DELETE CASCADE) WITHOUT ROWID; CREATE TABLE IF NOT EXISTS match_exceptions(corpus TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(corpus,ordinal)) WITHOUT ROWID; CREATE TABLE IF NOT EXISTS match_metadata(corpus TEXT PRIMARY KEY NOT NULL,payload TEXT NOT NULL,has_exceptions INTEGER NOT NULL) WITHOUT ROWID`); err != nil {
		return err
	}
	// Keep the operator's prior CN document as the partial backup atomically
	if old, e := matchDocumentTx(tx, "cn"); e == nil {
		if string(old) != string(payload) {
			if _, err := tx.Exec(`INSERT INTO records(name,payload) VALUES('cn_match_prep_partial.json',?) ON CONFLICT(name) DO UPDATE SET payload=excluded.payload`, string(old)); err != nil {
				return err
			}
		}
	}
	if _, err := tx.Exec(`INSERT INTO records(name,payload) SELECT 'cn_match_prep_partial.json',payload FROM records WHERE name='cn_match.json' AND json(payload)<>? ON CONFLICT(name) DO UPDATE SET payload=excluded.payload`, string(payload)); err != nil {
		return err
	}
	var document struct {
		Rows       []map[string]json.RawMessage `json:"rows"`
		Exceptions []json.RawMessage            `json:"exceptions"`
	}
	if err := json.Unmarshal(payload, &document); err != nil {
		return err
	}
	var top map[string]json.RawMessage
	if err := json.Unmarshal(payload, &top); err != nil {
		return err
	}
	delete(top, "rows")
	delete(top, "exceptions")
	meta, _ := json.Marshal(top)
	if _, err := tx.Exec(`INSERT INTO match_metadata VALUES('cn',?,?) ON CONFLICT(corpus) DO UPDATE SET payload=excluded.payload,has_exceptions=excluded.has_exceptions WHERE payload<>excluded.payload OR has_exceptions<>excluded.has_exceptions`, string(meta), boolInt(topHasExceptions(payload))); err != nil {
		return err
	}
	if _, err := tx.Exec(`CREATE INDEX IF NOT EXISTS match_rows_order ON match_rows(corpus,ordinal)`); err != nil {
		return err
	}
	ids := map[string]bool{}
	for i, row := range document.Rows {
		id := fmt.Sprint(i)
		if raw, ok := row["row_id"]; ok {
			_ = json.Unmarshal(raw, &id)
		} else if raw, ok := row["episode"]; ok {
			_ = json.Unmarshal(raw, &id)
		}
		ids[id] = true
		body := map[string]json.RawMessage{}
		for k, v := range row {
			if k != "en" && k != "jp" && k != "kr" && k != "cn" {
				body[k] = v
			}
		}
		encoded, _ := json.Marshal(body)
		if _, err := tx.Exec(`INSERT INTO match_rows VALUES('cn',?,?,?) ON CONFLICT(corpus,row_id) DO UPDATE SET ordinal=excluded.ordinal,payload=excluded.payload WHERE ordinal<>excluded.ordinal OR payload<>excluded.payload`, id, i, string(encoded)); err != nil {
			return err
		}
		for _, lang := range []string{"en", "jp", "kr", "cn"} {
			if raw, ok := row[lang]; ok {
				if _, err := tx.Exec(`INSERT INTO match_verdicts VALUES('cn',?,?,?) ON CONFLICT(corpus,row_id,language) DO UPDATE SET verdict=excluded.verdict WHERE verdict<>excluded.verdict`, id, lang, string(raw)); err != nil {
					return err
				}
			} else {
				_, _ = tx.Exec(`DELETE FROM match_verdicts WHERE corpus='cn' AND row_id=? AND language=?`, id, lang)
			}
		}
	}
	old, err := tx.Query(`SELECT row_id FROM match_rows WHERE corpus='cn'`)
	if err != nil {
		return err
	}
	var stale []string
	for old.Next() {
		var id string
		if err := old.Scan(&id); err != nil {
			old.Close()
			return err
		}
		if !ids[id] {
			stale = append(stale, id)
		}
	}
	old.Close()
	for _, id := range stale {
		if _, err := tx.Exec(`DELETE FROM match_rows WHERE corpus='cn' AND row_id=?`, id); err != nil {
			return err
		}
	}
	var oldExceptions string
	_ = tx.QueryRow(`SELECT group_concat(payload,char(10)) FROM (SELECT payload FROM match_exceptions WHERE corpus='cn' ORDER BY ordinal)`).Scan(&oldExceptions)
	newExceptions := make([]string, len(document.Exceptions))
	for i, v := range document.Exceptions {
		newExceptions[i] = string(v)
	}
	if oldExceptions != strings.Join(newExceptions, "\n") {
		if _, err := tx.Exec(`DELETE FROM match_exceptions WHERE corpus='cn'`); err != nil {
			return err
		}
		for i, v := range document.Exceptions {
			if _, err := tx.Exec(`INSERT INTO match_exceptions VALUES('cn',?,?)`, i, string(v)); err != nil {
				return err
			}
		}
	}
	if _, err := tx.Exec(`DELETE FROM records WHERE name='cn_match.json'`); err != nil {
		return err
	}
	return tx.Commit()
}
