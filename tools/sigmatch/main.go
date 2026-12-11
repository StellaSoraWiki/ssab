// SPDX-License-Identifier: CC0-1.0

package main

// sigmatch stores and compares wavelet hashes for images, animations, and
// extracted video frames

import (
	"database/sql"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"
)

func dbPath() string { return envOr("SSAB_SIGNATURE_DB", dataPath("signatures.db")) }

func main() {
	if len(os.Args) < 2 {
		usage()
		os.Exit(2)
	}
	if err := loadConfig(); err != nil {
		fmt.Fprintln(os.Stderr, "sigmatch:", err)
		os.Exit(1)
	}
	if enabled, known := matcherConfig.Switches[os.Args[1]]; known && !enabled {
		fmt.Fprintln(os.Stderr, "sigmatch:", os.Args[1], "is disabled")
		os.Exit(1)
	}
	var err error
	switch os.Args[1] {
	case "ingest":
		err = cmdIngest(os.Args[2:])
	case "match":
		err = cmdMatch(os.Args[2:])
	case "validate":
		err = cmdValidate(os.Args[2:])
	case "cnmatch":
		err = cmdCNMatch(os.Args[2:])
	case "stats":
		err = cmdStats()
	case "calibrate":
		err = cmdCalibrate(os.Args[2:])
	case "score":
		err = cmdScore(os.Args[2:])
	case "hash":
		if len(os.Args) < 3 {
			err = fmt.Errorf("usage: sigmatch hash FILE")
			break
		}
		t0 := time.Now()
		ss, herr := signatureFile(os.Args[2])
		if herr != nil {
			err = herr
			break
		}
		fmt.Printf("%s: %dx%d gif=%v in %s\n", os.Args[2], ss.Width, ss.Height, ss.IsGIF, time.Since(t0))
	default:
		usage()
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "sigmatch:", err)
		os.Exit(1)
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, `usage:
  sigmatch ingest [--posts] [--wiki] [--stickers] [--workers N]   (default: all)
  sigmatch match (--image PATH | --post POST_ID [--index N]) [--corpus CORPUS] [--around TS_MS] [--window-h HOURS] [--limit N]
  sigmatch validate
  sigmatch cnmatch        (full CN match -> ssab.db; requires validation to have passed)
  sigmatch stats`)
	fmt.Fprintln(os.Stderr, `  sigmatch calibrate --media-dir DIR [--manifest FILE] [--report FILE]`)
	fmt.Fprintln(os.Stderr, `  sigmatch score --hash-size N < input.json`)
}

func openStore() (*sql.DB, error) { return openDB(dbPath()) }

func cmdStats() error {
	db, err := openStore()
	if err != nil {
		return err
	}
	defer db.Close()
	counts, err := corpusCounts(db)
	if err != nil {
		return err
	}
	total := 0
	for c, n := range counts {
		fmt.Printf("%-12s %d\n", c, n)
		total += n
	}
	fmt.Printf("%-12s %d\n", "TOTAL", total)
	return nil
}

func cmdIngest(args []string) error {
	fs := flag.NewFlagSet("ingest", flag.ExitOnError)
	posts := fs.Bool("posts", false, "post pools only")
	wiki := fs.Bool("wiki", false, "wiki preview files only")
	stickers := fs.Bool("stickers", false, "sticker sets only")
	workers := fs.Int("workers", matcherConfig.Workers, "download/hash workers")
	fs.Parse(args)
	if *workers < 1 {
		return fmt.Errorf("workers must be positive")
	}
	all := !*posts && !*wiki && !*stickers
	if all || *posts || *wiki {
		db, err := openRecords("ro")
		if err != nil {
			return err
		}
		var count int
		err = db.QueryRow("SELECT count(*) FROM records").Scan(&count)
		db.Close()
		if err != nil {
			return fmt.Errorf("read ssab.db: %w", err)
		}
	}
	db, err := openStore()
	if err != nil {
		return err
	}
	defer db.Close()
	var jobs []job
	if all || *posts {
		jobs = append(jobs, collectPostJobs()...)
	}
	if all || *wiki {
		jobs = append(jobs, collectWikiJobs()...)
	}
	if all || *stickers {
		jobs = append(jobs, collectStickerJobs()...)
	}
	fmt.Printf("ingest: %d candidate images\n", len(jobs))
	start := time.Now()
	added, skipped, failed := runIngest(db, jobs, *workers)
	fmt.Printf("ingest: added %d, already present %d, failed %d, in %s\n",
		added, skipped, failed, time.Since(start).Round(time.Second))
	if failed > 0 {
		return fmt.Errorf("ingest failed for %d of %d images; rebuild is incomplete", failed, len(jobs))
	}
	return cmdStats()
}

func cmdMatch(args []string) error {
	fs := flag.NewFlagSet("match", flag.ExitOnError)
	imgPath := fs.String("image", "", "image file to match")
	postID := fs.String("post", "", "stored post/file id to match from")
	index := fs.Int("index", 0, "image index for --post")
	corpus := fs.String("corpus", "", "candidate corpus filter")
	around := fs.Int64("around", 0, "reference timestamp in milliseconds (window center)")
	windowH := fs.Float64("window-h", postsConfig.Match.WindowHours, "window half-width in hours")
	limit := fs.Int("limit", matcherConfig.ResultLimit, "candidates to return")
	fs.Parse(args)
	if *limit < 0 {
		return fmt.Errorf("--limit must be nonnegative")
	}
	// An explicit timestamp of zero is valid
	var aroundMs *int64
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "around" {
			aroundMs = around
		}
	})
	db, err := openStore()
	if err != nil {
		return err
	}
	defer db.Close()
	var ref *imageRow
	switch {
	case *imgPath != "":
		ss, err := signatureFile(*imgPath)
		if err != nil {
			return err
		}
		kind := "image"
		if ss.IsGIF {
			kind = "gif"
		}
		ref = &imageRow{PostID: *imgPath, Kind: kind, HashSize: ss.HashSize, Hash: ss.Hash, FrameHashes: ss.FrameHashes}
		if aroundMs == nil && *corpus == "" {
			return fmt.Errorf("--around TS_MS or --corpus is required with --image")
		}
	case *postID != "":
		ref = byPostImage(db, "", *postID, *index, "image")
		if ref == nil {
			ref = byPostImage(db, "", *postID, *index, "gif")
		}
		if ref == nil {
			ref = byPostImage(db, "", *postID, *index, "video")
		}
		if ref == nil {
			return fmt.Errorf("no stored image for post %s index %d", *postID, *index)
		}
		if aroundMs == nil {
			aroundMs = ref.TSms
		}
	default:
		return fmt.Errorf("one of --image or --post is required")
	}
	kinds := []string{"image", "gif"}
	if ref.Kind == "video" {
		kinds = []string{"video"}
	}
	cands, err := rankCandidates(db, ref, *corpus, aroundMs, *windowH, kinds)
	if err != nil {
		return err
	}
	v := judge(ref, cands)
	top := cands
	if len(top) > *limit {
		top = top[:*limit]
	}
	out := map[string]any{"verdict": v, "candidates": top}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", " ")
	return enc.Encode(out)
}

func cmdValidate(args []string) error {
	db, err := openStore()
	if err != nil {
		return err
	}
	defer db.Close()
	rep, err := runValidate(db)
	if err != nil {
		return err
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", " ")
	if err := enc.Encode(rep); err != nil {
		return err
	}
	fmt.Fprintf(os.Stderr, "validation: %d pairs, %d agreements, %d disagreements, %d skipped\n",
		rep.PairsChecked, rep.Agreements, len(rep.Disagreements), rep.Skipped)
	if len(rep.Disagreements) > 0 {
		return fmt.Errorf("validation FAILED: %d disagreements", len(rep.Disagreements))
	}
	return nil
}
