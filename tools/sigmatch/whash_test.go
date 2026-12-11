// SPDX-License-Identifier: CC0-1.0

package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"image"
	"image/color"
	"image/color/palette"
	"image/gif"
	"image/jpeg"
	"image/png"
	"math"
	"math/rand"
	"os"
	"path/filepath"
	"sort"
	"testing"
)

func TestCalibrationUsesSyntheticLocalMedia(t *testing.T) {
	dir := t.TempDir()
	paths := []string{filepath.Join(dir, "base.png"), filepath.Join(dir, "edited.png")}
	for n, path := range paths {
		img := image.NewNRGBA(image.Rect(0, 0, 48, 37))
		for y := 0; y < 37; y++ {
			for x := 0; x < 48; x++ {
				v := uint8((x*13 + y*7) % 256)
				if n == 1 && x >= 20 && x < 25 && y >= 10 && y < 15 {
					v ^= 90
				}
				img.SetNRGBA(x, y, color.NRGBA{R: v, G: v / 2, B: 255 - v, A: 255})
			}
		}
		f, err := os.Create(path)
		if err != nil {
			t.Fatal(err)
		}
		if err := png.Encode(f, img); err != nil {
			t.Fatal(err)
		}
		f.Close()
	}
	for _, size := range []int{8, 16, 32} {
		a, err := hashFile(paths[0], size)
		if err != nil {
			t.Fatal(err)
		}
		b, err := hashFile(paths[1], size)
		if err != nil {
			t.Fatal(err)
		}
		d, err := Hamming(a, b)
		if err != nil {
			t.Fatal(err)
		}
		if d < 0 || d > size*size {
			t.Fatalf("size %d: invalid distance %d", size, d)
		}
		if _, err := indexMedia(dir); err != nil {
			t.Fatal(err)
		}
	}
	animatedPath := filepath.Join(dir, "sample.gif")
	frames := []*image.Paletted{}
	for _, c := range []color.Color{color.RGBA{R: 255, A: 255}, color.RGBA{B: 255, A: 255}} {
		frame := image.NewPaletted(image.Rect(0, 0, 20, 18), palette.Plan9)
		for y := 0; y < frame.Bounds().Dy(); y++ {
			for x := 0; x < frame.Bounds().Dx(); x++ {
				frame.Set(x, y, c)
			}
		}
		frames = append(frames, frame)
	}
	out, err := os.Create(animatedPath)
	if err != nil {
		t.Fatal(err)
	}
	if err := gif.EncodeAll(out, &gif.GIF{Image: frames, Delay: []int{5, 5}, Disposal: []byte{gif.DisposalNone, gif.DisposalNone}}); err != nil {
		t.Fatal(err)
	}
	out.Close()
	sampled, err := hashFileFrames(animatedPath, 8)
	if err != nil {
		t.Fatal(err)
	}
	if len(sampled) != 8 {
		t.Fatalf("GIF sampled %d frames, want 8", len(sampled))
	}
	if _, err := pairHashDistance(animatedPath, paths[0], 8); err != nil {
		t.Fatal(err)
	}
}

func TestPillowGrayConversion(t *testing.T) {
	img := image.NewNRGBA(image.Rect(0, 0, 2, 2))
	img.SetNRGBA(0, 0, color.NRGBA{R: 255, A: 255})
	img.SetNRGBA(1, 0, color.NRGBA{G: 255, A: 255})
	img.SetNRGBA(0, 1, color.NRGBA{B: 255, A: 255})
	img.SetNRGBA(1, 1, color.NRGBA{R: 255, G: 255, B: 255, A: 255})
	got, err := GrayLanczos(img, 2)
	if err != nil {
		t.Fatal(err)
	}
	// Pillow's convert('L') integer ITU-R 601-2 conversion
	if got[0] != 76 || got[1] != 150 || got[2] != 29 || got[3] != 255 {
		t.Fatalf("gray pixels = %v", got)
	}
}

func TestLanczosConstantAndIdentity(t *testing.T) {
	for _, n := range []int{2, 8, 16} {
		im := image.NewGray(image.Rect(0, 0, n, n))
		for i := range im.Pix {
			im.Pix[i] = 73
		}
		got, err := GrayLanczos(im, n)
		if err != nil {
			t.Fatal(err)
		}
		for i, v := range got {
			if v != 73 {
				t.Fatalf("identity pixel %d = %d", i, v)
			}
		}
	}
	wide := image.NewGray(image.Rect(0, 0, 2048, 2))
	got, err := GrayLanczos(wide, 8)
	if err != nil || len(got) != 64 {
		t.Fatalf("extreme aspect resize: len=%d err=%v", len(got), err)
	}
}

func TestLanczosPillowGolden(t *testing.T) {
	im := image.NewGray(image.Rect(0, 0, 3, 2))
	copy(im.Pix, []byte{0, 80, 255, 255, 40, 0})
	got, err := GrayLanczos(im, 8)
	if err != nil {
		t.Fatal(err)
	}
	want, err := hex.DecodeString("0000002395f7ffff0000002985daffff1c1c1d316db1dee35d5b483c507f9ea3a29d764632485b5fe3dca15115161b1fffffc45900000000ffffdd5f00000000")
	if err != nil {
		t.Fatal(err)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("Pillow Lanczos pixel %d = %d, want %d", i, got[i], want[i])
		}
	}
}

func TestHaarKnownAnswerAndRoundTrip(t *testing.T) {
	a := []float64{1, 2, 3, 4}
	if err := HaarForward(a, 2, 1); err != nil {
		t.Fatal(err)
	}
	want := []float64{5, -1, -2, 0}
	for i := range want {
		if math.Abs(a[i]-want[i]) > 1e-12 {
			t.Fatalf("coefficient %d = %.15g, want %g", i, a[i], want[i])
		}
	}
	if err := HaarInverse(a, 2, 1); err != nil {
		t.Fatal(err)
	}
	for i, v := range []float64{1, 2, 3, 4} {
		if math.Abs(a[i]-v) > 1e-12 {
			t.Fatalf("round trip %v", a)
		}
	}
	rng := rand.New(rand.NewSource(7))
	for _, n := range []int{2, 4, 8, 16, 32} {
		for level := 0; level <= int(math.Log2(float64(n))); level++ {
			values := make([]float64, n*n)
			original := make([]float64, len(values))
			for i := range values {
				values[i] = rng.Float64() * 255
				original[i] = values[i]
			}
			if err := HaarForward(values, n, level); err != nil {
				t.Fatal(err)
			}
			if err := HaarInverse(values, n, level); err != nil {
				t.Fatal(err)
			}
			for i := range values {
				if math.Abs(values[i]-original[i]) > 1e-10 {
					t.Fatalf("n=%d level=%d index=%d error=%g", n, level, i, values[i]-original[i])
				}
			}
		}
	}
}

func TestMedianThresholdAndReferencePacking(t *testing.T) {
	values := []float64{-3, -1, 1, 3, 0, 0, 0, 0}
	// The even median is zero; strict greater-than sets only the high two bits
	got := thresholdBits(values)
	if len(got) != 1 || got[0] != 0x30 {
		t.Fatalf("packed bits = %x, want 30", got)
	}
	h, err := ParseWhash("12ab", 4)
	if err != nil || h.Hex() != "12ab" {
		t.Fatalf("hex round trip = %x, %v", h, err)
	}
	if _, err := ParseWhash("1", 2); err == nil {
		t.Fatal("expected invalid length error")
	}
}

func TestHashEdgeCasesAndProperties(t *testing.T) {
	for _, size := range []int{8, 16, 32} {
		for _, tc := range []struct {
			name string
			img  image.Image
		}{
			{"constant", image.NewGray(image.Rect(0, 0, 13, 7))},
			{"tiny", image.NewRGBA(image.Rect(0, 0, 1, 3))},
			{"odd", image.NewNRGBA(image.Rect(0, 0, 11, 17))},
			{"extreme", image.NewGray(image.Rect(0, 0, 1, 2049))},
			{"checker", checkerboard(31, 19)},
		} {
			t.Run(tc.name+"/"+string(rune('0'+size)), func(t *testing.T) {
				a, err := HashImage(tc.img, size)
				if err != nil {
					t.Fatal(err)
				}
				b, err := HashImage(tc.img, size)
				if err != nil {
					t.Fatal(err)
				}
				if len(a) != size*size/8 || a.Hex() != b.Hex() {
					t.Fatalf("unstable or wrong-length hash: %x %x", a, b)
				}
				d, err := Hamming(a, b)
				if err != nil || d != 0 {
					t.Fatalf("self distance %d, %v", d, err)
				}
			})
		}
	}
	black, white := image.NewGray(image.Rect(0, 0, 16, 16)), image.NewGray(image.Rect(0, 0, 16, 16))
	for i := range white.Pix {
		white.Pix[i] = 255
	}
	a, _ := HashImage(black, 8)
	b, _ := HashImage(white, 8)
	if d, _ := Hamming(a, b); d != 0 || a.Hex() != "0000000000000000" {
		t.Fatalf("constant images should have zero wHash distance, got %d", d)
	}
}

func TestImageHashReferenceGolden(t *testing.T) {
	im := image.NewGray(image.Rect(0, 0, 3, 2))
	copy(im.Pix, []byte{0, 80, 255, 255, 40, 0})
	got, err := HashImage(im, 8)
	if err != nil {
		t.Fatal(err)
	}
	if got.Hex() != "0f0f0fc7e3e0e0f0" {
		t.Fatalf("reference wHash = %s", got.Hex())
	}
}

func TestPinnedReferenceFixture(t *testing.T) {
	type fixture struct {
		Source struct {
			File   string `json:"file"`
			SHA256 string `json:"sha256"`
		} `json:"source"`
		HashHex     string `json:"hash_hex"`
		ResizedGray []int  `json:"resized_gray"`
	}
	data, err := os.ReadFile(filepath.Join("testdata", "whash", "small-odd.json"))
	if err != nil {
		t.Fatal(err)
	}
	var golden fixture
	if err := json.Unmarshal(data, &golden); err != nil {
		t.Fatal(err)
	}
	encoded, err := os.ReadFile(filepath.Join("testdata", "whash", golden.Source.File))
	if err != nil {
		t.Fatal(err)
	}
	if got := hex.EncodeToString(sha256Sum(encoded)); got != golden.Source.SHA256 {
		t.Fatalf("fixture checksum = %s, want %s", got, golden.Source.SHA256)
	}
	im, _, err := image.Decode(bytes.NewReader(encoded))
	if err != nil {
		t.Fatal(err)
	}
	pixels, err := GrayLanczos(im, 16)
	if err != nil {
		t.Fatal(err)
	}
	if len(pixels) != len(golden.ResizedGray) {
		t.Fatal("resized grayscale pixel count differs from pinned Pillow fixture")
	}
	for i, got := range pixels {
		if int(got) != golden.ResizedGray[i] {
			t.Fatalf("resized grayscale pixel %d = %d, want %d", i, got, golden.ResizedGray[i])
		}
	}
	hash, err := HashImage(im, 8)
	if err != nil {
		t.Fatal(err)
	}
	if hash.Hex() != golden.HashHex {
		t.Fatalf("hash = %s, want %s", hash.Hex(), golden.HashHex)
	}
}

func sha256Sum(data []byte) []byte {
	sum := sha256.Sum256(data)
	return sum[:]
}

func TestAllStandardColorModes(t *testing.T) {
	type mutableImage interface {
		image.Image
		Set(int, int, color.Color)
	}
	constructors := map[string]func() mutableImage{
		"gray":     func() mutableImage { return image.NewGray(image.Rect(0, 0, 8, 8)) },
		"gray16":   func() mutableImage { return image.NewGray16(image.Rect(0, 0, 8, 8)) },
		"rgba":     func() mutableImage { return image.NewRGBA(image.Rect(0, 0, 8, 8)) },
		"rgba64":   func() mutableImage { return image.NewRGBA64(image.Rect(0, 0, 8, 8)) },
		"nrgba":    func() mutableImage { return image.NewNRGBA(image.Rect(0, 0, 8, 8)) },
		"nrgba64":  func() mutableImage { return image.NewNRGBA64(image.Rect(0, 0, 8, 8)) },
		"cmyk":     func() mutableImage { return image.NewCMYK(image.Rect(0, 0, 8, 8)) },
		"paletted": func() mutableImage { return image.NewPaletted(image.Rect(0, 0, 8, 8), palette.Plan9) },
	}
	for name, makeImage := range constructors {
		t.Run(name, func(t *testing.T) {
			im := makeImage()
			for y := 0; y < 8; y++ {
				for x := 0; x < 8; x++ {
					imAtSet(im, x, y, color.NRGBA{R: uint8(x * 31), G: uint8(y * 31), B: uint8((x + y) * 15), A: 255})
				}
			}
			if _, err := HashImage(im, 8); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func imAtSet(im interface{ Set(int, int, color.Color) }, x, y int, c color.Color) { im.Set(x, y, c) }

func TestSimilarityProperties(t *testing.T) {
	base := patternImage(64)
	small, large := patternImage(32), patternImage(96)
	hBase, _ := HashImage(base, 8)
	hSmall, _ := HashImage(small, 8)
	hLarge, _ := HashImage(large, 8)
	for _, h := range []Whash{hSmall, hLarge} {
		d, _ := Hamming(hBase, h)
		if d > 16 {
			t.Fatalf("resolution change distance %d exceeds bound", d)
		}
	}
	edited := image.NewNRGBA(base.Bounds())
	copy(edited.Pix, base.Pix)
	for y := 28; y < 34; y++ {
		for x := 28; x < 34; x++ {
			edited.SetNRGBA(x, y, color.NRGBA{R: 255, G: 255, B: 255, A: 255})
		}
	}
	hEdited, _ := HashImage(edited, 8)
	if d, _ := Hamming(hBase, hEdited); d > 16 {
		t.Fatalf("localized edit distance %d exceeds bound", d)
	}
	checker, _ := HashImage(checkerboard(64, 64), 8)
	if d, _ := Hamming(hBase, checker); d < 5 {
		t.Fatalf("distinct patterns have insufficient separation: %d", d)
	}
}

func TestCompressionTolerance(t *testing.T) {
	original := patternImage(96)
	var encoded bytes.Buffer
	if err := jpeg.Encode(&encoded, original, &jpeg.Options{Quality: 82}); err != nil {
		t.Fatal(err)
	}
	compressed, err := jpeg.Decode(&encoded)
	if err != nil {
		t.Fatal(err)
	}
	a, _ := HashImage(original, 8)
	b, _ := HashImage(compressed, 8)
	d, _ := Hamming(a, b)
	if d > 12 {
		t.Fatalf("JPEG compression distance %d exceeds bound", d)
	}
}

func patternImage(n int) *image.NRGBA {
	im := image.NewNRGBA(image.Rect(0, 0, n, n))
	for y := 0; y < n; y++ {
		for x := 0; x < n; x++ {
			fx, fy := float64(x)/float64(n), float64(y)/float64(n)
			v := uint8(0)
			if fx > 0.18 && fx < 0.82 && fy > 0.18 && fy < 0.82 {
				v = 210
			}
			if fx > 0.38 && fx < 0.62 && fy > 0.38 && fy < 0.62 {
				v = 35
			}
			im.SetNRGBA(x, y, color.NRGBA{R: v, G: v, B: v, A: 255})
		}
	}
	return im
}

func checkerboard(w, h int) image.Image {
	im := image.NewGray(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			if (x+y)%2 == 0 {
				im.SetGray(x, y, color.Gray{255})
			}
		}
	}
	return im
}

func TestHammingMetric(t *testing.T) {
	a, b, c := Whash{0}, Whash{3}, Whash{7}
	dab, _ := Hamming(a, b)
	dbc, _ := Hamming(b, c)
	dac, _ := Hamming(a, c)
	if dab != 2 || dbc != 1 || dac != 3 || dab+dbc < dac {
		t.Fatalf("Hamming metric: %d %d %d", dab, dbc, dac)
	}
	if _, err := Hamming(a, Whash{0, 0}); err == nil {
		t.Fatal("expected unequal length error")
	}
}

func FuzzHaarRoundTrip(f *testing.F) {
	f.Add([]byte{1, 2, 3, 4}, uint8(2))
	f.Fuzz(func(t *testing.T, data []byte, exponent uint8) {
		n := 2 << (exponent % 6)
		values := make([]float64, n*n)
		for i := range values {
			if len(data) > 0 {
				values[i] = float64(data[i%len(data)])
			}
		}
		original := append([]float64(nil), values...)
		levels := int(exponent % uint8(math.Log2(float64(n))+1))
		if HaarForward(values, n, levels) != nil || HaarInverse(values, n, levels) != nil {
			t.Fatal("valid transform rejected")
		}
		for i := range values {
			if math.Abs(values[i]-original[i]) > 1e-9 {
				t.Fatalf("round trip error at %d", i)
			}
		}
	})
}

func FuzzHamming(f *testing.F) {
	f.Add([]byte{0, 255}, []byte{255, 0})
	f.Fuzz(func(t *testing.T, a, b []byte) {
		if len(a) == 0 || len(a) != len(b) {
			return
		}
		got, err := Hamming(a, b)
		if err != nil {
			t.Fatal(err)
		}
		want := 0
		for i := range a {
			want += int(bitsCount(a[i] ^ b[i]))
		}
		if got != want {
			t.Fatalf("got %d want %d", got, want)
		}
	})
}

func bitsCount(v byte) int {
	n := 0
	for v != 0 {
		n += int(v & 1)
		v >>= 1
	}
	return n
}

func FuzzHashImage(f *testing.F) {
	f.Add([]byte{0, 64, 255, 128}, uint8(3), uint8(2), uint8(8))
	f.Fuzz(func(t *testing.T, data []byte, wRaw, hRaw, sizeRaw uint8) {
		if len(data) == 0 {
			return
		}
		w, h := int(wRaw%32)+1, int(hRaw%32)+1
		if len(data) < w*h {
			return
		}
		size := []int{8, 16, 32}[sizeRaw%3]
		im := image.NewGray(image.Rect(0, 0, w, h))
		copy(im.Pix, data[:w*h])
		a, err := HashImage(im, size)
		if err != nil {
			t.Fatal(err)
		}
		b, err := HashImage(im, size)
		if err != nil || a.Hex() != b.Hex() {
			t.Fatalf("hash is nondeterministic: %v", err)
		}
	})
}

func TestGeneratedReferenceStages(t *testing.T) {
	type fixture struct {
		Source struct {
			File   string `json:"file"`
			SHA256 string `json:"sha256"`
		} `json:"source"`
		Size                          int       `json:"size"`
		ResizedGray                   []int     `json:"resized_gray"`
		CoefficientsAfterMaxLLRemoval []float64 `json:"coefficients_after_max_ll_removal"`
		LowCoefficients               []float64 `json:"low_coefficients"`
		Median                        float64   `json:"median"`
		UnstableBits                  []int     `json:"unstable_bits"`
		HashBits                      []int     `json:"hash_bits"`
		HashHex                       string    `json:"hash_hex"`
		FloatTolerance                float64   `json:"float_tolerance"`
	}
	var goldenFile struct {
		Fixtures map[string]fixture `json:"fixtures"`
	}
	data, err := os.ReadFile(filepath.Join("testdata", "whash", "fixtures.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &goldenFile); err != nil {
		t.Fatal(err)
	}
	for name, golden := range goldenFile.Fixtures {
		t.Run(name, func(t *testing.T) {
			encoded, err := os.ReadFile(filepath.Join("testdata", "whash", golden.Source.File))
			if err != nil {
				t.Fatal(err)
			}
			sum := sha256.Sum256(encoded)
			if got := hex.EncodeToString(sum[:]); got != golden.Source.SHA256 {
				t.Fatalf("source checksum = %s, want %s", got, golden.Source.SHA256)
			}
			im, _, err := image.Decode(bytes.NewReader(encoded))
			if err != nil {
				t.Fatal(err)
			}
			pixels, err := GrayLanczos(im, golden.Size*2)
			if err != nil {
				t.Fatal(err)
			}
			if len(pixels) != len(golden.ResizedGray) {
				t.Fatalf("resized pixel count = %d, want %d", len(pixels), len(golden.ResizedGray))
			}
			coeff := make([]float64, len(pixels))
			for i, v := range pixels {
				if int(v) != golden.ResizedGray[i] {
					t.Fatalf("resized grayscale pixel %d = %d, want %d", i, v, golden.ResizedGray[i])
				}
				coeff[i] = float64(v) / 255
			}
			n := golden.Size * 2
			if err := HaarForward(coeff, n, 4); err != nil {
				t.Fatal(err)
			}
			coeff[0] = 0
			if err := HaarInverse(coeff, n, 4); err != nil {
				t.Fatal(err)
			}
			compareFloats(t, "max-LL removal", coeff, golden.CoefficientsAfterMaxLLRemoval, golden.FloatTolerance)
			if err := HaarForward(coeff, n, 1); err != nil {
				t.Fatal(err)
			}
			low := make([]float64, golden.Size*golden.Size)
			for y := 0; y < golden.Size; y++ {
				for x := 0; x < golden.Size; x++ {
					low[y*golden.Size+x] = coeff[y*n+x]
				}
			}
			compareFloats(t, "low coefficients", low, golden.LowCoefficients, golden.FloatTolerance)
			ordered := append([]float64(nil), low...)
			// Median is independently checked, including the even-count average rule
			for i, value := range ordered {
				if math.Abs(value-golden.LowCoefficients[i]) > golden.FloatTolerance {
					t.Fatalf("low coefficient %d differs", i)
				}
			}
			if got := thresholdMedian(ordered); math.Abs(got-golden.Median) > golden.FloatTolerance {
				t.Fatalf("median = %.15g, want %.15g", got, golden.Median)
			}
			unstable := make(map[int]bool, len(golden.UnstableBits))
			for _, i := range golden.UnstableBits {
				unstable[i] = true
			}
			hash, err := HashImage(im, golden.Size)
			if err != nil {
				t.Fatal(err)
			}
			packed, err := hex.DecodeString(golden.HashHex)
			if err != nil {
				t.Fatal(err)
			}
			for i := range golden.HashBits {
				got := int((hash[i/8] >> uint(7-i%8)) & 1)
				want := int((packed[i/8] >> uint(7-i%8)) & 1)
				if !unstable[i] && got != want {
					t.Fatalf("stable hash bit %d = %d, want %d", i, got, want)
				}
			}
		})
	}
}

func compareFloats(t *testing.T, stage string, got, want []float64, tolerance float64) {
	t.Helper()
	if len(got) != len(want) {
		t.Fatalf("%s length = %d, want %d", stage, len(got), len(want))
	}
	for i := range got {
		if math.Abs(got[i]-want[i]) > tolerance {
			t.Fatalf("%s coefficient %d = %.15g, want %.15g (tolerance %g)", stage, i, got[i], want[i], tolerance)
		}
	}
}

func thresholdMedian(values []float64) float64 {
	ordered := append([]float64(nil), values...)
	sort.Float64s(ordered)
	middle := len(ordered) / 2
	if len(ordered)%2 == 1 {
		return ordered[middle]
	}
	return (ordered[middle-1] + ordered[middle]) / 2
}
