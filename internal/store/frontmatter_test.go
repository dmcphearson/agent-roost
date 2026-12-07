package store

import (
	"os"
	"path/filepath"
	"sort"
	"testing"
)

func TestParseFrontmatter(t *testing.T) {
	tests := []struct {
		name string
		text string
		fm   map[string]any
		body string
	}{
		{
			name: "no opening line: empty map, whole text is body",
			text: "hello\n---\na: b\n---\n",
			fm:   map[string]any{},
			body: "hello\n---\na: b\n---\n",
		},
		{
			name: "body starts on the line after the closing ---",
			text: "---\na: b\n---\nbody line\nmore\n",
			fm:   map[string]any{"a": "b"},
			body: "body line\nmore\n",
		},
		{
			name: "parsing stops at the closing ---",
			text: "---\na: b\n---\nc: d\n---\n",
			fm:   map[string]any{"a": "b"},
			body: "c: d\n---\n",
		},
		{
			name: "blank lines and comments are skipped",
			text: "---\n\n# note: not a key\na: b\n   \n---\n",
			fm:   map[string]any{"a": "b"},
			body: "",
		},
		{
			name: "plain value trimmed",
			text: "---\na:    spaced value   \n---\n",
			fm:   map[string]any{"a": "spaced value"},
			body: "",
		},
		{
			name: "plain value keeps colons after the first",
			text: "---\nurl: http://example.test/a:b\n---\n",
			fm:   map[string]any{"url": "http://example.test/a:b"},
			body: "",
		},
		{
			name: "double-quoted value is a JSON string",
			text: "---\na: \"line one\\nsaid \\\"hi\\\" caf\\u00e9 \\\\ end\"\nb: \"x: y\"\n---\n",
			fm:   map[string]any{"a": "line one\nsaid \"hi\" café \\ end", "b": "x: y"},
			body: "",
		},
		{
			name: "single-quoted value reads '' as '",
			text: "---\na: 'it''s here'\n---\n",
			fm:   map[string]any{"a": "it's here"},
			body: "",
		},
		{
			name: "empty value and [] are empty lists",
			text: "---\na:\nb: []\n---\n",
			fm:   map[string]any{"a": []any{}, "b": []any{}},
			body: "",
		},
		{
			name: "flow list",
			text: "---\ntags: [alpha, beta gamma]\n---\n",
			fm:   map[string]any{"tags": []any{"alpha", "beta gamma"}},
			body: "",
		},
		{
			name: "list of maps",
			text: "---\nsessions:\n  - name: Kickoff\n    id: 0000aaaa\n  - name: \"Second: take\"\n    id: 0000bbbb\nstatus: active\n---\n",
			fm: map[string]any{
				"sessions": []any{
					map[string]string{"name": "Kickoff", "id": "0000aaaa"},
					map[string]string{"name": "Second: take", "id": "0000bbbb"},
				},
				"status": "active",
			},
			body: "",
		},
		{
			name: "block list of strings",
			text: "---\ntags:\n  - one\n  - two words\n---\n",
			fm:   map[string]any{"tags": []any{"one", "two words"}},
			body: "",
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			fm, body := ParseFrontmatter(tt.text)
			if !sameFrontmatter(fm, tt.fm) {
				t.Errorf("frontmatter = %s, want %s", show(fm), show(tt.fm))
			}
			if body != tt.body {
				t.Errorf("body = %q, want %q", body, tt.body)
			}
		})
	}
}

// An empty value and [] read as a list with nothing in it, never as a string.
func TestParseFrontmatterEmptyIsList(t *testing.T) {
	fm, _ := ParseFrontmatter("---\na:\nb: []\n---\n")
	for _, k := range []string{"a", "b"} {
		v, ok := fm[k].([]any)
		if !ok || len(v) != 0 {
			t.Errorf("%s = %s, want an empty []any", k, show(fm[k]))
		}
	}
}

func TestYAMLText(t *testing.T) {
	tests := []struct{ in, want string }{
		{"plain", "plain"},
		{"Hello world (v2) a/b + c & d, it's @me", "Hello world (v2) a/b + c & d, it's @me"},
		{"2026-12-07 build_1", "2026-12-07 build_1"},
		{"", `""`},
		{"trailing ", `"trailing "`},
		{"a: b", `"a: b"`},
		{"-leading dash", `"-leading dash"`},
		{"#tag", `"#tag"`},
		{"[x]", `"[x]"`},
		{`say "hi"`, `"say \"hi\""`},
		{"two\nlines", `"two\nlines"`},
		{"naïve: yes", `"naïve: yes"`},
		{"café: menu", `"café: menu"`},
	}
	for _, tt := range tests {
		if got := YAMLText(tt.in); got != tt.want {
			t.Errorf("YAMLText(%q) = %s, want %s", tt.in, got, tt.want)
		}
	}
}

// What YAMLText writes, ParseFrontmatter reads back unchanged. The empty string is pinned by
// TestYAMLText and TestParseFrontmatterEmptyIsList instead.
func TestYAMLTextRoundTrip(t *testing.T) {
	for _, v := range roundTripValues {
		fm, _ := ParseFrontmatter("---\nk: " + YAMLText(v) + "\n---\n")
		if got, ok := fm["k"].(string); !ok || got != v {
			t.Errorf("round trip of %q: wrote %s, read %s", v, YAMLText(v), show(fm["k"]))
		}
	}
}

var roundTripValues = []string{
	"plain",
	"Hello world (v2) a/b + c & d, it's @me",
	"a: b",
	"key: value: more",
	"café",
	"naïve: yes",
	"日本語のテキスト",
	"trailing ",
	" leading",
	`say "hi"`,
	`back\slash`,
	"two\nlines",
	"tab\there",
	"#not a comment",
	"[not, a, list]",
	"'single'",
	"''",
	"a<b>&c",
	"-",
	"---",
}

// Python roost's frontmatter reader and Go's agree on every key and value of the fixtures.
func TestParseFrontmatterMatchesPython(t *testing.T) {
	home := tempHome(t)
	files, err := filepath.Glob(filepath.Join("testdata", "frontmatter", "*.md"))
	if err != nil || len(files) == 0 {
		t.Fatalf("no fixtures: %v", err)
	}
	sort.Strings(files)
	abs := make([]string, len(files))
	for i, f := range files {
		abs[i], _ = filepath.Abs(f)
	}
	var py map[string]map[string]any
	decodeJSON(t, runPython(t, home, "frontmatter.py", abs...), &py)
	for _, path := range abs {
		text, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		fm, _ := ParseFrontmatter(string(text))
		want, ok := py[path]
		if !ok {
			t.Fatalf("python printed nothing for %s", path)
		}
		if !sameFrontmatter(fm, want) {
			t.Errorf("%s:\n go     %s\n python %s", filepath.Base(path), show(fm), show(want))
		}
	}
}

// Python roost reads what YAMLText writes back to the same string.
func TestYAMLTextReadByPython(t *testing.T) {
	home := tempHome(t)
	values := append([]string{""}, roundTripValues...)
	text := "---\n"
	for i, v := range values {
		text += "k" + string(rune('a'+i/26)) + string(rune('a'+i%26)) + ": " + YAMLText(v) + "\n"
	}
	text += "---\n"
	path := filepath.Join(home, "written.md")
	if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
		t.Fatal(err)
	}
	var py map[string]map[string]any
	decodeJSON(t, runPython(t, home, "frontmatter.py", path), &py)
	got := py[path]
	for i, v := range values {
		k := "k" + string(rune('a'+i/26)) + string(rune('a'+i%26))
		if s, ok := got[k].(string); !ok || s != v {
			t.Errorf("python read %q (written as %s) as %s", v, YAMLText(v), show(got[k]))
		}
	}
}
