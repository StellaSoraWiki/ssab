// SPDX-License-Identifier: CC0-1.0

package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"

	"github.com/joho/godotenv"
	"gopkg.in/yaml.v3"
)

var commonConfig struct {
	DownloadTimeoutSeconds int    `yaml:"download_timeout_seconds"`
	DataEnv                string `yaml:"data_env"`
	DataDir                string `yaml:"data_dir"`
	DatabaseName           string `yaml:"database_name"`
	CacheEnv               string `yaml:"cache_env"`
	CacheDir               string `yaml:"cache_dir"`
}

var postsConfig struct {
	Languages          []string `yaml:"languages"`
	FrameOffsetSeconds int      `yaml:"frame_offset_seconds"`
	Match              struct {
		WindowHours float64 `yaml:"window_hours"`
	} `yaml:"match"`
}

var bilibiliConfig struct {
	CNHeaderSeries map[string]string `yaml:"cn_header_series"`
}

var matcherConfig struct {
	Switches       map[string]bool
	IngestAttempts int `yaml:"ingest_attempts"`
	Workers        int
	ResultLimit    int `yaml:"result_limit"`
	BusyTimeoutMS  int `yaml:"busy_timeout_ms"`
	HashSize       int `yaml:"hash_size"`
	Match          struct {
		High            float64 `yaml:"high"`
		Medium          float64 `yaml:"medium"`
		Rescue          float64 `yaml:"rescue"`
		Margin          float64 `yaml:"margin"`
		RescueMargin    float64 `yaml:"rescue_margin"`
		GIFHigh         float64 `yaml:"gif_high"`
		GIFMedium       float64 `yaml:"gif_medium"`
		GIFRescue       float64 `yaml:"gif_rescue"`
		GIFMargin       float64 `yaml:"gif_margin"`
		GIFRescueMargin float64 `yaml:"gif_rescue_margin"`
		RescueSeconds   int64   `yaml:"rescue_seconds"`
	} `yaml:"match"`
}

func envOr(key, fallback string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return fallback
}

func dataPath(name string) string {
	return filepath.Join(envOr(commonConfig.DataEnv, filepath.Join(postsDir, commonConfig.DataDir)), name)
}

func findRepoRoot() (string, error) {
	dir, err := os.Getwd()
	if err != nil {
		return "", err
	}
	for {
		if _, err := os.Stat(filepath.Join(dir, "flags", "core", "sigmatch.yaml")); err == nil {
			return dir, nil
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return "", errors.New("cannot locate flags/core/sigmatch.yaml from the current directory")
		}
		dir = parent
	}
}

func loadConfig() error {
	root, err := findRepoRoot()
	if err != nil {
		return err
	}
	if err := godotenv.Load(filepath.Join(root, ".env")); err != nil && !os.IsNotExist(err) {
		return err
	}
	postsDir = root
	for _, area := range []struct {
		name   string
		target any
	}{
		{"core/common", &commonConfig},
		{"sources/posts", &postsConfig},
		{"connectors/bilibili", &bilibiliConfig},
		{"core/sigmatch", &matcherConfig},
	} {
		if err := readFlags(root, area.name, area.target); err != nil {
			return err
		}
	}
	if matcherConfig.HashSize != 8 && matcherConfig.HashSize != 16 && matcherConfig.HashSize != 32 {
		return errors.New("hash_size must be 8, 16, or 32")
	}
	if matcherConfig.Workers < 1 || matcherConfig.IngestAttempts < 1 ||
		matcherConfig.ResultLimit < 0 {
		return errors.New("invalid sigmatch worker, retry, result, frame, or shift settings")
	}
	if err := validateThresholds(); err != nil {
		return err
	}
	return nil
}

func readFlags(root, area string, target any) error {
	name := area + ".yaml"
	path := filepath.Join(root, "flags", name)
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	var settings map[string]any
	if err := yaml.Unmarshal(data, &settings); err != nil {
		return fmt.Errorf("%s: %w", path, err)
	}
	if dir := os.Getenv("SSAB_FLAGS_DIR"); dir != "" {
		path = filepath.Join(dir, name)
		data, err = os.ReadFile(path)
		if err != nil && !os.IsNotExist(err) {
			return err
		}
		if err == nil {
			var overrides map[string]any
			if err := yaml.Unmarshal(data, &overrides); err != nil {
				return fmt.Errorf("%s: %w", path, err)
			}
			if err := overlayFlags(settings, overrides); err != nil {
				return fmt.Errorf("%s: %w", path, err)
			}
		}
	}
	data, err = yaml.Marshal(settings)
	if err != nil {
		return err
	}
	if err := yaml.Unmarshal(data, target); err != nil {
		return fmt.Errorf("%s: %w", name, err)
	}
	return nil
}

func overlayFlags(settings, overrides map[string]any) error {
	for key, value := range overrides {
		defaultValue, ok := settings[key]
		if !ok {
			return fmt.Errorf("unknown setting %q", key)
		}
		switch original := defaultValue.(type) {
		case map[string]any:
			nested, ok := value.(map[string]any)
			if !ok {
				return fmt.Errorf("%s must be a mapping", key)
			}
			if err := overlayFlags(original, nested); err != nil {
				return err
			}
		case bool:
			if _, ok := value.(bool); !ok {
				return fmt.Errorf("%s must be a boolean", key)
			}
			settings[key] = value
		default:
			settings[key] = value
		}
	}
	return nil
}
