package main

// Ingest: adds images to the signature store, skipping identities
// already present. Sources:
//   posts   — the Pacchi post pools (timeline, window, extra, and search JSON),
//             odyssey_posts.json, cn_posts_bilibili.json
//   wiki    — smp_files.json + odyssey_files.json preview files
//   stickers— local files under the stickers workspace
// Downloads land in the posts workspace cache with the Python
// pipeline's own file names (img_<basename>, wiki_<name>, vid_<base>),
// so the existing 1.1 GB cache is reused; nothing touches /tmp.

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
)

var postsDir = "."

func cachePath(name string) string {
	return filepath.Join(envOr("SSAB_CACHE", filepath.Join(postsDir, "cache")), name)
}

// download fetches url to dest via curl — the transfer path the
// Python pipeline proved against this proxy (Go's http client reads
// were cut near the end of large video bodies).
func download(url, dest string) error {
	if st, err := os.Stat(dest); err == nil && st.Size() > 0 {
		return nil
	}
	tmp := dest + ".part"
	var lastErr error
	for try := 0; try < matcherConfig.IngestAttempts; try++ {
		os.Remove(tmp)
		cmd := exec.Command("curl", "-s", "-m", fmt.Sprint(commonConfig.DownloadTimeoutSeconds), "-A", os.Getenv("USER_AGENT"), "-o", tmp, url)
		err := cmd.Run()
		if err == nil {
			if st, serr := os.Stat(tmp); serr == nil && st.Size() > 0 {
				return os.Rename(tmp, dest)
			}
			err = fmt.Errorf("curl produced no data for %s", url)
		}
		lastErr = err
	}
	return lastErr
}

func urlBaseName(u string) string {
	if i := strings.Index(u, "?"); i >= 0 {
		u = u[:i]
	}
	return u[strings.LastIndex(u, "/")+1:]
}

type post struct {
	ID      string   `json:"id"`
	TSms    int64    `json:"timestamp_ms"`
	Images  []string `json:"images"`
	Videos  []string `json:"videos"`
	URL     string   `json:"url"`
	Text    string   `json:"text"`
	Account string   `json:"account"`
	DateUTC string   `json:"date_utc"`
	corpus  string
}

type job struct {
	corpus, postID string
	idx            int
	kind           string // image | gif | video
	ts             *int64
	source         string // URL or local path
	cacheName      string // cache file for URL sources ("" = local path)
}

func loadPostsFile(path string) ([]post, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var list []post
	if err := json.Unmarshal(data, &list); err == nil {
		return list, nil
	}
	var m map[string]json.RawMessage
	if err := json.Unmarshal(data, &m); err != nil {
		return nil, err
	}
	var out []post
	for key, raw := range m {
		if key == "searches" {
			var searches map[string]map[string][]post
			if err := json.Unmarshal(raw, &searches); err == nil {
				for _, perLang := range searches {
					for language, posts := range perLang {
						for i := range posts {
							posts[i].corpus = "X-" + language
						}
						out = append(out, posts...)
					}
				}
			}
			continue
		}
		var posts []post
		if err := json.Unmarshal(raw, &posts); err == nil {
			out = append(out, posts...)
			continue
		}
		var wrap struct {
			Posts []post `json:"posts"`
		}
		if err := json.Unmarshal(raw, &wrap); err == nil {
			out = append(out, wrap.Posts...)
		}
	}
	// top-level {"posts": [...]} shape
	var wrap struct {
		Posts []post `json:"posts"`
	}
	if err := json.Unmarshal(data, &wrap); err == nil {
		out = append(out, wrap.Posts...)
	}
	return out, nil
}

// referencedPostIDs: post IDs named by the recorded match files
// (chosen entries + listed candidates). Video ingest is limited to
// these (plus wiki files): the pools carry hundreds of unreferenced
// video tweets whose 25 MB downloads are pure cost — the pipelines
// only ever matched videos for recorded rows.
func referencedPostIDs() map[string]bool {
	set := map[string]bool{}
	for _, name := range []string{"smp_match.json", "odyssey_match.json", "cn_match.json"} {
		data, err := os.ReadFile(dataPath(name))
		if err != nil {
			continue
		}
		var mf struct {
			Rows []struct {
				EN *mEntry `json:"en"`
				JP *mEntry `json:"jp"`
				KR *mEntry `json:"kr"`
				CN *mEntry `json:"cn"`
			} `json:"rows"`
		}
		if err := json.Unmarshal(data, &mf); err != nil {
			continue
		}
		for _, r := range mf.Rows {
			for _, e := range []*mEntry{r.EN, r.JP, r.KR, r.CN} {
				if e == nil {
					continue
				}
				if e.PostID != nil {
					set[*e.PostID] = true
				}
				for _, c := range e.Candidates {
					set[c.PostID] = true
				}
			}
		}
	}
	return set
}

func collectPostJobs() []job {
	refs := referencedPostIDs()
	var jobs []job
	files := map[string]string{ // path -> corpus prefix
		"data/smp_posts_timeline_EN.json": "X-EN",
		"data/smp_posts_timeline_JP.json": "X-JP",
		"data/smp_posts_timeline_KR.json": "X-KR",
		"data/smp_posts_windows_EN.json":  "X-EN",
		"data/smp_posts_windows_JP.json":  "X-JP",
		"data/smp_posts_windows_KR.json":  "X-KR",
		"data/smp_posts_extra_JP.json":    "X-JP",
		"data/smp_posts_direct_EN.json":   "X-EN",
		"data/smp_posts_extra_KR.json":    "X-KR",
		"data/smp_posts_search.json":      "", // corpus from account below
		"data/cn_posts_bilibili.json":     "CN",
	}
	accountCorpus := make(map[string]string)
	for _, language := range postsConfig.Languages {
		if account := os.Getenv("X_ACCOUNT_" + language); account != "" {
			accountCorpus[account] = "X-" + language
		}
	}
	for rel, corpus := range files {
		posts, err := loadPostsFile(dataPath(filepath.Base(rel)))
		if err != nil {
			fmt.Fprintf(os.Stderr, "ingest: skip %s: %v\n", rel, err)
			continue
		}
		for _, p := range posts {
			c := corpus
			if c == "" {
				c = p.corpus
				if c == "" {
					c = accountCorpus[p.Account]
				}
			}
			if c == "" || p.ID == "" {
				continue
			}
			ts := p.TSms
			for i, u := range p.Images {
				kind := "image"
				if strings.HasSuffix(strings.ToLower(urlBaseName(u)), ".gif") {
					kind = "gif"
				}
				jobs = append(jobs, job{corpus: c, postID: p.ID, idx: i, kind: kind,
					ts: &ts, source: u, cacheName: "img_" + urlBaseName(u)})
			}
			if len(p.Videos) > 0 && refs[p.ID] {
				u := p.Videos[0]
				jobs = append(jobs, job{corpus: c, postID: p.ID, idx: 0, kind: "video",
					ts: &ts, source: u, cacheName: "vid_" + urlBaseName(u)})
			}
		}
	}
	// odyssey pools: corpus per language key
	data, err := os.ReadFile(dataPath("odyssey_posts.json"))
	if err == nil {
		var byLang map[string][]post
		if err := json.Unmarshal(data, &byLang); err == nil {
			for lang, posts := range byLang {
				for _, p := range posts {
					ts := p.TSms
					for i, u := range p.Images {
						jobs = append(jobs, job{corpus: "ODY-" + lang, postID: p.ID, idx: i,
							kind: "image", ts: &ts, source: u, cacheName: "img_" + urlBaseName(u)})
					}
					if len(p.Videos) > 0 && refs[p.ID] {
						jobs = append(jobs, job{corpus: "ODY-" + lang, postID: p.ID, idx: 0,
							kind: "video", ts: &ts, source: p.Videos[0],
							cacheName: "vid_" + urlBaseName(p.Videos[0])})
					}
				}
			}
		}
	}
	return jobs
}

func collectWikiJobs() []job {
	var jobs []job
	for _, rel := range []string{"data/smp_files.json", "data/odyssey_files.json", "data/wiki_extra_files.json"} {
		data, err := os.ReadFile(dataPath(filepath.Base(rel)))
		if err != nil {
			continue
		}
		var files map[string]struct {
			URL string `json:"url"`
		}
		if err := json.Unmarshal(data, &files); err != nil {
			continue
		}
		for name, f := range files {
			if f.URL == "" {
				continue
			}
			kind := "image"
			if strings.HasSuffix(strings.ToLower(name), ".mp4") {
				kind = "video"
			}
			if strings.HasSuffix(strings.ToLower(name), ".gif") {
				kind = "gif"
			}
			jobs = append(jobs, job{corpus: "wiki", postID: name, idx: 0, kind: kind,
				source: f.URL, cacheName: "wiki_" + strings.ReplaceAll(name, " ", "_")})
		}
	}
	return jobs
}

func collectStickerJobs() []job {
	var jobs []job
	roots := []string{"unpacked", "KR-packs", "EN", "JP", "final"}
	exts := map[string]bool{".png": true, ".gif": true, ".jpg": true, ".jpeg": true}
	for _, root := range roots {
		base := filepath.Join(postsDir, root)
		if root == "unpacked" {
			base = envOr("SSAB_STICKER_DIR", base)
		}
		filepath.Walk(base, func(path string, info os.FileInfo, err error) error {
			if err != nil || info.IsDir() {
				return nil
			}
			ext := strings.ToLower(filepath.Ext(path))
			if !exts[ext] {
				return nil
			}
			rel, err := filepath.Rel(base, path)
			if err != nil {
				return err
			}
			kind := "image"
			if ext == ".gif" {
				kind = "gif"
			}
			jobs = append(jobs, job{corpus: "stickers", postID: filepath.Join(root, rel), idx: 0, kind: kind, source: path})
			return nil
		})
	}
	return jobs
}

// videoFrame mirrors frame_signature: frame ~1s in (poster fallback),
// cached as frame_<tag>.png in the posts cache.
func videoFrame(videoPath, tag string) (string, error) {
	out := cachePath("frame_" + tag + ".png")
	if _, err := os.Stat(out); err == nil {
		return out, nil
	}
	run := func(args ...string) bool {
		cmd := exec.Command("ffmpeg", args...)
		return cmd.Run() == nil && fileExists(out)
	}
	if !run("-y", "-loglevel", "error", "-ss", fmt.Sprint(postsConfig.FrameOffsetSeconds), "-i", videoPath, "-frames:v", "1", out) {
		run("-y", "-loglevel", "error", "-i", videoPath, "-frames:v", "1", out)
	}
	if !fileExists(out) {
		return "", fmt.Errorf("ffmpeg frame extract failed for %s", videoPath)
	}
	return out, nil
}

func fileExists(p string) bool { _, err := os.Stat(p); return err == nil }

func runIngest(db *sql.DB, jobs []job, workers int) (added, skipped, failed int) {
	var mu sync.Mutex
	var wg sync.WaitGroup
	ch := make(chan job, 64)
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := range ch {
				ok, err := ingestOne(db, j, &mu)
				mu.Lock()
				switch {
				case err != nil:
					failed++
					fmt.Fprintf(os.Stderr, "ingest fail %s %s #%d: %v\n", j.corpus, j.postID, j.idx, err)
				case ok:
					added++
				default:
					skipped++
				}
				mu.Unlock()
			}
		}()
	}
	for _, j := range jobs {
		ch <- j
	}
	close(ch)
	wg.Wait()
	return
}

var dbMu sync.Mutex

func ingestOne(db *sql.DB, j job, _ *sync.Mutex) (bool, error) {
	dbMu.Lock()
	present := hasImage(db, j.corpus, j.postID, j.idx, j.kind)
	dbMu.Unlock()
	if present {
		return false, nil
	}
	path := j.source
	if j.cacheName != "" {
		path = cachePath(j.cacheName)
		if err := download(j.source, path); err != nil {
			return false, err
		}
	}
	if j.kind == "video" {
		tag := "cand_" + j.postID
		if j.corpus == "wiki" {
			tag = "wiki_" + strings.ReplaceAll(j.postID, " ", "_")
		}
		fp, err := videoFrame(path, tag)
		if err != nil {
			return false, err
		}
		path = fp
	}
	ss, err := signatureFile(path)
	if err != nil {
		return false, err
	}
	kind := j.kind
	if ss.IsGIF && kind == "image" {
		kind = "gif"
	}
	r := &imageRow{Corpus: j.corpus, PostID: j.postID, ImageIndex: j.idx, Kind: kind,
		TSms: j.ts, Source: j.source, Width: ss.Width, Height: ss.Height,
		Gray8: ss.Gray8, Gray64: ss.Gray64, Sig: ss.Sig, FrameSig: ss.FrameSig}
	dbMu.Lock()
	defer dbMu.Unlock()
	if kind != j.kind && hasImage(db, j.corpus, j.postID, j.idx, kind) {
		return false, nil
	}
	return insertImage(db, r)
}
