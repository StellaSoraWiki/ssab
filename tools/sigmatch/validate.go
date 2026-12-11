// SPDX-License-Identifier: CC0-1.0

package main

// Compare wHash acceptance with the recorded verdicts in ssab.db

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"math"
	"strings"
)

type mEntry struct {
	PostID     *string  `json:"post_id"`
	ImageIndex *int     `json:"image_index"`
	Distance   *float64 `json:"distance"`
	Shifted    *float64 `json:"shifted_distance"`
	Confidence string   `json:"confidence"`
	How        string   `json:"how"`
	TSms       *int64   `json:"timestamp_ms"`
	Candidates []struct {
		PostID       string  `json:"post_id"`
		Distance     float64 `json:"distance"`
		DeltaSeconds *int64  `json:"delta_seconds"`
	} `json:"candidates"`
}

type mRow struct {
	RowID       string  `json:"row_id"`
	PreviewFile string  `json:"preview_file"`
	IsVideo     bool    `json:"is_video"`
	EN          *mEntry `json:"en"`
	JP          *mEntry `json:"jp"`
	KR          *mEntry `json:"kr"`
	CN          *mEntry `json:"cn"`
}

type disagreement struct {
	File     string   `json:"file"`
	Row      string   `json:"row"`
	Lang     string   `json:"lang"`
	Kind     string   `json:"kind"`
	Recorded string   `json:"recorded"`
	Go       string   `json:"go"`
	RecDist  *float64 `json:"recorded_distance,omitempty"`
	GoDist   *float64 `json:"go_distance,omitempty"`
}

type valReport struct {
	PairsChecked  int            `json:"pairs_checked"`
	Agreements    int            `json:"agreements"`
	Skipped       int            `json:"skipped"`
	Disagreements []disagreement `json:"disagreements"`
}

func wikiRow(db *sql.DB, fname string, isVideo bool) *imageRow {
	kinds := []string{"image", "gif", "video"}
	if isVideo {
		kinds = []string{"video"}
	}
	for _, k := range kinds {
		if r := byPostImage(db, "wiki", fname, 0, k); r != nil {
			return r
		}
	}
	return nil
}

func postRow(db *sql.DB, postID string, idx int) *imageRow {
	for _, k := range []string{"image", "gif"} {
		if r := byPostImage(db, "", postID, idx, k); r != nil {
			return r
		}
	}
	return nil
}

func runValidate(db *sql.DB) (*valReport, error) {
	rep := &valReport{}
	check := func(file string, row mRow, lang string, e *mEntry, wiki *imageRow, enTS *int64) {
		if e == nil {
			return
		}
		// accepted pair with a recorded distance
		if e.PostID != nil && e.Distance != nil {
			idx := 0
			if e.ImageIndex != nil {
				idx = *e.ImageIndex
			}
			pr := postRow(db, *e.PostID, idx)
			if wiki == nil || pr == nil {
				rep.Skipped++
				return
			}
			rep.PairsChecked++
			d := frameDistance(wiki, pr)
			thresholds := candidateThresholds(wiki.Kind)
			accept := false
			how := e.How
			if strings.Contains(how, "rescue") {
				accept = d <= thresholds.Rescue
			} else if lang == "en" {
				accept = d <= thresholds.High
			} else {
				accept = d <= thresholds.Medium
			}
			if !accept {
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "accept-flip",
					Recorded: fmt.Sprintf("accepted (%s) distance %.3f", how, *e.Distance),
					Go:       fmt.Sprintf("distance %.3f", d),
					RecDist:  e.Distance, GoDist: &d})
				return
			}
			rep.Agreements++
			return
		}
		// rejected: best recorded candidate must stay rejected
		if e.PostID == nil && e.Confidence == "rejected" && len(e.Candidates) > 0 {
			c0 := e.Candidates[0]
			pr := postRow(db, c0.PostID, 0)
			if wiki == nil || pr == nil {
				rep.Skipped++
				return
			}
			rep.PairsChecked++
			cands, err := rankCandidates(db, wiki, pr.Corpus, enTS, postsConfig.Match.WindowHours, []string{"image", "gif"})
			if err != nil {
				rep.Skipped++
				return
			}
			v := judge(wiki, cands)
			if v.Confidence != "rejected" {
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "reject-flip",
					Recorded: fmt.Sprintf("rejected, best %s", c0.PostID),
					Go:       v.Confidence, GoDist: &v.Best})
				return
			}
			rep.Agreements++
			return
		}
		// missing: no stored candidate in the +/-72h window may pass
		if e.PostID == nil && e.Confidence == "missing" && enTS != nil {
			corpus := map[string]string{"jp": "X-JP", "kr": "X-KR", "cn": "CN"}[lang]
			if corpus == "" || wiki == nil {
				rep.Skipped++
				return
			}
			rep.PairsChecked++
			cands, err := rankCandidates(db, wiki, corpus, enTS, postsConfig.Match.WindowHours, []string{"image", "gif"})
			if err != nil || len(cands) == 0 {
				rep.Agreements++
				return
			}
			if judge(wiki, cands).Confidence != "rejected" {
				d := cands[0].Distance
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "missing-flip",
					Recorded: "missing (no post within 72h)",
					Go:       fmt.Sprintf("candidate %s distance %.3f", cands[0].PostID, d),
					GoDist:   &d})
				return
			}
			rep.Agreements++
		}
	}
	for _, fname := range []string{"smp_match.json", "odyssey_match.json", "cn_match.json"} {
		data, err := readRecord("baseline/" + fname)
		if err != nil {
			return nil, err
		}
		var mf struct {
			Rows []mRow `json:"rows"`
		}
		if err := json.Unmarshal(data, &mf); err != nil {
			return nil, fmt.Errorf("%s: %w", fname, err)
		}
		for _, row := range mf.Rows {
			wiki := wikiRow(db, row.PreviewFile, row.IsVideo)
			var enTS *int64
			if row.EN != nil {
				enTS = row.EN.TSms
			}
			if !row.IsVideo {
				check(fname, row, "en", row.EN, wiki, enTS)
				check(fname, row, "jp", row.JP, wiki, enTS)
				check(fname, row, "kr", row.KR, wiki, enTS)
				check(fname, row, "cn", row.CN, wiki, enTS)
			}
		}
	}
	return rep, nil
}

// bestDistanceToPost: min distance from ref to any stored image of a post
func bestDistanceToPost(db *sql.DB, ref *imageRow, postID string) float64 {
	rows, err := db.Query(`SELECT `+rowCols+` FROM images WHERE post_id=? AND kind IN ('image','gif')`, postID)
	if err != nil {
		return math.NaN()
	}
	defer rows.Close()
	best := math.Inf(1)
	for rows.Next() {
		r, err := scanRow(rows)
		if err != nil {
			continue
		}
		if d := frameDistance(ref, r); d < best {
			best = d
		}
	}
	return best
}
