// SPDX-License-Identifier: CC0-1.0

package main

import (
	"encoding/hex"
	"errors"
	"image"
	"image/color"
	"math"
	"math/bits"
	"sort"
)

// Whash is a packed, row-major wavelet hash. Its byte length is size*size/8
type Whash []byte

// GrayLanczos performs Pillow-style RGB-to-L conversion followed by a
// separable Lanczos-3 resize. The returned pixels are row-major grayscale
func GrayLanczos(src image.Image, size int) ([]byte, error) {
	if src == nil || size < 2 || size&(size-1) != 0 {
		return nil, errors.New("whash: image and power-of-two size >= 2 required")
	}
	b := src.Bounds()
	w, h := b.Dx(), b.Dy()
	if w <= 0 || h <= 0 {
		return nil, errors.New("whash: empty image")
	}
	// Match the reference's no-upscale longest-edge cap before square resize
	if max(w, h) > 1024 {
		scale := 1024 / float64(max(w, h))
		w = max(1, int(math.Round(float64(w)*scale)))
		h = max(1, int(math.Round(float64(h)*scale)))
	}
	pix := make([]byte, b.Dx()*b.Dy())
	for y := 0; y < b.Dy(); y++ {
		for x := 0; x < b.Dx(); x++ {
			c := color.NRGBAModel.Convert(src.At(b.Min.X+x, b.Min.Y+y)).(color.NRGBA)
			pix[y*b.Dx()+x] = byte((uint32(c.R)*19595 + uint32(c.G)*38470 + uint32(c.B)*7471 + 32768) >> 16)
		}
	}
	if w != b.Dx() || h != b.Dy() {
		pix = lanczosResize(pix, b.Dx(), b.Dy(), w, h)
	}
	return lanczosResize(pix, w, h, size, size), nil
}

type resizeSpan struct {
	start   int
	weights []int64
}

const resamplePrecision = 22

func lanczos(x float64) float64 {
	x = math.Abs(x)
	if x == 0 {
		return 1
	}
	if x >= 3 {
		return 0
	}
	return math.Sin(math.Pi*x) * math.Sin(math.Pi*x/3) / (math.Pi * math.Pi * x * x / 3)
}

func spans(in, out int) []resizeSpan {
	scale := float64(in) / float64(out)
	filterScale := math.Max(1, scale)
	radius := 3 * filterScale
	r := make([]resizeSpan, out)
	for o := range r {
		center := (float64(o) + 0.5) * scale
		lo, end := int(center-radius+0.5), int(center+radius+0.5)
		lo, end = max(0, lo), min(in, end)
		ws := make([]float64, end-lo)
		sum := 0.0
		for i := range ws {
			ws[i] = lanczos((float64(lo+i) - center + 0.5) / filterScale)
			sum += ws[i]
		}
		weights := make([]int64, len(ws))
		for i, w := range ws {
			w /= sum
			if w < 0 {
				weights[i] = int64(-0.5 + w*(1<<resamplePrecision))
			} else {
				weights[i] = int64(0.5 + w*(1<<resamplePrecision))
			}
		}
		r[o] = resizeSpan{lo, weights}
	}
	return r
}

func lanczosResize(pix []byte, w, h, ow, oh int) []byte {
	xs, ys := spans(w, ow), spans(h, oh)
	tmp := make([]byte, h*ow)
	for y := 0; y < h; y++ {
		for x, s := range xs {
			sum := int64(1 << (resamplePrecision - 1))
			for i, v := range s.weights {
				sum += int64(pix[y*w+s.start+i]) * v
			}
			tmp[y*ow+x] = clampResampled(sum)
		}
	}
	out := make([]byte, ow*oh)
	for y, s := range ys {
		for x := 0; x < ow; x++ {
			sum := int64(1 << (resamplePrecision - 1))
			for i, wt := range s.weights {
				sum += int64(tmp[(s.start+i)*ow+x]) * wt
			}
			out[y*ow+x] = clampResampled(sum)
		}
	}
	return out
}

func clampResampled(sum int64) byte {
	v := sum >> resamplePrecision
	if v < 0 {
		return 0
	}
	if v > 255 {
		return 255
	}
	return byte(v)
}

// HaarForward applies an orthonormal, separable Haar transform in place.
// The active LL rectangle is reduced until the requested number of levels
func HaarForward(data []float64, size, levels int) error { return haar(data, size, levels, false) }

// HaarInverse reverses HaarForward in place
func HaarInverse(data []float64, size, levels int) error { return haar(data, size, levels, true) }

func haar(a []float64, n, levels int, inverse bool) error {
	if n < 2 || n&(n-1) != 0 || len(a) != n*n || levels < 0 || levels > bits.Len(uint(n))-1 {
		return errors.New("whash: invalid Haar dimensions or level")
	}
	tmp := make([]float64, n*n)
	if !inverse {
		width, height := n, n
		for l := 0; l < levels; l++ {
			for y := 0; y < height; y++ {
				for x := 0; x < width/2; x++ {
					p, q := a[y*n+2*x], a[y*n+2*x+1]
					tmp[y*n+x] = (p + q) / math.Sqrt2
					tmp[y*n+width/2+x] = (p - q) / math.Sqrt2
				}
			}
			for y := 0; y < height/2; y++ {
				for x := 0; x < width; x++ {
					p, q := tmp[(2*y)*n+x], tmp[(2*y+1)*n+x]
					a[y*n+x] = (p + q) / math.Sqrt2
					a[(height/2+y)*n+x] = (p - q) / math.Sqrt2
				}
			}
			width /= 2
			height /= 2
		}
	} else {
		width, height := n>>levels, n>>levels
		for l := levels - 1; l >= 0; l-- {
			width *= 2
			height *= 2
			for y := 0; y < height; y++ {
				for x := 0; x < width/2; x++ {
					lo, hi := a[y*n+x], a[y*n+width/2+x]
					tmp[y*n+2*x] = (lo + hi) / math.Sqrt2
					tmp[y*n+2*x+1] = (lo - hi) / math.Sqrt2
				}
			}
			for y := 0; y < height/2; y++ {
				for x := 0; x < width; x++ {
					lo, hi := tmp[y*n+x], tmp[(height/2+y)*n+x]
					a[(2*y)*n+x] = (lo + hi) / math.Sqrt2
					a[(2*y+1)*n+x] = (lo - hi) / math.Sqrt2
				}
			}
		}
	}
	return nil
}

// HashImage computes the canonical Haar wHash for size 8, 16, or 32
func HashImage(src image.Image, size int) (Whash, error) {
	if size != 8 && size != 16 && size != 32 {
		return nil, errors.New("whash: size must be 8, 16, or 32")
	}
	pixels, err := GrayLanczos(src, size*2)
	if err != nil {
		return nil, err
	}
	n := size * 2
	coeff := make([]float64, n*n)
	for i, v := range pixels {
		coeff[i] = float64(v) / 255
	}
	maxLevel := bits.Len(uint(n)) - 1
	if err = HaarForward(coeff, n, maxLevel); err != nil {
		return nil, err
	}
	ll := n >> maxLevel
	for y := 0; y < ll; y++ {
		for x := 0; x < ll; x++ {
			coeff[y*n+x] = 0
		}
	}
	if err = HaarInverse(coeff, n, maxLevel); err != nil {
		return nil, err
	}
	if err = HaarForward(coeff, n, 1); err != nil {
		return nil, err
	}
	low := make([]float64, size*size)
	for y := 0; y < size; y++ {
		for x := 0; x < size; x++ {
			v := coeff[y*n+x]
			if math.Abs(v) < 1e-12 {
				v = 0
			}
			low[y*size+x] = v
		}
	}
	return thresholdBits(low), nil
}

func thresholdBits(values []float64) Whash {
	ordered := append([]float64(nil), values...)
	sort.Float64s(ordered)
	median := ordered[len(ordered)/2]
	if len(ordered)%2 == 0 {
		median = (ordered[len(ordered)/2-1] + median) / 2
	}
	out := make(Whash, (len(values)+7)/8)
	for i, v := range values {
		if v > median {
			out[i/8] |= 1 << uint(7-i%8)
		}
	}
	return out
}

// Hamming returns the number of differing bits, or an error for unequal sizes
func Hamming(a, b Whash) (int, error) {
	if len(a) == 0 || len(a) != len(b) {
		return 0, errors.New("whash: hashes must have equal nonzero length")
	}
	d := 0
	for i := range a {
		d += bits.OnesCount8(a[i] ^ b[i])
	}
	return d, nil
}

// Hex returns the canonical lowercase representation
func (h Whash) Hex() string {
	const digits = "0123456789abcdef"
	out := make([]byte, len(h)*2)
	for i, v := range h {
		out[2*i] = digits[v>>4]
		out[2*i+1] = digits[v&15]
	}
	return string(out)
}

// ParseWhash decodes a reference-compatible hexadecimal hash of the given size
func ParseWhash(s string, size int) (Whash, error) {
	if size < 1 || size&(size-1) != 0 || len(s) != size*size/4 {
		return nil, errors.New("whash: invalid hex length or hash size")
	}
	out, err := hex.DecodeString(s)
	if err != nil {
		return nil, err
	}
	return Whash(out), nil
}
