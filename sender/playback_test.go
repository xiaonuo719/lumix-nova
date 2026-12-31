package main

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const playbackState = "7\t2\t100/A B.JPG\n"

func writeFixture(t *testing.T, path, data string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
}

func playbackFixture(t *testing.T) playbackSource {
	t.Helper()
	s := playbackSource{state: filepath.Join(t.TempDir(), "view"), roots: []string{t.TempDir(), t.TempDir()}}
	writeFixture(t, s.state, playbackState)
	for _, root := range s.roots {
		if err := os.Mkdir(filepath.Join(root, "100"), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.Rename(sample(t), filepath.Join(root, "100", "A B.JPG")); err != nil {
			t.Fatal(err)
		}
	}
	return s
}

func TestPlaybackInvalid(t *testing.T) {
	s := playbackFixture(t)
	for _, state := range []string{"", "7\t1\t100/A B.JPG", playbackState + playbackState, "0\t2\t100/A B.JPG\n",
		"7\t0\t100/A B.JPG\n", "7\t3\t100/A B.JPG\n", "7\t2\t/100/A B.JPG\n",
		"7\t2\t../100/A B.JPG\n", "7\t2\t100//A B.JPG\n", "7\t2\t100/A B.JPG\tfoo\n",
		"7\t2\t100/missing.JPG\n", strings.Repeat("1", 4096) + playbackState} {
		writeFixture(t, s.state, state)
		if _, err := s.Select(controls{}, io.Discard); err == nil {
			t.Fatalf("accepted %q", state)
		}
	}
	if err := os.Symlink(filepath.Join(s.roots[0], "100"), filepath.Join(s.roots[1], "alias")); err != nil {
		t.Fatal(err)
	}
	writeFixture(t, s.state, "8\t2\talias/A B.JPG\n")
	if _, err := s.Select(controls{}, io.Discard); err == nil {
		t.Fatal("followed an album symlink")
	}
}

func TestPlaybackFlow(t *testing.T) {
	for _, tc := range []struct{ change, keys string }{
		{"send", "ok\ndown\nok\n"}, {"cancel", "ok\nok\n"}, {"slot", "ok\ndown\nok\n"},
		{"revision", "ok\ndown\nok\n"}, {"missing", "ok\ndown\nok\n"}, {"replace", "ok\ndown\nok\n"},
		{"invalid", "ok\ndown\nok\n"}, {"card", "ok\ndown\nok\n"},
		{"path", "ok\ndown\nok\n"}, {"failure", "ok\ndown\nok\n"},
	} {
		t.Run(tc.change, func(t *testing.T) {
			s := playbackFixture(t)
			var prompts, events bytes.Buffer
			out := statusOutput{Writer: &prompts, stream: &events}
			photos, err := s.Select(controls{}, out)
			if err != nil {
				t.Fatal(err)
			}
			path := filepath.Join(s.roots[1], "100", "A B.JPG")
			if len(photos) != 1 || photos[0].path != path || !strings.Contains(prompts.String(), "卡2 / 100/A B.JPG") {
				t.Fatal(photos, prompts.String())
			}
			defer photos[0].playback.file.Close()
			dir := t.TempDir()
			bin := filepath.Join(dir, "owly")
			t.Setenv("TARGET", path)
			t.Setenv("CASE", tc.change)
			t.Setenv("MARKER", bin+".called")
			t.Setenv("TMPDIR", dir)
			// Replace the pathname after confirmation, before the backend reads it.
			script := "#!/bin/sh\nset -e\ncase $1 in\nbrowse) cat <<'EOF2'\n" + peers + "EOF2\n;;\n" + `
send)
  echo "$5" > "$MARKER"
  test "$#" -eq 5
  test "${5##*/}" = "A B.JPG"
  if [ "$CASE" = failure ]; then exit 2; fi
  mv "$TARGET" "$TARGET.old"
  echo wrong > "$TARGET"
  cmp "$TARGET.old" "$5"
  ;;
*) exit 2;;
esac
`
			if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
				t.Fatal(err)
			}
			switch tc.change {
			case "slot":
				writeFixture(t, s.state, "7\t1\t100/A B.JPG\n")
			case "path":
				writeFixture(t, s.state, "7\t2\t100/B.JPG\n")
			case "revision":
				writeFixture(t, s.state, "9\t2\t100/A B.JPG\n")
			case "invalid":
				writeFixture(t, s.state, "")
			case "missing":
				err = os.Remove(path)
			case "replace":
				if err = os.Rename(sample(t), path); err == nil {
					m := photos[0].info.ModTime()
					err = os.Chtimes(path, m, m)
				}
			case "card":
				root := s.roots[1]
				old := filepath.Join(t.TempDir(), "old")
				if err := os.Rename(root, old); err != nil {
					t.Fatal(err)
				}
				if err := os.Mkdir(root, 0700); err != nil {
					t.Fatal(err)
				}
				err = os.Rename(filepath.Join(old, "100"), filepath.Join(root, "100"))
			}
			if err != nil {
				t.Fatal(err)
			}
			err = run(context.Background(), bin, photos, presses(tc.keys), out, 1, time.Second, false)
			marker, readErr := os.ReadFile(os.Getenv("MARKER"))
			if tc.change == "send" || tc.change == "failure" {
				if (err == nil) != (tc.change == "send") || readErr != nil || events.String() != "search\nselect\nrequest\n" {
					t.Fatal(err, readErr, events.String())
				}
				if _, err := os.Lstat(filepath.Dir(strings.TrimSpace(string(marker)))); !os.IsNotExist(err) {
					t.Fatal("temporary directory left behind")
				}
			} else if err == nil || !os.IsNotExist(readErr) || events.String() != "search\nselect\n" || (tc.change == "cancel") != errors.Is(err, errCancelled) {
				t.Fatal(err, readErr, events.String())
			}
		})
	}
}
