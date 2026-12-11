// SPDX-License-Identifier: CC0-1.0

package main

import (
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"os"

	_ "golang.org/x/image/webp"
)

type sigSet struct {
	Hash          Whash
	FrameHashes   []Whash
	HashSize      int
	Width, Height int
	IsGIF         bool
}

func signatureFile(path string) (*sigSet, error) {
	width, height, err := decodeImageSize(path)
	if err != nil {
		return nil, err
	}
	frames, err := hashFileFrames(path, matcherConfig.HashSize)
	if err != nil {
		return nil, err
	}
	set := &sigSet{Hash: frames[0], HashSize: matcherConfig.HashSize, Width: width, Height: height, IsGIF: len(frames) > 1}
	if set.IsGIF {
		set.FrameHashes = frames
	}
	return set, nil
}

func frameDistance(a, b *imageRow) float64 {
	d, err := alignedFrameDistance(rowFrames(a), rowFrames(b))
	if err != nil {
		return 1e9
	}
	return d
}

func rowFrames(r *imageRow) []Whash {
	if len(r.FrameHashes) > 0 {
		return r.FrameHashes
	}
	return []Whash{r.Hash}
}

func decodeImageSize(path string) (int, int, error) {
	f, err := os.Open(path)
	if err != nil {
		return 0, 0, err
	}
	defer f.Close()
	im, _, err := image.DecodeConfig(f)
	if err != nil {
		return 0, 0, fmt.Errorf("decode image: %w", err)
	}
	return im.Width, im.Height, nil
}
