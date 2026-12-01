package main

// Match + the acceptance rules ported 1:1 from smp_step3_match.py's
// pool matching (also restated in cn_step3_match_prep.py):
//   candidates within +/-72h of the reference post;
//   best > 30  -> simultaneity rescue only: |delta| <= 3h, best <= 45,
//                 margin >= 8, shifted-gray <= 38  => high, else rejected;
//   margin < 3 -> ambiguous;
//   best <= 20 (margin >= 3 or no runner-up) -> high;
//   otherwise (20 < best <= 30) -> medium;
//   no candidates -> missing.

import (
	"database/sql"
	"fmt"
	"math"
	"sort"
)

type candidate struct {
	Corpus     string  `json:"corpus"`
	PostID     string  `json:"post_id"`
	ImageIndex int     `json:"image_index"`
	Kind       string  `json:"kind"`
	TSms       *int64  `json:"ts_ms,omitempty"`
	DeltaSec   *int64  `json:"delta_seconds,omitempty"`
	Distance   float64 `json:"distance"`
	row        *imageRow
}

type verdict struct {
	Confidence string   `json:"confidence"` // high|medium|ambiguous|rejected|missing
	How        string   `json:"how"`
	Best       float64  `json:"best,omitempty"`
	Margin     *float64 `json:"margin,omitempty"`
	Shifted    *float64 `json:"shifted_distance,omitempty"`
}

func judge(ref *imageRow, cands []*candidate) verdict {
	if len(cands) == 0 {
		return verdict{Confidence: "missing", How: "no candidates in window"}
	}
	best := cands[0]
	var margin *float64
	if len(cands) > 1 {
		m := cands[1].Distance - best.Distance
		margin = &m
	}
	v := verdict{Best: best.Distance, Margin: margin}
	if best.Distance > postsConfig.Match.MediumDistance {
		// simultaneity rescue
		if best.DeltaSec != nil && abs64(*best.DeltaSec) <= postsConfig.Match.RescueSeconds &&
			best.Distance <= postsConfig.Match.RescueDistance && (margin == nil || *margin >= postsConfig.Match.RescueMargin) {
			sd := shiftedGrayDistance(ref.Gray64, best.row.Gray64)
			v.Shifted = &sd
			if sd <= postsConfig.Match.ShiftedDistance {
				v.Confidence = "high"
				v.How = "simultaneity rescue (geometry-tolerant image check)"
				return v
			}
		}
		v.Confidence = "rejected"
		v.How = fmt.Sprintf("best candidate %s distance %.3f (> %g)", best.PostID, best.Distance, postsConfig.Match.MediumDistance)
		return v
	}
	if margin != nil && *margin < postsConfig.Match.Margin {
		v.Confidence = "ambiguous"
		v.How = fmt.Sprintf("margin %.3f < %g", *margin, postsConfig.Match.Margin)
		return v
	}
	if best.Distance <= postsConfig.Match.HighDistance {
		v.Confidence = "high"
		v.How = "pool match"
		return v
	}
	v.Confidence = "medium"
	v.How = "pool match"
	return v
}

func abs64(v int64) int64 {
	if v < 0 {
		return -v
	}
	return v
}

// rankCandidates: SQL prefilter (corpus + time window) -> gray8
// narrowing when the survivor set is large -> exact distances, sorted.
func rankCandidates(db *sql.DB, ref *imageRow, corpus string, aroundMs *int64, windowH float64, kinds []string) ([]*candidate, error) {
	var lo, hi int64 = math.MinInt64 / 2, math.MaxInt64 / 2
	if aroundMs != nil {
		w := int64(windowH * 3600 * 1000)
		lo, hi = *aroundMs-w, *aroundMs+w
	}
	rows, err := windowCandidates(db, corpus, lo, hi, kinds)
	if err != nil {
		return nil, err
	}
	// gray8 narrowing: keep the 200 closest by coarse grayscale when
	// the window holds more than that.
	type scored struct {
		r  *imageRow
		g8 float64
	}
	var pool []scored
	for _, r := range rows {
		if r.PostID == ref.PostID && r.Corpus == ref.Corpus && r.ImageIndex == ref.ImageIndex {
			continue
		}
		pool = append(pool, scored{r, distance(ref.Gray8, r.Gray8)})
	}
	sort.Slice(pool, func(i, j int) bool { return pool[i].g8 < pool[j].g8 })
	if len(pool) > matcherConfig.PrefilterLimit {
		pool = pool[:matcherConfig.PrefilterLimit]
	}
	var out []*candidate
	for _, s := range pool {
		c := &candidate{Corpus: s.r.Corpus, PostID: s.r.PostID, ImageIndex: s.r.ImageIndex,
			Kind: s.r.Kind, TSms: s.r.TSms, row: s.r}
		if aroundMs != nil && s.r.TSms != nil {
			d := (*s.r.TSms - *aroundMs) / 1000
			c.DeltaSec = &d
		}
		c.Distance = frameDistance(ref, s.r)
		out = append(out, c)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Distance < out[j].Distance })
	return out, nil
}
