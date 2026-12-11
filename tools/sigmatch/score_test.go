// SPDX-License-Identifier: CC0-1.0

package main

import (
	"bytes"
	"encoding/json"
	"image"
	"image/png"
	"io"
	"math"
	"os"
	"testing"
)

func TestAlignedFrameDistance(t *testing.T) {
	first := Whash{0x00}
	second := Whash{0x01}
	third := Whash{0x03}
	got, err := alignedFrameDistance([]Whash{first, second}, []Whash{second, third})
	if err != nil {
		t.Fatal(err)
	}
	if got != 1 {
		t.Fatalf("aligned mean = %v, want 1", got)
	}
	got, err = alignedFrameDistance([]Whash{first}, []Whash{second, third})
	if err != nil {
		t.Fatal(err)
	}
	if got != 1.5 {
		t.Fatalf("single-frame mean = %v, want 1.5", got)
	}
	if _, err := alignedFrameDistance([]Whash{first, second}, []Whash{third, third, third}); err == nil {
		t.Fatal("unaligned frame counts accepted")
	}
}

func TestCmdScoreRequestContract(t *testing.T) {
	path := t.TempDir() + "/reference.png"
	file, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := png.Encode(file, image.NewRGBA(image.Rect(0, 0, 8, 8))); err != nil {
		t.Fatal(err)
	}
	if err := file.Close(); err != nil {
		t.Fatal(err)
	}
	quotedPath, err := json.Marshal(path)
	if err != nil {
		t.Fatal(err)
	}
	tests := []struct {
		name    string
		body    string
		wantErr bool
	}{
		{name: "explicit empty candidates", body: `{"reference":` + string(quotedPath) + `,"candidates":[]}`, wantErr: false},
		{name: "omitted candidates", body: `{"reference":` + string(quotedPath) + `}`, wantErr: true},
		{name: "null candidates", body: `{"reference":` + string(quotedPath) + `,"candidates":null}`, wantErr: true},
		{name: "duplicate IDs", body: `{"reference":` + string(quotedPath) + `,"candidates":[{"id":"same","path":"one"},{"id":"same","path":"two"}]}`, wantErr: true},
		{name: "trailing JSON", body: `{"reference":` + string(quotedPath) + `,"candidates":[]} {}`, wantErr: true},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			oldStdin, oldStdout := os.Stdin, os.Stdout
			reader, inputWriter, err := os.Pipe()
			if err != nil {
				t.Fatal(err)
			}
			output, err := os.Create(os.DevNull)
			if err != nil {
				t.Fatal(err)
			}
			os.Stdin, os.Stdout = reader, output
			t.Cleanup(func() {
				os.Stdin, os.Stdout = oldStdin, oldStdout
				reader.Close()
				inputWriter.Close()
				output.Close()
			})
			go func() {
				_, _ = io.Copy(inputWriter, bytes.NewBufferString(test.body))
				inputWriter.Close()
			}()
			err = cmdScore([]string{"--hash-size", "8"})
			if (err != nil) != test.wantErr {
				t.Fatalf("cmdScore() error = %v, wantErr %v", err, test.wantErr)
			}
		})
	}
}

func TestWhashPairDistanceUsesAlignedFrames(t *testing.T) {
	a := &imageRow{HashSize: 8, Hash: make(Whash, 8), FrameHashes: []Whash{
		make(Whash, 8), make(Whash, 8),
	}}
	b := &imageRow{HashSize: 8, Hash: make(Whash, 8), FrameHashes: []Whash{
		make(Whash, 8), make(Whash, 8),
	}}
	b.FrameHashes[0][0] = 0xff
	got, err := whashPairDistance(a, b)
	if err != nil {
		t.Fatal(err)
	}
	if math.Abs(got-4) > 1e-9 {
		t.Fatalf("GIF mean distance = %v, want 4", got)
	}
}
