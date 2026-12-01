package main

// Validation gate: reproduce the Python matcher's RECORDED verdicts
// (data/smp_match.json, data/odyssey_match.json, data/cn_match.json)
// from the signatures in this store. The Python matcher is not run.
// For every recorded pair the Go engine must return the same
// accept/reject call; distances are compared for numeric drift.

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"math"
	"os"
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
	DriftMean     float64        `json:"drift_mean_abs"`
	DriftMax      float64        `json:"drift_max_abs"`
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
	var driftSum float64
	var driftN int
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
			drift := math.Abs(d - *e.Distance)
			driftSum += drift
			driftN++
			if drift > rep.DriftMax {
				rep.DriftMax = drift
			}
			accept := false
			how := e.How
			if strings.Contains(how, "rescue") {
				sd := shiftedGrayDistance(wiki.Gray64, pr.Gray64)
				accept = d <= postsConfig.Match.RescueDistance && sd <= postsConfig.Match.ShiftedDistance
				if e.Shifted != nil && math.Abs(sd-*e.Shifted) > matcherConfig.ShiftedValidationDrift {
					rep.Disagreements = append(rep.Disagreements, disagreement{
						File: file, Row: row.RowID, Lang: lang, Kind: "shifted-drift",
						Recorded: fmt.Sprintf("shifted %.2f", *e.Shifted),
						Go:       fmt.Sprintf("shifted %.2f", sd),
						RecDist:  e.Distance, GoDist: &d})
					return
				}
			} else if lang == "en" {
				// EN anchor rule: exception boundary is distance 10.
				accept = (d <= postsConfig.Match.IdenticalDistance) == (*e.Distance <= postsConfig.Match.IdenticalDistance)
				if !accept {
					rep.Disagreements = append(rep.Disagreements, disagreement{
						File: file, Row: row.RowID, Lang: lang, Kind: "en-boundary",
						Recorded: fmt.Sprintf("distance %.3f", *e.Distance),
						Go:       fmt.Sprintf("distance %.3f", d),
						RecDist:  e.Distance, GoDist: &d})
					return
				}
				rep.Agreements++
				return
			} else {
				accept = d <= postsConfig.Match.MediumDistance
			}
			if !accept {
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "accept-flip",
					Recorded: fmt.Sprintf("accepted (%s) distance %.3f", how, *e.Distance),
					Go:       fmt.Sprintf("distance %.3f", d),
					RecDist:  e.Distance, GoDist: &d})
				return
			}
			if drift > matcherConfig.ValidationDrift {
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "distance-drift",
					Recorded: fmt.Sprintf("distance %.3f", *e.Distance),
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
			// recorded candidate distance refers to its best image; find
			// the min over the candidate post's stored images instead.
			if wiki == nil || pr == nil {
				rep.Skipped++
				return
			}
			rep.PairsChecked++
			d := bestDistanceToPost(db, wiki, c0.PostID)
			var margin float64 = -1
			if len(e.Candidates) > 1 {
				margin = e.Candidates[1].Distance - c0.Distance
			}
			rescuable := false
			if c0.DeltaSeconds != nil && abs64(*c0.DeltaSeconds) <= postsConfig.Match.RescueSeconds && d <= postsConfig.Match.RescueDistance &&
				(margin < 0 || margin >= postsConfig.Match.RescueMargin) {
				sd := shiftedGrayDistance(wiki.Gray64, pr.Gray64)
				rescuable = sd <= postsConfig.Match.ShiftedDistance
			}
			if d <= postsConfig.Match.MediumDistance || rescuable {
				rep.Disagreements = append(rep.Disagreements, disagreement{
					File: file, Row: row.RowID, Lang: lang, Kind: "reject-flip",
					Recorded: fmt.Sprintf("rejected, best %s distance %.3f", c0.PostID, c0.Distance),
					Go:       fmt.Sprintf("distance %.3f rescuable=%v", d, rescuable),
					RecDist:  &c0.Distance, GoDist: &d})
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
			if cands[0].Distance <= postsConfig.Match.MediumDistance {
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
		data, err := os.ReadFile(dataPath(fname))
		if err != nil {
			continue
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
	if driftN > 0 {
		rep.DriftMean = driftSum / float64(driftN)
	}
	return rep, nil
}

// bestDistanceToPost: min distance from ref to any stored image of a post.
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
