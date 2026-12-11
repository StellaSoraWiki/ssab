// SPDX-License-Identifier: CC0-1.0

package main

import (
	"database/sql"
	"errors"
	"sort"
)

type whashThresholds struct {
	High          float64
	Medium        float64
	Rescue        float64
	Margin        float64
	RescueMargin  float64
	RescueSeconds int64
}

func whashPairDistance(a, b *imageRow) (float64, error) {
	if err := a.validate(); err != nil {
		return 0, err
	}
	if err := b.validate(); err != nil {
		return 0, err
	}
	if a.HashSize != b.HashSize {
		return 0, errors.New("whash: cannot compare different hash sizes")
	}
	return alignedFrameDistance(rowFrames(a), rowFrames(b))
}

func rankCandidates(db *sql.DB, ref *imageRow, corpus string, aroundMs *int64, windowH float64, kinds []string) ([]*candidate, error) {
	if err := ref.validate(); err != nil {
		return nil, err
	}
	query := `SELECT ` + rowCols + ` FROM whash_images WHERE hash_size=?`
	args := []any{ref.HashSize}
	if aroundMs != nil {
		window := int64(windowH * 3600 * 1000)
		query += ` AND ts_ms BETWEEN ? AND ?`
		args = append(args, *aroundMs-window, *aroundMs+window)
	}
	if corpus != "" {
		query += ` AND corpus=?`
		args = append(args, corpus)
	}
	if len(kinds) > 0 {
		query += ` AND kind IN (`
		for i, kind := range kinds {
			if i > 0 {
				query += `,`
			}
			query += `?`
			args = append(args, kind)
		}
		query += `)`
	}
	rows, err := db.Query(query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*candidate
	for rows.Next() {
		stored, err := scanRow(rows)
		if err != nil {
			return nil, err
		}
		if stored.PostID == ref.PostID && stored.Corpus == ref.Corpus && stored.ImageIndex == ref.ImageIndex {
			continue
		}
		distance, err := whashPairDistance(ref, stored)
		if err != nil {
			return nil, err
		}
		c := &candidate{Corpus: stored.Corpus, PostID: stored.PostID, ImageIndex: stored.ImageIndex,
			Kind: stored.Kind, TSms: stored.TSms, Distance: distance, row: stored}
		if aroundMs != nil && stored.TSms != nil {
			delta := (*stored.TSms - *aroundMs) / 1000
			c.DeltaSec = &delta
		}
		out = append(out, c)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].Distance < out[j].Distance })
	return out, nil
}

func judgeWhash(cands []*candidate, thresholds whashThresholds) verdict {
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
	if best.Distance > thresholds.Medium {
		if best.DeltaSec != nil && abs64(*best.DeltaSec) <= thresholds.RescueSeconds &&
			best.Distance <= thresholds.Rescue && (margin == nil || *margin >= thresholds.RescueMargin) {
			v.Confidence = "high"
			v.How = "simultaneity match"
			return v
		}
		v.Confidence = "rejected"
		v.How = "best candidate exceeds the medium threshold"
		return v
	}
	if margin != nil && *margin < thresholds.Margin {
		v.Confidence = "ambiguous"
		v.How = "candidate margin is below the configured threshold"
		return v
	}
	if best.Distance <= thresholds.High {
		v.Confidence, v.How = "high", "pool match"
		return v
	}
	v.Confidence, v.How = "medium", "pool match"
	return v
}
