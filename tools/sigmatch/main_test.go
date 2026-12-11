// SPDX-License-Identifier: CC0-1.0

package main

import (
	"bytes"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestDisabledCommand(t *testing.T) {
	if os.Getenv("SSAB_TEST_DISABLED_COMMAND") == "1" {
		os.Args = []string{"sigmatch", "match"}
		main()
		return
	}

	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, "core"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "core", "sigmatch.yaml"),
		[]byte("switches:\n  match: false\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("SSAB_FLAGS_DIR", dir)
	cmd := exec.Command(os.Args[0], "-test.run=^TestDisabledCommand$")
	cmd.Env = append(os.Environ(), "SSAB_TEST_DISABLED_COMMAND=1")
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	stdout, err := cmd.Output()

	var exitErr *exec.ExitError
	if !errors.As(err, &exitErr) || exitErr.ExitCode() != 1 {
		t.Fatalf("disabled match should exit 1, got %v (stderr: %s)", err, &stderr)
	}
	if len(stdout) != 0 || stderr.String() != "sigmatch: match is disabled\n" {
		t.Fatalf("unexpected stdout %q or stderr %q", stdout, stderr.String())
	}
}
