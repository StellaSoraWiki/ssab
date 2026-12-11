// SPDX-License-Identifier: CC0-1.0

package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
)

type scoreRequest struct {
	Reference  string           `json:"reference"`
	Candidates []scoreCandidate `json:"candidates"`
}

type scoreCandidate struct {
	ID   string `json:"id"`
	Path string `json:"path"`
}

type scoreResult struct {
	ID       string  `json:"id"`
	Distance float64 `json:"distance"`
}

type scoreResponse struct {
	HashSize int           `json:"hash_size"`
	Scores   []scoreResult `json:"scores"`
}

func cmdScore(args []string) error {
	fs := flag.NewFlagSet("score", flag.ContinueOnError)
	hashSize := fs.Int("hash-size", 0, "wHash size: 8, 16, or 32")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if fs.NArg() != 0 || *hashSize != 8 && *hashSize != 16 && *hashSize != 32 {
		return errors.New("usage: sigmatch score --hash-size 8|16|32 < input.json")
	}
	var request scoreRequest
	decoder := json.NewDecoder(os.Stdin)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&request); err != nil {
		return fmt.Errorf("decode score request: %w", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		if err == nil {
			return errors.New("decode score request: multiple JSON values")
		}
		return fmt.Errorf("decode score request: %w", err)
	}
	if request.Reference == "" {
		return errors.New("score request reference is required")
	}
	if request.Candidates == nil {
		return errors.New("score request candidates are required")
	}
	ids := make(map[string]bool, len(request.Candidates))
	for _, candidate := range request.Candidates {
		if candidate.ID == "" || candidate.Path == "" {
			return errors.New("each score candidate requires an id and path")
		}
		if ids[candidate.ID] {
			return fmt.Errorf("duplicate score candidate id %q", candidate.ID)
		}
		ids[candidate.ID] = true
	}
	reference, err := hashFileFrames(request.Reference, *hashSize)
	if err != nil {
		return fmt.Errorf("hash reference: %w", err)
	}
	response := scoreResponse{HashSize: *hashSize, Scores: make([]scoreResult, 0, len(request.Candidates))}
	for _, candidate := range request.Candidates {
		hashes, err := hashFileFrames(candidate.Path, *hashSize)
		if err != nil {
			return fmt.Errorf("hash candidate %q: %w", candidate.ID, err)
		}
		distance, err := alignedFrameDistance(reference, hashes)
		if err != nil {
			return fmt.Errorf("score candidate %q: %w", candidate.ID, err)
		}
		response.Scores = append(response.Scores, scoreResult{ID: candidate.ID, Distance: distance})
	}
	return json.NewEncoder(os.Stdout).Encode(response)
}

func alignedFrameDistance(a, b []Whash) (float64, error) {
	if len(a) == 0 || len(b) == 0 || len(a) != 1 && len(b) != 1 && len(a) != len(b) {
		return 0, errors.New("frame hashes do not align")
	}
	frames := max(len(a), len(b))
	total := 0
	for i := 0; i < frames; i++ {
		left, right := a[min(i, len(a)-1)], b[min(i, len(b)-1)]
		distance, err := Hamming(left, right)
		if err != nil {
			return 0, err
		}
		total += distance
	}
	return float64(total) / float64(frames), nil
}
