package store

import (
	"os"
	"path/filepath"
	"testing"
)

// demoProjects copies testdata/projects into home's default Projects folder and adds a project
// folder with no README. It returns the Projects folder.
func demoProjects(t *testing.T, home string) string {
	t.Helper()
	dir := filepath.Join(home, ".roost", "projects")
	if err := os.MkdirAll(filepath.Dir(dir), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.CopyFS(dir, os.DirFS(filepath.Join("testdata", "projects"))); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(dir, "epsilon-noreadme"), 0o755); err != nil {
		t.Fatal(err)
	}
	return dir
}

func markDone(t *testing.T, home, id string) {
	t.Helper()
	done := filepath.Join(home, ".roost", "_done")
	if err := os.MkdirAll(done, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(done, id+".md"), []byte("# closed\n"), 0o644); err != nil {
		t.Fatal(err)
	}
}

func writeConfig(t *testing.T, home, text string) {
	t.Helper()
	dir := filepath.Join(home, ".config", "roost")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "config.json"), []byte(text), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestProjectsDir(t *testing.T) {
	tests := []struct {
		name   string
		config string // "" means no config file
		want   string // relative to HOME, unless absolute
	}{
		{"no config file", "", ".roost/projects"},
		{"no projects_dir key", `{"other": "x"}`, ".roost/projects"},
		{"invalid JSON", `{"projects_dir": `, ".roost/projects"},
		{"tilde expanded", `{"projects_dir": "~/Work/Projects"}`, "Work/Projects"},
		{"absolute path", `{"projects_dir": "/srv/demo-projects"}`, "/srv/demo-projects"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			home := tempHome(t)
			if tt.config != "" {
				writeConfig(t, home, tt.config)
			}
			want := tt.want
			if !filepath.IsAbs(want) {
				want = filepath.Join(home, want)
			}
			got, err := ProjectsDir()
			if err != nil {
				t.Fatalf("ProjectsDir: %v", err)
			}
			if filepath.Clean(got) != want {
				t.Errorf("ProjectsDir() = %q, want %q", got, want)
			}
		})
	}
}

func TestListProjectsMissingFolder(t *testing.T) {
	tempHome(t)
	got, err := ListProjects()
	if err != nil {
		t.Fatalf("ListProjects with no Projects folder: %v", err)
	}
	if len(got) != 0 {
		t.Errorf("ListProjects() = %v, want none", got)
	}
}

func TestListProjectsUsesConfiguredFolder(t *testing.T) {
	home := tempHome(t)
	writeConfig(t, home, `{"projects_dir": "~/Elsewhere"}`)
	if err := os.MkdirAll(filepath.Join(home, "Elsewhere", "only-here"), 0o755); err != nil {
		t.Fatal(err)
	}
	demoProjects(t, home) // the default folder, which must not be read
	got, err := ListProjects()
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || got[0].ID != "only-here" {
		t.Errorf("ListProjects() IDs = %v, want [only-here]", ids(got))
	}
}

func ids(ps []Project) []string {
	out := make([]string, len(ps))
	for i, p := range ps {
		out[i] = p.ID
	}
	return out
}

func sameStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

// Each folder is a project, top level only, sorted by ID; _ and . folders and plain files are not.
func TestListProjectsIDs(t *testing.T) {
	home := tempHome(t)
	demoProjects(t, home)
	got, err := ListProjects()
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"alpha-rollout", "beta-legacy", "delta-blank-desc", "epsilon-noreadme", "eta-done-status", "gamma-empty-desc", "zeta-done"}
	if !sameStrings(ids(got), want) {
		t.Errorf("ListProjects() IDs = %v, want %v", ids(got), want)
	}
}

func TestListProjectsFields(t *testing.T) {
	home := tempHome(t)
	dir := demoProjects(t, home)
	markDone(t, home, "zeta-done")
	got, err := ListProjects()
	if err != nil {
		t.Fatal(err)
	}
	byID := map[string]Project{}
	for _, p := range got {
		byID[p.ID] = p
	}
	tests := []struct {
		id                                  string
		label, desc, status, typ, cat, repo string
		tags                                []string
		sessions                            []SessionRef
		closed                              bool
	}{
		{
			id: "alpha-rollout", label: "Alpha Rollout",
			desc:   "Roll out the demo badge printers: phase one, café edition",
			status: "active", cat: "Hardware", repo: "example/alpha-rollout",
			tags: []string{"printers", "badges"},
			sessions: []SessionRef{
				{Name: "Kickoff call", ID: "00000000-0000-4000-8000-000000000001"},
				{Name: "Driver testing", ID: "00000000-0000-4000-8000-000000000002"},
			},
		},
		{id: "beta-legacy", label: "Beta Legacy", desc: "Old style summary line", status: "Closed", tags: []string{"legacy", "archive"}, closed: true},
		{id: "delta-blank-desc", label: "Delta", desc: "Blank description falls back"},
		{id: "epsilon-noreadme", label: "epsilon-noreadme"},
		{id: "eta-done-status", label: "Eta", desc: "Done is not closed for a project", status: "done"},
		{id: "gamma-empty-desc", label: "gamma-empty-desc", desc: "Fallback summary text", status: "active", typ: "research"},
		{id: "zeta-done", label: "Zeta", desc: "Closed through a close-out file", status: "active", closed: true},
	}
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			p, ok := byID[tt.id]
			if !ok {
				t.Fatalf("%s not listed", tt.id)
			}
			check := func(field, got, want string) {
				if got != want {
					t.Errorf("%s = %q, want %q", field, got, want)
				}
			}
			check("Parent", p.Parent, "")
			check("Dir", p.Dir, filepath.Join(dir, tt.id))
			check("Label", p.Label, tt.label)
			check("Description", p.Description, tt.desc)
			check("Status", p.Status, tt.status)
			check("Type", p.Type, tt.typ)
			check("Category", p.Category, tt.cat)
			check("Repo", p.Repo, tt.repo)
			if !sameStrings(p.Tags, tt.tags) {
				t.Errorf("Tags = %q, want %q", p.Tags, tt.tags)
			}
			if len(p.Sessions) != len(tt.sessions) {
				t.Errorf("Sessions = %v, want %v", p.Sessions, tt.sessions)
			} else {
				for i := range tt.sessions {
					if p.Sessions[i] != tt.sessions[i] {
						t.Errorf("Sessions[%d] = %v, want %v", i, p.Sessions[i], tt.sessions[i])
					}
				}
			}
			if p.Closed != tt.closed {
				t.Errorf("Closed = %v, want %v", p.Closed, tt.closed)
			}
		})
	}
}

// Without its close-out file, zeta-done (status active) is open: the file alone closes it.
func TestDoneFileCloses(t *testing.T) {
	home := tempHome(t)
	demoProjects(t, home)
	before, err := ReadProject("zeta-done")
	if err != nil {
		t.Fatal(err)
	}
	markDone(t, home, "zeta-done")
	after, err := ReadProject("zeta-done")
	if err != nil {
		t.Fatal(err)
	}
	if before.Closed || !after.Closed {
		t.Errorf("Closed before/after the _done file = %v/%v, want false/true", before.Closed, after.Closed)
	}
}

func TestSubProjects(t *testing.T) {
	home := tempHome(t)
	dir := demoProjects(t, home)
	got, err := SubProjects("alpha-rollout")
	if err != nil {
		t.Fatal(err)
	}
	want := []Project{
		{ID: "alpha-rollout/badge-printers", Label: "Badge printers", Description: "Swap the badge printers", Status: "active", Type: "feature"},
		{ID: "alpha-rollout/old-drivers", Label: "Old drivers", Description: "Remove the old drivers", Status: "done", Type: "chore", Closed: true},
		{ID: "alpha-rollout/retired-idea", Label: "Retired idea", Description: "An idea set aside", Status: "CLOSED", Type: "research", Closed: true},
	}
	if !sameStrings(ids(got), ids(want)) {
		t.Fatalf("SubProjects IDs = %v, want %v", ids(got), ids(want))
	}
	slugs := []string{"badge-printers", "old-drivers", "retired-idea"}
	for i, w := range want {
		g := got[i]
		w.Parent = "alpha-rollout"
		w.Dir = filepath.Join(dir, "alpha-rollout", "sub", slugs[i])
		if g.Parent != w.Parent || g.Dir != w.Dir || g.Label != w.Label || g.Description != w.Description ||
			g.Status != w.Status || g.Type != w.Type || g.Closed != w.Closed {
			t.Errorf("SubProjects[%d] = %+v\nwant %+v", i, g, w)
		}
	}
}

func TestReadProject(t *testing.T) {
	home := tempHome(t)
	dir := demoProjects(t, home)
	tests := []struct {
		id, parent, dir, label, typ, status string
		closed                              bool
	}{
		{"alpha-rollout", "", filepath.Join(dir, "alpha-rollout"), "Alpha Rollout", "", "active", false},
		{"beta-legacy", "", filepath.Join(dir, "beta-legacy"), "Beta Legacy", "", "Closed", true},
		{"alpha-rollout/badge-printers", "alpha-rollout", filepath.Join(dir, "alpha-rollout", "sub", "badge-printers"), "Badge printers", "feature", "active", false},
		{"alpha-rollout/old-drivers", "alpha-rollout", filepath.Join(dir, "alpha-rollout", "sub", "old-drivers"), "Old drivers", "chore", "done", true},
	}
	for _, tt := range tests {
		t.Run(tt.id, func(t *testing.T) {
			p, err := ReadProject(tt.id)
			if err != nil {
				t.Fatalf("ReadProject(%q): %v", tt.id, err)
			}
			if p.ID != tt.id || p.Parent != tt.parent || p.Dir != tt.dir || p.Label != tt.label ||
				p.Type != tt.typ || p.Status != tt.status || p.Closed != tt.closed {
				t.Errorf("ReadProject(%q) = %+v", tt.id, p)
			}
		})
	}
}

func TestReadProjectMissing(t *testing.T) {
	home := tempHome(t)
	demoProjects(t, home)
	for _, id := range []string{"no-such-project", "alpha-rollout/no-such-sub", "no-such-project/badge-printers"} {
		if _, err := ReadProject(id); err == nil {
			t.Errorf("ReadProject(%q) gave no error", id)
		}
	}
}

// A project and sub-project made by Python roost read back in Go with the same label, description,
// status and type. A sub-project's label here is its README heading (Python calls it the title).
func TestReadProjectMadeByPython(t *testing.T) {
	home := tempHome(t)
	var py map[string]map[string]string
	decodeJSON(t, runPython(t, home, "make_projects.py"), &py)
	for _, side := range []string{"project", "sub"} {
		want := py[side]
		p, err := ReadProject(want["id"])
		if err != nil {
			t.Fatalf("ReadProject(%q): %v", want["id"], err)
		}
		got := map[string]string{"id": p.ID, "label": p.Label, "description": p.Description, "status": p.Status, "type": p.Type}
		for k, w := range want {
			if got[k] != w {
				t.Errorf("%s %s: go %q, python %q", side, k, got[k], w)
			}
		}
	}
	list, err := ListProjects()
	if err != nil || !sameStrings(ids(list), []string{"demo-launch"}) {
		t.Errorf("ListProjects() = %v, %v; want [demo-launch]", ids(list), err)
	}
	subs, err := SubProjects("demo-launch")
	if err != nil || !sameStrings(ids(subs), []string{"demo-launch/badge-printers"}) {
		t.Errorf("SubProjects(demo-launch) = %v, %v; want [demo-launch/badge-printers]", ids(subs), err)
	}
}
