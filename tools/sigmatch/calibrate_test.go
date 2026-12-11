// SPDX-License-Identifier: CC0-1.0

package main

import (
	"image"
	"image/color"
	"image/gif"
	"os"
	"path/filepath"
	"testing"
)

func TestParseRecordedPairsUsesFrozenVerdicts(t *testing.T) {
	payload := []byte(`{"rows":[
		{"preview_file":"preview.png","en":{"post_id":"confirmed","confidence":"high","image_url":"https://media/positive.png"}},
		{"preview_file":"preview.png","jp":{"confidence":"rejected","candidates":[{"post_id":"candidate","image_index":1}]}},
		{"preview_file":"preview.png","kr":{"confidence":"ambiguous","candidates":[{"post_id":"ignored"}]}},
		{"en":{"post_id":"missing-asset","confidence":"medium"}}
	]}`)
	pairs, err := parseRecordedPairs(payload, "Synthetic", map[string]string{"candidate/1": "https://media/candidate.png"})
	if err != nil {
		t.Fatal(err)
	}
	if len(pairs) != 4 {
		t.Fatalf("got %d pairs, want confirmed, rejected, ambiguous, and unresolved confirmed", len(pairs))
	}
	if !pairs[0].Same || pairs[0].B != "https://media/positive.png" {
		t.Fatalf("unexpected positive: %+v", pairs[0])
	}
	if pairs[1].Same || pairs[1].B != "https://media/candidate.png" {
		t.Fatalf("candidate ID was not resolved to its exact image: %+v", pairs[1])
	}
	if pairs[2].Status != "unresolved_verdict_ambiguous" || pairs[2].B != "" {
		t.Fatalf("ambiguous verdict was labeled: %+v", pairs[2])
	}
	if pairs[3].Status != "unresolved_confirmed" || pairs[3].A != "" {
		t.Fatalf("missing preview/media was skipped: %+v", pairs[3])
	}
}

func TestChooseThresholdReportsErrorsWithoutSeparation(t *testing.T) {
	threshold, fp, lost := chooseThreshold([]calibrationMeasurement{{same: true, dist: 7}, {same: false, dist: 2}}, 8)
	if threshold != 0 || fp != 0 || lost != 1 {
		t.Fatalf("got threshold=%d FP=%d lost=%d", threshold, fp, lost)
	}
	threshold, fp, lost = chooseThreshold([]calibrationMeasurement{{same: true, dist: 2}, {same: false, dist: 7}}, 8)
	if threshold != 2 || fp != 0 || lost != 0 {
		t.Fatalf("separable threshold = %d FP=%d lost=%d", threshold, fp, lost)
	}
}

func TestIsGIFInputUsesFileContent(t *testing.T) {
	path := filepath.Join(t.TempDir(), "animation.bin")
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	frame := image.NewPaletted(image.Rect(0, 0, 1, 1), color.Palette{color.Black, color.White})
	frame.SetColorIndex(0, 0, 1)
	if err := gif.Encode(f, frame, nil); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if !isGIFInput(path) {
		t.Fatal("GIF content with a non-GIF extension was not recognized")
	}
}

func TestPassingHashSizeSelectsOneSizeAcrossCorpora(t *testing.T) {
	corpora := []string{"posts", "stickers", "GIFs"}
	slices := []calibrationSlice{
		{Corpus: "posts", HashSize: 8, GatePass: true},
		{Corpus: "stickers", HashSize: 8, GatePass: false},
		{Corpus: "GIFs", HashSize: 8, GatePass: true},
		{Corpus: "posts", HashSize: 16, GatePass: true},
		{Corpus: "stickers", HashSize: 16, GatePass: true},
		{Corpus: "GIFs", HashSize: 16, GatePass: true},
		{Corpus: "posts", HashSize: 32, GatePass: false},
	}
	if got := passingHashSize(slices, []int{8, 16, 32}, corpora); got != 16 {
		t.Fatalf("selected size = %d, want 16", got)
	}
	if got := passingHashSize(slices[:3], []int{8}, corpora); got != 0 {
		t.Fatalf("selected size without all passing corpora = %d", got)
	}
}
