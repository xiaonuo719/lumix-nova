package main

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"image"
	"image/jpeg"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const peers = `{"event":"ready"}
{"event":"receiver","id":"ab12","name":"iPhone","address":"[fe80::1%4]:8770"}
{"event":"receiver","id":"ab12","name":"iPhone"}
{"event":"receiver","id":"cd34","name":"iPhone"}
`

func TestBrowse(t *testing.T) {
	p, e := parse(strings.NewReader(peers))
	if e != nil || len(p) != 2 || p[1].ID != "cd34" {
		t.Fatal(p, e)
	}
	for _, bad := range []string{"", "oops", `{"event":"receiver","id":"-x"}`, `{"event":"receiver","id":"a\nb"}`} {
		if _, e := parse(strings.NewReader(bad)); e == nil {
			t.Fatal(bad)
		}
	}
}
func sample(t *testing.T) string {
	path := filepath.Join(t.TempDir(), "A B.JPG")
	f, e := os.Create(path)
	if e != nil {
		t.Fatal(e)
	}
	if e = jpeg.Encode(f, image.NewRGBA(image.Rect(0, 0, 8, 8)), nil); e != nil {
		t.Fatal(e)
	}
	f.Close()
	return path
}
func TestFlow(t *testing.T) {
	path := sample(t)
	for _, c := range []struct {
		input string
		sent  bool
		fail  bool
		ok    bool
	}{
		{"2\nYES\n", true, false, true}, {"1\nNO\n", false, false, false}, {"3\nYES\n", false, false, false}, {"2\nYES\n", true, true, false}, {"", false, false, false}} {
		dir := t.TempDir()
		bin := filepath.Join(dir, "owly")
		t.Setenv("LOGFILE", filepath.Join(dir, "out"))
		script := "#!/bin/sh\ncase $1 in\nbrowse) cat <<'EOF2'\n" + peers + "EOF2\n;;\nsend) printf '%s\\n' \"$@\" > \"$LOGFILE\"; exit " + map[bool]string{true: "1", false: "0"}[c.fail] + ";;\n*) exit 2;; esac\n"
		if e := os.WriteFile(bin, []byte(script), 0700); e != nil {
			t.Fatal(e)
		}
		var out bytes.Buffer
		photos, err := selectPhotos([]string{path})
		if err != nil {
			t.Fatal(err)
		}
		e := run(context.Background(), bin, photos, bufio.NewScanner(strings.NewReader(c.input)), &out, 1, time.Second)
		got, err := os.ReadFile(os.Getenv("LOGFILE"))
		if (e == nil) != c.ok || (err == nil) != c.sent || c.sent && string(got) != "send\n--to\ncd34\n--\n"+path+"\n" {
			t.Fatalf("%+v %v %s %s", c, e, got, out.String())
		}
	}
}

func TestChangedFile(t *testing.T) {
	path := sample(t)
	p, e := inspect(path)
	if e != nil {
		t.Fatal(e)
	}
	os.WriteFile(path, []byte("incomplete"), 0600)
	if send(context.Background(), "/bin/true", []photo{p}, receiver{}, time.Second, io.Discard) == nil {
		t.Fatal("changed file accepted")
	}
}
func TestTimeout(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	os.WriteFile(bin, []byte("#!/bin/sh\nexec sleep 10\n"), 0700)
	p, e := inspect(sample(t))
	if e != nil {
		t.Fatal(e)
	}
	if send(context.Background(), bin, []photo{p}, receiver{}, 50*time.Millisecond, io.Discard) != context.DeadlineExceeded {
		t.Fatal("missing timeout")
	}
}
func TestRadio(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	os.WriteFile(bin, []byte("#!/bin/sh\necho '{\"event\":\"ready\"}'\nexec sleep 20\n"), 0700)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	cleanup, e := startRadio(ctx, bin, cancel)
	if e != nil {
		t.Fatal(e)
	}
	cleanup()
	select {
	case <-ctx.Done():
	case <-time.After(time.Second):
		t.Fatal("radio still active")
	}
}

func TestBatch(t *testing.T) {
	a := sample(t)
	b := sample(t)
	if _, err := selectPhotos([]string{a, b}); err == nil {
		t.Fatal("same basename")
	}
	c := filepath.Join(filepath.Dir(b), "second.JPG")
	if err := os.Rename(b, c); err != nil {
		t.Fatal(err)
	}
	photos, err := selectPhotos([]string{a, c, a})
	if err != nil || len(photos) != 2 {
		t.Fatal(photos, err)
	}
	bin := filepath.Join(t.TempDir(), "owly")
	if err = os.WriteFile(bin, []byte("#!/bin/sh\n[ \"$#\" = 6 ] || exit 2\nexit 1\n"), 0700); err != nil {
		t.Fatal(err)
	}
	if !errors.Is(send(context.Background(), bin, photos, receiver{ID: "123"}, time.Second, io.Discard), errDeclined) {
		t.Fatal("decline was not recognized")
	}
}

func TestPicker(t *testing.T) {
	root := t.TempDir()
	for _, name := range []string{"100", "101"} {
		d := filepath.Join(root, name)
		if err := os.Mkdir(d, 0700); err != nil {
			t.Fatal(err)
		}
		for _, n := range []string{"1.JPG", "2.jpeg", "3.jpg", "4.jpg", "5.jpg", "6.RW2", ".hidden.jpg"} {
			if err := os.WriteFile(filepath.Join(d, n), nil, 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
	if err := os.Symlink(sample(t), filepath.Join(root, "link.jpg")); err != nil {
		t.Fatal(err)
	}
	list, err := catalog([]string{root})
	if err != nil || len(list) != 10 {
		t.Fatal(err, list)
	}
	in := bufio.NewScanner(strings.NewReader("n\np\nn\n1 10\nYES\n"))
	paths, err := pick(list, in, io.Discard)
	if err != nil || len(paths) != 2 || paths[1] != list[9].path || !in.Scan() || in.Text() != "YES" {
		t.Fatal(err, paths)
	}
	for _, line := range []string{"", "0", "11", "1 -1"} {
		if _, err := pick(list, bufio.NewScanner(strings.NewReader(line)), io.Discard); err == nil {
			t.Fatal(line)
		}
	}
}
func TestProgress(t *testing.T) {
	var out bytes.Buffer
	p := progress{out: &out}
	for _, s := range []string{"1 / 1 bytes\racc", "epted\n\r5 / ", "10 bytes\r5 / 10 bytes\r11 / 10 bytes\r1 / 0 bytes\r10 / 10 bytes\n"} {
		p.Write([]byte(s))
	}
	if strings.Count(out.String(), "%") != 2 || !strings.Contains(out.String(), "50%") || !strings.Contains(out.String(), "100%") {
		t.Fatal(out.String())
	}
}

func TestSlowTransfer(t *testing.T) {
	p, err := inspect(sample(t))
	if err != nil {
		t.Fatal(err)
	}
	bin := filepath.Join(t.TempDir(), "mock")
	// Total duration exceeds timeout, but the byte counter advances below 1%.
	script := `#!/bin/sh
printf 'accepted\n' >&2
for n in 1 2 3 4 5; do
 sleep .10
 printf '%s / 10000 bytes\r' "$n" >&2
done
`
	if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	if err := send(context.Background(), bin, []photo{p}, receiver{}, 350*time.Millisecond, io.Discard); err != nil {
		t.Fatal(err)
	}
}
func TestNoRenewalOnRepeatedProgress(t *testing.T) {
	count := 0
	p := progress{out: io.Discard, touch: func() { count++ }}
	io.WriteString(&p, "accepted\naccepted\n10 / 100 bytes\r10 / 100 bytes\r9 / 100 bytes\r200 / 100 bytes\r")
	if count != 2 {
		t.Fatal(count)
	}
}
