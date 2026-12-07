package store

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

// tempHome points HOME at a fresh temp folder so nothing reads or writes the real ~/.roost.
func tempHome(t *testing.T) string {
	t.Helper()
	home := t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude"))
	return home
}

// sameValue compares a frontmatter value with what it should be. Values are strings, or lists whose
// items are strings or small string maps; an empty list matches a nil one.
func sameValue(got, want any) bool {
	switch w := want.(type) {
	case string:
		g, ok := got.(string)
		return ok && g == w
	case []any:
		g, ok := got.([]any)
		if !ok || len(g) != len(w) {
			return false
		}
		for i := range w {
			if !sameValue(g[i], w[i]) {
				return false
			}
		}
		return true
	case map[string]string:
		return sameMap(got, w)
	case map[string]any:
		m := map[string]string{}
		for k, v := range w {
			s, ok := v.(string)
			if !ok {
				return false
			}
			m[k] = s
		}
		return sameMap(got, m)
	}
	return false
}

func sameMap(got any, want map[string]string) bool {
	g, ok := got.(map[string]string)
	if !ok || len(g) != len(want) {
		return false
	}
	for k, v := range want {
		if gv, ok := g[k]; !ok || gv != v {
			return false
		}
	}
	return true
}

func sameFrontmatter(got, want map[string]any) bool {
	if len(got) != len(want) {
		return false
	}
	for k, w := range want {
		g, ok := got[k]
		if !ok || !sameValue(g, w) {
			return false
		}
	}
	return true
}

func show(v any) string { return fmt.Sprintf("%#v", v) }

// runPython runs a script from testdata/py with the macOS system Python, the repo root on its path,
// and HOME set to home. It skips the test only when /usr/bin/python3 is missing.
func runPython(t *testing.T, home, script string, args ...string) []byte {
	t.Helper()
	const python = "/usr/bin/python3"
	if _, err := os.Stat(python); err != nil {
		t.Skip("no /usr/bin/python3")
	}
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	scriptPath, err := filepath.Abs(filepath.Join("testdata", "py", script))
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(python, append([]string{scriptPath}, args...)...)
	cmd.Dir = home
	cmd.Env = append(os.Environ(), "HOME="+home, "PYTHONPATH="+root, "PYTHONDONTWRITEBYTECODE=1")
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	out, err := cmd.Output()
	if err != nil {
		t.Fatalf("python %s: %v\n%s", script, err, stderr.String())
	}
	return out
}

func decodeJSON(t *testing.T, data []byte, v any) {
	t.Helper()
	if err := json.Unmarshal(data, v); err != nil {
		t.Fatalf("python output isn't JSON: %v\n%s", err, data)
	}
}
