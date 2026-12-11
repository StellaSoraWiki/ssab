// SPDX-License-Identifier: CC0-1.0

package main

import (
	"fmt"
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
	Confidence string   `json:"confidence"`
	How        string   `json:"how"`
	Best       float64  `json:"best,omitempty"`
	Margin     *float64 `json:"margin,omitempty"`
}

func judge(ref *imageRow, cands []*candidate) verdict {
	kind := ref.Kind
	if len(cands) > 0 && cands[0].Kind == "gif" {
		kind = "gif"
	}
	return judgeWhash(cands, candidateThresholds(kind))
}

func abs64(v int64) int64 {
	if v < 0 {
		return -v
	}
	return v
}

func candidateThresholds(kind string) whashThresholds {
	t := whashThresholds{High: matcherConfig.Match.High, Medium: matcherConfig.Match.Medium, Rescue: matcherConfig.Match.Rescue, Margin: matcherConfig.Match.Margin, RescueMargin: matcherConfig.Match.RescueMargin, RescueSeconds: matcherConfig.Match.RescueSeconds}
	if kind == "gif" {
		t.High = matcherConfig.Match.GIFHigh
		t.Medium = matcherConfig.Match.GIFMedium
		t.Rescue = matcherConfig.Match.GIFRescue
		t.Margin = matcherConfig.Match.GIFMargin
		t.RescueMargin = matcherConfig.Match.GIFRescueMargin
	}
	return t
}

func validateThresholds() error {
	maxDistance := float64(matcherConfig.HashSize * matcherConfig.HashSize)
	if matcherConfig.Match.High < 0 || matcherConfig.Match.Medium < matcherConfig.Match.High || matcherConfig.Match.Rescue < matcherConfig.Match.Medium || matcherConfig.Match.Rescue > maxDistance || matcherConfig.Match.Margin < 0 || matcherConfig.Match.RescueMargin < 0 ||
		matcherConfig.Match.GIFHigh < 0 || matcherConfig.Match.GIFMedium < matcherConfig.Match.GIFHigh || matcherConfig.Match.GIFRescue < matcherConfig.Match.GIFMedium || matcherConfig.Match.GIFRescue > maxDistance || matcherConfig.Match.GIFMargin < 0 || matcherConfig.Match.GIFRescueMargin < 0 {
		return fmt.Errorf("invalid wHash thresholds")
	}
	return nil
}
