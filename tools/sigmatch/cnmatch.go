package main

// cnmatch: full CN (Bilibili) match for all Social Media Posts and
// Stella Odyssey rows. A 1:1 port of scripts/cn_step3_match_prep.py
// onto this engine (the Python file is documentation; it is not run):
//   - reference = the row's EN post image (or EN video frame);
//   - rows with a table CN link are anchored: the linked post is
//     image-verified (d <= 30, or d <= 45 with shifted-gray <= 38);
//     a failed anchor is flagged, never silently overridden;
//   - otherwise a +/-72h window pass over header-compatible CN posts
//     with the CN acceptance rules (ambiguous only when margin < 3
//     AND best > 20), a header-conflict guard, and a whole-pool
//     fallback scan for bundle/catch-up posts;
//   - series comes from the CN post's own header line.
// Writes data/cn_match.json in the prep script's schema. Read-only
// with respect to the wiki. Runs the validation gate first and
// refuses to proceed if it fails.

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"regexp"
	"sort"
	"strings"
)

var headerRe = regexp.MustCompile(`✧\s*([^丨|]+?)\s*[丨|]`)
var opusRe = regexp.MustCompile(`opus/(\d+)`)

func cnHeader(text string) (string, string, bool) {
	lines := strings.Split(text, "\n")
	if len(lines) > 3 {
		lines = lines[:3]
	}
	for _, ln := range lines {
		if m := headerRe.FindStringSubmatch(ln); m != nil {
			name := strings.TrimSpace(m[1])
			if s, ok := postsConfig.CNHeaderSeries[name]; ok {
				return name, s, true
			}
			return name, "OTHER:" + name, true
		}
	}
	return "", "", false
}

// headerCompatible: 0 = incompatible, 1 = compatible, 2 = unknown.
func headerCompatible(cnSeries string, has bool, rowSeries string) int {
	if !has {
		return 2
	}
	if cnSeries == "NOVA" {
		if rowSeries == "Nova Doodles" || rowSeries == "Nova Manga" {
			return 1
		}
		return 0
	}
	if cnSeries == rowSeries {
		return 1
	}
	return 0
}

type cnPost struct {
	post
	Header       string
	HeaderSeries string
	HasHeader    bool
	imgs         []*imageRow // from the store, by image index
}

type cnCand struct {
	p     *cnPost
	dist  float64
	imgIx int
	delta int64 // seconds
}

func cmdCNMatch(args []string) error {
	db, err := openStore()
	if err != nil {
		return err
	}
	defer db.Close()
	return cnMatch(db)
}

func loadJSONFile(name string, v any) error {
	data, err := os.ReadFile(dataPath(name))
	if err != nil {
		return err
	}
	return json.Unmarshal(data, v)
}

func cnMatch(db *sql.DB) error {
	// validation gate
	rep, err := runValidate(db)
	if err != nil {
		return err
	}
	if len(rep.Disagreements) > 0 {
		return fmt.Errorf("validation gate FAILED (%d disagreements); cnmatch refused", len(rep.Disagreements))
	}
	fmt.Printf("validation gate passed: %d pairs, %d agreements\n", rep.PairsChecked, rep.Agreements)

	// CN pool (text/headers) + stored images
	var cnWrap struct {
		CN []post `json:"CN"`
	}
	if err := loadJSONFile("cn_posts_bilibili.json", &cnWrap); err != nil {
		return err
	}
	var pool []*cnPost
	byID := map[string]*cnPost{}
	for _, p := range cnWrap.CN {
		cp := &cnPost{post: p}
		cp.Header, cp.HeaderSeries, cp.HasHeader = cnHeader(p.Text)
		rows, err := db.Query(`SELECT `+rowCols+` FROM images WHERE corpus='CN' AND post_id=? AND kind IN ('image','gif') ORDER BY image_index`, p.ID)
		if err != nil {
			return err
		}
		for rows.Next() {
			r, err := scanRow(rows)
			if err == nil {
				cp.imgs = append(cp.imgs, r)
			}
		}
		rows.Close()
		pool = append(pool, cp)
		byID[p.ID] = cp
	}
	fmt.Printf("cn pool: %d posts, %d with stored images\n", len(pool), func() int {
		n := 0
		for _, p := range pool {
			if len(p.imgs) > 0 {
				n++
			}
		}
		return n
	}())

	// work list
	type workItem struct {
		RowID, Page, Section, Series, Title, PreviewFile string
		IsVideo                                          bool
		EN                                               *mEntry
		ENImages                                         []string
		ENVideos                                         []string
		TableCN                                          string
	}
	var work []workItem
	var smpRows []struct {
		RowID       string            `json:"row_id"`
		Section     string            `json:"section"`
		Title       string            `json:"title"`
		PreviewFile string            `json:"preview_file"`
		Links       map[string]string `json:"links"`
	}
	if err := loadJSONFile("smp_rows.json", &smpRows); err != nil {
		return err
	}
	var smpMatch struct {
		Rows []struct {
			RowID   string  `json:"row_id"`
			Series  string  `json:"series"`
			IsVideo bool    `json:"is_video"`
			EN      *mEntry `json:"en"`
		} `json:"rows"`
	}
	if err := loadJSONFile("smp_match.json", &smpMatch); err != nil {
		return err
	}
	smpByID := map[string]int{}
	for i, r := range smpMatch.Rows {
		smpByID[r.RowID] = i
	}
	// EN entries in smp_match carry images/videos only in the raw JSON;
	// re-read them loosely.
	var smpMatchRaw struct {
		Rows []struct {
			RowID string `json:"row_id"`
			EN    struct {
				Images []string `json:"images"`
				Videos []string `json:"videos"`
			} `json:"en"`
		} `json:"rows"`
	}
	if err := loadJSONFile("smp_match.json", &smpMatchRaw); err != nil {
		return err
	}
	smpRawByID := map[string]int{}
	for i, r := range smpMatchRaw.Rows {
		smpRawByID[r.RowID] = i
	}
	for _, r := range smpRows {
		mi, ok := smpByID[r.RowID]
		if !ok {
			continue
		}
		m := smpMatch.Rows[mi]
		wi := workItem{RowID: r.RowID, Page: "Social Media Posts", Section: r.Section,
			Series: m.Series, Title: r.Title, PreviewFile: r.PreviewFile,
			IsVideo: m.IsVideo, EN: m.EN, TableCN: r.Links["CN"]}
		if ri, ok := smpRawByID[r.RowID]; ok {
			wi.ENImages = smpMatchRaw.Rows[ri].EN.Images
			wi.ENVideos = smpMatchRaw.Rows[ri].EN.Videos
		}
		work = append(work, wi)
	}
	var odyRows []struct {
		Episode     json.RawMessage   `json:"episode"`
		Title       string            `json:"title"`
		PreviewFile string            `json:"preview_file"`
		Links       map[string]string `json:"links"`
	}
	if err := loadJSONFile("odyssey_rows.json", &odyRows); err != nil {
		return err
	}
	var odyMatch struct {
		Rows []mRow `json:"rows"`
	}
	if err := loadJSONFile("odyssey_match.json", &odyMatch); err != nil {
		return err
	}
	for i, r := range odyRows {
		if i >= len(odyMatch.Rows) {
			break
		}
		ep := strings.Trim(string(r.Episode), `"`)
		work = append(work, workItem{
			RowID: "Stella Odyssey#" + ep, Page: "Stella Odyssey",
			Section: "Stella Odyssey", Series: "Stella Odyssey",
			Title: r.Title, PreviewFile: r.PreviewFile, IsVideo: false,
			EN: odyMatch.Rows[i].EN, TableCN: r.Links["CN"]})
	}
	fmt.Printf("cn work list: %d rows\n", len(work))

	windowMs := int64(postsConfig.Match.WindowHours * 3600 * 1000)
	var rowsOut []map[string]any
	var exceptions []map[string]any

	refFor := func(w workItem) *imageRow {
		if w.EN == nil || w.EN.PostID == nil {
			return nil
		}
		if w.IsVideo {
			return byPostImage(db, "", *w.EN.PostID, 0, "video")
		}
		idx := 0
		if w.EN.ImageIndex != nil {
			idx = *w.EN.ImageIndex
		}
		if r := postRow(db, *w.EN.PostID, idx); r != nil {
			return r
		}
		return nil
	}
	distTo := func(ref *imageRow, cp *cnPost) (float64, int) {
		best := math.Inf(1)
		bi := 0
		for _, im := range cp.imgs {
			if d := frameDistance(ref, im); d < best {
				best, bi = d, im.ImageIndex
			}
		}
		return best, bi
	}
	shiftedTo := func(ref *imageRow, cp *cnPost) float64 {
		best := math.Inf(1)
		for _, im := range cp.imgs {
			if sd := shiftedGrayDistance(ref.Gray64, im.Gray64); sd < best {
				best = sd
			}
		}
		return best
	}
	candList := func(ref *imageRow, enTS int64, posts []*cnPost) []cnCand {
		var out []cnCand
		for _, p := range posts {
			if len(p.imgs) == 0 {
				continue
			}
			d, bi := distTo(ref, p)
			out = append(out, cnCand{p: p, dist: d, imgIx: bi,
				delta: (p.TSms - enTS) / 1000})
		}
		sort.Slice(out, func(i, j int) bool { return out[i].dist < out[j].dist })
		return out
	}
	candRecs := func(cands []cnCand, n int) []map[string]any {
		var out []map[string]any
		for i, c := range cands {
			if i >= n {
				break
			}
			hs := any(nil)
			if c.p.HasHeader {
				hs = c.p.HeaderSeries
			}
			out = append(out, map[string]any{
				"post_id": c.p.ID, "distance": c.dist,
				"delta_seconds": c.delta, "image_index": c.imgIx,
				"header_series": hs})
		}
		return out
	}

	for _, w := range work {
		rec := map[string]any{
			"row_id": w.RowID, "page": w.Page, "section": w.Section,
			"series": w.Series, "title": w.Title, "preview_file": w.PreviewFile,
			"is_video": w.IsVideo, "table_cn_link": nil, "cn": nil, "notes": []string{},
		}
		if w.TableCN != "" {
			rec["table_cn_link"] = w.TableCN
		}
		notes := []string{}
		var enTS int64
		if w.EN != nil && w.EN.TSms != nil {
			enTS = *w.EN.TSms
			rec["en"] = map[string]any{"post_id": *w.EN.PostID, "date_utc": "",
				"timestamp_ms": enTS, "image_index": w.EN.ImageIndex}
		}
		ref := refFor(w)
		if ref == nil {
			rec["status"] = "error"
			notes = append(notes, "reference image not in signature store")
			rec["notes"] = notes
			rowsOut = append(rowsOut, rec)
			continue
		}
		fillCN := func(c cnCand, conf, how string, shifted *float64) {
			e := map[string]any{
				"post_id": c.p.ID, "url": c.p.URL, "date_utc": c.p.DateUTC,
				"timestamp_ms": c.p.TSms, "delta_seconds": c.delta,
				"confidence": conf, "how": how, "distance": c.dist,
				"image_index": c.imgIx, "images": c.p.Images, "text": c.p.Text,
				"header": nil, "header_series": nil,
			}
			if c.imgIx < len(c.p.Images) {
				e["image_url"] = c.p.Images[c.imgIx]
			}
			if c.p.HasHeader {
				e["header"] = c.p.Header
				e["header_series"] = c.p.HeaderSeries
			}
			if shifted != nil {
				e["shifted_distance"] = *shifted
			}
			rec["cn"] = e
			rec["status"] = "matched"
		}
		status := ""
		// ---- anchor pass
		anchorID := ""
		if w.TableCN != "" {
			if m := opusRe.FindStringSubmatch(w.TableCN); m != nil {
				anchorID = m[1]
			}
		}
		if anchorID != "" {
			ap, inPool := byID[anchorID]
			if inPool && len(ap.imgs) > 0 {
				d, bi := distTo(ref, ap)
				entry := cnCand{p: ap, dist: d, imgIx: bi, delta: (ap.TSms - enTS) / 1000}
				rec["candidates"] = candRecs([]cnCand{entry}, 3)
				var shifted *float64
				verified := d <= postsConfig.Match.MediumDistance
				if !verified && d <= postsConfig.Match.RescueDistance {
					sd := shiftedTo(ref, ap)
					shifted = &sd
					verified = sd <= postsConfig.Match.ShiftedDistance
				}
				if verified {
					conf := "medium"
					if d <= postsConfig.Match.HighDistance {
						conf = "high"
					}
					fillCN(entry, conf, "table link, image-verified", shifted)
					status = "matched"
				} else {
					status = "anchor_unverified"
					note := fmt.Sprintf("table CN link %s failed image verification (distance %.3f, shifted %v); link NOT trusted",
						anchorID, d, ptrOrNil(shifted))
					notes = append(notes, note)
					exceptions = append(exceptions, map[string]any{
						"row_id": w.RowID, "kind": "table_link_mismatch", "detail": note})
					var window []*cnPost
					for _, p := range pool {
						if abs64(p.TSms-enTS) <= windowMs && p.ID != anchorID {
							window = append(window, p)
						}
					}
					alt := candList(ref, enTS, window)
					rec["fallback_candidates"] = candRecs(alt, 3)
					if len(alt) > 0 && alt[0].dist <= postsConfig.Match.HighDistance {
						notes = append(notes, fmt.Sprintf(
							"strong alternative in window: %s distance %.3f (image index %d)",
							alt[0].p.ID, alt[0].dist, alt[0].imgIx))
					}
				}
			} else {
				status = "anchor_unverified"
				note := fmt.Sprintf("table CN link %s not in pool", anchorID)
				notes = append(notes, note)
				exceptions = append(exceptions, map[string]any{
					"row_id": w.RowID, "kind": "table_link_not_in_pool", "detail": note})
			}
		}
		// ---- window + fallback pass
		if status != "matched" && status != "anchor_unverified" {
			var window, compat, incompat []*cnPost
			for _, p := range pool {
				if abs64(p.TSms-enTS) <= windowMs {
					window = append(window, p)
					if headerCompatible(p.HeaderSeries, p.HasHeader, w.Series) != 0 {
						compat = append(compat, p)
					} else {
						incompat = append(incompat, p)
					}
				}
			}
			_ = window
			cands := candList(ref, enTS, compat)
			rec["candidates"] = candRecs(cands, 3)
			var incompatBest *cnCand
			if len(incompat) > 0 {
				if ic := candList(ref, enTS, incompat); len(ic) > 0 {
					incompatBest = &ic[0]
				}
			}
			// CN apply_rules
			wStatus, wHow := "", ""
			var chosen *cnCand
			var rescueShift *float64
			if len(cands) == 0 {
				wStatus, wHow = "missing", "no candidates"
			} else {
				best := cands[0]
				var second *float64
				if len(cands) > 1 {
					s := cands[1].dist
					second = &s
				}
				var margin *float64
				if second != nil {
					m := *second - best.dist
					margin = &m
				}
				switch {
				case best.dist > postsConfig.Match.MediumDistance:
					if abs64(best.delta) <= postsConfig.Match.RescueSeconds && best.dist <= postsConfig.Match.RescueDistance &&
						(second == nil || *second >= best.dist+8) {
						sd := shiftedTo(ref, best.p)
						if sd <= postsConfig.Match.ShiftedDistance {
							wStatus, chosen, wHow = "matched", &best, "simultaneity rescue"
							rescueShift = &sd
						}
					}
					if wStatus != "matched" {
						wStatus = "rejected"
						wHow = fmt.Sprintf("best candidate %s distance %.3f (> %g)", best.p.ID, best.dist, postsConfig.Match.MediumDistance)
					}
				case margin != nil && *margin < postsConfig.Match.Margin && best.dist > postsConfig.Match.HighDistance:
					wStatus = "ambiguous"
					wHow = fmt.Sprintf("best %s distance %.3f, margin %.3f", best.p.ID, best.dist, *margin)
				case best.dist <= postsConfig.Match.HighDistance && (margin == nil || *margin >= postsConfig.Match.Margin):
					wStatus, chosen, wHow = "matched", &best, "pool match (high)"
				default:
					wStatus, chosen, wHow = "matched", &best, "pool match (medium)"
				}
			}
			blocked := false
			if wStatus == "matched" && incompatBest != nil &&
				incompatBest.dist <= postsConfig.Match.HighDistance && incompatBest.dist <= chosen.dist {
				status = "ambiguous"
				blocked = true
				note := fmt.Sprintf("header-incompatible candidate %s (%s) distance %.3f rivals the series match",
					incompatBest.p.ID, incompatBest.p.HeaderSeries, incompatBest.dist)
				notes = append(notes, note)
				exceptions = append(exceptions, map[string]any{
					"row_id": w.RowID, "kind": "header_conflict", "detail": note})
			} else if wStatus == "matched" {
				conf := "medium"
				if strings.HasSuffix(wHow, "(high)") || wHow == "simultaneity rescue" {
					conf = "high"
				}
				fillCN(*chosen, conf, wHow, rescueShift)
				status = "matched"
				if incompatBest != nil && incompatBest.dist <= postsConfig.Match.MediumDistance {
					notes = append(notes, fmt.Sprintf(
						"note: header-incompatible candidate %s (%s) at distance %.3f was passed over",
						incompatBest.p.ID, incompatBest.p.HeaderSeries, incompatBest.dist))
				}
			}
			if wStatus != "matched" && !blocked {
				// fallback: whole pool, header-compatible, any timestamp
				var poolCompat []*cnPost
				for _, p := range pool {
					if headerCompatible(p.HeaderSeries, p.HasHeader, w.Series) != 0 {
						poolCompat = append(poolCompat, p)
					}
				}
				fc := candList(ref, enTS, poolCompat)
				rec["fallback_candidates"] = candRecs(fc, 3)
				fbMatched := false
				if len(fc) > 0 {
					b := fc[0]
					var second *float64
					if len(fc) > 1 {
						s := fc[1].dist
						second = &s
					}
					var margin *float64
					if second != nil {
						m := *second - b.dist
						margin = &m
					}
					switch {
					case b.dist <= postsConfig.Match.HighDistance && (margin == nil || *margin >= postsConfig.Match.RescueMargin):
						fillCN(b, "high", "extended window (image-verified, series header agrees)", nil)
						fbMatched = true
					case b.dist <= postsConfig.Match.RescueDistance && (margin == nil || *margin >= postsConfig.Match.RescueMargin):
						sd := shiftedTo(ref, b.p)
						if sd <= postsConfig.Match.ShiftedDistance {
							fillCN(b, "high", "extended window + shifted-grayscale rescue (no time constraint)", &sd)
							fbMatched = true
						}
					}
					if !fbMatched && b.dist <= postsConfig.Match.MediumDistance && (margin == nil || *margin < postsConfig.Match.RescueMargin) {
						status = "ambiguous"
						note := fmt.Sprintf("fallback best %s distance %.3f, margin %v", b.p.ID, b.dist, ptrOrNil(margin))
						notes = append(notes, note)
						exceptions = append(exceptions, map[string]any{
							"row_id": w.RowID, "kind": "ambiguous_fallback", "detail": note})
					}
				}
				if !fbMatched && status != "ambiguous" {
					status = wStatus
					notes = append(notes, "window pass: "+wHow)
					exceptions = append(exceptions, map[string]any{
						"row_id": w.RowID, "kind": wStatus, "detail": wHow})
				}
				if fbMatched {
					status = "matched"
				}
			}
			if status == "" {
				status = wStatus
			}
		}
		if rec["status"] == nil {
			rec["status"] = status
		}
		rec["notes"] = notes
		rowsOut = append(rowsOut, rec)
	}
	// claims consistency
	claims := map[string][]string{}
	for _, r := range rowsOut {
		if cn, ok := r["cn"].(map[string]any); ok && cn != nil {
			key := fmt.Sprintf("%s/%v", cn["post_id"], cn["image_index"])
			claims[key] = append(claims[key], r["row_id"].(string))
		}
	}
	for key, rs := range claims {
		if len(rs) > 1 {
			exceptions = append(exceptions, map[string]any{
				"row_id": rs, "kind": "shared_image_claim",
				"detail": fmt.Sprintf("CN image %s claimed by rows %v", key, rs)})
		}
	}
	out := map[string]any{"rows": rowsOut, "exceptions": exceptions}
	data, err := json.MarshalIndent(out, "", " ")
	if err != nil {
		return err
	}
	// preserve the Python prep's partial file before overwriting
	_ = os.WriteFile(dataPath("cn_match_prep_partial.json"),
		mustRead(dataPath("cn_match.json")), 0o664)
	if err := os.WriteFile(dataPath("cn_match.json"), data, 0o664); err != nil {
		return err
	}
	counts := map[string]int{}
	for _, r := range rowsOut {
		counts[fmt.Sprint(r["status"])]++
	}
	fmt.Printf("cnmatch: %v, exceptions %d -> data/cn_match.json\n", counts, len(exceptions))
	return nil
}

func ptrOrNil(f *float64) any {
	if f == nil {
		return nil
	}
	return *f
}

func mustRead(p string) []byte {
	b, _ := os.ReadFile(p)
	return b
}
