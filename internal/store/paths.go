package store

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
)

// Home is the person's home folder, from $HOME.
func Home() (string, error) {
	return os.UserHomeDir()
}

// RoostHome is ~/.roost.
func RoostHome() (string, error) {
	home, err := Home()
	if err != nil {
		return "", err
	}
	return filepath.Join(home, ".roost"), nil
}

// ConfigPath is ~/.config/roost/config.json.
func ConfigPath() (string, error) {
	home, err := Home()
	if err != nil {
		return "", err
	}
	return filepath.Join(home, ".config", "roost", "config.json"), nil
}

// Config reads config.json. A missing or unreadable file, or invalid JSON, is an empty config.
func Config() map[string]any {
	cfg := map[string]any{}
	path, err := ConfigPath()
	if err != nil {
		return cfg
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return cfg
	}
	if json.Unmarshal(data, &cfg) != nil {
		return map[string]any{}
	}
	return cfg
}

// ProjectsDir is the Projects folder: config's projects_dir with ~ expanded, else ~/.roost/projects.
func ProjectsDir() (string, error) {
	home, err := Home()
	if err != nil {
		return "", err
	}
	dir, _ := Config()["projects_dir"].(string)
	if dir == "" {
		dir = "~/.roost/projects"
	}
	return expandHome(dir, home), nil
}

func expandHome(path, home string) string {
	if path == "~" {
		return home
	}
	if rest, ok := strings.CutPrefix(path, "~/"); ok {
		return filepath.Join(home, rest)
	}
	return path
}
