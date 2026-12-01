package main

import (
	"database/sql"
	"fmt"

	_ "github.com/mattn/go-sqlite3"
)

type imageRow struct {
	ID         int64
	Corpus     string
	PostID     string
	ImageIndex int
	Kind       string // image | gif | video
	TSms       *int64
	Source     string
	Width      int
	Height     int
	Lum        int
	Gray8      []byte
	Gray64     []byte
	Sig        []byte
	FrameSig   []byte
}

func openDB(path string) (*sql.DB, error) {
	db, err := sql.Open("sqlite3", fmt.Sprintf("%s?_journal_mode=WAL&_busy_timeout=%d", path, matcherConfig.BusyTimeoutMS))
	if err != nil {
		return nil, err
	}
	_, err = db.Exec(`
CREATE TABLE IF NOT EXISTS images (
  id INTEGER PRIMARY KEY,
  corpus TEXT NOT NULL,
  post_id TEXT NOT NULL,
  image_index INTEGER NOT NULL,
  kind TEXT NOT NULL DEFAULT 'image',
  ts_ms INTEGER,
  source TEXT,
  width INTEGER, height INTEGER,
  lum INTEGER,
  gray8 BLOB, gray64 BLOB, sig BLOB, framesig BLOB,
  UNIQUE(corpus, post_id, image_index, kind)
);
CREATE INDEX IF NOT EXISTS idx_images_corpus_ts ON images(corpus, ts_ms);
CREATE INDEX IF NOT EXISTS idx_images_post ON images(post_id);
CREATE INDEX IF NOT EXISTS idx_images_lum ON images(lum);
`)
	return db, err
}

func lumOf(gray64 []byte) int {
	sum := 0
	for _, v := range gray64 {
		sum += int(v)
	}
	return sum / len(gray64)
}

func insertImage(db *sql.DB, r *imageRow) (bool, error) {
	res, err := db.Exec(`INSERT OR IGNORE INTO images
		(corpus, post_id, image_index, kind, ts_ms, source, width, height, lum, gray8, gray64, sig, framesig)
		VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)`,
		r.Corpus, r.PostID, r.ImageIndex, r.Kind, r.TSms, r.Source,
		r.Width, r.Height, lumOf(r.Gray64), r.Gray8, r.Gray64, r.Sig, r.FrameSig)
	if err != nil {
		return false, err
	}
	n, _ := res.RowsAffected()
	return n > 0, nil
}

func hasImage(db *sql.DB, corpus, postID string, idx int, kind string) bool {
	var n int
	err := db.QueryRow(`SELECT COUNT(*) FROM images WHERE corpus=? AND post_id=? AND image_index=? AND kind=?`,
		corpus, postID, idx, kind).Scan(&n)
	return err == nil && n > 0
}

const rowCols = `id, corpus, post_id, image_index, kind, ts_ms, source, width, height, lum, gray8, gray64, sig, framesig`

func scanRow(rows *sql.Rows) (*imageRow, error) {
	r := &imageRow{}
	err := rows.Scan(&r.ID, &r.Corpus, &r.PostID, &r.ImageIndex, &r.Kind, &r.TSms,
		&r.Source, &r.Width, &r.Height, &r.Lum, &r.Gray8, &r.Gray64, &r.Sig, &r.FrameSig)
	return r, err
}

// byPostImage finds one stored image by post/file id and image index
// (any corpus unless corpus != "").
func byPostImage(db *sql.DB, corpus, postID string, idx int, kind string) *imageRow {
	q := `SELECT ` + rowCols + ` FROM images WHERE post_id=? AND image_index=? AND kind=?`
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
		r, err := scanRow(rows)
		if err == nil {
			return r
		}
	}
	return nil
}

// windowCandidates is the SQL prefilter: corpus + timestamp window
// (indexed), returning survivors for in-Go distance narrowing.
func windowCandidates(db *sql.DB, corpus string, loMs, hiMs int64, kinds []string) ([]*imageRow, error) {
	q := `SELECT ` + rowCols + ` FROM images WHERE ts_ms>=? AND ts_ms<=?`
	args := []any{loMs, hiMs}
	if corpus != "" {
		q += ` AND corpus=?`
		args = append(args, corpus)
	}
	if len(kinds) > 0 {
		q += ` AND kind IN (`
		for i, k := range kinds {
			if i > 0 {
				q += `,`
			}
			q += `?`
			args = append(args, k)
		}
		q += `)`
	}
	rows, err := db.Query(q, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*imageRow
	for rows.Next() {
		r, err := scanRow(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, r)
	}
	return out, nil
}

func corpusCounts(db *sql.DB) (map[string]int, error) {
	rows, err := db.Query(`SELECT corpus, COUNT(*) FROM images GROUP BY corpus ORDER BY corpus`)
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
	return out, nil
}
