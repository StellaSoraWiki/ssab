package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image"
	"image/draw"
	"image/gif"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"io/fs"
	"math"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

type calibrationPair struct {
	Corpus    string          `json:"corpus"`
	ID        string          `json:"id"`
	A         string          `json:"a"`
	B         string          `json:"b"`
	Same      bool            `json:"same_artwork"`
	Distance  *int            `json:"distance,omitempty"`
	Distances map[int]float64 `json:"distances,omitempty"`
	Status    string          `json:"status"`
}

type calibrationSlice struct {
	Corpus            string   `json:"corpus"`
	HashSize          int      `json:"hash_size"`
	Pairs             int      `json:"pairs"`
	Positive          int      `json:"confirmed_matches"`
	Negative          int      `json:"different_artwork_pairs"`
	Missing           []string `json:"missing_assets"`
	BestThresholdBits int      `json:"best_threshold_bits"`
	FalsePositives    int      `json:"false_positives"`
	LostMatches       int      `json:"lost_matches"`
	GatePass          bool     `json:"gate_pass"`
	Unresolved        int      `json:"unresolved_cases"`
}

type calibrationReport struct {
	HashSizes        []int              `json:"hash_sizes"`
	MediaDir         string             `json:"media_dir"`
	Manifest         string             `json:"manifest,omitempty"`
	Slices           []calibrationSlice `json:"slices"`
	Pairs            []calibrationPair  `json:"pairs"`
	GatePass         bool               `json:"gate_pass"`
	SelectedHashSize int                `json:"selected_hash_size,omitempty"`
}

type mediaManifest map[string]string

func cmdCalibrate(args []string) error {
	fs := flag.NewFlagSet("calibrate", flag.ContinueOnError)
	mediaDir := fs.String("media-dir", "", "directory containing already-downloaded media")
	manifestPath := fs.String("manifest", "", "optional JSON object mapping URL or inventory name to local path")
	reportPath := fs.String("report", "", "write JSON report to this path (default stdout)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *mediaDir == "" {
		return errors.New("calibrate: --media-dir is required; network retrieval is disabled")
	}
	manifest := mediaManifest{}
	if *manifestPath != "" {
		b, err := os.ReadFile(*manifestPath)
		if err != nil {
			return err
		}
		if err := json.Unmarshal(b, &manifest); err != nil {
			return fmt.Errorf("manifest: %w", err)
		}
	}
	lookup, err := indexMedia(*mediaDir)
	if err != nil {
		return err
	}
	resolve := func(key string) string {
		if p := manifest[key]; p != "" {
			if !filepath.IsAbs(p) {
				p = filepath.Join(filepath.Dir(*manifestPath), p)
			}
			if isFile(p) {
				return p
			}
		}
		name := key
		if u, e := url.Parse(key); e == nil && u.Path != "" {
			name = filepath.Base(u.Path)
		}
		name = filepath.Base(strings.TrimPrefix(name, "File:"))
		return lookup[strings.ToLower(name)]
	}
	rep := calibrationReport{HashSizes: []int{8, 16, 32}, MediaDir: *mediaDir, Manifest: *manifestPath}
	for _, source := range []struct{ name, corpus string }{{"smp_match.json", "Social Media Posts"}, {"odyssey_match.json", "Stella Odyssey"}, {"cn_match.json", "CN"}} {
		pairs, err := recordedPairs(source.name, source.corpus)
		if err != nil {
			return err
		}
		rep.Pairs = append(rep.Pairs, pairs...)
	}
	stickerPairs, err := stickerPairs()
	if err != nil {
		return err
	}
	rep.Pairs = append(rep.Pairs, stickerPairs...)
	resolved := make([][2]string, len(rep.Pairs))
	for i := range rep.Pairs {
		resolved[i] = [2]string{resolve(rep.Pairs[i].A), resolve(rep.Pairs[i].B)}
		if rep.Pairs[i].Status != "" {
			continue
		}
		if resolved[i][0] == "" || resolved[i][1] == "" {
			rep.Pairs[i].Status = "missing"
			continue
		}
		rep.Pairs[i].Distances = map[int]float64{}
		for _, size := range rep.HashSizes {
			d, e := pairHashDistance(resolved[i][0], resolved[i][1], size)
			if e != nil {
				rep.Pairs[i].Status = "decode_error"
				break
			}
			rep.Pairs[i].Distances[size] = d
			if size == 8 {
				v := int(math.Round(d))
				rep.Pairs[i].Distance = &v
				rep.Pairs[i].Status = "ok"
			}
		}
	}
	// GIF pairs are reported as their own slice as well as in their parent
	// corpus. The manifest may point to local animated media files.
	originalPairCount := len(rep.Pairs)
	for i := 0; i < originalPairCount; i++ {
		pair := rep.Pairs[i]
		if isGIFInput(resolved[i][0]) || isGIFInput(resolved[i][1]) {
			pair.Corpus = "GIFs"
			rep.Pairs = append(rep.Pairs, pair)
			resolved = append(resolved, resolved[i])
		}
	}
	for _, corpus := range []string{"Social Media Posts", "Stella Odyssey", "CN", "Stickers", "GIFs"} {
		for _, hashSize := range rep.HashSizes {
			var sl calibrationSlice
			sl.Corpus = corpus
			sl.HashSize = hashSize
			missing := map[string]bool{}
			var vals []calibrationMeasurement
			for i := range rep.Pairs {
				p := &rep.Pairs[i]
				if p.Corpus != corpus {
					continue
				}
				sl.Pairs++
				if p.Status != "ok" {
					sl.Unresolved++
					if resolved[i][0] == "" || p.Status == "decode_error" {
						missing[missingAssetName(p.A, p.ID, "preview")] = true
					}
					if resolved[i][1] == "" || p.Status == "decode_error" {
						missing[missingAssetName(p.B, p.ID, "media")] = true
					}
					continue
				}
				if p.Same {
					sl.Positive++
				} else {
					sl.Negative++
				}
				distance, ok := p.Distances[hashSize]
				if !ok {
					continue
				}
				vals = append(vals, calibrationMeasurement{p.Same, distance})
			}
			for f := range missing {
				sl.Missing = append(sl.Missing, f)
			}
			sort.Strings(sl.Missing)
			// Size 8 is the report's detailed baseline. Larger sizes are swept and
			// summarized as additional corpus rows.
			chosen, falseAtChosen, lostAtChosen := chooseThreshold(vals, hashSize)
			sl.BestThresholdBits = chosen
			sl.FalsePositives, sl.LostMatches = falseAtChosen, lostAtChosen
			sl.GatePass = len(sl.Missing) == 0 && sl.Unresolved == 0 && sl.Pairs > 0 && sl.Positive > 0 && sl.Negative > 0 && chosen >= 0 && falseAtChosen == 0 && lostAtChosen == 0
			rep.Slices = append(rep.Slices, sl)
		}
	}
	rep.SelectedHashSize = passingHashSize(rep.Slices, rep.HashSizes, []string{"Social Media Posts", "Stella Odyssey", "CN", "Stickers", "GIFs"})
	rep.GatePass = rep.SelectedHashSize != 0
	data, err := json.MarshalIndent(rep, "", "  ")
	if err != nil {
		return err
	}
	if *reportPath != "" {
		if err := os.WriteFile(*reportPath, append(data, '\n'), 0644); err != nil {
			return err
		}
	} else {
		fmt.Println(string(data))
	}
	if !rep.GatePass {
		return errors.New("calibration gate failed: missing or unresolved assets, insufficient positive/negative coverage, or no single hash size passes every corpus")
	}
	return nil
}

func missingAssetName(asset, pairID, role string) string {
	if asset != "" {
		return asset
	}
	return "<missing " + role + " for " + pairID + ">"
}

func passingHashSize(slices []calibrationSlice, sizes []int, corpora []string) int {
	for _, size := range sizes {
		passes := true
		for _, corpus := range corpora {
			found := false
			for _, sl := range slices {
				if sl.HashSize == size && sl.Corpus == corpus {
					found = true
					passes = passes && sl.GatePass
				}
			}
			passes = passes && found
		}
		if passes {
			return size
		}
	}
	return 0
}

type calibrationMeasurement struct {
	same bool
	dist float64
}

func chooseThreshold(vals []calibrationMeasurement, size int) (threshold, falsePositives, lostMatches int) {
	threshold, bestErrors := -1, int(^uint(0)>>1)
	for t := 0; t <= size*size; t++ {
		fp, lost := 0, 0
		for _, v := range vals {
			if v.same && v.dist > float64(t) {
				lost++
			}
			if !v.same && v.dist <= float64(t) {
				fp++
			}
		}
		if fp == 0 && lost == 0 {
			return t, 0, 0
		}
		errors := fp + lost
		if errors < bestErrors || errors == bestErrors && fp < falsePositives {
			threshold, falsePositives, lostMatches, bestErrors = t, fp, lost, errors
		}
	}
	return
}

func isGIFInput(path string) bool {
	if path == "" {
		return false
	}
	f, err := os.Open(path)
	if err != nil {
		return false
	}
	defer f.Close()
	var header [6]byte
	if _, err := io.ReadFull(f, header[:]); err != nil {
		return false
	}
	return string(header[:]) == "GIF87a" || string(header[:]) == "GIF89a"
}

func isFile(path string) bool { st, err := os.Stat(path); return err == nil && !st.IsDir() }

func indexMedia(root string) (map[string]string, error) {
	out := map[string]string{}
	duplicates := map[string]bool{}
	err := filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if !d.IsDir() {
			name := strings.ToLower(filepath.Base(path))
			if _, exists := out[name]; exists {
				duplicates[name] = true
			} else {
				out[name] = path
			}
		}
		return nil
	})
	for name := range duplicates {
		out[name] = ""
	}
	return out, err
}

func hashFile(path string, size int) (Whash, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	im, _, err := image.Decode(f)
	if err != nil {
		return nil, err
	}
	return HashImage(im, size)
}

func pairHashDistance(pathA, pathB string, size int) (float64, error) {
	a, err := hashFileFrames(pathA, size)
	if err != nil {
		return 0, err
	}
	b, err := hashFileFrames(pathB, size)
	if err != nil {
		return 0, err
	}
	frames := max(len(a), len(b))
	total := 0
	for i := 0; i < frames; i++ {
		d, err := Hamming(a[min(i, len(a)-1)], b[min(i, len(b)-1)])
		if err != nil {
			return 0, err
		}
		total += d
	}
	return float64(total) / float64(frames), nil
}

func hashFileFrames(path string, size int) ([]Whash, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	g, gifErr := gif.DecodeAll(bytes.NewReader(data))
	if gifErr != nil || len(g.Image) == 0 {
		im, _, err := image.Decode(bytes.NewReader(data))
		if err != nil {
			return nil, err
		}
		h, err := HashImage(im, size)
		return []Whash{h}, err
	}
	w, h := g.Config.Width, g.Config.Height
	if w == 0 || h == 0 {
		b := g.Image[0].Bounds()
		w, h = b.Dx(), b.Dy()
	}
	canvas := image.NewRGBA(image.Rect(0, 0, w, h))
	indices := make([]int, 8)
	targets := map[int]bool{}
	for slot := range indices {
		idx := 0
		if len(g.Image) > 1 {
			idx = int(math.Round(float64(slot) * float64(len(g.Image)-1) / 7))
		}
		indices[slot] = idx
		targets[idx] = true
	}
	sampled := map[int]*image.RGBA{}
	var saved *image.RGBA
	for i, frame := range g.Image {
		if i > 0 {
			switch g.Disposal[i-1] {
			case gif.DisposalBackground:
				draw.Draw(canvas, g.Image[i-1].Bounds(), image.Transparent, image.Point{}, draw.Src)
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
		if targets[i] {
			snap := image.NewRGBA(canvas.Bounds())
			copy(snap.Pix, canvas.Pix)
			sampled[i] = snap
		}
	}
	out := make([]Whash, 8)
	for slot, idx := range indices {
		out[slot], err = HashImage(sampled[idx], size)
		if err != nil {
			return nil, err
		}
	}
	return out, nil
}

func recordedPairs(filename, corpus string) ([]calibrationPair, error) {
	b, err := readRecord("baseline/" + filename)
	if err != nil {
		return nil, err
	}
	return parseRecordedPairs(b, corpus, recordedMediaByPostID())
}

func parseRecordedPairs(b []byte, corpus string, assets map[string]string) ([]calibrationPair, error) {
	var doc struct {
		Rows []map[string]json.RawMessage `json:"rows"`
	}
	if err := json.Unmarshal(b, &doc); err != nil {
		return nil, err
	}
	var out []calibrationPair
	for _, row := range doc.Rows {
		var preview string
		_ = json.Unmarshal(row["preview_file"], &preview)
		id := preview
		if id == "" {
			id = "row-without-preview"
		}
		for _, lang := range []string{"en", "jp", "kr", "cn"} {
			raw := row[lang]
			if len(raw) == 0 || string(raw) == "null" {
				continue
			}
			var v struct {
				PostID     *string  `json:"post_id"`
				ImageURL   string   `json:"image_url"`
				Images     []string `json:"images"`
				ImageIndex int      `json:"image_index"`
				Confidence string   `json:"confidence"`
				Candidates []struct {
					PostID     string `json:"post_id"`
					ImageIndex int    `json:"image_index"`
				} `json:"candidates"`
			}
			if json.Unmarshal(raw, &v) != nil {
				out = append(out, calibrationPair{Corpus: corpus, ID: id + "/" + lang, A: preview, Status: "unresolved_invalid_verdict"})
				continue
			}
			media := verdictMedia(v.ImageURL, v.Images, v.ImageIndex)
			confirmed := v.PostID != nil && (v.Confidence == "high" || v.Confidence == "medium")
			if confirmed {
				pair := calibrationPair{Corpus: corpus, ID: id + "/" + lang, A: preview, B: media, Same: true}
				if preview == "" || media == "" {
					pair.Status = "unresolved_confirmed"
				}
				out = append(out, pair)
			}
			if v.Confidence == "rejected" {
				for n, c := range v.Candidates {
					candidateMedia := assets[fmt.Sprintf("%s/%d", c.PostID, c.ImageIndex)]
					pair := calibrationPair{Corpus: corpus, ID: fmt.Sprintf("%s/%s/rejected-candidate-%d", id, lang, n), A: preview, B: candidateMedia, Same: false}
					if preview == "" || candidateMedia == "" {
						pair.Status = "unresolved_rejected_candidate"
					}
					out = append(out, pair)
				}
			} else if !confirmed {
				out = append(out, calibrationPair{Corpus: corpus, ID: id + "/" + lang, A: preview, Status: "unresolved_verdict_" + v.Confidence})
			}
		}
	}
	return out, nil
}

func verdictMedia(imageURL string, images []string, index int) string {
	if imageURL != "" {
		return imageURL
	}
	if index >= 0 && index < len(images) {
		return images[index]
	}
	return ""
}

func recordedMediaByPostID() map[string]string {
	out := map[string]string{}
	for _, name := range []string{"smp_posts_timeline_EN.json", "smp_posts_timeline_JP.json", "smp_posts_timeline_KR.json", "smp_posts_windows_EN.json", "smp_posts_windows_JP.json", "smp_posts_windows_KR.json", "smp_posts_extra_JP.json", "smp_posts_direct_EN.json", "smp_posts_extra_KR.json", "smp_posts_search.json", "odyssey_posts.json", "cn_posts_bilibili.json"} {
		posts, err := loadPostPool(name)
		if err != nil {
			continue
		}
		for _, p := range posts {
			for i, image := range p.Images {
				out[fmt.Sprintf("%s/%d", p.ID, i)] = image
			}
		}
	}
	return out
}

var languageToken = regexp.MustCompile(`(?i)\b(CN|EN|JP|KR)\b`)

func stickerPairs() ([]calibrationPair, error) {
	b, err := readRecord("stickers_inventory.json")
	if err != nil {
		root, rootErr := findRepoRoot()
		if rootErr != nil {
			return nil, rootErr
		}
		b, err = os.ReadFile(filepath.Join(root, "data", "stickers_inventory.json"))
		if err != nil {
			return nil, err
		}
	}
	var inv struct {
		InCategory []string `json:"in_category"`
	}
	if err := json.Unmarshal(b, &inv); err != nil {
		return nil, err
	}
	groups := map[string][]string{}
	for _, item := range inv.InCategory {
		name := strings.TrimPrefix(item, "File:")
		stem := strings.TrimSuffix(name, filepath.Ext(name))
		key := languageToken.ReplaceAllString(stem, "LANG")
		groups[key] = append(groups[key], name)
	}
	var out []calibrationPair
	keys := make([]string, 0, len(groups))
	for key := range groups {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		names := groups[key]
		if len(names) < 2 {
			continue
		}
		sort.Strings(names)
		for i := 0; i < len(names); i++ {
			for j := i + 1; j < len(names); j++ {
				if names[i] == names[j] {
					continue
				}
				out = append(out, calibrationPair{Corpus: "Stickers", ID: key + "/" + filepath.Base(names[i]) + "/" + filepath.Base(names[j]), A: names[i], B: names[j], Same: true})
			}
		}
	}
	// A bounded deterministic sample provides different-artwork coverage
	// without expanding every cross-product of inventory groups.
	for i := 0; i+1 < len(keys); i++ {
		a, b := groups[keys[i]], groups[keys[i+1]]
		sort.Strings(a)
		sort.Strings(b)
		out = append(out, calibrationPair{Corpus: "Stickers", ID: "different/" + keys[i] + "/" + keys[i+1], A: a[0], B: b[0], Same: false})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out, nil
}
