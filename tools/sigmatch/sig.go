package main

// Signature construction ported 1:1 from the Python pipeline
// (smp_step3_match.py):
//   signature: image converted to RGB, resized to 64x64 (Pillow 13's
//     default resize filter is BICUBIC; Go side uses Catmull-Rom, the
//     closest kernel in golang.org/x/image/draw — drift vs the recorded
//     Python distances is measured by the validate command).
//   distance:  mean absolute difference over all signature bytes.
//   shifted_gray_distance: min over shifts dx,dy in [-5,5] of the mean
//     absolute difference of the 64x64 grayscale images over the
//     overlapping region. PIL 'L' conversion uses the ITU-R 601-2
//     integer luma below.
// GIF signatures (per task design): 8 evenly spaced frames, each
// composited with premultiplied alpha (draw.Over onto a transparent
// canvas, honoring frame offsets and disposal), signature taken from
// the premultiplied RGB values at 64x64. GIF-vs-GIF distance is the
// min over frame pairs, mirroring the sticker matchers.

import (
	"bytes"
	"fmt"
	"image"
	"image/gif"
	_ "image/jpeg"
	_ "image/png"
	"math"
	"os"

	"golang.org/x/image/draw"
	_ "golang.org/x/image/webp"
)

const sigSize = 64
const sigBytes = sigSize * sigSize * 3

func luma(r, g, b uint32) uint8 {
	// PIL libImaging integer ITU-R 601-2 luma.
	return uint8((r*19595 + g*38470 + b*7471 + 32768) >> 16)
}

// rawRGB64 returns a 64x64 NRGBA image of the source's RGB channels —
// the PIL convert('RGB').resize(BICUBIC) path, implemented as PIL
// does it: convert to raw RGB bytes, then a separable bicubic
// (Catmull-Rom, a=-0.5, support 2 scaled by the reduction factor)
// resample, horizontal pass then vertical, with the intermediate
// rounded back to bytes. Float64 weights are used where PIL uses
// fixed-point; the residual drift is measured by validate.
func rawRGB64(src image.Image) *image.NRGBA {
	b := src.Bounds()
	w, h := b.Dx(), b.Dy()
	// Convert to raw RGB bytes. Opaque sources go through RGBA
	// (premultiplied == raw when opaque); alpha sources through
	// NRGBA so raw RGB under transparency survives, as in PIL.
	var pix []byte // interleaved RGB, w*h*3
	if op, ok := src.(interface{ Opaque() bool }); ok && op.Opaque() {
		rgba := image.NewRGBA(image.Rect(0, 0, w, h))
		draw.Draw(rgba, rgba.Bounds(), src, b.Min, draw.Src)
		pix = make([]byte, 0, w*h*3)
		for i := 0; i < len(rgba.Pix); i += 4 {
			pix = append(pix, rgba.Pix[i], rgba.Pix[i+1], rgba.Pix[i+2])
		}
	} else {
		nr := image.NewNRGBA(image.Rect(0, 0, w, h))
		draw.Draw(nr, nr.Bounds(), src, b.Min, draw.Src)
		pix = make([]byte, 0, w*h*3)
		for i := 0; i < len(nr.Pix); i += 4 {
			pix = append(pix, nr.Pix[i], nr.Pix[i+1], nr.Pix[i+2])
		}
	}
	small := pilResize(pix, w, h, sigSize, sigSize)
	out := image.NewNRGBA(image.Rect(0, 0, sigSize, sigSize))
	for i := 0; i < sigSize*sigSize; i++ {
		out.Pix[i*4], out.Pix[i*4+1], out.Pix[i*4+2], out.Pix[i*4+3] =
			small[i*3], small[i*3+1], small[i*3+2], 255
	}
	return out
}

func cubicKernel(t float64) float64 {
	const a = -0.5
	t = math.Abs(t)
	switch {
	case t < 1:
		return (a+2)*t*t*t - (a+3)*t*t + 1
	case t < 2:
		return a * (t*t*t - 5*t*t + 8*t - 4)
	}
	return 0
}

type span struct {
	start   int
	weights []float64
}

// resampleSpans precomputes PIL-style filter weights for one axis.
func resampleSpans(in, out int) []span {
	scale := float64(in) / float64(out)
	filterScale := math.Max(1, scale)
	support := 2.0 * filterScale
	spans := make([]span, out)
	for o := 0; o < out; o++ {
		center := (float64(o)+0.5)*scale - 0.5
		lo := int(math.Ceil(center - support))
		hi := int(math.Floor(center + support))
		if lo < 0 {
			lo = 0
		}
		if hi > in-1 {
			hi = in - 1
		}
		w := make([]float64, 0, hi-lo+1)
		sum := 0.0
		for i := lo; i <= hi; i++ {
			v := cubicKernel((float64(i) - center) / filterScale)
			w = append(w, v)
			sum += v
		}
		if sum == 0 {
			sum = 1
		}
		for i := range w {
			w[i] /= sum
		}
		spans[o] = span{start: lo, weights: w}
	}
	return spans
}

// pilResize: separable bicubic resample of interleaved RGB bytes.
func pilResize(pix []byte, w, h, ow, oh int) []byte {
	// horizontal pass: w -> ow
	xs := resampleSpans(w, ow)
	tmp := make([]byte, ow*h*3)
	for y := 0; y < h; y++ {
		rowIn := pix[y*w*3:]
		rowOut := tmp[y*ow*3:]
		for ox, sp := range xs {
			var r, g, bl float64
			for k, wgt := range sp.weights {
				i := (sp.start + k) * 3
				r += float64(rowIn[i]) * wgt
				g += float64(rowIn[i+1]) * wgt
				bl += float64(rowIn[i+2]) * wgt
			}
			o := ox * 3
			rowOut[o] = clampByte(r)
			rowOut[o+1] = clampByte(g)
			rowOut[o+2] = clampByte(bl)
		}
	}
	// vertical pass: h -> oh
	ys := resampleSpans(h, oh)
	out := make([]byte, ow*oh*3)
	for oy, sp := range ys {
		for x := 0; x < ow; x++ {
			var r, g, bl float64
			for k, wgt := range sp.weights {
				i := ((sp.start+k)*ow + x) * 3
				r += float64(tmp[i]) * wgt
				g += float64(tmp[i+1]) * wgt
				bl += float64(tmp[i+2]) * wgt
			}
			o := (oy*ow + x) * 3
			out[o] = clampByte(r)
			out[o+1] = clampByte(g)
			out[o+2] = clampByte(bl)
		}
	}
	return out
}

func clampByte(v float64) byte {
	v = math.Round(v)
	if v < 0 {
		return 0
	}
	if v > 255 {
		return 255
	}
	return byte(v)
}

func sigFromNRGBA(im *image.NRGBA) []byte {
	sig := make([]byte, 0, sigBytes)
	for y := 0; y < sigSize; y++ {
		for x := 0; x < sigSize; x++ {
			i := im.PixOffset(x, y)
			sig = append(sig, im.Pix[i], im.Pix[i+1], im.Pix[i+2])
		}
	}
	return sig
}

func grayFromNRGBA(im *image.NRGBA) []byte {
	g := make([]byte, 0, sigSize*sigSize)
	for y := 0; y < sigSize; y++ {
		for x := 0; x < sigSize; x++ {
			i := im.PixOffset(x, y)
			g = append(g, luma(uint32(im.Pix[i]), uint32(im.Pix[i+1]), uint32(im.Pix[i+2])))
		}
	}
	return g
}

// gray8Of block-averages a 64x64 grayscale image into 8x8 (prefilter).
func gray8Of(gray64 []byte) []byte {
	out := make([]byte, 64)
	for by := 0; by < 8; by++ {
		for bx := 0; bx < 8; bx++ {
			sum := 0
			for y := 0; y < 8; y++ {
				for x := 0; x < 8; x++ {
					sum += int(gray64[(by*8+y)*64+bx*8+x])
				}
			}
			out[by*8+bx] = byte(sum / 64)
		}
	}
	return out
}

type sigSet struct {
	Sig      []byte // 64x64 RGB, frame 0 for GIFs
	Gray64   []byte
	Gray8    []byte
	FrameSig []byte // GIF only: matcherConfig.GIFFrames * sigBytes
	Width    int
	Height   int
	IsGIF    bool
}

func signatureBytes(data []byte) (*sigSet, error) {
	// GIF path: multi-frame compositing.
	if g, err := gif.DecodeAll(bytes.NewReader(data)); err == nil && len(g.Image) > 0 {
		return gifSignature(g)
	}
	img, _, err := image.Decode(bytes.NewReader(data))
	if err != nil {
		return nil, err
	}
	small := rawRGB64(img)
	b := img.Bounds()
	return &sigSet{
		Sig:    sigFromNRGBA(small),
		Gray64: grayFromNRGBA(small),
		Gray8:  gray8Of(grayFromNRGBA(small)),
		Width:  b.Dx(), Height: b.Dy(),
	}, nil
}

func signatureFile(path string) (*sigSet, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return signatureBytes(data)
}

// gifSignature composites frames (premultiplied, draw.Over) and samples
// 8 evenly spaced composited frames.
func gifSignature(g *gif.GIF) (*sigSet, error) {
	w, h := g.Config.Width, g.Config.Height
	if w == 0 || h == 0 {
		b := g.Image[0].Bounds()
		w, h = b.Dx(), b.Dy()
	}
	canvas := image.NewRGBA(image.Rect(0, 0, w, h))
	n := len(g.Image)
	// sample targets: 8 evenly spaced frame indices (streaming — only
	// sampled frames are snapshotted; a long GIF's full frame stack
	// would be gigabytes).
	targets := map[int]int{} // frame index -> sample slot
	for s := 0; s < matcherConfig.GIFFrames; s++ {
		idx := 0
		if n > 1 {
			idx = int(math.Round(float64(s) * float64(n-1) / float64(matcherConfig.GIFFrames-1)))
		}
		if _, dup := targets[idx]; !dup {
			targets[idx] = s
		}
	}
	sampled := map[int]*image.RGBA{}
	var saved *image.RGBA
	for i, frame := range g.Image {
		if i > 0 {
			switch g.Disposal[i-1] {
			case gif.DisposalBackground:
				// clear previous frame's rect to transparent
				prev := g.Image[i-1].Bounds()
				draw.Draw(canvas, prev, image.Transparent, image.Point{}, draw.Src)
			case gif.DisposalPrevious:
				if saved != nil {
					copy(canvas.Pix, saved.Pix)
				}
			}
		}
		if g.Disposal[i] == gif.DisposalPrevious {
			saved = image.NewRGBA(canvas.Bounds())
			copy(saved.Pix, canvas.Pix)
		}
		draw.Draw(canvas, frame.Bounds(), frame, frame.Bounds().Min, draw.Over)
		if _, want := targets[i]; want {
			snap := image.NewRGBA(canvas.Bounds())
			copy(snap.Pix, canvas.Pix)
			sampled[i] = snap
		}
	}
	frames := make([]byte, 0, matcherConfig.GIFFrames*sigBytes)
	var first *sigSet
	for s := 0; s < matcherConfig.GIFFrames; s++ {
		idx := 0
		if n > 1 {
			idx = int(math.Round(float64(s) * float64(n-1) / float64(matcherConfig.GIFFrames-1)))
		}
		small := premultRGB64(sampled[idx])
		if s == 0 {
			gray := grayFromNRGBA(small)
			first = &sigSet{Sig: sigFromNRGBA(small), Gray64: gray, Gray8: gray8Of(gray),
				Width: w, Height: h, IsGIF: true}
		}
		frames = append(frames, sigFromNRGBA(small)...)
	}
	first.FrameSig = frames
	return first, nil
}

// premultRGB64 scales a premultiplied RGBA image to 64x64 keeping the
// premultiplied channel values (alpha dropped) — the premultiplied-RGBA
// signature for one GIF frame.
func premultRGB64(src *image.RGBA) *image.NRGBA {
	out := image.NewRGBA(image.Rect(0, 0, sigSize, sigSize))
	draw.CatmullRom.Scale(out, out.Bounds(), src, src.Bounds(), draw.Src, nil)
	n := image.NewNRGBA(image.Rect(0, 0, sigSize, sigSize))
	for y := 0; y < sigSize; y++ {
		for x := 0; x < sigSize; x++ {
			i := out.PixOffset(x, y)
			j := n.PixOffset(x, y)
			n.Pix[j], n.Pix[j+1], n.Pix[j+2], n.Pix[j+3] = out.Pix[i], out.Pix[i+1], out.Pix[i+2], 255
		}
	}
	return n
}

// distance: mean absolute difference over signature bytes (Python:
// round(sum(abs)/len, 3)).
func distance(a, b []byte) float64 {
	if len(a) != len(b) || len(a) == 0 {
		return math.NaN()
	}
	sum := 0
	for i := range a {
		d := int(a[i]) - int(b[i])
		if d < 0 {
			d = -d
		}
		sum += d
	}
	return math.Round(float64(sum)/float64(len(a))*1000) / 1000
}

// frameDistance: min over frame pairs when both sides carry frame sigs;
// GIF vs still compares the still against every sampled frame.
func frameDistance(a, b *imageRow) float64 {
	if len(a.FrameSig) > 0 && len(b.FrameSig) > 0 {
		best := math.Inf(1)
		for i := 0; i+sigBytes <= len(a.FrameSig); i += sigBytes {
			for j := 0; j+sigBytes <= len(b.FrameSig); j += sigBytes {
				if d := distance(a.FrameSig[i:i+sigBytes], b.FrameSig[j:j+sigBytes]); d < best {
					best = d
				}
			}
		}
		return best
	}
	if len(a.FrameSig) > 0 {
		best := math.Inf(1)
		for i := 0; i+sigBytes <= len(a.FrameSig); i += sigBytes {
			if d := distance(a.FrameSig[i:i+sigBytes], b.Sig); d < best {
				best = d
			}
		}
		return best
	}
	if len(b.FrameSig) > 0 {
		return frameDistance(b, a)
	}
	return distance(a.Sig, b.Sig)
}

// shiftedGrayDistance compares grayscale signatures across small shifts.
func shiftedGrayDistance(a, b []byte) float64 {
	if len(a) != sigSize*sigSize || len(b) != sigSize*sigSize {
		return math.NaN()
	}
	best := math.Inf(1)
	shift := postsConfig.Match.MaximumShift
	for dx := -shift; dx <= shift; dx++ {
		for dy := -shift; dy <= shift; dy++ {
			tot, n := 0, 0
			for y := 0; y < 64; y++ {
				for x := 0; x < 64; x++ {
					x2, y2 := x+dx, y+dy
					if x2 >= 0 && x2 < 64 && y2 >= 0 && y2 < 64 {
						d := int(a[y*64+x]) - int(b[y2*64+x2])
						if d < 0 {
							d = -d
						}
						tot += d
						n++
					}
				}
			}
			if d := float64(tot) / float64(n); d < best {
				best = d
			}
		}
	}
	return math.Round(best*100) / 100
}

var _ = fmt.Sprintf
