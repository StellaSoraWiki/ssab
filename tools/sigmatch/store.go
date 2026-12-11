// SPDX-License-Identifier: CC0-1.0

package main

import (
	"database/sql"
	"errors"
	"fmt"
	"os"

	_ "github.com/mattn/go-sqlite3"
)

const whashSchemaVersion = 2

const whashSchema = `
CREATE TABLE IF NOT EXISTS store_metadata (key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS whash_images (
  id INTEGER PRIMARY KEY,
  corpus TEXT NOT NULL,
  post_id TEXT NOT NULL,
  image_index INTEGER NOT NULL,
  kind TEXT NOT NULL,
  ts_ms INTEGER,
  source TEXT,
  width INTEGER NOT NULL,
  height INTEGER NOT NULL,
  hash_size INTEGER NOT NULL CHECK(hash_size IN (8, 16, 32)),
  hash BLOB NOT NULL,
  frame_hashes BLOB,
  UNIQUE(corpus, post_id, image_index, kind)
);
CREATE INDEX IF NOT EXISTS idx_whash_corpus_ts ON whash_images(corpus, ts_ms);
CREATE INDEX IF NOT EXISTS idx_whash_post ON whash_images(post_id);
INSERT INTO store_metadata(key, value) VALUES('schema_version', '2') ON CONFLICT(key) DO NOTHING;
INSERT INTO store_metadata(key, value) VALUES('hash_algorithm', 'haar-whash') ON CONFLICT(key) DO NOTHING;
INSERT INTO store_metadata(key, value) VALUES('hash_format', 'row-major, most-significant bit first') ON CONFLICT(key) DO NOTHING;
INSERT INTO store_metadata(key, value) VALUES('hash_size', '%d') ON CONFLICT(key) DO NOTHING;
INSERT INTO store_metadata(key, value) VALUES('small_image_deviation', 'upscale images smaller than the hash size') ON CONFLICT(key) DO NOTHING;
INSERT INTO store_metadata(key, value) VALUES('coefficient_deviation', 'snap absolute coefficients below 1e-12 to zero') ON CONFLICT(key) DO NOTHING;
`

type imageRow struct {
	ID             int64
	Corpus, PostID string
	ImageIndex     int
	Kind           string
	TSms           *int64
	Source         string
	Width, Height  int
	HashSize       int
	Hash           Whash
	FrameHashes    []Whash
}

func (r *imageRow) validate() error {
	if r == nil || r.HashSize != 8 && r.HashSize != 16 && r.HashSize != 32 {
		return errors.New("whash: invalid stored image or hash size")
	}
	want := r.HashSize * r.HashSize / 8
	if len(r.Hash) != want {
		return errors.New("whash: invalid stored hash length")
	}
	for _, frame := range r.FrameHashes {
		if len(frame) != want {
			return errors.New("whash: invalid stored frame hash length")
		}
	}
	return nil
}

func openDB(path string) (*sql.DB, error) {
	_, statErr := os.Stat(path)
	existing := statErr == nil
	db, err := sql.Open("sqlite3", fmt.Sprintf("%s?_busy_timeout=%d", path, matcherConfig.BusyTimeoutMS))
	if err != nil {
		return nil, err
	}
	fail := func(err error) (*sql.DB, error) { db.Close(); return nil, err }
	if existing {
		var table string
		err = db.QueryRow(`SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1`).Scan(&table)
		if err == nil {
			var version string
			metaErr := db.QueryRow(`SELECT value FROM store_metadata WHERE key='schema_version'`).Scan(&version)
			if metaErr != nil || version != fmt.Sprint(whashSchemaVersion) {
				return fail(fmt.Errorf("%s contains a legacy or unrecognized signature store; preserve it and set SSAB_SIGNATURE_DB to a new path (for example data/signatures-whash.db), then run sigmatch ingest", path))
			}
			var storedSize string
			metaErr = db.QueryRow(`SELECT value FROM store_metadata WHERE key='hash_size'`).Scan(&storedSize)
			if metaErr == nil && storedSize != fmt.Sprint(matcherConfig.HashSize) {
				return fail(fmt.Errorf("%s uses wHash size %s; preserve it and set SSAB_SIGNATURE_DB to a new path before ingesting with hash_size %d", path, storedSize, matcherConfig.HashSize))
			}
			if errors.Is(metaErr, sql.ErrNoRows) {
				var minSize, maxSize sql.NullInt64
				if err := db.QueryRow(`SELECT MIN(hash_size), MAX(hash_size) FROM whash_images`).Scan(&minSize, &maxSize); err != nil {
					return fail(err)
				}
				if minSize.Valid && (minSize.Int64 != int64(matcherConfig.HashSize) || maxSize.Int64 != int64(matcherConfig.HashSize)) {
					return fail(fmt.Errorf("%s contains hashes at sizes %d through %d; preserve it and set SSAB_SIGNATURE_DB to a new path before ingesting with hash_size %d", path, minSize.Int64, maxSize.Int64, matcherConfig.HashSize))
				}
			} else if metaErr != nil {
				return fail(metaErr)
			}
		} else if !errors.Is(err, sql.ErrNoRows) {
			return fail(err)
		}
	}
	if _, err := db.Exec(`PRAGMA journal_mode=WAL`); err != nil {
		return fail(err)
	}
	if _, err := db.Exec(fmt.Sprintf(whashSchema, matcherConfig.HashSize)); err != nil {
		return fail(err)
	}
	return db, nil
}

func insertImage(db *sql.DB, r *imageRow) (bool, error) {
	if err := r.validate(); err != nil {
		return false, err
	}
	var frames []byte
	for _, frame := range r.FrameHashes {
		frames = append(frames, frame...)
	}
	res, err := db.Exec(`INSERT OR IGNORE INTO whash_images
		(corpus,post_id,image_index,kind,ts_ms,source,width,height,hash_size,hash,frame_hashes)
		VALUES(?,?,?,?,?,?,?,?,?,?,?)`, r.Corpus, r.PostID, r.ImageIndex, r.Kind, r.TSms, r.Source, r.Width, r.Height, r.HashSize, r.Hash, frames)
	if err != nil {
		return false, err
	}
	n, err := res.RowsAffected()
	return n > 0, err
}

func hasImage(db *sql.DB, corpus, postID string, idx int, kind string) bool {
	var n int
	return db.QueryRow(`SELECT COUNT(*) FROM whash_images WHERE corpus=? AND post_id=? AND image_index=? AND kind=?`, corpus, postID, idx, kind).Scan(&n) == nil && n > 0
}

const rowCols = `id,corpus,post_id,image_index,kind,ts_ms,source,width,height,hash_size,hash,frame_hashes`

func scanRow(rows *sql.Rows) (*imageRow, error) {
	r := &imageRow{}
	var hash, frames []byte
	if err := rows.Scan(&r.ID, &r.Corpus, &r.PostID, &r.ImageIndex, &r.Kind, &r.TSms, &r.Source, &r.Width, &r.Height, &r.HashSize, &hash, &frames); err != nil {
		return nil, err
	}
	r.Hash = Whash(hash)
	frameSize := r.HashSize * r.HashSize / 8
	if frameSize == 0 || len(frames)%frameSize != 0 {
		return nil, errors.New("whash: invalid stored frame hash data")
	}
	if len(frames) > 0 {
		for i := 0; i < len(frames); i += frameSize {
			r.FrameHashes = append(r.FrameHashes, Whash(frames[i:i+frameSize]))
		}
	}
	return r, r.validate()
}

func byPostImage(db *sql.DB, corpus, postID string, idx int, kind string) *imageRow {
	q := `SELECT ` + rowCols + ` FROM whash_images WHERE post_id=? AND image_index=? AND kind=?`
	args := []any{postID, idx, kind}
	if corpus != "" {
		q += ` AND corpus=?`
		args = append(args, corpus)
	}
	q += ` LIMIT 1`
	rows, err := db.Query(q, args...)
	if err != nil {
		return nil
	}
	defer rows.Close()
	if rows.Next() {
		r, e := scanRow(rows)
		if e == nil {
			return r
		}
	}
	return nil
}

func corpusCounts(db *sql.DB) (map[string]int, error) {
	rows, err := db.Query(`SELECT corpus,COUNT(*) FROM whash_images GROUP BY corpus ORDER BY corpus`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]int{}
	for rows.Next() {
		var c string
		var n int
		if err := rows.Scan(&c, &n); err != nil {
			return nil, err
		}
		out[c] = n
	}
	return out, rows.Err()
}
